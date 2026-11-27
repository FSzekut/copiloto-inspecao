"""Orquestra pergunta → modelo → validador → executor, com no máximo uma nova tentativa (spec, seção 6).

SQL reprovado na validação ou que falha no banco volta ao modelo com o erro, **uma vez**. Falhou de novo: recusa
explícita. Nenhum SQL que não passou pela validação é executado.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from copiloto import config
from copiloto.escopo import Escopo, Usuario, resolver
from copiloto.provedores.base import Provedor, Saida
from copiloto.sql.executor import ErroExecucao, Resultado, executar
from copiloto.sql.validador import ErroValidacao

Desfecho = Literal["respondida", "esclarecer", "recusada", "falhou"]


@dataclass
class Tentativa:
    saida: Saida
    erro: str | None = None          # motivo:mensagem do validador ou do executor


@dataclass
class Resposta:
    pergunta: str
    desfecho: Desfecho
    resultado: Resultado | None = None
    tentativas: list[Tentativa] = field(default_factory=list)
    usuario: Usuario | None = None
    escopo: Escopo | None = None

    @property
    def decisao(self):
        return self.tentativas[-1].saida.decisao

    @property
    def sql(self) -> str | None:
        return self.resultado.sql if self.resultado else None


def responder(pergunta: str, provedor: Provedor, banco: Path = config.CAMINHO_BANCO,
              max_tentativas: int = 2, usuario: Usuario | None = None, historico: list | None = None) -> Resposta:
    escopo = resolver(usuario, banco)
    resposta = Resposta(pergunta=pergunta, desfecho="falhou", usuario=usuario, escopo=escopo)
    anterior = None
    for _ in range(max_tentativas):
        saida = provedor.gerar(pergunta, anterior, historico=historico)
        tentativa = Tentativa(saida)
        resposta.tentativas.append(tentativa)
        d = saida.decisao
        if d.tipo == "esclarecer":
            resposta.desfecho = "esclarecer"
            return resposta
        if d.tipo == "recusar":
            resposta.desfecho = "recusada"
            return resposta
        try:
            resposta.resultado = executar(d.sql, banco, escopo=escopo)
            resposta.desfecho = "respondida"
            return resposta
        except (ErroValidacao, ErroExecucao) as e:
            tentativa.erro = f"{e.motivo}: {e.mensagem}"
            anterior = (saida, tentativa.erro)
    return resposta
