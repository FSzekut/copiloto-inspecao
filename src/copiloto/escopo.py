"""Quem é o usuário e o que "meu/minha" significa para ele (spec, seção 6.2).

É interpretação, não restrição: sem possessivo, todo usuário vê todas as unidades. "Meus" só restringe para GESTOR:
- GESTOR de unidade: a unidade dele; GESTOR de regional: as unidades da regional; GESTOR sem base: todas
- ADMIN, SESMT e CONSULTA: todas

Quem é o usuário vem do login (a aplicação passa o login). O modelo nunca recebe essa informação: ele só escreve
`escopo_unidades()` / `escopo_regionais()` no SQL, e o executor registra essas funções com os valores do usuário.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

from copiloto import config


@dataclass(frozen=True)
class Usuario:
    login: str
    nome: str
    perfil: str
    unidade: str | None = None
    regional: str | None = None


@dataclass(frozen=True)
class Escopo:
    unidades: tuple[str, ...]
    regionais: tuple[str, ...]
    frase: str | None = None            # para escopo_unidades(): "na sua unidade (LES2)"; None quando "meus" = tudo
    frase_regional: str | None = None   # para escopo_regionais(): "na sua regional (Leste)"


def carregar_usuario(login: str, banco: Path = config.CAMINHO_BANCO) -> Usuario:
    con = sqlite3.connect(f"file:{banco}?mode=ro", uri=True)
    try:
        r = con.execute("SELECT login, nome, perfil, unidade_sigla, regional FROM usuario WHERE login = ?",
                        (login,)).fetchone()
    finally:
        con.close()
    if r is None:
        raise LookupError(f"usuário não encontrado: {login}")
    return Usuario(*r)


def resolver(usuario: Usuario | None, banco: Path = config.CAMINHO_BANCO) -> Escopo:
    con = sqlite3.connect(f"file:{banco}?mode=ro", uri=True)
    try:
        todas = con.execute("SELECT sigla, regional FROM unidade ORDER BY sigla").fetchall()
    finally:
        con.close()
    tudo = Escopo(tuple(s for s, _ in todas), tuple(sorted({r for _, r in todas})))
    if usuario is None or usuario.perfil != "GESTOR":
        return tudo
    if usuario.unidade:
        reg = next(r for s, r in todas if s == usuario.unidade)
        return Escopo((usuario.unidade,), (reg,), f"na sua unidade ({usuario.unidade})", f"na sua regional ({reg})")
    if usuario.regional:
        unis = tuple(s for s, r in todas if r == usuario.regional)
        frase = f"na sua regional ({usuario.regional})"
        return Escopo(unis, (usuario.regional,), frase, frase)
    return tudo
