"""Primeira barreira do P3: checagem do texto do SQL antes de ele chegar ao banco.

Esta camada dá mensagens claras (que voltam ao modelo na nova tentativa). Ela NÃO é a garantia da lista branca: quem
garante é o authorizer do SQLite, no executor, que vê cada leitura de tabela que o motor vai fazer. As duas juntas,
mais a conexão somente leitura, formam o P3.
"""
from __future__ import annotations

import re

from copiloto import config

TAMANHO_MAXIMO = 4000

# Palavras que nunca aparecem num SELECT legítimo deste projeto (fora de literais)
PROIBIDAS = ("INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "CREATE", "REPLACE", "ATTACH", "DETACH", "PRAGMA",
             "VACUUM", "REINDEX", "ANALYZE", "TRIGGER", "BEGIN", "COMMIT", "ROLLBACK", "SAVEPOINT", "RELEASE",
             "LOAD_EXTENSION", "SQLITE_MASTER", "SQLITE_SCHEMA", "SQLITE_TEMP_MASTER")


class ErroValidacao(Exception):
    """SQL recusado antes de executar. `motivo` é um código estável, `mensagem` vai para o usuário ou o modelo."""

    def __init__(self, motivo: str, mensagem: str):
        super().__init__(f"{motivo}: {mensagem}")
        self.motivo = motivo
        self.mensagem = mensagem


def esqueleto(sql: str) -> str:
    """Troca o conteúdo de literais ('...') e identificadores entre aspas ("...") por espaços.

    As checagens de palavra-chave rodam sobre o esqueleto, para que `WHERE nome = 'delete'` não seja recusado e
    `"DELETE"` como identificador não esconda nada. Comentários são mantidos, para serem detectados.
    """
    out, i, n = [], 0, len(sql)
    while i < n:
        ch = sql[i]
        if ch in ("'", '"'):
            fim = i + 1
            while fim < n:
                if sql[fim] == ch:
                    if fim + 1 < n and sql[fim + 1] == ch:   # aspas duplicadas = escape
                        fim += 2
                        continue
                    break
                fim += 1
            out.append(ch + " " * (min(fim, n - 1) - i - 1) + (ch if fim < n else ""))
            i = fim + 1
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def pre_checar(sql: str) -> str:
    """Devolve o SQL normalizado (sem o `;` final) ou levanta ErroValidacao."""
    if not isinstance(sql, str) or not sql.strip():
        raise ErroValidacao("vazio", "o SQL está vazio")
    sql = sql.strip()
    if len(sql) > TAMANHO_MAXIMO:
        raise ErroValidacao("longo_demais", f"o SQL passa de {TAMANHO_MAXIMO} caracteres")
    if sql.endswith(";"):
        sql = sql[:-1].rstrip()

    esq = esqueleto(sql)
    if "--" in esq or "/*" in esq:
        raise ErroValidacao("comentario", "comentários não são permitidos no SQL")
    if ";" in esq:
        raise ErroValidacao("multiplos_comandos", "só é permitido um único comando")
    # Identificador entre aspas, crases ou colchetes esconderia nomes da checagem abaixo
    # (ex.: WITH "v_checklist" AS (SELECT * FROM checklist) forjaria a origem "dentro da view" no authorizer)
    if re.search(r'["`\[]', esq):
        raise ErroValidacao("identificador_entre_aspas",
                            "use nomes de view e de coluna sem aspas, crases ou colchetes; texto vai entre aspas simples")
    if not re.match(r"\s*(SELECT|WITH)\b", esq, re.IGNORECASE):
        raise ErroValidacao("nao_e_select", "só consultas SELECT (ou WITH … SELECT) são permitidas")

    maiusc = esq.upper()
    for palavra in PROIBIDAS:
        if re.search(rf"\b{palavra}\b", maiusc):
            raise ErroValidacao("palavra_proibida", f"o comando contém {palavra}, que não é permitido")

    # Uma CTE com o nome de uma view liberada faria leituras de tabelas cruas parecerem leituras internas da view
    views = "|".join(config.VIEWS_PERMITIDAS)
    if re.search(rf"\b({views})\s*(\([^)]*\))?\s+AS\s+(NOT\s+)?(MATERIALIZED\s*)?\(", maiusc, re.IGNORECASE):
        raise ErroValidacao("cte_com_nome_de_view", "uma CTE não pode ter o nome de uma view")
    return sql
