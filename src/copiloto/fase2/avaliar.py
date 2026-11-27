"""Acurácia de execução (spec, seção 7): o SQL gerado devolve as mesmas linhas que o SQL de referência?

Usada na escolha do checkpoint (fase 2, conjunto de validação) e na avaliação final (T07, perguntas do Fernando).

Dois números, sempre lado a lado (para ninguém escolher o mais bonito):
- **Estrita**: mesmo número de colunas e as mesmas linhas (sem ordem, números arredondados a 1 casa)
- **Relaxada**: a unidade vale pela sigla ou pelo nome; colunas podem vir em outra ordem e o modelo pode trazer colunas
  a mais; mas a coluna principal da referência (a primeira) e todas as colunas numéricas dela precisam estar lá, com os
  mesmos valores linha a linha. Motivo, achado no diagnóstico de 27/11: o modelo sem ajuste respondeu a unidade certa
  pelo nome ("Base Leste 2") e a métrica estrita contou erro

Em ambas: os dois SQLs passam pelo validador e executam com o MESMO escopo (um gestor fixo, para o possessivo valer
igual); SQL do modelo que não passa ou falha conta como erro. `recusar` e `esclarecer` acertam quando o tipo bate.
"""
from __future__ import annotations

import itertools
import sqlite3
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

from copiloto import config
from copiloto.escopo import Usuario, resolver
from copiloto.sql.executor import ErroExecucao, executar
from copiloto.sql.validador import ErroValidacao

USUARIO_PADRAO = Usuario("g.les2", "Gestor de avaliação", "GESTOR", "LES2")


def _normalizar_linhas(linhas) -> Counter:
    def norm(v):
        if isinstance(v, float):
            return round(v, 1)
        return v
    return Counter(tuple(norm(v) for v in linha) for linha in linhas)


def _rodar(sql: str, banco: Path, escopo):
    return executar(sql, banco, limite=5000, escopo=escopo)


@lru_cache(maxsize=8)
def _mapa_entidades(banco: str) -> dict:
    """Nome da unidade → sigla (o modelo pode identificar a unidade pelos dois)."""
    con = sqlite3.connect(f"file:{banco}?mode=ro", uri=True)
    try:
        return {nome: sigla for sigla, nome in con.execute("SELECT sigla, nome FROM unidade")}
    finally:
        con.close()


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _relaxado(mod, ref, mapa: dict) -> bool:
    def norm(v):
        if isinstance(v, float):
            return round(v, 1)
        if isinstance(v, str):
            return mapa.get(v.strip(), v.strip())
        return v
    lr = [tuple(norm(v) for v in l) for l in ref.linhas]
    lm = [tuple(norm(v) for v in l) for l in mod.linhas]
    if len(lr) != len(lm):
        return False
    if not lr:
        return True
    n_ref = len(ref.colunas)
    exigidas = [0] + [j for j in range(1, n_ref) if all(_num(l[j]) or l[j] is None for l in lr)]
    col_ref = {j: Counter(l[j] for l in lr) for j in exigidas}
    col_mod = {k: Counter(l[k] for l in lm) for k in range(len(mod.colunas))}
    candidatas = [[k for k, c in col_mod.items() if c == col_ref[j]] for j in exigidas]
    if any(not c for c in candidatas):
        return False
    alvo = Counter(tuple(l[j] for j in exigidas) for l in lr)
    for escolha in itertools.product(*candidatas):
        if len(set(escolha)) == len(escolha) and Counter(tuple(l[k] for k in escolha) for l in lm) == alvo:
            return True
    return False


def comparar(sql_modelo: str, sql_ref: str, banco: Path = config.CAMINHO_BANCO,
             usuario: Usuario = USUARIO_PADRAO) -> tuple[bool, bool]:
    """(acerto estrito, acerto relaxado) do SQL do modelo contra o de referência."""
    escopo = resolver(usuario, banco)
    ref = _rodar(sql_ref, banco, escopo)
    try:
        mod = _rodar(sql_modelo, banco, escopo)
    except (ErroValidacao, ErroExecucao):
        return False, False
    estrito = len(mod.colunas) == len(ref.colunas) and _normalizar_linhas(mod.linhas) == _normalizar_linhas(ref.linhas)
    return estrito, estrito or _relaxado(mod, ref, _mapa_entidades(str(banco)))


def mesmo_resultado(sql_modelo: str, sql_ref: str, banco: Path = config.CAMINHO_BANCO,
                    usuario: Usuario = USUARIO_PADRAO) -> bool:
    """Acerto estrito (mantido para compatibilidade)."""
    return comparar(sql_modelo, sql_ref, banco, usuario)[0]


def acertos(ref: dict, modelo: dict | None, banco: Path = config.CAMINHO_BANCO) -> tuple[bool, bool]:
    """(estrito, relaxado). `modelo` None = saída que não virou JSON válido."""
    if modelo is None or modelo.get("tipo") != ref["tipo"]:
        return False, False
    if ref["tipo"] == "sql":
        return comparar(modelo["sql"], ref["sql"], banco) if modelo.get("sql") else (False, False)
    return True, True


def acertou(ref: dict, modelo: dict | None, banco: Path = config.CAMINHO_BANCO) -> bool:
    """Acerto estrito (mantido para compatibilidade)."""
    return acertos(ref, modelo, banco)[0]


def resumir(itens: list[tuple[str, dict, dict | None]], banco: Path = config.CAMINHO_BANCO) -> dict:
    """`itens` = [(família, decisão de referência, decisão do modelo ou None)].

    `acuracia` é a relaxada; `acuracia_estrita` vem junto. Os recortes por tipo e por família usam a relaxada.
    """
    por_tipo, por_familia = defaultdict(lambda: [0, 0]), defaultdict(lambda: [0, 0])
    invalidos = estritos = relaxados = 0
    for familia, ref, mod in itens:
        est, rel = acertos(ref, mod, banco)
        estritos += est
        relaxados += rel
        invalidos += mod is None
        for d, chave in ((por_tipo, ref["tipo"]), (por_familia, familia)):
            d[chave][0] += rel
            d[chave][1] += 1
    pct = lambda a, n: round(100 * a / n, 1) if n else None  # noqa: E731
    n = len(itens)
    return {"n": n, "acuracia": pct(relaxados, n), "acuracia_estrita": pct(estritos, n), "json_invalido": pct(invalidos, n),
            "por_tipo": {k: pct(*v) for k, v in sorted(por_tipo.items())},
            "por_familia": {k: pct(*v) for k, v in sorted(por_familia.items())}}
