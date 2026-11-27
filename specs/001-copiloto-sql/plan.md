# Plano técnico: 001-copiloto-sql

> Deriva de [spec.md](spec.md) v0.1, aprovada em 27/11/2026.

## Stack

- **Python 3.12**, ambiente com `uv`. Biblioteca padrão onde der (`sqlite3`, `random`, `json`, `argparse`)
- **SQLite** como banco, aberto **somente leitura** (`file:...?mode=ro`) pelo executor
- **pytest** para testes e para o gate da avaliação
- Fase 1, modelo de API: ⟪Claude Haiku ou Gemini Flash⟫, atrás de uma interface `Provedor`
- Fase 2, treino: Colab com `transformers`, `peft`, `trl` e `bitsandbytes` (requisitos à parte, `requirements-treino.txt`)

## Estrutura

```
copiloto-inspecao/
├── CLAUDE.md                  # regras para agentes: princípios P1–P7 e onde está cada coisa
├── README.md
├── requirements.txt
├── specs/001-copiloto-sql/    # spec, plan, tasks
├── src/copiloto/
│   ├── config.py              # caminhos, semente, data de referência
│   ├── dados/
│   │   ├── esquema.sql        # tabelas e as três views da lista branca
│   │   └── gerar.py           # gerador de dados sintéticos (determinístico pela semente)
│   ├── sql/                   # fase 1: prompt, validador, executor
│   ├── provedores/            # fase 1 e 2: API e modelo local
│   └── avaliacao/             # fase 1: conjunto, métricas, relatório
├── tests/
├── data/                      # banco gerado (fora do git; recria com um comando)
├── outputs/                   # relatórios (fora do git)
└── logs/                      # JSONL por pergunta (fora do git)
```

## Decisões

1. **Nomes das colunas espelham um checklist real de inspeção** (seis itens de segurança, notas técnicas e comportamentais, parecer,
   ciclo e semana), com vocabulário de manutenção de campo. Na migração, as views do sistema de origem expõem os mesmos nomes, e o
   modelo ajustado não precisa ser treinado de novo
2. **O banco não vai para o git.** É recriado de forma idêntica pela semente (`python -m copiloto.dados.gerar`), e um
   teste confere que duas gerações dão o mesmo conteúdo
3. **Regras sintéticas documentadas** no gerador (índice de segurança, índice global, parecer), para a avaliação poder
   conferir qualquer número
4. **Padrões plantados de propósito**, listados em `gerar.py`, para as perguntas da avaliação terem o que achar
5. **Data de referência fixa** em `config.py`: "últimas N semanas" dá sempre o mesmo resultado
