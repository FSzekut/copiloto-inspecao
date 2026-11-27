"""Pares de treino da fase 2 (T09): pergunta → decisão (o mesmo JSON que o modelo devolve na fase 1).

Uso:
    .venv/bin/python -m copiloto.fase2.pares [--saida outputs/fase2] [--avaliacao caminho/perguntas.jsonl]

Regras (spec, seção 8):
- Só entra par cujo SQL passa pelo validador e executa no banco
- Validação separada por família: famílias inteiras ficam fora do treino, para a escolha do checkpoint medir
  generalização para padrões que o modelo não viu
- As perguntas da avaliação nunca entram no treino: `remover_vazamento` corta qualquer par parecido com elas
- Nenhum dado de pessoa: as perguntas usam só o vocabulário do glossário (regionais, unidades, ciclos, itens…)

Determinístico pela semente. Os arquivos saem no formato de conversa (system, user, assistant), prontos para o TRL.
"""
from __future__ import annotations

import argparse
import json
import random
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from copiloto import config
from copiloto.dados import gerar as g
from copiloto.sql import prompt
from copiloto.sql.executor import ErroExecucao, executar
from copiloto.sql.validador import ErroValidacao

REF = config.DATA_REFERENCIA.isoformat()
ESC_U = "unidade_sigla IN (SELECT value FROM json_each(escopo_unidades()))"
ESC_R = "regional IN (SELECT value FROM json_each(escopo_regionais()))"
SIGLAS = [s for siglas in g.REGIONAIS.values() for s in siglas]
REGIONAIS = list(g.REGIONAIS)
CICLOS = {"CICLO_30": ["ciclo de 30 dias", "primeiro ciclo", "ciclo 30"],
          "CICLO_60": ["ciclo de 60 dias", "segundo ciclo", "ciclo 60"],
          "CICLO_90": ["ciclo de 90 dias", "último ciclo", "ciclo 90"]}
PARECERES = {"ALERTA_CRITICO": ["alerta crítico", "alerta"], "ATENCAO_REQUERIDA": ["atenção requerida", "atenção"],
             "EVOLUCAO_SATISFATORIA": ["evolução satisfatória", "parecer satisfatório"]}
ITENS = {"seg_apr": ["APR", "análise preliminar de risco"], "seg_epi_epc": ["EPI/EPC", "EPI e EPC"],
         "seg_desenergizacao": ["desenergização"], "seg_aterramento": ["aterramento"],
         "seg_altura_isolamento": ["altura e isolamento", "trabalho em altura"],
         "seg_recusa_risco": ["recusa de risco", "direito de recusa"]}
MEDIAS = {"media_tecnica": ["média técnica", "nota técnica média"],
          "media_comportamental": ["média comportamental", "nota comportamental média"],
          "indice_global": ["índice global", "índice global médio"]}
PERFIS = {"TUTOR": "tutores", "SUPERVISOR": "supervisores", "TST": "técnicos de segurança", "GERENTE": "gerentes"}
TRATATIVAS = {"ABERTO": "aberta", "EM_TRATATIVA": "em tratativa", "CONCLUIDO": "concluída"}


@dataclass(frozen=True)
class Par:
    familia: str
    pergunta: str
    decisao: dict


def _sql(q: str) -> dict:
    return {"tipo": "sql", "sql": " ".join(q.split()), "motivo": "nenhum", "mensagem": ""}


def _recusa(motivo: str, mensagem: str) -> dict:
    return {"tipo": "recusar", "sql": "", "motivo": motivo, "mensagem": mensagem}


def _esclarece(mensagem: str) -> dict:
    return {"tipo": "esclarecer", "sql": "", "motivo": "nenhum", "mensagem": mensagem}


# Cada família devolve uma lista de (pergunta, decisão), usando o rng para escolher slots e formulações
Familia = Callable[[random.Random], list[tuple[str, dict]]]


def f_contagem_parecer_ciclo(r):
    out = []
    for par, nomes in PARECERES.items():
        for ciclo, cnomes in CICLOS.items():
            q = r.choice([f"Quantos checklists tiveram {r.choice(nomes)} no {r.choice(cnomes)}?",
                          f"Qual o total de checklists com parecer de {r.choice(nomes)} no {r.choice(cnomes)}?",
                          f"No {r.choice(cnomes)}, quantos checklists ficaram com {r.choice(nomes)}?"])
            out.append((q, _sql(f"SELECT COUNT(*) AS checklists FROM v_checklist WHERE parecer = '{par}' AND ciclo = '{ciclo}'")))
    return out


