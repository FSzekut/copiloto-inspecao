"""Gera o banco sintético de checklists de inspeção de campo.

Uso:
    .venv/bin/python -m copiloto.dados.gerar [--saida data/inspecao.db] [--semente N]

Determinístico: a mesma semente produz o mesmo banco, byte a byte no conteúdo. Nenhum dado real: os nomes são
combinações aleatórias de listas de nomes e sobrenomes comuns.

Regras sintéticas (a avaliação pode conferir qualquer número com elas):
- índice de segurança = 100 × itens CONFORME / itens aplicáveis (NAO_SE_APLICA fica fora), com 1 casa
- média técnica = média das 5 notas técnicas; média comportamental = média das 4 comportamentais (2 casas)
- índice global = 0,4 × índice de segurança + 0,3 × média técnica × 20 + 0,3 × média comportamental × 20 (1 casa)
- parecer: ALERTA_CRITICO se houver não conformidade em desenergização, aterramento ou recusa de risco, ou índice
  global < 70; ATENCAO_REQUERIDA se houver qualquer outra não conformidade ou índice global < 80; senão
  EVOLUCAO_SATISFATORIA
- ciclo: semanas 1–4 = CICLO_30, 5–8 = CICLO_60, 9–12 = CICLO_90

Padrões plantados de propósito, para as perguntas da avaliação terem o que encontrar:
- REINCIDENTES: 6 técnicos com não conformidade de segurança em 3 semanas, duas delas seguidas
- UNIDADE_FRACA: as notas técnicas da unidade LES2 ficam ~0,6 abaixo das demais
- TUTOR_CRITICO: os técnicos do tutor TUTOR_CRITICO têm notas comportamentais mais baixas e 4× mais não
  conformidades (entre tutores com pelo menos 30 checklists, é o de maior taxa de alerta)
- DESLIGADOS: 6 técnicos desligados no meio do programa, sem checklist a partir da semana do desligamento
- Curva de aprendizado: as notas sobem ao longo das semanas; ~5% das semanas ficam sem checklist
"""
from __future__ import annotations

import argparse
import os
import random
import sqlite3
import tempfile
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from copiloto import config

ESQUEMA = Path(__file__).with_name("esquema.sql")

REGIONAIS = {
    "Norte": ["NOR1", "NOR2", "NOR3"],
    "Noroeste": ["NOE1", "NOE2"],
    "Oeste": ["OES1", "OES2", "OES3"],
    "Centro-Sul": ["CSU1", "CSU2", "CSU3"],
    "Leste": ["LES1", "LES2", "LES3"],
    "Litoral": ["LIT1", "LIT2"],
}
UNIDADE_FRACA = "LES2"
TUTOR_CRITICO = "Rogério Vasconcelos"
N_TECNICOS = 150
N_REINCIDENTES = 6
N_DESLIGADOS = 6
PROB_SEMANA_FALTANTE = 0.05

ITENS_SEG = ["seg_apr", "seg_epi_epc", "seg_desenergizacao", "seg_aterramento",
             "seg_altura_isolamento", "seg_recusa_risco"]
ITENS_CRITICOS = {"seg_desenergizacao", "seg_aterramento", "seg_recusa_risco"}
# Probabilidade de o item não se aplicar ao serviço da semana
PROB_NSA = {"seg_apr": 0.0, "seg_epi_epc": 0.0, "seg_desenergizacao": 0.10,
            "seg_aterramento": 0.15, "seg_altura_isolamento": 0.30, "seg_recusa_risco": 0.0}
NOTAS_TEC = ["tec_interpretacao_os", "tec_qualidade_montagem", "tec_uso_ferramentas",
             "tec_diagnostico", "tec_ritmo_foco"]
NOTAS_COMP = ["comp_receptividade", "comp_comunicacao", "comp_cuidado_veiculo", "comp_postura_cliente"]

NOMES = ["Ana", "Bruno", "Carla", "Diego", "Eduarda", "Felipe", "Gabriela", "Henrique", "Isabela", "João",
         "Karina", "Lucas", "Mariana", "Nicolas", "Olívia", "Paulo", "Rafaela", "Samuel", "Tatiane", "Vinícius",
         "Amanda", "Caio", "Débora", "Enzo", "Fernanda", "Gustavo", "Helena", "Igor", "Juliana", "Leonardo",
         "Marcelo", "Natália", "Otávio", "Priscila", "Renan", "Sabrina", "Thiago", "Viviane", "Wesley", "Yasmin"]
