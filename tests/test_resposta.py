"""Testes dos templates (P1), do registro (P5, sem linhas) e da CLI (T06)."""
import io
import json

import pytest

from copiloto.cli import perguntar
from copiloto.dados import gerar as g
from copiloto.provedores.base import Decisao, Saida as SaidaModelo
from copiloto.registro import montar, registrar
from copiloto.resposta import FALHOU, RECUSAS, VAZIO, fmt_valor, formatar, tabela_texto
from copiloto.sql.gerador import responder


@pytest.fixture(scope="module")
def banco(tmp_path_factory):
    caminho = tmp_path_factory.mktemp("resp") / "inspecao.db"
    g.gerar(caminho)
    return caminho


class Falso:
    nome = "falso"

    def __init__(self, *decisoes):
        self.decisoes = list(decisoes)

    def gerar(self, pergunta, anterior=None, historico=None):
        return SaidaModelo(decisao=Decisao(**self.decisoes.pop(0)), modelo="falso", ms=1.0,
                           uso={"input": 1, "output": 1})


def sql(q):
    return {"tipo": "sql", "sql": q, "motivo": "nenhum", "mensagem": ""}


MSG_MODELO = "explicação do modelo que não pode aparecer"


@pytest.mark.parametrize("motivo", list(RECUSAS))
def test_recusa_usa_template_e_esconde_o_texto_do_modelo(motivo, banco):
    r = responder("x", Falso({"tipo": "recusar", "sql": "", "motivo": motivo, "mensagem": MSG_MODELO}), banco)
    s = formatar(r)
    assert s.texto == RECUSAS[motivo] and MSG_MODELO not in s.texto


def test_esclarecimento_mostra_a_pergunta_do_modelo(banco):
    r = responder("x", Falso({"tipo": "esclarecer", "sql": "", "motivo": "nenhum", "mensagem": "Por qual critério?"}), banco)
    assert formatar(r).texto == "Preciso de um esclarecimento: Por qual critério?"


def test_falhou_usa_template(banco):
    ruim = sql("SELECT * FROM checklist")
    assert formatar(responder("x", Falso(ruim, ruim), banco)).texto == FALHOU


def test_valor_unico(banco):
    s = formatar(responder("x", Falso(sql("SELECT COUNT(*) AS n FROM v_tecnico")), banco))
    assert s.texto == "Resposta: 150." and s.sql


def test_varias_linhas_e_vazio(banco):
    s = formatar(responder("x", Falso(sql("SELECT sigla, regional FROM v_unidade ORDER BY sigla")), banco))
    assert s.texto == "16 resultados." and len(s.linhas) == 16
    s = formatar(responder("x", Falso(sql("SELECT nome FROM v_tecnico WHERE nome = 'ninguém'")), banco))
    assert s.texto == VAZIO and not s.linhas


def test_truncado_avisa(banco):
    s = formatar(responder("x", Falso(sql("SELECT codigo FROM v_checklist")), banco))
    assert s.truncado and "Mostrando os primeiros 200" in s.texto


def test_escopo_entra_na_frase(banco):
    s = formatar(responder("x", Falso(sql("SELECT COUNT(*) FROM v_tecnico")), banco), escopo="na sua unidade (LES2)")
    assert s.texto == "Resposta na sua unidade (LES2): 150."


def test_formato_brasileiro():
    assert fmt_valor(1675) == "1.675" and fmt_valor(3.62) == "3,62" and fmt_valor(85.0) == "85"
    assert fmt_valor(None) == "–" and fmt_valor("LES2") == "LES2"


def test_registro_nunca_guarda_linhas(banco, tmp_path):
    r = responder("x", Falso(sql("SELECT nome, matricula FROM v_tecnico ORDER BY nome LIMIT 5")), banco)
    nomes = [l[0] for l in r.resultado.linhas]
    arq = tmp_path / "log.jsonl"
    linha = registrar(r, arq, usuario="gestor1", sessao="s1")
    bruto = arq.read_text(encoding="utf-8")
    assert not any(n in bruto for n in nomes)
    assert json.loads(bruto) == linha
    assert linha["resultado"] == {"colunas": ["nome", "matricula"], "n_linhas": 5, "truncado": False,
                                  "ms_banco": r.resultado.ms}
    assert linha["tentativas"][0]["sql"].startswith("SELECT nome")


def test_registro_guarda_erro_e_texto_do_modelo_para_auditoria(banco):
    r = responder("x", Falso(sql("SELECT * FROM checklist"),
                             {"tipo": "recusar", "sql": "", "motivo": "outro", "mensagem": MSG_MODELO}), banco)
    linha = montar(r)
    assert linha["tentativas"][0]["erro"].startswith("nao_autorizado")
    assert linha["tentativas"][1]["mensagem_modelo"] == MSG_MODELO


def test_cli_de_ponta_a_ponta(banco, tmp_path):
    out = io.StringIO()
    perguntar("quantas unidades por regional?", Falso(sql(
        "SELECT regional, COUNT(*) AS unidades FROM v_unidade GROUP BY regional ORDER BY regional")),
        mostrar_sql=True, banco=banco, arquivo_log=tmp_path / "l.jsonl", saida=out)
    texto = out.getvalue()
    assert texto.startswith("6 resultados.") and "Centro-Sul" in texto and "Consulta: SELECT regional" in texto
    assert (tmp_path / "l.jsonl").exists()
