"""Página de demonstração (T08): servidor só com a biblioteca padrão e uma página em HTML e JavaScript puros.

Uso:
    .venv/bin/python -m copiloto.web            # http://127.0.0.1:8765
    .venv/bin/python -m copiloto.web --porta 9000

Escuta só em 127.0.0.1. Na demonstração, o usuário é escolhido numa lista; num sistema real ele vem do login.
A chamada ao modelo acontece fora de qualquer trava (spec 6.4): o servidor atende cada pergunta na sua thread.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from copiloto import config
from copiloto.conversa import Sessoes
from copiloto.escopo import carregar_usuario
from copiloto.registro import ARQUIVO, registrar
from copiloto.resposta import fmt_valor, formatar
from copiloto.sql.gerador import responder

PAGINA = Path(__file__).with_name("web_pagina.html")
MAX_CORPO = 10_000
MAX_PERGUNTA = 500


class App:
    def __init__(self, provedor, banco: Path = config.CAMINHO_BANCO, sessoes: Sessoes | None = None,
                 arquivo_log: Path = ARQUIVO):
        self.provedor, self.banco, self.arquivo_log = provedor, Path(banco), Path(arquivo_log)
        self.sessoes = sessoes or Sessoes()

    def usuarios(self) -> list[dict]:
        con = sqlite3.connect(f"file:{self.banco}?mode=ro", uri=True)
        try:
            return [{"login": l, "nome": n, "perfil": p, "unidade": u, "regional": r}
                    for l, n, p, u, r in con.execute(
                        "SELECT login, nome, perfil, unidade_sigla, regional FROM usuario ORDER BY perfil, login")]
        finally:
            con.close()

    def perguntar(self, sessao_id: str, login: str | None, pergunta: str) -> dict:
        usuario = carregar_usuario(login, self.banco) if login else None
        sessao = self.sessoes.obter(sessao_id, usuario)
        resp = responder(pergunta, self.provedor, self.banco, usuario=usuario, historico=sessao.historico())
        sessao.registrar(resp)
        registrar(resp, self.arquivo_log, sessao=sessao_id)
        s = formatar(resp)
        valor_unico = len(s.linhas) == 1 and len(s.colunas) == 1
        return {
            "desfecho": resp.desfecho,
            "texto": s.texto,
            "colunas": [] if valor_unico else s.colunas,
            "linhas": [] if valor_unico else [[fmt_valor(v) for v in linha] for linha in s.linhas],
            "sql": s.sql,
            "truncado": s.truncado,
            "tentativas": len(resp.tentativas),
            "ms_modelo": round(sum(t.saida.ms for t in resp.tentativas)),
            "turnos_no_historico": len(sessao.historico()),
        }

    def nova(self, sessao_id: str) -> None:
        self.sessoes.encerrar(sessao_id)


def criar_servidor(app: App, host: str = "127.0.0.1", porta: int = 8765) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):          # o registro de perguntas já existe; sem ruído no terminal
            pass

        def _json(self, status: int, dados) -> None:
            corpo = json.dumps(dados, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(corpo)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(corpo)

        def _corpo(self) -> dict:
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_CORPO:
                raise ValueError("corpo grande demais")
            return json.loads(self.rfile.read(n) or b"{}")

        def do_GET(self):
            if self.path in ("/", "/index.html"):
                corpo = PAGINA.read_bytes()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(corpo)))
                self.send_header("Content-Security-Policy",
                                 "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'")
                self.end_headers()
                self.wfile.write(corpo)
            elif self.path == "/api/usuarios":
                self._json(HTTPStatus.OK, {"usuarios": app.usuarios(), "modelo": app.provedor.nome})
            else:
                self._json(HTTPStatus.NOT_FOUND, {"erro": "não encontrado"})

        def do_POST(self):
            try:
                dados = self._corpo()
            except (ValueError, json.JSONDecodeError):
                return self._json(HTTPStatus.BAD_REQUEST, {"erro": "requisição inválida"})
            sid = str(dados.get("sessao") or "")[:64]
            if not sid:
                return self._json(HTTPStatus.BAD_REQUEST, {"erro": "sessão ausente"})
            if self.path == "/api/nova":
                app.nova(sid)
                return self._json(HTTPStatus.OK, {"ok": True})
            if self.path != "/api/perguntar":
                return self._json(HTTPStatus.NOT_FOUND, {"erro": "não encontrado"})
            pergunta = str(dados.get("pergunta") or "").strip()
            if not pergunta or len(pergunta) > MAX_PERGUNTA:
                return self._json(HTTPStatus.BAD_REQUEST,
                                  {"erro": f"escreva uma pergunta de até {MAX_PERGUNTA} caracteres"})
            try:
                self._json(HTTPStatus.OK, app.perguntar(sid, dados.get("login") or None, pergunta))
            except LookupError:
                self._json(HTTPStatus.BAD_REQUEST, {"erro": "usuário desconhecido"})
            except Exception as e:  # noqa: BLE001 - erro do modelo ou da rede não pode derrubar a página
                self._json(HTTPStatus.BAD_GATEWAY,
                           {"erro": "O modelo não respondeu. Tente de novo.", "detalhe": type(e).__name__})

    return ThreadingHTTPServer((host, porta), Handler)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--porta", type=int, default=8765)
    ap.add_argument("--provedor", choices=["claude", "local"], default="claude")
    ap.add_argument("--adaptador", default="adaptador/final")
    args = ap.parse_args()
    from copiloto.cli import criar_provedor
    servidor = criar_servidor(App(criar_provedor(args.provedor, args.adaptador)), porta=args.porta)
    print(f"Copiloto em http://127.0.0.1:{args.porta}  (Ctrl+C encerra)")
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        servidor.server_close()


if __name__ == "__main__":
    main()