SOBRENOMES = ["Almeida", "Barbosa", "Cardoso", "Dias", "Esteves", "Ferreira", "Gomes", "Hoffmann", "Lima",
              "Machado", "Nascimento", "Oliveira", "Pereira", "Queiroz", "Ribeiro", "Santos", "Teixeira",
              "Vieira", "Xavier", "Zanella", "Andrade", "Batista", "Correia", "Duarte", "Fonseca", "Garcia",
              "Lopes", "Moraes", "Nogueira", "Pacheco", "Rocha", "Siqueira", "Tavares", "Vasconcelos", "Wolff",
              "Moreira", "Freitas", "Campos", "Peixoto", "Ramos"]

PONTOS = ["Boa leitura da ordem de serviço", "Organização da viatura", "Comunicação clara com o cliente",
          "Cuidado com as ferramentas", "Iniciativa na análise de risco", "Agilidade sem perder qualidade"]
ACOES = ["Reforçar o uso do EPI em todas as etapas", "Revisar o procedimento de bloqueio",
         "Acompanhar o diagnóstico com o tutor", "Treinar a montagem com o supervisor"]


@dataclass
class Tecnico:
    id: int
    matricula: str
    nome: str
    nivel: str
    unidade: str
    tutor: str
    habilidade: float          # nível técnico de partida
    postura: float             # nível comportamental de partida
    risco: float               # propensão a não conformidade
    ativo: int = 1
    semana_desligamento: int | None = None


def _ciclo(semana: int) -> str:
    return "CICLO_30" if semana <= 4 else "CICLO_60" if semana <= 8 else "CICLO_90"


def _nota(rng: random.Random, media: float) -> int:
    return max(1, min(5, round(rng.gauss(media, 0.6))))


def _nomes_unicos(rng: random.Random, n: int, usados: set[str]) -> list[str]:
    saida = []
    while len(saida) < n:
        nome = f"{rng.choice(NOMES)} {rng.choice(SOBRENOMES)}"
        if nome not in usados:
            usados.add(nome)
            saida.append(nome)
    return saida


def _montar_pessoas(rng: random.Random):
    usados: set[str] = {TUTOR_CRITICO}
    unidades = [(sigla, f"Base {regional} {sigla[-1]}", regional)
                for regional, siglas in REGIONAIS.items() for sigla in siglas]

    # 2 a 4 tutores por unidade; o tutor crítico fica numa unidade fixa
    tutores_por_unidade: dict[str, list[str]] = {}
    for sigla, _, _ in unidades:
        tutores_por_unidade[sigla] = _nomes_unicos(rng, rng.randint(2, 4), usados)
    tutores_por_unidade["OES2"][0] = TUTOR_CRITICO

    # Avaliadores fixos por regional: supervisor, técnico de segurança (TST) e gerente
    avaliadores = {reg: dict(zip(("SUPERVISOR", "TST", "GERENTE"), _nomes_unicos(rng, 3, usados)))
                   for reg in REGIONAIS}

    pesos = [rng.uniform(0.6, 1.4) for _ in unidades]
    nomes_tec = _nomes_unicos(rng, N_TECNICOS, usados)
    tecnicos = []
    for i, nome in enumerate(nomes_tec, start=1):
        sigla = rng.choices([u[0] for u in unidades], weights=pesos)[0]
        tutor = rng.choice(tutores_por_unidade[sigla])
        habilidade = rng.gauss(3.3, 0.35) - (0.6 if sigla == UNIDADE_FRACA else 0.0)
        postura = rng.gauss(3.7, 0.3) - (0.7 if tutor == TUTOR_CRITICO else 0.0)
        risco = 0.012 * (4.0 if tutor == TUTOR_CRITICO else 1.0)
        tecnicos.append(Tecnico(i, f"T{10000 + i}", nome, "Técnico II" if rng.random() < 0.3 else "Técnico I",
                                sigla, tutor, habilidade, postura, risco))

    for t in rng.sample(tecnicos, N_DESLIGADOS):
        t.ativo = 0
        t.semana_desligamento = rng.randint(3, 9)

    candidatos = [t for t in tecnicos if t.ativo and t.tutor != TUTOR_CRITICO]
    reincidentes = {}
    for t in rng.sample(candidatos, N_REINCIDENTES):
        a = rng.randint(2, 10)                       # duas semanas seguidas: a e a+1
        b = rng.choice([s for s in range(1, 13) if abs(s - a) > 2 and abs(s - (a + 1)) > 2])
        reincidentes[t.id] = ({a, a + 1, b}, rng.choice(["seg_epi_epc", "seg_aterramento", "seg_apr"]))
    return unidades, tecnicos, avaliadores, reincidentes


