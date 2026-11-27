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
    assert r["n"] == 3 and r["acuracia"] == 33.3 and r["acuracia_estrita"] == 33.3 and r["json_invalido"] == 33.3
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


# ---------- métrica relaxada (diagnóstico de 27/11) ----------
from copiloto.fase2.avaliar import comparar

REF_UNI = ("SELECT unidade_sigla, ROUND(AVG(media_tecnica), 2) AS m FROM v_checklist GROUP BY unidade_sigla "
           "ORDER BY AVG(media_tecnica), unidade_sigla LIMIT 1")


def test_unidade_pelo_nome_conta_so_na_relaxada(banco):
    # Caso real do diagnóstico: "Base Leste 2" em vez de "LES2"
    pelo_nome = ("SELECT u.nome, ROUND(AVG(c.media_tecnica), 2) FROM v_checklist c JOIN v_unidade u "
                 "ON u.sigla = c.unidade_sigla GROUP BY u.sigla ORDER BY AVG(c.media_tecnica) LIMIT 1")
    assert comparar(pelo_nome, REF_UNI, banco) == (False, True)


def test_coluna_a_mais_e_outra_ordem_contam_na_relaxada(banco):
    extra = ("SELECT ROUND(AVG(media_tecnica), 2), unidade_sigla, COUNT(*) FROM v_checklist GROUP BY unidade_sigla "
             "ORDER BY AVG(media_tecnica) LIMIT 1")
    assert comparar(extra, REF_UNI, banco) == (False, True)


def test_faltar_o_numero_ou_errar_o_valor_erra_nas_duas(banco):
    so_sigla = "SELECT unidade_sigla FROM v_checklist GROUP BY unidade_sigla ORDER BY AVG(media_tecnica) LIMIT 1"
    assert comparar(so_sigla, REF_UNI, banco) == (False, False)
    errada = "SELECT unidade_sigla, ROUND(AVG(media_tecnica), 2) FROM v_checklist GROUP BY unidade_sigla ORDER BY AVG(media_tecnica) DESC LIMIT 1"
    assert comparar(errada, REF_UNI, banco) == (False, False)


def test_lista_de_tecnicos_sem_a_unidade_conta_na_relaxada(banco):
    ref = ("SELECT t.nome, t.unidade_sigla FROM v_tecnico t WHERE t.ativo = 1 AND NOT EXISTS (SELECT 1 FROM v_checklist c "
           "WHERE c.tecnico_id = t.tecnico_id AND c.semana = 12) ORDER BY t.nome")
    so_nome = ("SELECT nome FROM v_tecnico WHERE ativo = 1 AND tecnico_id NOT IN "
               "(SELECT tecnico_id FROM v_checklist WHERE semana = 12)")
    assert comparar(so_nome, ref, banco) == (False, True)


def test_percentual_errado_erra_nas_duas(banco):
    # Caso real do diagnóstico: filtrar as não conformidades e dividir a contagem por ela mesma (100% em tudo)
    ref = "SELECT regional, ROUND(100.0 * AVG(tem_nao_conformidade), 1) FROM v_checklist GROUP BY regional"
    errado = ("SELECT regional, ROUND(COUNT(*) * 100 / COUNT(*), 2) FROM v_checklist WHERE tem_nao_conformidade = 1 "
              "GROUP BY regional")
    assert comparar(errado, ref, banco) == (False, False)


def test_resumir_traz_as_duas(banco):
    sql = {"tipo": "sql", "sql": REF_UNI, "motivo": "nenhum", "mensagem": ""}
    pelo_nome = {"tipo": "sql", "sql": ("SELECT u.nome, ROUND(AVG(c.media_tecnica), 2) FROM v_checklist c JOIN v_unidade u "
                 "ON u.sigla = c.unidade_sigla GROUP BY u.sigla ORDER BY AVG(c.media_tecnica) LIMIT 1")}
    r = resumir([("a", sql, sql), ("a", sql, pelo_nome)], banco)
    assert r["acuracia"] == 100.0 and r["acuracia_estrita"] == 50.0
