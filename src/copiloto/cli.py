"""Linha de comando do copiloto.

Uso:
    .venv/bin/python -m copiloto "Quantos técnicos estão ativos em cada regional?"
    .venv/bin/python -m copiloto              # modo interativo; linha vazia ou "sair" encerra
    .venv/bin/python -m copiloto --sql "…"    # mostra também a consulta executada
"""
from __future__ import annotations

import argparse
import sys

from copiloto import config
from copiloto.conversa import Sessoes
from copiloto.escopo import carregar_usuario
from copiloto.registro import registrar
from copiloto.resposta import formatar, tabela_texto
from copiloto.sql.gerador import responder


def perguntar(pergunta: str, provedor, mostrar_sql: bool = False, banco=config.CAMINHO_BANCO,
              arquivo_log=None, saida=sys.stdout, usuario=None, sessao=None) -> None:
    historico = sessao.historico() if sessao else None
    resp = responder(pergunta, provedor, banco, usuario=usuario, historico=historico)
    if sessao:
        sessao.registrar(resp)
    kw = {"arquivo": arquivo_log} if arquivo_log else {}
    registrar(resp, sessao=sessao.id if sessao else None, **kw)
    s = formatar(resp)
    print(s.texto, file=saida)
    valor_unico = len(s.linhas) == 1 and len(s.colunas) == 1     # a frase já traz o valor
    tab = "" if valor_unico else tabela_texto(s)
    if tab:
        print(tab, file=saida)
    if mostrar_sql and s.sql:
        print(f"\nConsulta: {s.sql}", file=saida)


def criar_provedor(nome: str, adaptador: str = "adaptador/final"):
    """Importa só o que for usar: a API não precisa de torch, e o modelo local não precisa da chave."""
    if nome == "local":
        from copiloto.fase2.local import ProvedorLocal
        return ProvedorLocal(adaptador=str(config.RAIZ / adaptador) if adaptador else None)
    from copiloto.provedores.claude import ProvedorClaude
    return ProvedorClaude()


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="Copiloto de dados para checklists de inspeção")
    ap.add_argument("pergunta", nargs="*", help="pergunta em português; sem ela, abre o modo interativo")
    ap.add_argument("--sql", action="store_true", help="mostra a consulta executada")
    ap.add_argument("--usuario", help="login do usuário (ex.: g.les2, gr.leste, admin1); define o que é 'meu'")
    ap.add_argument("--provedor", choices=["claude", "local"], default="claude",
                    help="claude (API, fase 1) ou local (modelo pequeno com o adaptador da fase 2; nada sai da máquina)")
    ap.add_argument("--adaptador", default="adaptador/final", help="pasta do adaptador LoRA, com --provedor local")
    args = ap.parse_args(argv)
    usuario = carregar_usuario(args.usuario) if args.usuario else None
    provedor = criar_provedor(args.provedor, args.adaptador)
    if args.pergunta:
        perguntar(" ".join(args.pergunta), provedor, args.sql, usuario=usuario)
        return
    quem = f" · {usuario.login} ({usuario.perfil})" if usuario else ""
    print(f"Copiloto de inspeção ({provedor.nome}){quem}. 'nova' começa outra conversa; linha vazia ou 'sair' encerra.")
    sessao = Sessoes().obter("cli", usuario)
    while True:
        try:
            q = input("\n> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not q or q.lower() in {"sair", "exit", "quit"}:
            break
        if q.lower() == "nova":
            sessao.zerar()
            print("Nova conversa.")
            continue
        perguntar(q, provedor, args.sql, usuario=usuario, sessao=sessao)


if __name__ == "__main__":
    main()