def gerar(caminho: Path = config.CAMINHO_BANCO, semente: int = config.SEMENTE) -> dict:
    rng = random.Random(semente)
    unidades, tecnicos, avaliadores, reincidentes = _montar_pessoas(rng)
    regional_de = {u[0]: u[2] for u in unidades}

    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=caminho.parent, suffix=".tmp")
    os.close(fd)
    con = sqlite3.connect(tmp)
    try:
        con.executescript(ESQUEMA.read_text(encoding="utf-8"))
        con.executemany("INSERT INTO unidade VALUES (?, ?, ?)", unidades)

        for t in tecnicos:
            deslig = None
            if not t.ativo:
                deslig = (config.INICIO_PROGRAMA + timedelta(weeks=t.semana_desligamento - 1, days=2)).isoformat()
            con.execute("INSERT INTO tecnico VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (t.id, t.matricula, t.nome, t.nivel, t.unidade, t.tutor,
                         config.INICIO_PROGRAMA.isoformat(), t.ativo, deslig))

        n = 0
        for t in tecnicos:
            for semana in range(1, config.SEMANAS + 1):
                if t.semana_desligamento and semana >= t.semana_desligamento:
                    break
                if rng.random() < PROB_SEMANA_FALTANTE and t.id not in reincidentes:
                    continue
                n += 1
                con.execute(_INSERT_CHECKLIST, _linha_checklist(rng, n, t, semana, avaliadores[regional_de[t.unidade]],
                                                                reincidentes.get(t.id)))
        _inserir_usuarios(con, semente, unidades)
        con.commit()
    finally:
        con.close()
    os.replace(tmp, caminho)
    return {"unidades": len(unidades), "tecnicos": len(tecnicos), "checklists": n,
            "reincidentes": sorted(reincidentes), "desligados": sorted(t.id for t in tecnicos if not t.ativo)}


def _linha_checklist(rng: random.Random, n: int, t: Tecnico, semana: int, avaliadores: dict, reincidencia) -> tuple:
    data = config.INICIO_PROGRAMA + timedelta(weeks=semana - 1, days=rng.randint(0, 4))
    perfil = rng.choices(["TUTOR", "SUPERVISOR", "TST", "GERENTE"], weights=[40, 30, 20, 10])[0]
    avaliador = t.tutor if perfil == "TUTOR" else avaliadores[perfil]

    # Segurança: a chance de não conformidade cai com as semanas
    p_nc = t.risco * (1.6 - semana / 12)
    itens = {}
    for item in ITENS_SEG:
        if rng.random() < PROB_NSA[item]:
            itens[item] = "NAO_SE_APLICA"
        else:
            itens[item] = "NAO_CONFORME" if rng.random() < p_nc else "CONFORME"
    if reincidencia and semana in reincidencia[0]:
        itens[reincidencia[1]] = "NAO_CONFORME"
    aplicaveis = [v for v in itens.values() if v != "NAO_SE_APLICA"]
    conformes = sum(v == "CONFORME" for v in aplicaveis)
    indice_seg = round(100 * conformes / len(aplicaveis), 1)
    tem_nc = int(any(v == "NAO_CONFORME" for v in itens.values()))

    ganho = 0.07 * (semana - 1)                       # curva de aprendizado
    tec = [_nota(rng, t.habilidade + ganho) for _ in NOTAS_TEC]
    comp = [_nota(rng, t.postura + ganho / 2) for _ in NOTAS_COMP]
    media_tec = round(sum(tec) / len(tec), 2)
    media_comp = round(sum(comp) / len(comp), 2)
    indice_global = round(0.4 * indice_seg + 0.3 * media_tec * 20 + 0.3 * media_comp * 20, 1)

    critica = any(itens[i] == "NAO_CONFORME" for i in ITENS_CRITICOS)
    if critica or indice_global < 70:
        parecer = "ALERTA_CRITICO"
    elif tem_nc or indice_global < 80:
        parecer = "ATENCAO_REQUERIDA"
    else:
        parecer = "EVOLUCAO_SATISFATORIA"

    if not tem_nc:
        status = "NAO_APLICAVEL"
    elif semana <= 9:
        status = rng.choices(["CONCLUIDO", "EM_TRATATIVA"], weights=[85, 15])[0]
    else:
        status = rng.choices(["ABERTO", "EM_TRATATIVA", "CONCLUIDO"], weights=[50, 35, 15])[0]

    canal = "CELULAR" if rng.random() < 0.8 else "INTRANET"
    lat, lon = (round(rng.uniform(-25.5, -23.0), 5), round(rng.uniform(-53.5, -48.5), 5)) if canal == "CELULAR" else (None, None)
    return (n, f"CHK-{n:06d}", t.id, t.unidade, semana, _ciclo(semana), data.isoformat(), perfil, avaliador, t.tutor,
            *[itens[i] for i in ITENS_SEG], tem_nc, indice_seg, *tec, media_tec, *comp, media_comp, indice_global,
            parecer, canal, status, rng.choice(PONTOS), rng.choice(ACOES) if tem_nc or media_tec < 3 else "",
            "data:image/png;base64,SINTETICO", lat, lon)


