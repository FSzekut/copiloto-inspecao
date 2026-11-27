"""Testes da conversa por sessão (T15, spec 6.3 e 6.4)."""
import io
import json
from types import SimpleNamespace

import pytest

from copiloto.cli import perguntar
from copiloto.conversa import MAX_TURNOS, Sessoes, Turno
from copiloto.dados import gerar as g
from copiloto.escopo import Usuario
from copiloto.provedores.base import Decisao, Saida as SaidaModelo
from copiloto.provedores.claude import ProvedorClaude
from copiloto.sql.gerador import responder


@pytest.fixture(scope="module")
def banco(tmp_path_factory):
    caminho = tmp_path_factory.mktemp("conv") / "inspecao.db"
    g.gerar(caminho)
    return caminho


class Falso:
    """Devolve as decisões em ordem e guarda o histórico que recebeu em cada chamada."""
    nome = "falso"

    def __init__(self, *decisoes):
        self.decisoes = list(decisoes)
        self.historicos = []

    def gerar(self, pergunta, anterior=None, historico=None):
        self.historicos.append(list(historico or []))
        return SaidaModelo(decisao=Decisao(**self.decisoes.pop(0)), modelo="falso", ms=1.0, uso={})


def sql(q):
    return {"tipo": "sql", "sql": q, "motivo": "nenhum", "mensagem": ""}


NOMES_LES2 = "SELECT nome, unidade_sigla FROM v_tecnico WHERE unidade_sigla = 'LES2' ORDER BY nome"


def test_turno_guarda_pergunta_desfecho_e_sql_mas_nao_linhas(banco):
    r = responder("técnicos da LES2", Falso(sql(NOMES_LES2)), banco)
    t = Turno.de(r)
    assert t == Turno("técnicos da LES2", "respondida", NOMES_LES2, None)
    assert not any(isinstance(v, (list, tuple)) for v in vars(t).values())


def test_esclarecimento_vira_turno(banco):
    r = responder("melhor técnico?", Falso({"tipo": "esclarecer", "sql": "", "motivo": "nenhum",
                                            "mensagem": "Por qual critério?"}), banco)
    assert Turno.de(r).esclarecimento == "Por qual critério?"


def test_sessao_guarda_so_os_ultimos_5(banco):
    s = Sessoes().obter("s1")
    for i in range(7):
        s.registrar(responder(f"p{i}", Falso(sql("SELECT 1 AS um")), banco))
    assert [t.pergunta for t in s.historico()] == [f"p{i}" for i in range(7 - MAX_TURNOS, 7)]


def test_historico_chega_ao_modelo_na_pergunta_seguinte(banco):
    s = Sessoes().obter("s1")
    prov = Falso(sql(NOMES_LES2), sql("SELECT COUNT(*) FROM v_tecnico WHERE unidade_sigla = 'LES2' AND ativo = 1"))
    perguntar("quem são os técnicos da LES2?", prov, banco=banco, sessao=s, saida=io.StringIO(),
              arquivo_log=banco.parent / "l.jsonl")
    perguntar("e desses, quantos estão ativos?", prov, banco=banco, sessao=s, saida=io.StringIO(),
              arquivo_log=banco.parent / "l.jsonl")
    assert prov.historicos[0] == []
    assert [t.pergunta for t in prov.historicos[1]] == ["quem são os técnicos da LES2?"]
    assert prov.historicos[1][0].sql == NOMES_LES2


def test_mensagens_do_historico_nao_levam_linhas(banco):
    r = responder("técnicos da LES2", Falso(sql(NOMES_LES2)), banco)
    nomes = [linha[0] for linha in r.resultado.linhas]
    msgs = ProvedorClaude.mensagens_do_historico([Turno.de(r)])
    assert [m["role"] for m in msgs] == ["user", "assistant"]
    assert json.loads(msgs[1]["content"]) == {"tipo": "sql", "sql": NOMES_LES2}
    bruto = json.dumps(msgs, ensure_ascii=False)
    assert nomes and not any(n in bruto for n in nomes)


def test_requisicao_ao_claude_tem_historico_antes_da_pergunta():
    uso = SimpleNamespace(input_tokens=1, output_tokens=1, cache_read_input_tokens=0, cache_creation_input_tokens=0)
    resp = SimpleNamespace(parsed_output=Decisao(**sql("SELECT 1")), stop_reason="end_turn", usage=uso, content=[])
    pedidos = []
    cli = SimpleNamespace(messages=SimpleNamespace(parse=lambda **kw: (pedidos.append(kw), resp)[1]))
    hist = [Turno("p1", "respondida", "SELECT 1"), Turno("p2", "esclarecer", esclarecimento="Qual ciclo?")]
    ProvedorClaude(client=cli).gerar("p3", historico=hist)
    msgs = pedidos[0]["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant", "user", "assistant", "user"]
    assert msgs[-1] == {"role": "user", "content": "p3"}
    assert json.loads(msgs[3]["content"]) == {"tipo": "esclarecer", "mensagem": "Qual ciclo?"}


def test_sessoes_isoladas_e_mesma_chave_com_outro_login_nao_herda(banco):
    sessoes = Sessoes()
    a, b = Usuario("g.les2", "A", "GESTOR", "LES2"), Usuario("g.nor1", "B", "GESTOR", "NOR1")
    sa = sessoes.obter("tok-a", a)
    sa.registrar(responder("pergunta de A", Falso(sql("SELECT 1")), banco))
    assert sessoes.obter("tok-b", b).historico() == []
    assert sessoes.obter("tok-a", a).historico()[0].pergunta == "pergunta de A"
    assert sessoes.obter("tok-a", b).historico() == []        # chave reaproveitada por outro login


def test_sessao_expira_por_inatividade(banco):
    agora = [0.0]
    sessoes = Sessoes(expira_s=60, relogio=lambda: agora[0])
    sessoes.obter("s").registrar(responder("q", Falso(sql("SELECT 1")), banco))
    agora[0] = 59
    assert sessoes.obter("s").historico()
    agora[0] = 59 + 61
    assert sessoes.obter("s").historico() == []


def test_nova_conversa_zera(banco):
    s = Sessoes().obter("s")
    s.registrar(responder("q", Falso(sql("SELECT 1")), banco))
    s.zerar()
    assert s.historico() == []
