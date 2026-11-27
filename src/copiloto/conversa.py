"""Conversa por sessão (spec, seções 6.3 e 6.4).

Cada sessão guarda até 5 turnos: a pergunta, o desfecho e o SQL executado (ou a pergunta de esclarecimento).
**Nunca as linhas do resultado** (P2). As sessões ficam em memória, isoladas por id (no sistema de origem, o token
da sessão de login), e expiram depois de 30 minutos sem uso. O gerenciador é seguro para várias threads.
"""
from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass, field

from copiloto.escopo import Usuario
from copiloto.sql.gerador import Resposta

MAX_TURNOS = 5
EXPIRA_S = 30 * 60


@dataclass(frozen=True)
class Turno:
    pergunta: str
    desfecho: str
    sql: str | None = None                 # o SQL executado, quando respondida
    esclarecimento: str | None = None      # a pergunta do modelo, quando esclarecer

    @classmethod
    def de(cls, resposta: Resposta) -> "Turno":
        d = resposta.decisao
        return cls(pergunta=resposta.pergunta, desfecho=resposta.desfecho, sql=resposta.sql,
                   esclarecimento=d.mensagem if resposta.desfecho == "esclarecer" else None)


@dataclass
class Sessao:
    id: str
    usuario: Usuario | None = None
    turnos: deque = field(default_factory=lambda: deque(maxlen=MAX_TURNOS))
    ultimo_uso: float = field(default_factory=time.monotonic)

    def historico(self) -> list[Turno]:
        return list(self.turnos)

    def registrar(self, resposta: Resposta) -> None:
        self.turnos.append(Turno.de(resposta))
        self.ultimo_uso = time.monotonic()

    def zerar(self) -> None:
        self.turnos.clear()


class Sessoes:
    """Sessões em memória. Uma sessão por id; um usuário não enxerga a sessão de outro."""

    def __init__(self, expira_s: float = EXPIRA_S, relogio=time.monotonic):
        self._sessoes: dict[str, Sessao] = {}
        self._trava = threading.Lock()
        self.expira_s = expira_s
        self._relogio = relogio

    def obter(self, id_sessao: str, usuario: Usuario | None = None) -> Sessao:
        agora = self._relogio()
        with self._trava:
            self._limpar(agora)
            s = self._sessoes.get(id_sessao)
            if s is None or (usuario and s.usuario and s.usuario.login != usuario.login):
                # Sessão nova, ou a mesma chave usada por outro login: nunca herda o histórico de outra pessoa
                s = Sessao(id=id_sessao, usuario=usuario, ultimo_uso=agora)
                self._sessoes[id_sessao] = s
            s.ultimo_uso = agora
            return s

    def encerrar(self, id_sessao: str) -> None:
        with self._trava:
            self._sessoes.pop(id_sessao, None)

    def __len__(self) -> int:
        with self._trava:
            return len(self._sessoes)

    def _limpar(self, agora: float) -> None:
        vencidas = [k for k, s in self._sessoes.items() if agora - s.ultimo_uso > self.expira_s]
        for k in vencidas:
            del self._sessoes[k]