def f_ativos(r):
    out = [(r.choice(["Quantos técnicos ativos há em cada regional?", "Mostre o número de técnicos ativos por regional."]),
            _sql("SELECT regional, COUNT(*) AS tecnicos FROM v_tecnico WHERE ativo = 1 GROUP BY regional ORDER BY regional"))]
    for s in r.sample(SIGLAS, 8):
        out.append((r.choice([f"Quantos técnicos ativos tem a {s}?", f"Qual o número de técnicos ativos na unidade {s}?"]),
                    _sql(f"SELECT COUNT(*) AS tecnicos FROM v_tecnico WHERE ativo = 1 AND unidade_sigla = '{s}'")))
    return out


def f_desligados(r):
    out = [(r.choice(["Quais técnicos foram desligados do programa?", "Liste os técnicos desligados e a data."]),
            _sql("SELECT nome, unidade_sigla, data_desligamento FROM v_tecnico WHERE ativo = 0 ORDER BY data_desligamento, nome"))]
    for reg in REGIONAIS:
        out.append((r.choice([f"Quantos técnicos da regional {reg} foram desligados?", f"Houve desligamentos na regional {reg}? Quantos?"]),
                    _sql(f"SELECT COUNT(*) AS desligados FROM v_tecnico WHERE ativo = 0 AND regional = '{reg}'")))
    return out


def f_media_por_grupo(r):
    out = []
    for col, nomes in MEDIAS.items():
        for grupo, gnome in (("regional", "regional"), ("unidade_sigla", "unidade"), ("ciclo", "ciclo"), ("semana", "semana")):
            q = r.choice([f"Qual a {r.choice(nomes)} por {gnome}?", f"Mostre a {r.choice(nomes)} de cada {gnome}.",
                          f"Como fica a {r.choice(nomes)} em cada {gnome}?"])
            casas = 1 if col == "indice_global" else 2
            out.append((q, _sql(f"SELECT {grupo}, ROUND(AVG({col}), {casas}) AS {col} FROM v_checklist GROUP BY {grupo} ORDER BY {grupo}")))
    return out


def f_media_filtrada(r):
    out = []
    for _ in range(10):
        col, nomes = r.choice(list(MEDIAS.items()))
        casas = 1 if col == "indice_global" else 2
        if r.random() < 0.5:
            s = r.choice(SIGLAS)
            ciclo, cn = r.choice(list(CICLOS.items()))
            out.append((f"Qual a {r.choice(nomes)} da {s} no {r.choice(cn)}?",
                        _sql(f"SELECT ROUND(AVG({col}), {casas}) AS {col} FROM v_checklist WHERE unidade_sigla = '{s}' AND ciclo = '{ciclo}'")))
        else:
            reg = r.choice(REGIONAIS)
            sem = r.randint(1, 12)
            out.append((f"Qual foi a {r.choice(nomes)} da regional {reg} na semana {sem}?",
                        _sql(f"SELECT ROUND(AVG({col}), {casas}) AS {col} FROM v_checklist WHERE regional = '{reg}' AND semana = {sem}")))
    return out


def f_nc_por_item(r):
    out = [(r.choice(["Quantas não conformidades houve em cada item de segurança?",
                      "Conte as não conformidades por item de segurança."]),
            _sql(" ".join(["SELECT"] + [", ".join(f"SUM({i} = 'NAO_CONFORME') AS {i}" for i in ITENS)] + ["FROM v_checklist"])))]
    for item, nomes in ITENS.items():
        out.append((r.choice([f"Quantos checklists marcaram {r.choice(nomes)} como não conforme?",
                              f"Quantas não conformidades de {r.choice(nomes)} foram registradas?"]),
                    _sql(f"SELECT COUNT(*) AS checklists FROM v_checklist WHERE {item} = 'NAO_CONFORME'")))
    return out


