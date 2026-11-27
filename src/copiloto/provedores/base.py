"""Interface comum aos provedores de modelo (API na fase 1, modelo local na fase 2)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field

MOTIVOS = Literal["nenhum", "fora_do_escopo", "pedido_de_escrita", "dado_nao_disponivel", "outro"]


class Decisao(BaseModel):
    """O que o modelo devolve. Todos os campos são obrigatórios; os que não se aplicam vão vazios ou "nenhum"."""

    tipo: Literal["sql", "esclarecer", "recusar"] = Field(description="sql, esclarecer ou recusar")
    sql: str = Field(description="A consulta SQLite quando tipo = sql; vazio nos outros casos")
    motivo: MOTIVOS = Field(description="Categoria da recusa; 'nenhum' quando tipo não é recusar")
    mensagem: str = Field(description="Pergunta de esclarecimento ou explicação da recusa; vazio quando tipo = sql")


@dataclass
class Saida:
    decisao: Decisao
    modelo: str
    ms: float
    uso: dict[str, int] = field(default_factory=dict)   # input, output, cache_read, cache_write
    stop_reason: str | None = None
    request_id: str | None = None
    bruto: Any = None                                    # conteúdo devolvido, para a nova tentativa


class Provedor(Protocol):
    nome: str

    def gerar(self, pergunta: str, anterior: tuple[Saida, str] | None = None, historico: list | None = None) -> Saida:
        """Gera a decisão para a pergunta. `anterior` = (saída da tentativa anterior, erro que ela causou).
        `historico` = turnos anteriores da conversa (pergunta, desfecho, SQL ou esclarecimento; nunca linhas)."""
        ...
