# Copiloto de inspeção: regras para agentes

Leia `specs/001-copiloto-sql/spec.md` antes de mudar qualquer coisa. Princípios que **não** se negociam:

1. **P1** O modelo não responde fato: só escreve SQL. A resposta é o resultado executado, com frase por template
2. **P2** O modelo nunca vê linhas de dados: só esquema das views, glossário, exemplos e a pergunta
3. **P3** O validador decide: um único `SELECT`, só views da lista branca (`v_checklist`, `v_tecnico`, `v_unidade`),
   sem `PRAGMA`/`ATTACH`/escrita, `LIMIT` forçado, conexão `mode=ro`, tempo máximo
4. **P4** Sem base, sem invenção: vazio vira "não encontrei"; fora do escopo, recusa; ambígua, pedido de esclarecimento
5. **P5** Tudo registrado em `logs/` (JSONL por pergunta)
6. **P6** Só dados sintéticos. Nada de dado real neste repositório
7. **P7** Número no README só do relatório em `outputs/`

Ambiente: `uv venv` + `uv pip install -r requirements.txt`; rodar com `.venv/bin/python` e `.venv/bin/pytest`
(não usar `uv run`). O banco não vai para o git: `.venv/bin/python -m copiloto.dados.gerar` recria igual.
As perguntas da avaliação **nunca** entram nos pares de treino da fase 2.

Fase 1 usa `claude-haiku-5-5` (`config.MODELO_API`). A chave fica em `.env` (`ANTHROPIC_API_KEY`, fora do git).
O teste que chama a API de verdade só roda com `COPILOTO_API=1 .venv/bin/pytest -k ao_vivo`.
O prompt (`sql/prompt.py`) nunca recebe linhas do banco; `test_prompt_nao_contem_dados_do_banco` vigia isso.

Fase 2: `python -m copiloto.fase2.pares` gera os pares em `outputs/fase2/` a partir das famílias de pergunta e de
`fase2/parafrases.json` (versionado; regerar com `copiloto.fase2.parafrasear` custa centavos). Paráfrase só vira par se
mantiver siglas, regionais, números (inclusive por extenso), direção das comparações e possessivo. Com o T03 pronto,
rodar sempre com `--avaliacao` para cortar perguntas parecidas com a avaliação.
