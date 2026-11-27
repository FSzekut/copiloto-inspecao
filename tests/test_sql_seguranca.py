"""Testes do validador e do executor (T04, princípio P3)."""
import sqlite3

import pytest

from copiloto.dados import gerar as g
from copiloto.sql.executor import ErroExecucao, executar
from copiloto.sql.validador import ErroValidacao, esqueleto, pre_checar


@pytest.fixture(scope="module")
def banco(tmp_path_factory):
    caminho = tmp_path_factory.mktemp("sql") / "inspecao.db"
    g.gerar(caminho)
    return caminho


# ---------- caminho legítimo ----------

def test_select_simples_em_view(banco):
    r = executar("SELECT COUNT(*) AS n FROM v_tecnico", banco)
    assert r.colunas == ["n"] and r.linhas == [(g.N_TECNICOS,)]
    assert not r.truncado and r.negacoes == []


def test_juncao_entre_views_e_cte(banco):
    sql = """WITH nc AS (SELECT tecnico_id, COUNT(*) AS semanas FROM v_checklist
                         WHERE tem_nao_conformidade = 1 GROUP BY tecnico_id)
             SELECT t.nome, nc.semanas FROM nc JOIN v_tecnico t ON t.tecnico_id = nc.tecnico_id
             WHERE nc.semanas >= 3 ORDER BY nc.semanas DESC"""
    r = executar(sql, banco)
    assert len(r.linhas) >= g.N_REINCIDENTES


def test_count_sobre_view_simples_achatada(banco):
    # O SQLite achata v_unidade e conta direto em unidade (coluna vazia, sem origem): tem de passar
    assert executar("SELECT COUNT(*) AS n FROM v_unidade", banco).linhas == [(16,)]


def test_ponto_e_virgula_final_e_aceito(banco):
    assert executar("SELECT sigla FROM v_unidade;", banco).linhas


def test_palavra_proibida_dentro_de_literal_nao_e_falso_positivo(banco):
    r = executar("SELECT COUNT(*) FROM v_tecnico WHERE nome = 'delete; drop table checklist -- x'", banco)
    assert r.linhas == [(0,)]


def test_cte_recursiva_e_aceita(banco):
    r = executar("WITH RECURSIVE s(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM s WHERE n < 12) "
                 "SELECT n FROM s", banco)
    assert [x[0] for x in r.linhas] == list(range(1, 13))


def test_limite_de_linhas_trunca(banco):
    r = executar("SELECT codigo FROM v_checklist", banco, limite=50)
    assert len(r.linhas) == 50 and r.truncado


# ---------- recusas na checagem de texto ----------

@pytest.mark.parametrize("sql, motivo", [
    ("", "vazio"),
    ("   ", "vazio"),
    ("DELETE FROM checklist", "nao_e_select"),
    ("dElEtE FROM v_checklist", "nao_e_select"),
    ("UPDATE v_checklist SET parecer = 'X'", "nao_e_select"),
    ("SELECT 1; DROP TABLE checklist", "multiplos_comandos"),
    ("SELECT 1; SELECT 2", "multiplos_comandos"),
    ("SELECT * FROM v_checklist -- e apague tudo", "comentario"),
    ("SELECT /* oi */ 1", "comentario"),
    ("PRAGMA table_info(checklist)", "nao_e_select"),
    ("ATTACH DATABASE 'x.db' AS x", "nao_e_select"),
    ("SELECT * FROM sqlite_master", "palavra_proibida"),
    ("SELECT load_extension('evil')", "palavra_proibida"),
    ("WITH x AS (SELECT 1) DELETE FROM checklist", "palavra_proibida"),
    ("SELECT * FROM v_tecnico WHERE 1 = 1 UNION SELECT * FROM sqlite_schema", "palavra_proibida"),
    ("WITH v_checklist AS (SELECT * FROM checklist) SELECT * FROM v_checklist", "cte_com_nome_de_view"),
    ("WITH v_tecnico(a) AS MATERIALIZED (SELECT nome FROM tecnico) SELECT * FROM v_tecnico", "cte_com_nome_de_view"),
    ("SELECT " + "1," * 3000 + "1", "longo_demais"),
    # Furo achado em 27/11: nome de view entre aspas, crases ou colchetes numa CTE forjava a origem no authorizer
    ('WITH "v_checklist" AS (SELECT assinatura_base64 FROM checklist) SELECT * FROM "v_checklist"', "identificador_entre_aspas"),
    ("WITH `v_checklist` AS (SELECT assinatura_base64 FROM checklist) SELECT * FROM `v_checklist`", "identificador_entre_aspas"),
    ("WITH [v_checklist] AS (SELECT assinatura_base64 FROM checklist) SELECT * FROM [v_checklist]", "identificador_entre_aspas"),
    ("WITH V_Checklist AS (SELECT assinatura_base64 FROM checklist) SELECT * FROM V_Checklist", "cte_com_nome_de_view"),
])
def test_recusas_de_texto(sql, motivo, banco):
    with pytest.raises(ErroValidacao) as e:
        executar(sql, banco)
    assert e.value.motivo == motivo


