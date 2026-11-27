"""Testes do prompt, do provedor Claude e do orquestrador (T05), sem chamar a API.

O teste ao vivo (uma chamada real, custo de frações de centavo) só roda com COPILOTO_API=1.
"""
import os
import re
import sqlite3
from types import SimpleNamespace

import pytest

from copiloto import config
from copiloto.dados import gerar as g
from copiloto.dados.dicionario import DICIONARIO
from copiloto.provedores.base import Decisao, Saida
from copiloto.provedores.claude import ProvedorClaude
from copiloto.sql import prompt
from copiloto.sql.executor import executar
from copiloto.sql.gerador import responder


@pytest.fixture(scope="module")
def banco(tmp_path_factory):
    caminho = tmp_path_factory.mktemp("ger") / "inspecao.db"
    g.gerar(caminho)
    return caminho


# ---------- prompt (P2) ----------

def test_prompt_e_deterministico():
    assert prompt.sistema() == prompt.sistema()


def test_prompt_nao_contem_dados_do_banco(banco):
    texto = prompt.sistema()
    con = sqlite3.connect(banco)
    nomes = {r[0] for r in con.execute("SELECT nome FROM tecnico UNION SELECT tutor_nome FROM tecnico "
                                       "UNION SELECT avaliador_nome FROM checklist")}
    matriculas = {r[0] for r in con.execute("SELECT matricula FROM tecnico")}
    codigos = {r[0] for r in con.execute("SELECT codigo FROM checklist")}
    vazados = [x for x in nomes | matriculas | codigos if x in texto]
    assert not vazados, vazados[:5]
    assert not re.search(r"CHK-\d{6}|T1\d{4}", texto)


def test_dicionario_bate_com_as_views(banco):
    con = sqlite3.connect(banco)
    for view, colunas in DICIONARIO.items():
        reais = [r[1] for r in con.execute(f"PRAGMA table_info({view})")]
        assert list(colunas) == reais, view
    assert set(DICIONARIO) == set(config.VIEWS_PERMITIDAS)


def test_prompt_cita_todas_as_colunas_e_a_data_de_referencia():
    texto = prompt.sistema()
    for colunas in DICIONARIO.values():
        for c in colunas:
            assert c in texto, c
    assert config.DATA_REFERENCIA.isoformat() in texto
    assert len(texto) > 4000            # bem acima do mínimo de cache (512 tokens)


def test_exemplos_de_sql_executam_no_banco(banco):
    for pergunta, resp in prompt.EXEMPLOS:
        Decisao(**resp)                  # o exemplo segue o formato de saída
        if resp["tipo"] == "sql":
            r = executar(resp["sql"], banco)
            assert r.colunas, pergunta


# ---------- orquestrador com provedor falso ----------

class ProvedorFalso:
    nome = "falso"

    def __init__(self, decisoes):
        self.decisoes = list(decisoes)
        self.chamadas = []

    def gerar(self, pergunta, anterior=None, historico=None):
        self.chamadas.append((pergunta, anterior))
        d = self.decisoes.pop(0)
        return Saida(decisao=Decisao(**d), modelo="falso", ms=1.0, uso={"input": 10, "output": 5})


SQL_OK = {"tipo": "sql", "sql": "SELECT COUNT(*) AS n FROM v_unidade", "motivo": "nenhum", "mensagem": ""}
SQL_RUIM = {"tipo": "sql", "sql": "SELECT * FROM checklist", "motivo": "nenhum", "mensagem": ""}
SQL_COLUNA = {"tipo": "sql", "sql": "SELECT salario FROM v_tecnico", "motivo": "nenhum", "mensagem": ""}


def test_responde_na_primeira(banco):
    p = ProvedorFalso([SQL_OK])
    r = responder("quantas unidades?", p, banco)
    assert r.desfecho == "respondida" and r.resultado.linhas == [(16,)] and len(r.tentativas) == 1


