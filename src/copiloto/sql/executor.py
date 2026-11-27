"""Executor somente leitura (P3).

Camadas, da mais fraca para a mais forte:
1. `validador.pre_checar`: texto (um comando, SELECT/WITH, sem palavra proibida, sem comentário)
2. Conexão `mode=ro` e `PRAGMA query_only = ON`: o banco recusa qualquer escrita
3. **Authorizer do SQLite**: o motor pergunta antes de cada leitura. Só passa leitura de view liberada, de tabela
   lida por dentro de uma view liberada, ou de CTE (leitura sem schema); funções, menos `load_extension`; CTE
   recursiva. Todo o resto é negado
4. Tempo máximo (progress handler) e limite de linhas (fetch de no máximo `limite + 1`)
"""
from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass, field
from pathlib import Path

from copiloto import config
from copiloto.sql.validador import ErroValidacao, pre_checar

LIMITE_PADRAO = 200
TIMEOUT_PADRAO_S = 2.0
FUNCOES_NEGADAS = {"load_extension"}


class ErroExecucao(Exception):
    """SQL que passou na validação mas falhou no banco (coluna inexistente, tempo esgotado…)."""

    def __init__(self, motivo: str, mensagem: str):
        super().__init__(f"{motivo}: {mensagem}")
        self.motivo = motivo
        self.mensagem = mensagem


@dataclass
class Resultado:
    sql: str
    colunas: list[str]
    linhas: list[tuple]
    truncado: bool
    ms: float
    negacoes: list[str] = field(default_factory=list)


def _authorizer(negacoes: list[str]):
    views = set(config.VIEWS_PERMITIDAS)

    def autorizar(acao, arg1, arg2, schema, origem):
        if acao in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_RECURSIVE):
            return sqlite3.SQLITE_OK
        if acao == sqlite3.SQLITE_READ:
            # Leitura sem schema é de uma CTE (não há tabela física por trás). Tabela real vem sempre com 'main'.
            # A origem só vale como "dentro de uma view" porque o validador proíbe CTE com nome de view.
            if schema is None or arg1 in views or origem in views:
                return sqlite3.SQLITE_OK
            negacoes.append(f"leitura de {arg1}")
            return sqlite3.SQLITE_DENY
        if acao == sqlite3.SQLITE_FUNCTION:
            if (arg2 or "").lower() in FUNCOES_NEGADAS:
                negacoes.append(f"função {arg2}")
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK
        negacoes.append(f"ação {acao} ({arg1 or arg2})")
        return sqlite3.SQLITE_DENY

    return autorizar


def executar(sql: str, banco: Path = config.CAMINHO_BANCO, limite: int = LIMITE_PADRAO,
             timeout_s: float = TIMEOUT_PADRAO_S) -> Resultado:
    sql = pre_checar(sql)
    con = sqlite3.connect(f"file:{banco}?mode=ro", uri=True)
    negacoes: list[str] = []
    try:
        con.execute("PRAGMA query_only = ON")
        con.set_authorizer(_authorizer(negacoes))
        inicio = time.perf_counter()
        prazo = inicio + timeout_s
        con.set_progress_handler(lambda: 1 if time.perf_counter() > prazo else 0, 1000)
        try:
            cur = con.execute(sql)
            linhas = cur.fetchmany(limite + 1)
        except sqlite3.DatabaseError as e:
            msg = str(e)
            if negacoes or "not authorized" in msg:
                raise ErroValidacao("nao_autorizado",
                                    "o SQL tenta ler algo fora das views permitidas "
                                    f"({', '.join(config.VIEWS_PERMITIDAS)}): {'; '.join(negacoes) or msg}") from e
            if "interrupted" in msg:
                raise ErroExecucao("tempo_esgotado", f"a consulta passou de {timeout_s:g} s") from e
            raise ErroExecucao("erro_sqlite", msg) from e
        ms = (time.perf_counter() - inicio) * 1000
        colunas = [d[0] for d in cur.description] if cur.description else []
        truncado = len(linhas) > limite
        return Resultado(sql, colunas, linhas[:limite], truncado, round(ms, 2), negacoes)
    finally:
        con.close()