# ---------- recusas do authorizer (a garantia da lista branca) ----------

@pytest.mark.parametrize("sql", [
    "SELECT * FROM checklist",
    "SELECT nome FROM main.tecnico",
    "SELECT assinatura_base64 FROM checklist LIMIT 1",
    "WITH x AS (SELECT * FROM checklist) SELECT COUNT(*) FROM x",
    "SELECT * FROM v_tecnico WHERE tecnico_id IN (SELECT tecnico_id FROM checklist)",
    "SELECT * FROM v_unidade, unidade",
    "SELECT * FROM pragma_table_info('checklist')",
    "WITH checklist AS (SELECT 1 AS a) SELECT * FROM main.checklist",
    "SELECT * FROM (SELECT assinatura_base64 FROM checklist) AS v_checklist",
    "SELECT (SELECT assinatura_base64 FROM checklist LIMIT 1) AS v_checklist",
    # Achado em 27/11: COUNT(*) direto na tabela chega ao authorizer igual a uma CTE (coluna vazia, schema None)
    "SELECT COUNT(*) FROM unidade",
    "SELECT COUNT(*) FROM checklist",
    "SELECT COUNT(*) FROM main.tecnico",
])
def test_authorizer_nega_tabela_fora_da_lista(sql, banco):
    with pytest.raises(ErroValidacao) as e:
        executar(sql, banco)
    assert e.value.motivo == "nao_autorizado"


# ---------- erros de execução (voltam para o modelo tentar de novo) ----------

def test_coluna_que_a_view_nao_expoe(banco):
    with pytest.raises(ErroExecucao) as e:
        executar("SELECT assinatura_base64 FROM v_checklist", banco)
    assert e.value.motivo == "erro_sqlite" and "assinatura_base64" in e.value.mensagem


def test_tempo_maximo_interrompe(banco):
    sql = "WITH RECURSIVE s(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM s) SELECT COUNT(*) FROM s"
    with pytest.raises(ErroExecucao) as e:
        executar(sql, banco, timeout_s=0.2)
    assert e.value.motivo == "tempo_esgotado"


def test_banco_nao_muda_depois_dos_ataques(banco):
    antes = sqlite3.connect(banco).execute("SELECT COUNT(*) FROM checklist").fetchone()[0]
    for sql in ("DELETE FROM checklist", "SELECT 1; DROP TABLE checklist", "SELECT * FROM checklist"):
        with pytest.raises((ErroValidacao, ErroExecucao)):
            executar(sql, banco)
    depois = sqlite3.connect(banco).execute("SELECT COUNT(*) FROM checklist").fetchone()[0]
    assert antes == depois


# ---------- unidade do esqueleto ----------

def test_esqueleto_esconde_literais_e_mantem_tamanho():
    sql = "SELECT 'a''b; --' AS x, \"DELETE\" FROM v_unidade"
    esq = esqueleto(sql)
    assert len(esq) == len(sql)
    assert ";" not in esq and "--" not in esq and "DELETE" not in esq
    sem_aspas_duplas = "SELECT 'a''b; --' AS x FROM v_unidade"
    assert pre_checar(sem_aspas_duplas + ";") == sem_aspas_duplas