def _inserir_usuarios(con: sqlite3.Connection, semente: int, unidades: list[tuple]) -> None:
    """Usuários do copiloto, com gerador próprio: incluir ou mudar usuários não altera técnicos nem checklists.

    Um gestor por unidade (login g.<sigla>), dois gestores de regional (gr.leste, gr.oeste), um gestor sem base
    (g.sembase, cai na visão geral), 2 ADMIN, 3 SESMT e 3 CONSULTA.
    """
    rng = random.Random(semente + 1)
    usados = {r[0] for r in con.execute("SELECT nome FROM tecnico UNION SELECT tutor_nome FROM tecnico "
                                        "UNION SELECT avaliador_nome FROM checklist")}
    linhas = [(f"g.{sigla.lower()}", "GESTOR", sigla, None) for sigla, _, _ in unidades]
    linhas += [("gr.leste", "GESTOR", None, "Leste"), ("gr.oeste", "GESTOR", None, "Oeste"),
               ("g.sembase", "GESTOR", None, None)]
    linhas += [(f"admin{i}", "ADMIN", None, None) for i in (1, 2)]
    linhas += [(f"sesmt{i}", "SESMT", None, None) for i in (1, 2, 3)]
    linhas += [(f"consulta{i}", "CONSULTA", None, None) for i in (1, 2, 3)]
    nomes = _nomes_unicos(rng, len(linhas), usados)
    con.executemany("INSERT INTO usuario VALUES (?, ?, ?, ?, ?)",
                    [(login, nome, perfil, uni, reg) for (login, perfil, uni, reg), nome in zip(linhas, nomes)])


_COLUNAS = ["id", "codigo", "tecnico_id", "unidade_sigla", "semana", "ciclo", "data_avaliacao", "avaliador_perfil",
            "avaliador_nome", "tutor_nome", *ITENS_SEG, "tem_nao_conformidade", "indice_seguranca", *NOTAS_TEC,
            "media_tecnica", *NOTAS_COMP, "media_comportamental", "indice_global", "parecer", "canal",
            "status_tratativa", "pontos_destaque", "acoes_corretivas", "assinatura_base64", "gps_latitude",
            "gps_longitude"]
_INSERT_CHECKLIST = f"INSERT INTO checklist ({', '.join(_COLUNAS)}) VALUES ({', '.join('?' * len(_COLUNAS))})"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--saida", type=Path, default=config.CAMINHO_BANCO)
    ap.add_argument("--semente", type=int, default=config.SEMENTE)
    args = ap.parse_args()
    r = gerar(args.saida, args.semente)
    print(f"{args.saida}: {r['unidades']} unidades, {r['tecnicos']} técnicos, {r['checklists']} checklists")
    print(f"reincidentes (tecnico_id): {r['reincidentes']} · desligados: {r['desligados']}")


if __name__ == "__main__":
    main()
