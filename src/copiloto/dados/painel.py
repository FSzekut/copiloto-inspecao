"""Gera um painel HTML autocontido para explorar o banco sintético.

Uso:
    .venv/bin/python -m copiloto.dados.painel [--banco data/inspecao.db] [--saida outputs/painel.html]

Serve para olhar os dados antes de escrever as perguntas da avaliação. Lê só as views da lista branca, sem CDN e sem
dependência fora da biblioteca padrão: o arquivo abre em qualquer navegador, inclusive no celular.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

from copiloto import config
from copiloto.dados import gerar as g

DICIONARIO = {
    "v_unidade": {
        "sigla": "Código da unidade (ex.: NOR1)", "nome": "Nome da base", "regional": "Uma das 6 regionais",
    },
    "v_tecnico": {
        "tecnico_id": "Identificador do técnico", "matricula": "Matrícula fictícia (T10001…)",
        "nome": "Nome fictício", "nivel": "Técnico I ou Técnico II", "unidade_sigla": "Unidade do técnico",
        "regional": "Regional da unidade", "tutor_nome": "Tutor responsável",
        "data_inicio": "Início no programa (todos em 07/09/2026)", "ativo": "1 = ativo, 0 = desligado",
        "data_desligamento": "Data do desligamento (só quando ativo = 0)",
    },
    "v_checklist": {
        "checklist_id": "Identificador", "codigo": "Código do checklist (CHK-000123)",
        "tecnico_id": "Técnico avaliado", "unidade_sigla": "Unidade", "regional": "Regional",
        "semana": "Semana do programa, 1 a 12", "ciclo": "CICLO_30 (sem. 1–4), CICLO_60 (5–8), CICLO_90 (9–12)",
        "data_avaliacao": "Data do checklist (AAAA-MM-DD)",
        "avaliador_perfil": "TUTOR, SUPERVISOR, TST (técnico de segurança) ou GERENTE",
        "avaliador_nome": "Quem avaliou", "tutor_nome": "Tutor do técnico",
        "seg_apr": "Análise preliminar de risco", "seg_epi_epc": "EPI e EPC",
        "seg_desenergizacao": "Desenergização (item crítico)", "seg_aterramento": "Aterramento (item crítico)",
        "seg_altura_isolamento": "Trabalho em altura e isolamento", "seg_recusa_risco": "Direito de recusa (item crítico)",
        "tem_nao_conformidade": "1 se algum item de segurança foi NAO_CONFORME",
        "indice_seguranca": "% de itens conformes entre os aplicáveis",
        "tec_interpretacao_os": "Nota 1–5: interpretação da ordem de serviço",
        "tec_qualidade_montagem": "Nota 1–5: qualidade da montagem", "tec_uso_ferramentas": "Nota 1–5: uso de ferramentas",
        "tec_diagnostico": "Nota 1–5: diagnóstico", "tec_ritmo_foco": "Nota 1–5: ritmo e foco",
        "media_tecnica": "Média das 5 notas técnicas",
        "comp_receptividade": "Nota 1–5: receptividade", "comp_comunicacao": "Nota 1–5: comunicação",
        "comp_cuidado_veiculo": "Nota 1–5: cuidado com o veículo", "comp_postura_cliente": "Nota 1–5: postura com o cliente",
        "media_comportamental": "Média das 4 notas comportamentais",
        "indice_global": "0,4 × segurança + 0,3 × técnica × 20 + 0,3 × comportamental × 20",
        "parecer": "EVOLUCAO_SATISFATORIA, ATENCAO_REQUERIDA ou ALERTA_CRITICO",
        "canal": "CELULAR ou INTRANET", "status_tratativa": "NAO_APLICAVEL, ABERTO, EM_TRATATIVA ou CONCLUIDO",
    },
}

ROTULO_ITEM = {"seg_apr": "APR", "seg_epi_epc": "EPI/EPC", "seg_desenergizacao": "Desenergização",
               "seg_aterramento": "Aterramento", "seg_altura_isolamento": "Altura e isolamento",
               "seg_recusa_risco": "Recusa de risco"}


def _linhas(con, sql, params=()):
    cur = con.execute(sql, params)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def coletar(con: sqlite3.Connection) -> dict:
    um = lambda sql: con.execute(sql).fetchone()[0]  # noqa: E731
    d = {
        "tiles": {
            "unidades": um("SELECT COUNT(*) FROM v_unidade"),
            "regionais": um("SELECT COUNT(DISTINCT regional) FROM v_unidade"),
            "tecnicos": um("SELECT COUNT(*) FROM v_tecnico"),
            "desligados": um("SELECT COUNT(*) FROM v_tecnico WHERE ativo = 0"),
            "checklists": um("SELECT COUNT(*) FROM v_checklist"),
            "pct_alerta": um("SELECT ROUND(100.0 * AVG(parecer = 'ALERTA_CRITICO'), 1) FROM v_checklist"),
            "pct_nc": um("SELECT ROUND(100.0 * AVG(tem_nao_conformidade), 1) FROM v_checklist"),
        },
        "semanas": list(range(1, config.SEMANAS + 1)),
        "inicio": config.INICIO_PROGRAMA.isoformat(),
        "referencia": config.DATA_REFERENCIA.isoformat(),
    }
    par = {(r["semana"], r["parecer"]): r["n"] for r in _linhas(
        con, "SELECT semana, parecer, COUNT(*) n FROM v_checklist GROUP BY 1, 2")}
    d["pareceres"] = {p: [par.get((s, p), 0) for s in d["semanas"]]
                      for p in ("EVOLUCAO_SATISFATORIA", "ATENCAO_REQUERIDA", "ALERTA_CRITICO")}
    med = {r["semana"]: r for r in _linhas(con, """SELECT semana, ROUND(AVG(media_tecnica), 2) tec,
                                                   ROUND(AVG(media_comportamental), 2) comp
                                                   FROM v_checklist GROUP BY semana""")}
    d["medias"] = {"tec": [med[s]["tec"] for s in d["semanas"]], "comp": [med[s]["comp"] for s in d["semanas"]]}
    d["nc_item"] = [{"label": ROTULO_ITEM[i],
                     "value": um(f"SELECT COUNT(*) FROM v_checklist WHERE {i} = 'NAO_CONFORME'"),
                     "nsa": um(f"SELECT COUNT(*) FROM v_checklist WHERE {i} = 'NAO_SE_APLICA'")}
                    for i in g.ITENS_SEG]
    d["unidades"] = _linhas(con, """
        SELECT u.sigla, u.nome, u.regional, COUNT(DISTINCT c.tecnico_id) tecnicos, COUNT(c.checklist_id) checklists,
               ROUND(AVG(c.media_tecnica), 2) media_tecnica, ROUND(AVG(c.media_comportamental), 2) media_comp,
               ROUND(100.0 * AVG(c.parecer = 'ALERTA_CRITICO'), 1) pct_alerta, SUM(c.tem_nao_conformidade) nc
        FROM v_unidade u LEFT JOIN v_checklist c ON c.unidade_sigla = u.sigla
        GROUP BY u.sigla ORDER BY u.regional, u.sigla""")
    d["tutores"] = _linhas(con, """
        SELECT tutor_nome tutor, MIN(unidade_sigla) unidade, COUNT(DISTINCT tecnico_id) tecnicos, COUNT(*) checklists,
               ROUND(100.0 * AVG(parecer = 'ALERTA_CRITICO'), 1) pct_alerta,
               ROUND(AVG(media_comportamental), 2) media_comp, SUM(tem_nao_conformidade) nc
        FROM v_checklist GROUP BY tutor_nome ORDER BY tutor_nome""")
    d["tecnicos"] = _linhas(con, """
        SELECT t.tecnico_id id, t.nome, t.matricula, t.unidade_sigla unidade, t.regional, t.tutor_nome tutor, t.nivel,
               t.ativo, t.data_desligamento desligamento, COUNT(c.checklist_id) checklists,
               SUM(c.tem_nao_conformidade) semanas_nc, ROUND(AVG(c.media_tecnica), 2) media_tecnica,
               ROUND(AVG(c.media_comportamental), 2) media_comp,
               SUM(c.parecer = 'ALERTA_CRITICO') alertas
        FROM v_tecnico t LEFT JOIN v_checklist c ON c.tecnico_id = t.tecnico_id
        GROUP BY t.tecnico_id ORDER BY t.nome""")
    d["amostra"] = _linhas(con, """
        SELECT codigo, tecnico_id, unidade_sigla, semana, ciclo, data_avaliacao, avaliador_perfil,
               tem_nao_conformidade, indice_seguranca, media_tecnica, media_comportamental, indice_global, parecer,
               canal, status_tratativa
        FROM v_checklist ORDER BY data_avaliacao DESC, codigo LIMIT 40""")
    d["dicionario"] = [{"view": v, "coluna": c, "descricao": desc}
                       for v, cols in DICIONARIO.items() for c, desc in cols.items()]
    d["plantados"] = [
        f"Reincidentes: {g.N_REINCIDENTES} técnicos com não conformidade de segurança em 3 semanas, duas delas seguidas",
        f"Unidade fraca: {g.UNIDADE_FRACA}, com notas técnicas cerca de 0,6 abaixo das demais",
        f"Tutor crítico: {g.TUTOR_CRITICO}, com notas comportamentais mais baixas e mais não conformidades",
        f"Desligados: {g.N_DESLIGADOS} técnicos, sem checklist a partir do desligamento",
        "Curva de aprendizado: as notas sobem ao longo das semanas; cerca de 5% das semanas ficam sem checklist",
    ]
    return d


def gerar_painel(banco: Path = config.CAMINHO_BANCO, saida: Path = config.DIR_OUTPUTS / "painel.html") -> Path:
    con = sqlite3.connect(f"file:{banco}?mode=ro", uri=True)
    try:
        dados = coletar(con)
    finally:
        con.close()
    saida = Path(saida)
    saida.parent.mkdir(parents=True, exist_ok=True)
    modelo = Path(__file__).with_name("painel_modelo.html").read_text(encoding="utf-8")
    saida.write_text(modelo.replace("/*__DADOS__*/null", json.dumps(dados, ensure_ascii=False)), encoding="utf-8")
    return saida


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--banco", type=Path, default=config.CAMINHO_BANCO)
    ap.add_argument("--saida", type=Path, default=config.DIR_OUTPUTS / "painel.html")
    args = ap.parse_args()
    print(gerar_painel(args.banco, args.saida))


if __name__ == "__main__":
    main()
