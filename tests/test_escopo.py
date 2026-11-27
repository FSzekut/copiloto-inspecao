"""Testes do usuário e do possessivo (T14, spec 6.2)."""
import sqlite3

import pytest

from copiloto.dados import gerar as g
from copiloto.escopo import Usuario, carregar_usuario, resolver
from copiloto.provedores.base import Decisao, Saida as SaidaModelo
from copiloto.registro import montar
from copiloto.resposta import formatar
from copiloto.sql import prompt
from copiloto.sql.executor import executar
from copiloto.sql.gerador import responder
from copiloto.sql.validador import ErroValidacao

MEUS = "SELECT COUNT(*) AS n FROM v_tecnico WHERE unidade_sigla IN (SELECT value FROM json_each(escopo_unidades()))"
MINHA_REG = "SELECT COUNT(*) AS n FROM v_tecnico WHERE regional IN (SELECT value FROM json_each(escopo_regionais()))"


@pytest.fixture(scope="module")
def banco(tmp_path_factory):
    caminho = tmp_path_factory.mktemp("esc") / "inspecao.db"
    g.gerar(caminho)
    return caminho


def _n(banco, sql, login=None):
    u = carregar_usuario(login, banco) if login else None
    return executar(sql, banco, escopo=resolver(u, banco)).linhas[0][0]


def test_usuarios_sinteticos_nao_mudam_os_dados(banco, tmp_path):
    # Os usuários usam gerador próprio: técnicos e checklists continuam os mesmos
    con = sqlite3.connect(banco)
    assert con.execute("SELECT COUNT(*) FROM usuario").fetchone()[0] == 16 + 3 + 2 + 3 + 3
    assert con.execute("SELECT COUNT(*) FROM checklist").fetchone()[0] == 1675
    nomes_usuarios = {r[0] for r in con.execute("SELECT nome FROM usuario")}
    nomes_outros = {r[0] for r in con.execute("SELECT nome FROM tecnico UNION SELECT tutor_nome FROM tecnico")}
    assert not nomes_usuarios & nomes_outros


@pytest.mark.parametrize("login, perfil", [("admin1", "ADMIN"), ("sesmt2", "SESMT"), ("consulta1", "CONSULTA"),
                                           ("g.sembase", "GESTOR")])
def test_meus_e_visao_geral_para_quem_nao_e_gestor_de_base(banco, login, perfil):
    assert carregar_usuario(login, banco).perfil == perfil
    assert _n(banco, MEUS, login) == g.N_TECNICOS
    assert resolver(carregar_usuario(login, banco), banco).frase is None


def test_gestor_de_unidade(banco):
    con = sqlite3.connect(banco)
    esperado = con.execute("SELECT COUNT(*) FROM tecnico WHERE unidade_sigla = 'LES2'").fetchone()[0]
    assert _n(banco, MEUS, "g.les2") == esperado
    e = resolver(carregar_usuario("g.les2", banco), banco)
    assert e.unidades == ("LES2",) and e.regionais == ("Leste",) and e.frase == "na sua unidade (LES2)"
    # "Minha regional" do gestor de unidade é a regional da unidade, não só a unidade
    reg = con.execute("SELECT COUNT(*) FROM v_tecnico WHERE regional = 'Leste'").fetchone()[0]
    assert _n(banco, MINHA_REG, "g.les2") == reg > esperado


def test_gestor_de_regional(banco):
    con = sqlite3.connect(banco)
    esperado = con.execute("SELECT COUNT(*) FROM v_tecnico WHERE regional = 'Leste'").fetchone()[0]
    assert _n(banco, MEUS, "gr.leste") == esperado
    e = resolver(carregar_usuario("gr.leste", banco), banco)
    assert e.unidades == ("LES1", "LES2", "LES3") and e.frase == "na sua regional (Leste)"


def test_sem_possessivo_ninguem_e_filtrado(banco):
    sql = "SELECT COUNT(*) AS n FROM v_tecnico"
    assert {_n(banco, sql, login) for login in ("g.les2", "gr.oeste", "admin1", None)} == {g.N_TECNICOS}


def test_sem_usuario_a_funcao_existe_e_devolve_tudo(banco):
    assert _n(banco, MEUS) == g.N_TECNICOS


def test_usuario_inexistente(banco):
    with pytest.raises(LookupError):
        carregar_usuario("ninguem", banco)


def test_modelo_nao_le_a_tabela_de_usuarios(banco):
    with pytest.raises(ErroValidacao) as e:
        executar("SELECT login, perfil FROM usuario", banco)
    assert e.value.motivo == "nao_autorizado"


def test_prompt_e_o_mesmo_para_todos_e_nao_cita_usuario(banco):
    texto = prompt.sistema()
    con = sqlite3.connect(banco)
    for login, nome in con.execute("SELECT login, nome FROM usuario"):
        assert login not in texto and nome not in texto
    assert "escopo_unidades()" in texto and "escopo_regionais()" in texto


class Falso:
    nome = "falso"

    def __init__(self, sql):
        self.sql = sql

    def gerar(self, pergunta, anterior=None, historico=None):
        return SaidaModelo(decisao=Decisao(tipo="sql", sql=self.sql, motivo="nenhum", mensagem=""), modelo="falso",
                           ms=1.0, uso={})


def test_resposta_ganha_a_frase_do_escopo_so_com_possessivo(banco):
    gestor = carregar_usuario("g.les2", banco)
    r = responder("quantos são os meus técnicos?", Falso(MEUS), banco, usuario=gestor)
    assert formatar(r).texto.startswith("Resposta na sua unidade (LES2): ")
    r = responder("quantos técnicos existem?", Falso("SELECT COUNT(*) AS n FROM v_tecnico"), banco, usuario=gestor)
    assert formatar(r).texto == f"Resposta: {g.N_TECNICOS}."
    r = responder("quantos são os meus técnicos?", Falso(MEUS), banco, usuario=carregar_usuario("admin1", banco))
    assert formatar(r).texto == f"Resposta: {g.N_TECNICOS}."


def test_frase_segue_a_funcao_usada(banco):
    # Achado no teste ao vivo de 27/11: "minha regional" saía como "na sua unidade (LES2)"
    gestor = carregar_usuario("g.les2", banco)
    r = responder("média da minha regional?", Falso(MINHA_REG), banco, usuario=gestor)
    assert formatar(r).texto.startswith("Resposta na sua regional (Leste): ")
    r = responder("média da minha regional?", Falso(MINHA_REG), banco, usuario=carregar_usuario("gr.leste", banco))
    assert formatar(r).texto.startswith("Resposta na sua regional (Leste): ")


def test_registro_guarda_login_e_perfil(banco):
    r = responder("q", Falso(MEUS), banco, usuario=Usuario("g.les2", "Fulano", "GESTOR", "LES2"))
    linha = montar(r)
    assert linha["usuario"] == "g.les2" and linha["perfil"] == "GESTOR"
