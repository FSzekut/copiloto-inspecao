"""Teste de carga (T16, spec 6.4): muitas sessões simultâneas, cada uma com um gestor diferente.

Uso:
    .venv/bin/python -m copiloto.carga                          # 40 sessões × 5 turnos, provedor falso (2,5 s)
    .venv/bin/python -m copiloto.carga --sessoes 10 --turnos 1 --real   # rajada real no Claude (custa centavos)

Confere três coisas, além de medir o tempo:
1. Isolamento: o histórico de cada sessão só tem as perguntas dela
2. Escopo sob concorrência: "meus técnicos" devolve a contagem da unidade de cada gestor, nunca a de outro
3. Registro íntegro: uma linha JSON válida por pergunta, sem linhas misturadas
"""
from __future__ import annotations

import argparse
import json
import random
import sqlite3
import statistics
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from copiloto import config
from copiloto.conversa import Sessoes
from copiloto.escopo import carregar_usuario
from copiloto.provedores.base import Decisao, Saida
from copiloto.registro import registrar
from copiloto.sql.gerador import responder

PERGUNTA = "[{sessao}#{turno}] Quantos são os meus técnicos?"
SQL_MEUS = ("SELECT COUNT(*) AS n FROM v_tecnico "
            "WHERE unidade_sigla IN (SELECT value FROM json_each(escopo_unidades()))")


class ProvedorLento:
    """Provedor falso que responde sempre a mesma consulta com possessivo, depois de uma latência simulada."""
    nome = "falso com latência"

    def __init__(self, latencia_s: float, variacao: float = 0.4):
        self.latencia_s, self.variacao = latencia_s, variacao
        self._rng = random.Random(7)
        self._trava = threading.Lock()

    def gerar(self, pergunta, anterior=None, historico=None):
        with self._trava:
            espera = self.latencia_s * self._rng.uniform(1 - self.variacao, 1 + self.variacao)
        time.sleep(espera)
        return Saida(decisao=Decisao(tipo="sql", sql=SQL_MEUS, motivo="nenhum", mensagem=""), modelo="falso",
                     ms=round(espera * 1000, 1), uso={})


@dataclass
class Medida:
    sessao: str
    login: str
    total_ms: float
    modelo_ms: float
    desfecho: str
    valor: int | None
    historico_ok: bool
    erro: str | None = None


@dataclass
class Relatorio:
    medidas: list[Medida] = field(default_factory=list)
    parede_s: float = 0.0
    linhas_log: int = 0
    log_ok: bool = True

    def resumo(self, esperado: dict[str, int]) -> dict:
        ok = [m for m in self.medidas if m.erro is None]
        tot = sorted(m.total_ms for m in ok)
        pipe = sorted(m.total_ms - m.modelo_ms for m in ok)
        pct = lambda v, p: v[min(len(v) - 1, int(p * len(v)))] if v else None  # noqa: E731
        return {
            "perguntas": len(self.medidas), "erros": len(self.medidas) - len(ok),
            "tipos_de_erro": sorted({m.erro.split(":")[0] for m in self.medidas if m.erro}),
            "tempo_parede_s": round(self.parede_s, 2),
            "latencia_ms": {"p50": pct(tot, .5), "p95": pct(tot, .95), "max": tot[-1] if tot else None},
            "pipeline_sem_modelo_ms": {"p50": round(pct(pipe, .5), 1) if pipe else None,
                                       "p95": round(pct(pipe, .95), 1) if pipe else None},
            "isolamento_historico": all(m.historico_ok for m in ok),
            "escopo_correto": all(m.valor == esperado[m.login] for m in ok if m.desfecho == "respondida"),
            "respondidas": sum(m.desfecho == "respondida" for m in ok),
            "linhas_no_registro": self.linhas_log, "registro_integro": self.log_ok,
        }


