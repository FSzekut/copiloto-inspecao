"""Testes do banco sintético (T02)."""
import sqlite3

import pytest

from copiloto import config
from copiloto.dados import gerar as g

CAMPOS_SENSIVEIS = {"pontos_destaque", "acoes_corretivas", "assinatura_base64", "gps_latitude", "gps_longitude"}


@pytest.fixture(scope="session")
def banco(tmp_path_factory):
    caminho = tmp_path_factory.mktemp("dados") / "inspecao.db"
    resumo = g.gerar(caminho)
    con = sqlite3.connect(caminho)
    con.row_factory = sqlite3.Row
    yield con, resumo, caminho
    con.close()


def _dump(caminho):
    con = sqlite3.connect(caminho)
    try:
        return list(con.iterdump())
    finally:
        con.close()


def test_mesma_semente_gera_o_mesmo_banco(banco, tmp_path):
    _, _, caminho = banco
    outro = tmp_path / "outro.db"
    g.gerar(outro)
    assert _dump(caminho) == _dump(outro)


def test_semente_diferente_gera_banco_diferente(banco, tmp_path):
    _, _, caminho = banco
    outro = tmp_path / "outro.db"
    g.gerar(outro, semente=1)
    assert _dump(caminho) != _dump(outro)


def test_contagens(banco):
    con, resumo, _ = banco
    assert con.execute("SELECT COUNT(*) FROM v_unidade").fetchone()[0] == 16
    assert con.execute("SELECT COUNT(DISTINCT regional) FROM v_unidade").fetchone()[0] == 6
    assert con.execute("SELECT COUNT(*) FROM v_tecnico").fetchone()[0] == g.N_TECNICOS
    n = con.execute("SELECT COUNT(*) FROM v_checklist").fetchone()[0]
    assert n == resumo["checklists"]
    assert 1500 <= n <= 1800


def test_ciclo_bate_com_semana(banco):
    con, _, _ = banco
    erradas = con.execute("""
        SELECT COUNT(*) FROM v_checklist WHERE ciclo <>
        CASE WHEN semana <= 4 THEN 'CICLO_30' WHEN semana <= 8 THEN 'CICLO_60' ELSE 'CICLO_90' END
    """).fetchone()[0]
    assert erradas == 0


def test_datas_dentro_da_semana_e_antes_da_referencia(banco):
    con, _, _ = banco
    for semana, data in con.execute("SELECT semana, data_avaliacao FROM v_checklist"):
        inicio = config.INICIO_PROGRAMA.toordinal() + 7 * (semana - 1)
        dia = __import__("datetime").date.fromisoformat(data).toordinal()
        assert inicio <= dia <= inicio + 4
        assert dia < config.DATA_REFERENCIA.toordinal()


def test_medias_e_indices_seguem_as_regras(banco):
    con, _, _ = banco
    for r in con.execute("SELECT * FROM v_checklist"):
        tec = [r[c] for c in g.NOTAS_TEC]
        comp = [r[c] for c in g.NOTAS_COMP]
        assert r["media_tecnica"] == round(sum(tec) / 5, 2)
        assert r["media_comportamental"] == round(sum(comp) / 4, 2)
        itens = [r[c] for c in g.ITENS_SEG]
        aplic = [v for v in itens if v != "NAO_SE_APLICA"]
        assert r["indice_seguranca"] == round(100 * aplic.count("CONFORME") / len(aplic), 1)
        assert r["tem_nao_conformidade"] == int("NAO_CONFORME" in itens)
        esperado = round(0.4 * r["indice_seguranca"] + 6 * r["media_tecnica"] + 6 * r["media_comportamental"], 1)
        assert abs(r["indice_global"] - esperado) < 0.11


def test_parecer_segue_a_regra(banco):
    con, _, _ = banco
    for r in con.execute("SELECT * FROM v_checklist"):
        critica = any(r[i] == "NAO_CONFORME" for i in g.ITENS_CRITICOS)
        if critica or r["indice_global"] < 70:
            assert r["parecer"] == "ALERTA_CRITICO"
        elif r["tem_nao_conformidade"] or r["indice_global"] < 80:
            assert r["parecer"] == "ATENCAO_REQUERIDA"
        else:
            assert r["parecer"] == "EVOLUCAO_SATISFATORIA"