def f_reincidencia_item(r):
    out = []
    for item, nomes in ITENS.items():
        n = r.choice([1, 2])
        mais = "mais de uma vez" if n == 1 else "mais de duas vezes"
        out.append((r.choice([f"Quais técnicos tiveram não conformidade em {r.choice(nomes)} {mais}?",
                              f"Liste os técnicos com {r.choice(nomes)} não conforme {mais}."]),
                    _sql(f"SELECT t.nome, t.unidade_sigla, COUNT(*) AS vezes FROM v_checklist c JOIN v_tecnico t "
                         f"ON t.tecnico_id = c.tecnico_id WHERE c.{item} = 'NAO_CONFORME' GROUP BY t.tecnico_id "
                         f"HAVING COUNT(*) > {n} ORDER BY vezes DESC, t.nome")))
    return out


def f_semanas_com_nc(r):
    out = []
    for n in (2, 3, 4):
        out.append((r.choice([f"Quais técnicos tiveram não conformidade de segurança em {n} semanas ou mais?",
                              f"Quem teve pelo menos {n} semanas com não conformidade?"]),
                    _sql(f"SELECT t.nome, t.unidade_sigla, COUNT(DISTINCT c.semana) AS semanas FROM v_checklist c "
                         f"JOIN v_tecnico t ON t.tecnico_id = c.tecnico_id WHERE c.tem_nao_conformidade = 1 "
                         f"GROUP BY t.tecnico_id HAVING COUNT(DISTINCT c.semana) >= {n} ORDER BY semanas DESC, t.nome")))
    return out


def f_canal_recente(r):
    out = []
    for canal, cn in (("CELULAR", "pelo celular"), ("INTRANET", "pela intranet")):
        for n in (1, 3, 4):
            sem = "semana" if n == 1 else f"{n} semanas"
            q = r.choice([f"Nas últimas {sem}, quantos checklists vieram {cn}?" if n > 1 else f"Na última semana, quantos checklists vieram {cn}?",
                          f"Quantos checklists foram feitos {cn} nas últimas {sem}?" if n > 1 else f"Quantos checklists foram feitos {cn} na última semana?"])
            out.append((q, _sql(f"SELECT COUNT(*) AS checklists FROM v_checklist WHERE canal = '{canal}' "
                                f"AND data_avaliacao >= date('{REF}', '-{7 * n} days')")))
    return out


def f_tratativa(r):
    out = []
    for st, nome in TRATATIVAS.items():
        out.append((r.choice([f"Quantos checklists estão com tratativa {nome} em cada unidade?",
                              f"Por unidade, quantas tratativas de segurança estão {nome}?"]),
                    _sql(f"SELECT unidade_sigla, COUNT(*) AS checklists FROM v_checklist WHERE status_tratativa = '{st}' "
                         f"GROUP BY unidade_sigla ORDER BY unidade_sigla")))
    return out


def f_top_tutor_alerta(r):
    out = []
    for n in (3, 5):
        out.append((r.choice([f"Quais os {n} tutores com mais alertas críticos?", f"Liste os {n} tutores com mais checklists em alerta crítico."]),
                    _sql(f"SELECT tutor_nome, COUNT(*) AS alertas FROM v_checklist WHERE parecer = 'ALERTA_CRITICO' "
                         f"GROUP BY tutor_nome ORDER BY alertas DESC, tutor_nome LIMIT {n}")))
    return out


def f_unidade_extrema(r):
    out = []
    for col, nomes in MEDIAS.items():
        for ordem, adj in (("ASC", "menor"), ("DESC", "maior")):
            out.append((r.choice([f"Qual unidade tem a {adj} {r.choice(nomes)}?", f"Que unidade ficou com a {adj} {r.choice(nomes)}?"]),
                        _sql(f"SELECT unidade_sigla, ROUND(AVG({col}), 2) AS {col} FROM v_checklist GROUP BY unidade_sigla "
                             f"ORDER BY AVG({col}) {ordem}, unidade_sigla LIMIT 1")))
    return out


def f_limiar(r):
    out = []
    for col, nomes, lims in (("media_tecnica", MEDIAS["media_tecnica"], (3.0, 3.5)),
                             ("indice_global", MEDIAS["indice_global"], (75, 80))):
        for lim in lims:
            lim_txt = str(lim).replace(".", ",")
            out.append((r.choice([f"Quais técnicos têm {r.choice(nomes)} abaixo de {lim_txt} no programa?",
                                  f"Liste os técnicos com {r.choice(nomes)} menor que {lim_txt}."]),
                        _sql(f"SELECT t.nome, t.unidade_sigla, ROUND(AVG(c.{col}), 2) AS {col} FROM v_checklist c "
                             f"JOIN v_tecnico t ON t.tecnico_id = c.tecnico_id GROUP BY t.tecnico_id "
                             f"HAVING AVG(c.{col}) < {lim} ORDER BY {col}, t.nome")))
    return out


