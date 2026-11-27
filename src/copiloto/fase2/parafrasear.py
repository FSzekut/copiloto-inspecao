"""Gera reformulações das perguntas de treino com o Claude Haiku (T09) e grava em fase2/parafrases.json.

Uso:
    .venv/bin/python -m copiloto.fase2.parafrasear [--por-pergunta 3] [--lote 15]

As perguntas são sintéticas e não contêm dado (P2). O arquivo gerado vai para o repositório: o treino no Colab usa
as mesmas paráfrases sem chamar a API. Cada reformulação ainda passa por `parafrase_valida` na hora de virar par.
"""
from __future__ import annotations

import argparse
import json

import anthropic
from pydantic import BaseModel

from copiloto import config
from copiloto.fase2.pares import ARQUIVO_PARAFRASES, gerar_pares, parafrase_valida

INSTRUCAO = """Você reescreve perguntas de gestores sobre checklists semanais de inspeção de campo, em português do Brasil.
Para cada pergunta, escreva {n} reformulações naturais, do jeito que gestores diferentes perguntariam (formal, direto,
coloquial, com outra ordem das palavras). Regras obrigatórias:
- Mantenha exatamente o mesmo significado e o mesmo pedido
- Mantenha exatamente as siglas de unidade (ex.: LES2), os nomes de regional e todos os números
- Se a pergunta tem possessivo (meu, minha, meus, minhas), mantenha um possessivo; se não tem, não acrescente
- Não acrescente filtros, períodos nem critérios que a pergunta não tem
Devolva uma lista com uma entrada por pergunta, na mesma ordem."""


class Reformulacoes(BaseModel):
    original: str
    reformulacoes: list[str]


class Lote(BaseModel):
    itens: list[Reformulacoes]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--por-pergunta", type=int, default=3)
    ap.add_argument("--lote", type=int, default=15)
    args = ap.parse_args()
    config.carregar_env()
    cliente = anthropic.Anthropic()
    feitas = json.loads(ARQUIVO_PARAFRASES.read_text(encoding="utf-8")) if ARQUIVO_PARAFRASES.exists() else {}
    perguntas = [p.pergunta for p in gerar_pares() if p.pergunta not in feitas]
    sistema = INSTRUCAO.format(n=args.por_pergunta)
    tokens = {"input": 0, "output": 0}
    for i in range(0, len(perguntas), args.lote):
        lote = perguntas[i:i + args.lote]
        resp = cliente.messages.parse(
            model=config.MODELO_API, max_tokens=8000, system=sistema, output_config={"effort": "low"},
            messages=[{"role": "user", "content": "\n".join(f"{k + 1}. {q}" for k, q in enumerate(lote))}],
            output_format=Lote)
        tokens["input"] += resp.usage.input_tokens
        tokens["output"] += resp.usage.output_tokens
        if resp.parsed_output is None:
            continue
        for q, item in zip(lote, resp.parsed_output.itens):
            feitas[q] = item.reformulacoes[: args.por_pergunta]
        ARQUIVO_PARAFRASES.write_text(json.dumps(feitas, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{min(i + args.lote, len(perguntas))}/{len(perguntas)}", flush=True)
    validas = sum(parafrase_valida(q, a) for q, alts in feitas.items() for a in alts)
    total = sum(len(a) for a in feitas.values())
    print(f"reformulações: {total}, válidas: {validas} · tokens {tokens}")


if __name__ == "__main__":
    main()
