"""Testes dos pares de treino da fase 2 (T09)."""
import json
import sqlite3

import pytest

from copiloto.dados import gerar as g
from copiloto.fase2.pares import (FAMILIAS_VALIDACAO, Par, carregar_parafrases, dividir, gerar_pares, para_conversa,
                                  parafrase_valida, remover_vazamento)
from copiloto.provedores.base import Decisao
from copiloto.sql import prompt
from copiloto.sql.executor import executar


@pytest.fixture(scope="module")
def banco(tmp_path_factory):
    caminho = tmp_path_factory.mktemp("f2") / "inspecao.db"
    g.gerar(caminho)
    return caminho


@pytest.fixture(scope="module")
def pares(banco):
    return gerar_pares(banco, parafrases=carregar_parafrases())


def test_volume_e_mistura(pares):
    tipos = {t: sum(p.decisao["tipo"] == t for p in pares) for t in ("sql", "recusar", "esclarecer")}
    assert 1000 <= len(pares) <= 2500
    assert tipos["recusar"] >= 100 and tipos["esclarecer"] >= 30


def test_deterministico(banco, pares):
    assert gerar_pares(banco, parafrases=carregar_parafrases()) == pares


def test_todo_sql_passa_no_validador_e_devolve_linhas(banco, pares):
    for p in pares:
        Decisao(**p.decisao)
        if p.decisao["tipo"] == "sql":
            assert executar(p.decisao["sql"], banco).linhas, p.pergunta


def test_perguntas_sem_nome_de_pessoa(banco, pares):
    con = sqlite3.connect(banco)
    nomes = {r[0] for r in con.execute("SELECT nome FROM tecnico UNION SELECT tutor_nome FROM tecnico "
                                       "UNION SELECT avaliador_nome FROM checklist UNION SELECT nome FROM usuario")}
    texto = "\n".join(p.pergunta for p in pares)
    assert not [n for n in nomes if n in texto]


def test_validacao_por_familia_sem_atravessar(pares):
    treino, validacao = dividir(pares)
    assert validacao and treino
    assert {p.familia for p in validacao} == set(FAMILIAS_VALIDACAO)
    assert not {p.familia for p in treino} & set(FAMILIAS_VALIDACAO)
    assert not {p.pergunta for p in treino} & {p.pergunta for p in validacao}


@pytest.mark.parametrize("original, parafrase, esperado", [
    ("Quantos técnicos ativos tem a LES2?", "Qual a quantidade de técnicos ativos na LES2?", True),
    ("Quantos técnicos ativos tem a LES2?", "Quantos técnicos ativos tem a LES3?", False),
    ("Qual a média técnica da regional Norte na semana 5?", "Qual a média técnica da regional Noroeste na semana 5?", False),
    ("Qual a média técnica da regional Norte na semana 5?", "Na semana 6, qual a média técnica da regional Norte?", False),
    ("Quantos dos meus técnicos tiveram alerta?", "Quantos técnicos tiveram alerta?", False),
    ("Quantos técnicos tiveram alerta?", "Quantos dos meus técnicos tiveram alerta?", False),
    ("Liste os técnicos com média técnica menor que 3,5.", "Relacione os técnicos cuja média técnica é inferior a 3,5.", True),
    ("Liste os técnicos com média técnica menor que 3,5.", "Liste os técnicos com média técnica acima de 3,5.", False),
    ("Quem teve não conformidade em 3 semanas ou mais?", "Quem teve não conformidade em três semanas ou mais?", True),
    ("Quem teve não conformidade em 3 semanas ou mais?", "Quem teve não conformidade em pelo menos 3 semanas?", True),
    ("Quem teve não conformidade em APR mais de uma vez?", "Quem teve não conformidade em APR mais de duas vezes?", False),
    ("Qual unidade tem a maior média técnica?", "Qual unidade tem a menor média técnica?", False),
    ("Qual a pior unidade?", "Qual a pior unidade?", False),
])
def test_parafrase_valida(original, parafrase, esperado):
    assert parafrase_valida(original, parafrase) is esperado


def test_remover_vazamento():
    ps = [Par("x", "Quantos técnicos ativos tem a LES2?", {}), Par("x", "Qual a média técnica por ciclo?", {})]
    mantidos, removidos = remover_vazamento(ps, ["quantos técnicos ativos tem a LES2"])
    assert [p.pergunta for p in removidos] == ["Quantos técnicos ativos tem a LES2?"] and len(mantidos) == 1


def test_formato_de_conversa_usa_o_prompt_compacto(pares):
    c = para_conversa(pares[0], prompt.sistema_compacto())
    assert [m["role"] for m in c["messages"]] == ["system", "user", "assistant"]
    assert c["messages"][0]["content"] == prompt.sistema_compacto()
    Decisao(**json.loads(c["messages"][2]["content"]))


def test_prompt_compacto_sem_exemplos_e_menor():
    assert "Exemplos" not in prompt.sistema_compacto() and "Exemplos" in prompt.sistema()
    assert len(prompt.sistema_compacto()) < len(prompt.sistema())


def test_prompt_minimo_sem_dados(banco):
    texto = prompt.sistema_compacto()
    con = sqlite3.connect(banco)
    nomes = {r[0] for r in con.execute("SELECT nome FROM tecnico UNION SELECT matricula FROM tecnico "
                                       "UNION SELECT codigo FROM checklist UNION SELECT nome FROM usuario")}
    assert not [n for n in nomes if n in texto]
    for colunas in __import__("copiloto.dados.dicionario", fromlist=["x"]).DICIONARIO.values():
        assert all(c in texto for c in colunas)


def test_notebook_e_json_valido_e_celulas_compilam():
    import ast
    from pathlib import Path
    nb = json.loads((Path(__file__).parents[1] / "notebooks" / "treino_qlora.ipynb").read_text(encoding="utf-8"))
    codigo = ["".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code"]
    assert len(codigo) >= 5
    for s in codigo:
        ast.parse("\n".join(l for l in s.splitlines() if not l.lstrip().startswith(("!", "%"))))
    tudo = "\n".join(codigo)
    assert "warmup_ratio" not in tudo and "MAX_LENGTH = 1536" in tudo and "get_device_capability" in tudo
    assert "PASSOS_FINAL = 55" in tudo and tudo.count("files.download(") == 1
