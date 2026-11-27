# Tarefas: 001-copiloto-sql

| # | Tarefa | Fase | Estado |
|---|---|---|---|
| T01 | Estrutura do repositório, `uv venv`, `requirements.txt`, `.gitignore`, `CLAUDE.md`, README inicial | 1 | ✅ 27/11 |
| T02 | Esquema SQLite (tabelas e as três views da lista branca) e gerador de dados sintéticos com padrões plantados; testes | 1 | ✅ 27/11 |
| T03 | Conjunto de avaliação: ~40 perguntas do Fernando, com SQL de referência escrito por mim e conferido por ele | 1 | ⏳ |
| T04 | Validador de SQL (P3) e executor somente leitura, com testes de injeção | 1 | ✅ 27/11 |
| T05 | Prompt (esquema, glossário, exemplos), saída JSON e interface `Provedor`; provedor de API (Claude Haiku 5.5) | 1 | ✅ 27/11 |
| T06 | Resposta por template, registro JSONL (P5), CLI | 1 | ✅ 27/11 |
| T07 | Avaliação: acurácia de execução, recusas, latência e tokens; relatório; gate no pytest | 1 | ⏳ |
| T08 | Página simples de demonstração (`python -m copiloto.web`; o painel dos dados, `copiloto.dados.painel`, saiu antes para apoiar o T03) | 1 | ✅ 27/11 |
| T09 | Pares de treino (templates e paráfrases, só pares que executam) e conjunto de validação separado. 1.707 pares (1.570 treino, 137 validação por família); a trava de vazamento roda quando o T03 existir (`--avaliacao`) | 2 | ✅ 27/11 |
| T10 | QLoRA no Colab e escolha do checkpoint por acurácia de execução. Rodada 2 (27/11): sem ajuste 26,3% relaxada, checkpoint 50 com 61,3% relaxada e 59,1% estrita nas famílias fora do treino; modelo final pré-registrado (55 passos, todas as famílias) em `adaptador/final/` | 2 | ✅ 27/11 |
| T11 | Provedor local (4 bits, GTX 1650) e comparação dos três modelos. Provedor ligado à CLI e à página (`--provedor local`); a comparação espera o T03 e roda no Colab | 2 | 🟡 |
| T12 | README com os números do relatório | 2 | ⏳ |
| T13 | Contexto do negócio: `contexto/resumo.md` (escrito pelo Fernando), carregado no prompt, coberto pelo teste do P2 | 1 | ⏳ antes do T07 |
| T14 | Usuário: tabela `usuario` sintética, funções `escopo_unidades()` e `escopo_regionais()` por conexão, regra do possessivo no prompt, testes | 1 | ✅ 27/11 |
| T15 | Conversa: histórico de perguntas, desfechos e SQLs (sem linhas), pergunta de seguimento e resposta a esclarecimento | 1 | ✅ 27/11 |
| T16 | Teste de carga: 40 sessões simultâneas com provedor falso e rajada real de 10 perguntas (seção 6.4) | 1 | ✅ 27/11 |

T13 e T14 mudam o prompt, então entram antes da primeira medição (T07). O T03 pode incluir perguntas com possessivo
("meus técnicos") e de seguimento.
