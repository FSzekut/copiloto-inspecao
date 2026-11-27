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
