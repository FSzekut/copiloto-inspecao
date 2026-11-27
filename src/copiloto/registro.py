"""Registro por pergunta (P5): uma linha JSONL em logs/, para auditoria e avaliação.

Guarda a pergunta, cada tentativa (decisão, SQL, erro, tokens, latência, modelo) e o tamanho do resultado.
**Nunca guarda as linhas do resultado**: o registro não pode virar uma cópia dos dados.
"""
from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path

from copiloto import config
from copiloto.sql.gerador import Resposta

ARQUIVO = config.DIR_LOGS / "perguntas.jsonl"
_TRAVA = threading.Lock()     # várias sessões gravando ao mesmo tempo: uma linha inteira por vez


def montar(resposta: Resposta, usuario: str | None = None, sessao: str | None = None) -> dict:
    r = resposta.resultado
    u = resposta.usuario
    return {
        "quando": datetime.now().isoformat(timespec="seconds"),
        "usuario": usuario or (u.login if u else None),
        "perfil": u.perfil if u else None,
        "sessao": sessao,
        "pergunta": resposta.pergunta,
        "desfecho": resposta.desfecho,
        "tentativas": [{
            "tipo": t.saida.decisao.tipo,
            "sql": t.saida.decisao.sql or None,
            "motivo": t.saida.decisao.motivo,
            "mensagem_modelo": t.saida.decisao.mensagem or None,
            "erro": t.erro,
            "ms_modelo": t.saida.ms,
            "uso": t.saida.uso,
            "modelo": t.saida.modelo,
            "stop_reason": t.saida.stop_reason,
            "request_id": t.saida.request_id,
        } for t in resposta.tentativas],
        "resultado": None if r is None else {
            "colunas": r.colunas, "n_linhas": len(r.linhas), "truncado": r.truncado, "ms_banco": r.ms,
        },
    }


def registrar(resposta: Resposta, arquivo: Path = ARQUIVO, **kw) -> dict:
    linha = montar(resposta, **kw)
    Path(arquivo).parent.mkdir(parents=True, exist_ok=True)
    texto = json.dumps(linha, ensure_ascii=False) + "\n"
    with _TRAVA, open(arquivo, "a", encoding="utf-8") as f:
        f.write(texto)
    return linha
