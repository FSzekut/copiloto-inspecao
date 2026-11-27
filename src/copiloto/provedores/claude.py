"""Provedor da fase 1: Claude Haiku pela API da Anthropic, com saída estruturada e cache do prompt de sistema."""
from __future__ import annotations

import json
import time

import anthropic

from copiloto import config
from copiloto.provedores.base import Decisao, Saida
from copiloto.sql import prompt


class ProvedorClaude:
    def __init__(self, modelo: str = config.MODELO_API, effort: str = config.EFFORT_API,
                 client: anthropic.Anthropic | None = None, max_tokens: int = 8000):
        if client is None:
            config.carregar_env()
            client = anthropic.Anthropic()
        self.client = client
        self.modelo = modelo
        self.effort = effort
        self.max_tokens = max_tokens
        self.nome = f"{modelo} (effort {effort})"
        # Bloco de sistema fixo com marca de cache: é o mesmo em todas as chamadas
        self._sistema = [{"type": "text", "text": prompt.sistema(), "cache_control": {"type": "ephemeral"}}]

    @staticmethod
    def mensagens_do_historico(historico) -> list[dict]:
        """Cada turno vira a pergunta do gestor e a decisão que o modelo tomou (o SQL executado). Nunca linhas (P2)."""
        msgs = []
        for t in historico or []:
            if t.desfecho == "respondida":
                decisao = {"tipo": "sql", "sql": t.sql}
            elif t.desfecho == "esclarecer":
                decisao = {"tipo": "esclarecer", "mensagem": t.esclarecimento}
            else:
                decisao = {"tipo": "recusar" if t.desfecho == "recusada" else "falhou"}
            msgs += [{"role": "user", "content": t.pergunta},
                     {"role": "assistant", "content": json.dumps(decisao, ensure_ascii=False)}]
        return msgs

    def gerar(self, pergunta: str, anterior: tuple[Saida, str] | None = None, historico: list | None = None) -> Saida:
        mensagens = self.mensagens_do_historico(historico) + [{"role": "user", "content": pergunta}]
        if anterior is not None:
            saida_anterior, erro = anterior
            # Devolve o conteúdo completo da resposta anterior (inclusive os blocos de thinking), sem editar
            mensagens += [{"role": "assistant", "content": saida_anterior.bruto},
                          {"role": "user", "content": prompt.mensagem_de_correcao(erro)}]

        inicio = time.perf_counter()
        resp = self.client.messages.parse(
            model=self.modelo,
            max_tokens=self.max_tokens,
            system=self._sistema,
            messages=mensagens,
            output_config={"effort": self.effort},
            output_format=Decisao,
        )
        ms = round((time.perf_counter() - inicio) * 1000, 1)

        u = resp.usage
        uso = {"input": u.input_tokens, "output": u.output_tokens,
               "cache_read": u.cache_read_input_tokens or 0, "cache_write": u.cache_creation_input_tokens or 0}

        if resp.stop_reason == "refusal" or resp.parsed_output is None:
            # Recusa de segurança (o Haiku não tem fallback no servidor) ou saída que não validou
            decisao = Decisao(tipo="recusar", sql="", motivo="outro",
                              mensagem="O modelo não produziu uma consulta para esta pergunta.")
        else:
            decisao = resp.parsed_output
        return Saida(decisao=decisao, modelo=self.modelo, ms=ms, uso=uso, stop_reason=resp.stop_reason,
                     request_id=getattr(resp, "_request_id", None), bruto=resp.content)