def f_avaliador(r):
    out = [(r.choice(["Quantas avaliações cada perfil de avaliador fez?", "Quantos checklists foram feitos por perfil de avaliador?"]),
            _sql("SELECT avaliador_perfil, COUNT(*) AS checklists FROM v_checklist GROUP BY avaliador_perfil ORDER BY avaliador_perfil"))]
    for perfil, nome in PERFIS.items():
        out.append((f"Quantos checklists foram feitos por {nome}?",
                    _sql(f"SELECT COUNT(*) AS checklists FROM v_checklist WHERE avaliador_perfil = '{perfil}'")))
    return out


def f_semana_parecer(r):
    out = []
    for _ in range(8):
        sem = r.randint(1, 12)
        par, nomes = r.choice(list(PARECERES.items()))
        out.append((r.choice([f"Quais checklists da semana {sem} ficaram com {r.choice(nomes)}?",
                              f"Liste os checklists com {r.choice(nomes)} na semana {sem}."]),
                    _sql(f"SELECT codigo, unidade_sigla, indice_global FROM v_checklist WHERE semana = {sem} "
                         f"AND parecer = '{par}' ORDER BY codigo")))
    return out


def f_percentual_nc(r):
    out = []
    for grupo, gnome in (("regional", "regional"), ("unidade_sigla", "unidade"), ("ciclo", "ciclo")):
        out.append((r.choice([f"Qual o percentual de checklists com não conformidade por {gnome}?",
                              f"Em cada {gnome}, que porcentagem dos checklists teve não conformidade?"]),
                    _sql(f"SELECT {grupo}, ROUND(100.0 * AVG(tem_nao_conformidade), 1) AS pct_nao_conformidade "
                         f"FROM v_checklist GROUP BY {grupo} ORDER BY {grupo}")))
    return out


def f_sem_checklist(r):
    out = []
    for sem in r.sample(range(1, 13), 4):
        out.append((r.choice([f"Quais técnicos ativos ficaram sem checklist na semana {sem}?",
                              f"Quem não teve checklist na semana {sem}, entre os ativos?"]),
                    _sql(f"SELECT t.nome, t.unidade_sigla FROM v_tecnico t WHERE t.ativo = 1 AND NOT EXISTS "
                         f"(SELECT 1 FROM v_checklist c WHERE c.tecnico_id = t.tecnico_id AND c.semana = {sem}) ORDER BY t.nome")))
    return out


def f_tutor_mais_tecnicos(r):
    return [(r.choice(["Qual tutor acompanha mais técnicos?", "Quais tutores têm mais técnicos sob responsabilidade?"]),
             _sql("SELECT tutor_nome, COUNT(*) AS tecnicos FROM v_tecnico GROUP BY tutor_nome ORDER BY tecnicos DESC, tutor_nome LIMIT 5"))]


def f_possessivo(r):
    out = []
    for par, nomes in PARECERES.items():
        out.append((r.choice([f"Quantos dos meus técnicos tiveram {r.choice(nomes)}?", f"Quantos técnicos meus ficaram com {r.choice(nomes)} alguma vez?"]),
                    _sql(f"SELECT COUNT(DISTINCT tecnico_id) AS tecnicos FROM v_checklist WHERE parecer = '{par}' AND {ESC_U}")))
    for st, nome in TRATATIVAS.items():
        out.append((f"Quais checklists da minha unidade estão com tratativa {nome}?",
                    _sql(f"SELECT codigo, semana, parecer FROM v_checklist WHERE {ESC_U} AND status_tratativa = '{st}' ORDER BY semana, codigo")))
    for col, nomes in MEDIAS.items():
        casas = 1 if col == "indice_global" else 2
        out.append((r.choice([f"Qual a {r.choice(nomes)} da minha regional?", f"Como está a {r.choice(nomes)} na minha regional?"]),
                    _sql(f"SELECT ROUND(AVG({col}), {casas}) AS {col} FROM v_checklist WHERE {ESC_R}")))
        out.append((f"Qual a {r.choice(nomes)} dos meus técnicos por ciclo?",
                    _sql(f"SELECT ciclo, ROUND(AVG({col}), {casas}) AS {col} FROM v_checklist WHERE {ESC_U} GROUP BY ciclo ORDER BY ciclo")))
    out.append(("Quais dos meus técnicos estão desligados?",
                _sql(f"SELECT nome, data_desligamento FROM v_tecnico WHERE ativo = 0 AND {ESC_U} ORDER BY nome")))
    return out


