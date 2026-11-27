# Tarefas: 001-copiloto-sql

| # | Tarefa | Fase | Estado |
|---|---|---|---|
| T01 | Estrutura do repositório, `uv venv`, `requirements.txt`, `.gitignore`, `CLAUDE.md`, README inicial | 1 | ✅ 27/11 |
| T02 | Esquema SQLite (tabelas e as três views da lista branca) e gerador de dados sintéticos com padrões plantados; testes | 1 | ✅ 27/11 |
| T03 | Conjunto de avaliação: ~40 perguntas do Fernando, com SQL de referência escrito por mim e conferido por ele | 1 | ⏳ |
| T04 | Validador de SQL (P3) e executor somente leitura, com testes de injeção | 1 | ✅ 27/11 |
| T05 | Prompt (esquema, glossário, exemplos), saída JSON e interface `Provedor`; provedor de API (Claude Haiku 5.5) | 1 | ✅ 27/11 |
| T06 | Resposta por template, registro JSONL (P5), CLI | 1 | ⏳ |
| T07 | Avaliação: acurácia de execução, recusas, latência e tokens; relatório; gate no pytest | 1 | ⏳ |
| T08 | Página simples de demonstração (o painel dos dados, `copiloto.dados.painel`, saiu antes, em 27/11, para apoiar o T03) | 1 | ⏳ |
| T09 | Pares de treino (templates e paráfrases, só pares que executam) e conjunto de validação separado | 2 | ⏳ |
| T10 | QLoRA no Colab e escolha do checkpoint por acurácia de execução | 2 | ⏳ |
| T11 | Provedor local (4 bits, GTX 1650) e comparação dos três modelos | 2 | ⏳ |
| T12 | README com os números do relatório | 2 | ⏳ |