def contagens_esperadas(banco: Path) -> dict[str, int]:
    con = sqlite3.connect(banco)
    try:
        por_unidade = dict(con.execute("SELECT unidade_sigla, COUNT(*) FROM tecnico GROUP BY unidade_sigla"))
        return {login: por_unidade.get(uni, 0)
                for login, uni in con.execute("SELECT login, unidade_sigla FROM usuario WHERE unidade_sigla IS NOT NULL")}
    finally:
        con.close()


def rodar(provedor, n_sessoes: int = 40, turnos: int = 5, banco: Path = config.CAMINHO_BANCO,
          arquivo_log: Path | None = None, pergunta: str = PERGUNTA) -> tuple[Relatorio, dict[str, int]]:
    esperado = contagens_esperadas(banco)
    logins = sorted(esperado)                       # os gestores de unidade
    sessoes = Sessoes()
    log = arquivo_log or Path(tempfile.mkdtemp()) / "carga.jsonl"
    rel = Relatorio()
    trava = threading.Lock()

    def uma_sessao(i: int) -> None:
        login = logins[i % len(logins)]
        usuario = carregar_usuario(login, banco)
        sid = f"s{i:02d}"
        sessao = sessoes.obter(sid, usuario)
        for t in range(turnos):
            q = pergunta.format(sessao=sid, turno=t)
            inicio = time.perf_counter()
            try:
                hist = sessao.historico()
                ok_hist = all(h.pergunta.startswith(f"[{sid}#") for h in hist) if "{sessao}" in pergunta else True
                r = responder(q, provedor, banco, usuario=usuario, historico=hist)
                sessao.registrar(r)
                registrar(r, log, sessao=sid)
                total = (time.perf_counter() - inicio) * 1000
                valor = r.resultado.linhas[0][0] if r.resultado and r.resultado.linhas else None
                m = Medida(sid, login, round(total, 1), sum(x.saida.ms for x in r.tentativas), r.desfecho, valor, ok_hist)
            except Exception as e:      # noqa: BLE001 - a carga registra qualquer falha
                m = Medida(sid, login, round((time.perf_counter() - inicio) * 1000, 1), 0, "erro", None, True,
                           f"{type(e).__name__}: {e}")
            with trava:
                rel.medidas.append(m)

    inicio = time.perf_counter()
    with ThreadPoolExecutor(max_workers=n_sessoes) as ex:
        list(ex.map(uma_sessao, range(n_sessoes)))
    rel.parede_s = time.perf_counter() - inicio

    linhas = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    rel.linhas_log = len(linhas)
    try:
        rel.log_ok = all(json.loads(linha)["pergunta"] for linha in linhas)
    except (json.JSONDecodeError, KeyError):
        rel.log_ok = False
    return rel, esperado


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sessoes", type=int, default=40)
    ap.add_argument("--turnos", type=int, default=5)
    ap.add_argument("--latencia", type=float, default=2.5, help="latência simulada do modelo (s), sem --real")
    ap.add_argument("--real", action="store_true", help="usa o Claude de verdade (custa centavos)")
    args = ap.parse_args()
    if args.real:
        from copiloto.provedores.claude import ProvedorClaude
        provedor, pergunta = ProvedorClaude(), "Quantos são os meus técnicos?"
    else:
        provedor, pergunta = ProvedorLento(args.latencia), PERGUNTA
    rel, esperado = rodar(provedor, args.sessoes, args.turnos, pergunta=pergunta)
    resumo = rel.resumo(esperado)
    resumo["provedor"] = provedor.nome
    print(json.dumps(resumo, ensure_ascii=False, indent=2))
    config.DIR_OUTPUTS.mkdir(parents=True, exist_ok=True)
    destino = config.DIR_OUTPUTS / f"carga_{'real' if args.real else 'falso'}_{args.sessoes}x{args.turnos}.json"
    destino.write_text(json.dumps(resumo, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"relatório: {destino}")


if __name__ == "__main__":
    main()