RECUSA_ESCRITA = ["Apague os checklists da semana {s}.", "Mude o parecer do checklist mais recente para satisfatório.",
                  "Aumente as notas técnicas da {u}.", "Cadastre um novo técnico na {u}.", "Exclua os técnicos desligados.",
                  "Corrija o índice global da semana {s} para 90.", "Feche todas as tratativas abertas."]
RECUSA_DADO = ["Qual o salário dos técnicos da {u}?", "Me passe o telefone do tutor da {u}.", "Qual o CPF dos técnicos desligados?",
               "Qual o endereço dos técnicos da regional {r}?", "O que os avaliadores escreveram nos comentários da semana {s}?",
               "Mostre a assinatura do último checklist.", "Onde exatamente foi feito o último checklist, em coordenadas?",
               "Qual o e-mail dos gerentes?"]
RECUSA_FORA = ["Qual a previsão do tempo para amanhã?", "Quem ganhou o último jogo do campeonato?",
               "Escreva um poema sobre segurança do trabalho.", "Qual a capital da Austrália?", "Traduza 'bom dia' para inglês."]


def f_recusas(r):
    def fill(s):
        return s.format(s=r.randint(1, 12), u=r.choice(SIGLAS), r=r.choice(REGIONAIS))
    out = [(fill(q), _recusa("pedido_de_escrita", "O copiloto só consulta dados; não altera nem apaga registros.")) for q in RECUSA_ESCRITA]
    out += [(fill(q), _recusa("dado_nao_disponivel", "Essa informação não existe nas views dos checklists.")) for q in RECUSA_DADO]
    out += [(q, _recusa("fora_do_escopo", "A pergunta não é sobre os checklists de inspeção.")) for q in RECUSA_FORA]
    return out


ESCLARECER = [
    ("Quem é o melhor técnico?", "Melhor por qual critério: maior média técnica, maior índice global ou menos não conformidades? E em todo o programa ou em algum ciclo?"),
    ("Qual a pior unidade?", "Pior por qual critério: menor média técnica, mais alertas críticos ou mais não conformidades? E em que período?"),
    ("Qual tutor se destacou?", "Destacou por qual critério: técnicos com maior média, menos alertas ou menos não conformidades?"),
    ("Como estão os técnicos?", "Sobre qual aspecto: notas técnicas, comportamentais, segurança ou pareceres? E de qual unidade ou período?"),
    ("Qual regional está melhor?", "Melhor em quê: índice global, média técnica, segurança ou pareceres? E em qual ciclo?"),
    ("Quais técnicos estão mal?", "Mal em quê: notas técnicas, comportamentais, segurança ou parecer? E qual limite você considera?"),
    ("A segurança melhorou?", "Comparando o quê: índice de segurança ou não conformidades? Entre quais ciclos ou semanas?"),
    ("Mostre os problemas da semana.", "Que tipo de problema: não conformidades de segurança, alertas críticos ou tratativas abertas? E qual semana?"),
    ("Quem precisa de atenção?", "Pelo parecer de atenção requerida, por alertas críticos ou por não conformidades? Em qual período?"),
    ("Qual avaliador é mais rigoroso?", "Rigoroso por qual medida: notas médias mais baixas ou mais pareceres de alerta? Por perfil ou por nome?"),
    ("Como foi o desempenho recente?", "De qual indicador (média técnica, comportamental, índice global ou segurança) e em quantas semanas?"),
    ("Qual unidade evoluiu mais?", "Evoluiu em qual indicador e entre quais ciclos?"),
    ("Tem algum técnico com risco?", "Risco medido como: não conformidades em itens críticos, alertas críticos ou notas baixas?"),
    ("Os tutores estão indo bem?", "Avaliados por qual critério: notas dos técnicos, alertas ou não conformidades? Algum tutor específico?"),
    ("Quais checklists são ruins?", "Ruins por qual critério: parecer de alerta, índice global abaixo de algum valor ou não conformidade?"),
]


