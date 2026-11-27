# Copiloto de inspeção

Perguntas em português sobre checklists de inspeção de campo, respondidas com uma tabela verificável. O modelo só
escreve SQL, um validador decide o que executa, e **o modelo nunca vê os dados das pessoas**. Na segunda fase, um modelo
pequeno ajustado com QLoRA roda local, e nem a pergunta sai da máquina.

> Em construção. Especificação em [`specs/001-copiloto-sql/spec.md`](specs/001-copiloto-sql/spec.md).
> Todos os dados são sintéticos.

## Como rodar

```bash
uv venv && uv pip install -r requirements.txt
.venv/bin/python -m copiloto.dados.gerar      # cria data/inspecao.db
.venv/bin/python -m copiloto.dados.painel     # painel para explorar os dados: outputs/painel.html
.venv/bin/pytest
```
