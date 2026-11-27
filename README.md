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

Perguntar (precisa de `ANTHROPIC_API_KEY` no `.env`):

```bash
.venv/bin/python -m copiloto --sql "Quais os 5 técnicos com mais semanas com não conformidade de segurança?"
.venv/bin/python -m copiloto          # modo interativo
.venv/bin/python -m copiloto --usuario g.les2 "Quantos dos meus técnicos tiveram alerta crítico?"
```

O `--usuario` define o que é "meu": para um gestor de unidade (`g.les2`) ou de regional (`gr.leste`), o possessivo
filtra a base dele; para `admin1`, `sesmt1` e `consulta1`, é a visão geral. O modelo não sabe quem é o usuário: ele
escreve `escopo_unidades()` no SQL, e o executor preenche a função com o que vem do login.

Página de demonstração (servidor só com a biblioteca padrão, em `http://127.0.0.1:8765`):

```bash
.venv/bin/python -m copiloto.web
```

Cada pergunta vira uma linha em `logs/perguntas.jsonl`, com a decisão do modelo, o SQL, tokens e latência, e
**nunca as linhas do resultado**.

## Fase 2: modelo pequeno ajustado com QLoRA

[Abrir o notebook de treino no Colab](https://colab.research.google.com/github/FSzekut/copiloto-inspecao/blob/main/notebooks/treino_qlora.ipynb)

O notebook clona este repositório, gera os dados sintéticos e os pares de treino, treina um Qwen2.5-Coder-1.5B-Instruct
com QLoRA e escolhe o checkpoint pela acurácia de execução em famílias de pergunta que o treino não viu. O modelo ajustado
usa um prompt de ~730 tokens, contra ~2,8 mil do prompt completo que o modelo sem ajuste precisa.

### Resultado do experimento de generalização (rodada 2, Colab, 27/11/2026)

Três famílias de pergunta ficaram fora do treino; a tabela mede só nelas. Fonte: [`resultados/fase2_rodada2_colab.json`](resultados/fase2_rodada2_colab.json).

| Modelo | Prompt | Acurácia relaxada | Acurácia estrita |
|---|---|---|---|
| Qwen2.5-Coder-1.5B sem ajuste | completo, ~2,8 mil tokens | 26,3% | 0% |
| Ajustado, checkpoint 25 | mínimo, ~730 tokens | 53,3% | 16,1% |
| **Ajustado, checkpoint 50** | mínimo, ~730 tokens | **61,3%** | **59,1%** |
| Ajustado, checkpoints 75 e 99 | mínimo, ~730 tokens | 41,6% | 40,9% |

Depois do passo 50 a acurácia cai: o modelo passa a decorar as formulações do treino. Por isso o checkpoint é escolhido
pela acurácia de execução, e não pelo último passo. A família de percentual fica em 0% em todos: é um padrão que não
estava no treino desse experimento. O modelo final treina com todas as famílias por 55 passos, número fixado antes da
avaliação final.

**Estrita**: mesmas colunas e mesmas linhas. **Relaxada**: a unidade vale pela sigla ou pelo nome, e colunas extras ou
em outra ordem são aceitas, desde que a coluna principal e todos os números batam.

### Rodar o modelo local

```bash
uv pip install torch -r requirements-treino.txt      # inferência na GPU
.venv/bin/python -m copiloto --provedor local --sql "Quantos técnicos ativos há em cada regional?"
.venv/bin/python -m copiloto.web --provedor local
```

O adaptador (`adaptador/final/`) não está no repositório; ele sai do notebook.