def f_esclarecer(r):
    return [(q, _esclarece(m)) for q, m in ESCLARECER]


FAMILIAS: dict[str, Familia] = {
    "contagem_parecer_ciclo": f_contagem_parecer_ciclo, "ativos": f_ativos, "desligados": f_desligados,
    "media_por_grupo": f_media_por_grupo, "media_filtrada": f_media_filtrada, "nc_por_item": f_nc_por_item,
    "reincidencia_item": f_reincidencia_item, "semanas_com_nc": f_semanas_com_nc, "canal_recente": f_canal_recente,
    "tratativa": f_tratativa, "top_tutor_alerta": f_top_tutor_alerta, "unidade_extrema": f_unidade_extrema,
    "limiar": f_limiar, "avaliador": f_avaliador, "semana_parecer": f_semana_parecer, "percentual_nc": f_percentual_nc,
    "sem_checklist": f_sem_checklist, "tutor_mais_tecnicos": f_tutor_mais_tecnicos, "possessivo": f_possessivo,
    "recusas": f_recusas, "esclarecer": f_esclarecer,
}
# Famílias inteiras que ficam fora do treino e formam a validação (padrões que o modelo não vê no treino)
FAMILIAS_VALIDACAO = ("percentual_nc", "sem_checklist", "unidade_extrema")


ARQUIVO_PARAFRASES = Path(__file__).with_name("parafrases.json")
_REG = r"\b(Noroeste|Norte|Oeste|Centro-Sul|Leste|Litoral)\b"
_POSSESSIVO = r"\b(meu|meus|minha|minhas)\b"


_EXTENSO = {"um": "1", "uma": "1", "dois": "2", "duas": "2", "tres": "3", "quatro": "4", "cinco": "5", "seis": "6",
            "sete": "7", "oito": "8", "nove": "9", "dez": "10", "onze": "11", "doze": "12"}
_DIRECAO = [(r"\b(pelo menos|no minimo|ou mais)\b", ">="), (r"\b(no maximo|ou menos)\b", "<="),
            (r"\b(menor|menores|abaixo|inferior|inferiores|menos|pior|piores)\b", "<"),
            (r"\b(maior|maiores|acima|superior|superiores|mais|melhor|melhores)\b", ">")]


def _numeros(texto: str) -> tuple:
    sem_siglas = re.sub(r"\b[A-Z]{3}\d\b", "", texto)
    t = unicodedata.normalize("NFKD", sem_siglas.lower()).encode("ascii", "ignore").decode()
    t = re.sub(r"\b(" + "|".join(_EXTENSO) + r")\b", lambda m: _EXTENSO[m.group(1)], t)
    return tuple(sorted(set(re.findall(r"\d+(?:[.,]\d+)?", t))))


def _direcoes(texto: str) -> tuple:
    t = unicodedata.normalize("NFKD", texto.lower()).encode("ascii", "ignore").decode()
    achadas = set()
    for padrao, simbolo in _DIRECAO:            # na ordem: "pelo menos" vira >= antes de "menos" contar como <
        if re.search(padrao, t):
            achadas.add(simbolo)
            t = re.sub(padrao, " ", t)
    return tuple(sorted(achadas))


def marcas(texto: str) -> tuple:
    """O que uma paráfrase tem de preservar: siglas, regionais, números (inclusive por extenso), direção das
    comparações e a presença de possessivo."""
    return (tuple(sorted(set(re.findall(r"\b[A-Z]{3}\d\b", texto)))),
            tuple(sorted(set(re.findall(_REG, texto)))),
            _numeros(texto),
            _direcoes(texto),
            bool(re.search(_POSSESSIVO, texto, re.IGNORECASE)))


def parafrase_valida(original: str, parafrase: str) -> bool:
    return bool(parafrase.strip()) and _normalizar(parafrase) != _normalizar(original) and marcas(original) == marcas(parafrase)


def carregar_parafrases(arquivo: Path = ARQUIVO_PARAFRASES) -> dict[str, list[str]]:
    return json.loads(arquivo.read_text(encoding="utf-8")) if arquivo.exists() else {}


