"""Testes do servidor da página de demonstração (T08)."""
import json
import threading
import urllib.error
import urllib.request

import pytest

from copiloto.dados import gerar as g
from copiloto.provedores.base import Decisao, Saida
from copiloto.web import PAGINA, App, criar_servidor

MEUS = "SELECT COUNT(*) AS n FROM v_tecnico WHERE unidade_sigla IN (SELECT value FROM json_each(escopo_unidades()))"


class Falso:
    nome = "falso"

    def __init__(self):
        self.falhar = False

    def gerar(self, pergunta, anterior=None, historico=None):
        if self.falhar:
            raise RuntimeError("API fora do ar")
        if "regional" in pergunta:
            q = "SELECT regional, COUNT(*) AS tecnicos FROM v_tecnico GROUP BY regional ORDER BY regional"
        else:
            q = MEUS
        return Saida(decisao=Decisao(tipo="sql", sql=q, motivo="nenhum", mensagem=""), modelo="falso", ms=5.0, uso={})


@pytest.fixture(scope="module")
def servidor(tmp_path_factory):
    d = tmp_path_factory.mktemp("web")
    banco = d / "inspecao.db"
    g.gerar(banco)
    prov = Falso()
    srv = criar_servidor(App(prov, banco, arquivo_log=d / "log.jsonl"), porta=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", prov
    srv.shutdown()
    srv.server_close()


def _get(url):
    with urllib.request.urlopen(url) as r:
        return r.status, r.headers, r.read().decode()


def _post(url, dados):
    req = urllib.request.Request(url, data=json.dumps(dados).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_pagina_sem_innerhtml_e_com_csp(servidor):
    base, _ = servidor
    status, cab, html = _get(base + "/")
    assert status == 200 and "Copiloto de inspeção" in html
    assert "default-src 'self'" in cab["Content-Security-Policy"]
    assert "innerHTML" not in PAGINA.read_text(encoding="utf-8")


def test_lista_de_usuarios(servidor):
    base, _ = servidor
    _, _, corpo = _get(base + "/api/usuarios")
    dados = json.loads(corpo)
    logins = {u["login"] for u in dados["usuarios"]}
    assert {"g.les2", "gr.leste", "admin1", "consulta1"} <= logins and dados["modelo"] == "falso"


def test_pergunta_respondida_com_escopo_e_historico(servidor):
    base, _ = servidor
    s, r = _post(base + "/api/perguntar", {"sessao": "a", "login": "g.les2", "pergunta": "quantos são os meus?"})
    assert s == 200 and r["desfecho"] == "respondida" and r["texto"].startswith("Resposta na sua unidade (LES2): ")
    assert r["colunas"] == [] and r["sql"] == MEUS and r["turnos_no_historico"] == 1
    s, r = _post(base + "/api/perguntar", {"sessao": "a", "login": "g.les2", "pergunta": "por regional"})
    assert r["colunas"] == ["regional", "tecnicos"] and len(r["linhas"]) == 6 and r["turnos_no_historico"] == 2


def test_sessoes_isoladas_e_nova_conversa(servidor):
    base, _ = servidor
    _post(base + "/api/perguntar", {"sessao": "b", "login": "admin1", "pergunta": "x"})
    s, r = _post(base + "/api/perguntar", {"sessao": "c", "login": "admin1", "pergunta": "x"})
    assert r["turnos_no_historico"] == 1
    assert _post(base + "/api/nova", {"sessao": "b"})[0] == 200
    s, r = _post(base + "/api/perguntar", {"sessao": "b", "login": "admin1", "pergunta": "x"})
    assert r["turnos_no_historico"] == 1


@pytest.mark.parametrize("dados, status", [
    ({"login": "g.les2", "pergunta": "x"}, 400),                       # sem sessão
    ({"sessao": "d", "pergunta": ""}, 400),                            # pergunta vazia
    ({"sessao": "d", "pergunta": "x" * 501}, 400),                     # pergunta longa
    ({"sessao": "d", "login": "ninguem", "pergunta": "x"}, 400),       # usuário desconhecido
])
def test_entradas_invalidas(servidor, dados, status):
    base, _ = servidor
    assert _post(base + "/api/perguntar", dados)[0] == status


def test_erro_do_modelo_vira_502_sem_derrubar(servidor):
    base, prov = servidor
    prov.falhar = True
    try:
        s, r = _post(base + "/api/perguntar", {"sessao": "e", "pergunta": "x"})
        assert s == 502 and "Tente de novo" in r["erro"]
    finally:
        prov.falhar = False
    assert _post(base + "/api/perguntar", {"sessao": "e", "pergunta": "x"})[0] == 200


def test_rota_desconhecida(servidor):
    base, _ = servidor
    assert _post(base + "/api/outra", {"sessao": "f"})[0] == 404
