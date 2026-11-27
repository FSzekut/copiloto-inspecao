"""Acurácia de execução (spec, seção 7): o SQL gerado devolve as mesmas linhas que o SQL de referência?

Usada na escolha do checkpoint (fase 2, conjunto de validação) e na avaliação final (T07, perguntas do Fernando).

Regras de comparação:
- `sql`: os dois SQLs passam pelo validador e executam com o MESMO escopo (um gestor fixo, para o possessivo valer
  igual nos dois); as linhas são comparadas sem ordem, com números arredondados a 1 casa e sem olhar nome de coluna.
  SQL do modelo que não passa no validador ou falha conta como erro
- `recusar` e `esclarecer`: acerta quando o tipo bate
"""
from __future__ import annotations

from collections import Counter, defaultdict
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


def mesmo_resultado(sql_modelo: str, sql_ref: str, banco: Path = config.CAMINHO_BANCO,
                    usuario: Usuario = USUARIO_PADRAO) -> bool:
    escopo = resolver(usuario, banco)
    ref = _rodar(sql_ref, banco, escopo)
    try:
        mod = _rodar(sql_modelo, banco, escopo)
    except (ErroValidacao, ErroExecucao):
        return False
    if len(mod.colunas) != len(ref.colunas):
        return False
    return _normalizar_linhas(mod.linhas) == _normalizar_linhas(ref.linhas)


def acertou(ref: dict, modelo: dict | None, banco: Path = config.CAMINHO_BANCO) -> bool:
    """`ref` e `modelo` no formato da Decisao (dict). `modelo` None = saída que não virou JSON válido."""
    if modelo is None or modelo.get("tipo") != ref["tipo"]:
        return False
    if ref["tipo"] == "sql":
        return bool(modelo.get("sql")) and mesmo_resultado(modelo["sql"], ref["sql"], banco)
    return True


def resumir(itens: list[tuple[str, dict, dict | None]], banco: Path = config.CAMINHO_BANCO) -> dict:
    """`itens` = [(família, decisão de referência, decisão do modelo ou None)]. Devolve acurácia geral e por grupo."""
    por_tipo, por_familia = defaultdict(lambda: [0, 0]), defaultdict(lambda: [0, 0])
    invalidos = acertos = 0
    for familia, ref, mod in itens:
        ok = acertou(ref, mod, banco)
        acertos += ok
        invalidos += mod is None
        for d, chave in ((por_tipo, ref["tipo"]), (por_familia, familia)):
            d[chave][0] += ok
            d[chave][1] += 1
    pct = lambda a, n: round(100 * a / n, 1) if n else None  # noqa: E731
    n = len(itens)
    return {"n": n, "acuracia": pct(acertos, n), "json_invalido": pct(invalidos, n),
            "por_tipo": {k: pct(*v) for k, v in sorted(por_tipo.items())},
            "por_familia": {k: pct(*v) for k, v in sorted(por_familia.items())}}
