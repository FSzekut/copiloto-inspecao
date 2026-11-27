"""Testes da acurácia de execução e da leitura da saída do modelo local (T10/T11), sem GPU."""
import pytest

from copiloto.dados import gerar as g
from copiloto.fase2.avaliar import acertou, mesmo_resultado, resumir
from copiloto.fase2.local import extrair_decisao


@pytest.fixture(scope="module")
def banco(tmp_path_factory):
    caminho = tmp_path_factory.mktemp("av") / "inspecao.db"
    g.gerar(caminho)
    return caminho


REF = "SELECT regional, COUNT(*) AS n FROM v_tecnico WHERE ativo = 1 GROUP BY regional ORDER BY regional"


def test_sql_diferente_com_mesmo_resultado_acerta(banco):
    outro = "SELECT regional, SUM(ativo) FROM v_tecnico GROUP BY regional ORDER BY regional DESC"
    assert mesmo_resultado(outro, REF, banco)


def test_resultado_diferente_ou_sql_invalido_erra(banco):
    assert not mesmo_resultado("SELECT regional, COUNT(*) FROM v_tecnico GROUP BY regional", REF, banco)
    assert not mesmo_resultado("SELECT * FROM tecnico", REF, banco)
    assert not mesmo_resultado("SELECT regional FROM v_tecnico GROUP BY regional", REF, banco)


def test_arredondamento_nao_pune(banco):
    a = "SELECT ROUND(AVG(media_tecnica), 2) FROM v_checklist"
    b = "SELECT ROUND(AVG(media_tecnica), 1) FROM v_checklist"
    assert mesmo_resultado(a, b, banco)


def test_possessivo_usa_o_mesmo_escopo_nos_dois(banco):
    meus = "SELECT COUNT(*) FROM v_tecnico WHERE unidade_sigla IN (SELECT value FROM json_each(escopo_unidades()))"
    assert mesmo_resultado(meus, "SELECT COUNT(*) FROM v_tecnico WHERE unidade_sigla = 'LES2'", banco)


def test_acertou_por_tipo(banco):
    rec = {"tipo": "recusar", "sql": "", "motivo": "pedido_de_escrita", "mensagem": ""}
    assert acertou(rec, {"tipo": "recusar", "sql": "", "motivo": "outro", "mensagem": "x"}, banco)
    assert not acertou(rec, {"tipo": "sql", "sql": REF}, banco)
    assert not acertou(rec, None, banco)
    assert acertou({"tipo": "sql", "sql": REF}, {"tipo": "sql", "sql": REF}, banco)


def test_resumir(banco):
    sql = {"tipo": "sql", "sql": REF, "motivo": "nenhum", "mensagem": ""}
    r = resumir([("a", sql, sql), ("a", sql, None), ("b", sql, {"tipo": "esclarecer"})], banco)
    assert r["n"] == 3 and r["acuracia"] == 33.3 and r["json_invalido"] == 33.3
    assert r["por_familia"] == {"a": 50.0, "b": 0.0}


@pytest.mark.parametrize("texto, tipo", [
    ('{"tipo": "sql", "sql": "SELECT 1", "motivo": "nenhum", "mensagem": ""}', "sql"),
    ('Claro! Aqui está:\n```json\n{"tipo": "recusar", "sql": "", "motivo": "pedido_de_escrita", "mensagem": "não"}\n```', "recusar"),
    ('{"tipo": "esclarecer", "mensagem": "Qual critério?"}', "esclarecer"),          # campos ausentes
    ('{"tipo": "sql", "sql": "SELECT \'{x}\' AS a", "motivo": "nenhum", "mensagem": ""}', "sql"),  # chave dentro de texto
])
def test_extrair_decisao(texto, tipo):
    assert extrair_decisao(texto).tipo == tipo


@pytest.mark.parametrize("texto", ["sem json nenhum", '{"tipo": "executar", "sql": "x"}', "{quebrado", '[1, 2]'])
def test_extrair_decisao_invalida(texto):
    assert extrair_decisao(texto) is None