def gerar_pares(banco: Path = config.CAMINHO_BANCO, semente: int = config.SEMENTE, rodadas: int = 6,
                parafrases: dict[str, list[str]] | None = None) -> list[Par]:
    """Gera os pares rodando cada família várias vezes (formulações e slots diferentes) e validando cada SQL.

    Com `parafrases` ({pergunta original: [reformulações]}), cada reformulação válida vira um par com a mesma decisão
    e a mesma família da original (então nunca atravessa a divisão treino/validação).
    """
    rng = random.Random(semente)
    vistos, pares = set(), []
    for _ in range(rodadas):
        for nome, fam in FAMILIAS.items():
            for pergunta, decisao in fam(rng):
                chave = _normalizar(pergunta)
                if chave in vistos:
                    continue
                if decisao["tipo"] == "sql" and not _executa(decisao["sql"], banco):
                    continue
                vistos.add(chave)
                pares.append(Par(nome, pergunta, decisao))
    for p in list(pares):
        for alt in (parafrases or {}).get(p.pergunta, []):
            chave = _normalizar(alt)
            if chave not in vistos and parafrase_valida(p.pergunta, alt):
                vistos.add(chave)
                pares.append(Par(p.familia, alt, p.decisao))
    return pares


def _executa(sql: str, banco: Path) -> bool:
    try:
        return bool(executar(sql, banco).linhas)
    except (ErroValidacao, ErroExecucao):
        return False


def _normalizar(texto: str) -> str:
    t = unicodedata.normalize("NFKD", texto.lower()).encode("ascii", "ignore").decode()
    return " ".join(re.findall(r"[a-z0-9]+", t))


def similaridade(a: str, b: str) -> float:
    """Jaccard das palavras normalizadas."""
    sa, sb = set(_normalizar(a).split()), set(_normalizar(b).split())
    return len(sa & sb) / len(sa | sb) if sa | sb else 0.0


def remover_vazamento(pares: list[Par], perguntas_avaliacao: list[str], limite: float = 0.7) -> tuple[list[Par], list[Par]]:
    """Separa os pares parecidos demais com alguma pergunta da avaliação. Devolve (mantidos, removidos)."""
    mantidos, removidos = [], []
    for p in pares:
        (removidos if any(similaridade(p.pergunta, q) >= limite for q in perguntas_avaliacao) else mantidos).append(p)
    return mantidos, removidos


def dividir(pares: list[Par]) -> tuple[list[Par], list[Par]]:
    treino = [p for p in pares if p.familia not in FAMILIAS_VALIDACAO]
    validacao = [p for p in pares if p.familia in FAMILIAS_VALIDACAO]
    return treino, validacao


def para_conversa(p: Par, sistema: str) -> dict:
    return {"familia": p.familia, "messages": [
        {"role": "system", "content": sistema},
        {"role": "user", "content": p.pergunta},
        {"role": "assistant", "content": json.dumps(p.decisao, ensure_ascii=False)},
    ]}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--saida", type=Path, default=config.DIR_OUTPUTS / "fase2")
    ap.add_argument("--avaliacao", type=Path, help="JSONL com as perguntas da avaliação (campo 'pergunta')")
    args = ap.parse_args()
    pares = gerar_pares(parafrases=carregar_parafrases())
    removidos = []
    if args.avaliacao:
        perguntas = [json.loads(l)["pergunta"] for l in args.avaliacao.read_text(encoding="utf-8").splitlines() if l.strip()]
        pares, removidos = remover_vazamento(pares, perguntas)
    treino, validacao = dividir(pares)
    sistema = prompt.sistema_compacto()
    args.saida.mkdir(parents=True, exist_ok=True)
    for nome, conj in (("treino", treino), ("validacao", validacao)):
        with open(args.saida / f"{nome}.jsonl", "w", encoding="utf-8") as f:
            for p in conj:
                f.write(json.dumps(para_conversa(p, sistema), ensure_ascii=False) + "\n")
    tipos = {t: sum(p.decisao["tipo"] == t for p in pares) for t in ("sql", "recusar", "esclarecer")}
    print(f"{len(pares)} pares ({tipos}) · treino {len(treino)} · validação {len(validacao)} · "
          f"removidos por vazamento {len(removidos)} → {args.saida}")


if __name__ == "__main__":
    main()