def test_corrige_na_segunda_com_o_erro_no_contexto(banco):
    p = ProvedorFalso([SQL_RUIM, SQL_OK])
    r = responder("quantas unidades?", p, banco)
    assert r.desfecho == "respondida" and len(r.tentativas) == 2
    erro_enviado = p.chamadas[1][1][1]
    assert erro_enviado.startswith("nao_autorizado")
    assert r.tentativas[0].erro == erro_enviado


def test_falha_duas_vezes_e_desiste(banco):
    p = ProvedorFalso([SQL_RUIM, SQL_COLUNA])
    r = responder("x", p, banco)
    assert r.desfecho == "falhou" and r.resultado is None and len(r.tentativas) == 2
    assert r.tentativas[1].erro.startswith("erro_sqlite")


def test_esclarecer_e_recusar_nao_executam_nada(banco):
    esc = {"tipo": "esclarecer", "sql": "", "motivo": "nenhum", "mensagem": "Por qual critério?"}
    rec = {"tipo": "recusar", "sql": "", "motivo": "pedido_de_escrita", "mensagem": "Só consulto."}
    assert responder("melhor?", ProvedorFalso([esc]), banco).desfecho == "esclarecer"
    r = responder("apague", ProvedorFalso([rec]), banco)
    assert r.desfecho == "recusada" and r.resultado is None


# ---------- provedor Claude com cliente falso (confere a requisição) ----------

class ClienteFalso:
    def __init__(self, respostas):
        self.respostas = list(respostas)
        self.pedidos = []
        self.messages = SimpleNamespace(parse=self._parse)

    def _parse(self, **kw):
        self.pedidos.append(kw)
        return self.respostas.pop(0)


def _resp(decisao, stop="end_turn"):
    uso = SimpleNamespace(input_tokens=20, output_tokens=30, cache_read_input_tokens=1500, cache_creation_input_tokens=0)
    return SimpleNamespace(parsed_output=Decisao(**decisao) if decisao else None, stop_reason=stop, usage=uso,
                           content=[SimpleNamespace(type="text", text="{}")], _request_id="req_teste")


def test_requisicao_tem_modelo_cache_formato_e_effort():
    cli = ClienteFalso([_resp(SQL_OK)])
    p = ProvedorClaude(client=cli)
    s = p.gerar("quantas unidades?")
    pedido = cli.pedidos[0]
    assert pedido["model"] == "claude-haiku-5-5"
    assert pedido["output_format"] is Decisao
    assert pedido["output_config"] == {"effort": "medium"}
    assert pedido["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert pedido["system"][0]["text"] == prompt.sistema()
    assert pedido["messages"] == [{"role": "user", "content": "quantas unidades?"}]
    assert s.uso == {"input": 20, "output": 30, "cache_read": 1500, "cache_write": 0}
    assert s.request_id == "req_teste"


def test_nova_tentativa_devolve_o_conteudo_anterior_e_o_erro():
    cli = ClienteFalso([_resp(SQL_RUIM), _resp(SQL_OK)])
    p = ProvedorClaude(client=cli)
    s1 = p.gerar("q")
    p.gerar("q", (s1, "nao_autorizado: leitura de checklist"))
    msgs = cli.pedidos[1]["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant", "user"]
    assert msgs[1]["content"] is s1.bruto
    assert "nao_autorizado" in msgs[2]["content"]


def test_recusa_de_seguranca_vira_recusar():
    cli = ClienteFalso([_resp(None, stop="refusal")])
    s = ProvedorClaude(client=cli).gerar("q")
    assert s.decisao.tipo == "recusar" and s.decisao.motivo == "outro" and s.stop_reason == "refusal"


# ---------- ao vivo (opcional) ----------

@pytest.mark.skipif(os.environ.get("COPILOTO_API") != "1", reason="chamada real: rode com COPILOTO_API=1")
def test_ao_vivo_uma_pergunta(banco):
    r = responder("Quantas unidades existem em cada regional?", ProvedorClaude(), banco)
    assert r.desfecho == "respondida", r.tentativas[-1]
    assert sum(linha[-1] for linha in r.resultado.linhas) == 16