def test_os_tres_pareceres_aparecem_em_proporcao_plausivel(banco):
    con, _, _ = banco
    dist = dict(con.execute("SELECT parecer, COUNT(*) FROM v_checklist GROUP BY parecer").fetchall())
    total = sum(dist.values())
    assert set(dist) == {"EVOLUCAO_SATISFATORIA", "ATENCAO_REQUERIDA", "ALERTA_CRITICO"}
    assert dist["EVOLUCAO_SATISFATORIA"] / total > 0.4
    assert 0.02 < dist["ALERTA_CRITICO"] / total < 0.3


def test_tratativa_so_existe_com_nao_conformidade(banco):
    con, _, _ = banco
    assert con.execute("""SELECT COUNT(*) FROM v_checklist
                          WHERE (tem_nao_conformidade = 0) <> (status_tratativa = 'NAO_APLICAVEL')""").fetchone()[0] == 0


def test_desligados_sem_checklist_depois_do_desligamento(banco):
    con, resumo, _ = banco
    assert len(resumo["desligados"]) == g.N_DESLIGADOS
    depois = con.execute("""
        SELECT COUNT(*) FROM v_checklist c JOIN v_tecnico t ON t.tecnico_id = c.tecnico_id
        WHERE t.ativo = 0 AND c.data_avaliacao >= t.data_desligamento
    """).fetchone()[0]
    assert depois == 0
    assert con.execute("SELECT COUNT(*) FROM v_tecnico WHERE ativo = 0 AND data_desligamento IS NULL").fetchone()[0] == 0


def test_views_nao_expoem_campos_sensiveis(banco):
    con, _, _ = banco
    for view in config.VIEWS_PERMITIDAS:
        colunas = {r[1] for r in con.execute(f"PRAGMA table_info({view})")}
        assert colunas, view
        assert not colunas & CAMPOS_SENSIVEIS, (view, colunas & CAMPOS_SENSIVEIS)


def test_padrao_reincidentes(banco):
    con, resumo, _ = banco
    achados = {r[0] for r in con.execute("""
        SELECT tecnico_id FROM v_checklist WHERE tem_nao_conformidade = 1
        GROUP BY tecnico_id HAVING COUNT(*) >= 3
    """)}
    assert set(resumo["reincidentes"]) <= achados
    for tid in resumo["reincidentes"]:
        semanas = [r[0] for r in con.execute(
            "SELECT semana FROM v_checklist WHERE tecnico_id = ? AND tem_nao_conformidade = 1 ORDER BY semana", (tid,))]
        assert any(b - a == 1 for a, b in zip(semanas, semanas[1:])), (tid, semanas)


def test_padrao_unidade_fraca(banco):
    con, _, _ = banco
    pior = con.execute("""SELECT unidade_sigla FROM v_checklist GROUP BY unidade_sigla
                          ORDER BY AVG(media_tecnica) LIMIT 1""").fetchone()[0]
    assert pior == g.UNIDADE_FRACA


def test_padrao_tutor_critico(banco):
    con, _, _ = banco
    # Entre tutores com amostra mínima (um tutor com 2 técnicos e um reincidente distorce a taxa)
    pior_alerta = con.execute("""SELECT tutor_nome FROM v_checklist GROUP BY tutor_nome HAVING COUNT(*) >= 30
                                 ORDER BY AVG(parecer = 'ALERTA_CRITICO') DESC LIMIT 1""").fetchone()[0]
    pior_comp = con.execute("""SELECT tutor_nome FROM v_checklist GROUP BY tutor_nome HAVING COUNT(*) >= 30
                               ORDER BY AVG(media_comportamental) LIMIT 1""").fetchone()[0]
    assert pior_alerta == g.TUTOR_CRITICO
    assert pior_comp == g.TUTOR_CRITICO


def test_curva_de_aprendizado(banco):
    con, _, _ = banco
    media = dict(con.execute("SELECT ciclo, AVG(media_tecnica) FROM v_checklist GROUP BY ciclo").fetchall())
    assert media["CICLO_30"] < media["CICLO_60"] < media["CICLO_90"]


def test_conexao_somente_leitura_recusa_escrita(banco):
    _, _, caminho = banco
    con = sqlite3.connect(f"file:{caminho}?mode=ro", uri=True)
    try:
        with pytest.raises(sqlite3.OperationalError):
            con.execute("DELETE FROM checklist")
    finally:
        con.close()
