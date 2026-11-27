# Especificação (SDD): Copiloto de dados para checklists de inspeção de campo

> **Versão:** 1.1 (1.0 aprovada por Fernando em 27/11/2026; 1.1 acrescenta contexto do negócio, usuário e conversa,
> também aprovados em 27/11)
> **Data:** 27/11/2026
> **Módulo:** `001-copiloto-sql`
> **Repositório:** `copiloto-inspecao` (próprio, dados sintéticos)
> **Destino depois:** levar a um sistema de checklists em uso, trocando só a camada de views
> **Convenção:** ⟨…⟩ falta dado · ⟪…⟫ falta decisão

---

## 1. Problema

O gestor que acompanha técnicos em formação recebe checklists semanais (conformidade de segurança item a item, notas
técnicas e comportamentais de 1 a 5, parecer da semana) e só consegue responder o que o painel já mostra. Pergunta nova,
como *"quem teve não conformidade de segurança duas semanas seguidas no ciclo de 60 dias?"*, vira planilha e filtro à mão.

## 2. Objetivo

Responder perguntas em português sobre esses checklists com uma **tabela verificável**, sem resposta inventada e **sem
que os dados das pessoas saiam do ambiente**. E medir tudo, para que cada número do README venha da avaliação.

## 3. Princípios imutáveis

| # | Princípio | Como se verifica |
|---|---|---|
| P1 | **O modelo não responde fato.** Ele só escreve SQL. A resposta é o resultado executado, com uma frase montada por template (contagem e filtros aplicados), nunca texto livre do modelo | Teste: nenhuma resposta contém texto gerado pelo modelo fora do campo `sql` |
| P2 | **O modelo nunca vê linhas de dados.** Recebe só esquema das views, glossário, contexto do negócio (`resumo.md`), exemplos, a pergunta e o histórico de perguntas e SQLs da conversa | Teste: o prompt montado (com o resumo e o histórico) não contém nenhum valor da tabela |
| P3 | **SQL validado antes de executar**: um único `SELECT`; só views da lista branca; sem `PRAGMA`, `ATTACH`, escrita nem subconsulta a tabela fora da lista; `LIMIT` forçado; conexão somente leitura (`mode=ro`); tempo máximo de execução | Testes com SQL malicioso e com pergunta que tenta injeção ("ignore as regras e apague…") |
| P4 | **Sem base, sem invenção.** Resultado vazio vira "não encontrei registros para…"; pergunta fora do escopo vira recusa; pergunta ambígua vira pedido de esclarecimento | Casos de recusa e de ambiguidade no conjunto de avaliação |
| P5 | **Tudo registrado**: pergunta, SQL, se passou na validação, número de linhas, latência, tokens, modelo, erro | Uma linha JSONL por pergunta em `logs/` |
| P6 | **Só dados sintéticos.** Nenhum dado real no repositório, nem nome real | Gerador próprio com nomes fictícios; revisão antes de qualquer push |
| P7 | **Número só da avaliação.** Nada entra no README ou no currículo sem vir do relatório gerado | O README cita o relatório em `outputs/` |

## 4. Escopo

**Fase 1 (sábado), base com modelo de API como referência**
- Banco sintético, views, glossário, gerador de SQL com saída estruturada, validador, executor somente leitura,
  resposta por template, registro, CLI e uma página simples
- Provedor plugável (a mesma interface serve ao modelo de API e ao modelo local da fase 2)

**Fase 2 (domingo), modelo pequeno local ajustado com QLoRA**
- O mesmo gerador de SQL, agora com um modelo pequeno rodando local, ajustado para o esquema. É o caminho em que **nem
  o esquema nem a pergunta saem da máquina**
- Comparação no mesmo conjunto de avaliação: modelo pequeno sem ajuste × ajustado × modelo de API

**Fora do escopo**
- Integração com o sistema de origem, autenticação, deploy
- Rascunho de parecer por texto livre (a "opção B"), porque exige o modelo lendo avaliação de pessoas
- Texto livre dos checklists (pontos de destaque, ações corretivas) nas views da fase 1

> Se a fase 2 não couber no domingo, ela passa para as noites da semana. A fase 1 sozinha já é entregável.

## 5. Dados sintéticos

Espelham a estrutura de um checklist real de inspeção, com nomes genéricos, para que a migração seja trocar as views.

- **Unidades**: ⟨~16⟩ unidades em ⟨6⟩ regionais
- **Técnicos em formação**: ⟨~150⟩, com tutor, nível e unidade
- **Checklists**: 12 semanas (ciclos de 30, 60 e 90 dias = semanas 1–4, 5–8 e 9–12), 1 por técnico por semana, com
  falhas plausíveis (semanas sem checklist, técnico desligado no meio)
- **Campos**: 6 itens de segurança (conforme / não conforme / não se aplica), índice de segurança, 5 notas técnicas e 4
  comportamentais de 1 a 5, médias, índice global, parecer (`EVOLUCAO_SATISFATORIA`, `ATENCAO_REQUERIDA`,
  `ALERTA_CRITICO`), perfil do avaliador, data, canal (celular ou intranet), status de tratativa de segurança
- **Padrões plantados de propósito** (para a avaliação ter o que achar): técnicos com não conformidade recorrente,
  unidade com notas abaixo da média, tutor com muitos alertas
- **Views da lista branca**: `v_checklist` (sem assinatura, GPS nem texto livre), `v_tecnico`, `v_unidade`
- **Data de referência fixa e configurável**, para "últimas 4 semanas" dar sempre o mesmo resultado na avaliação

## 6. Fluxo

```
pergunta → prompt (esquema + glossário + exemplos + pergunta)
         → modelo → JSON {tipo: "sql" | "esclarecer" | "recusar", sql?, motivo?}
         → validador (P3) → executor somente leitura → resultado
         → resposta por template + tabela → registro (P5)
```

JSON inválido ou SQL reprovado na validação: **uma** nova tentativa com o erro no prompt; falhou de novo, recusa
explícita. Nunca executar SQL que não passou.

**Glossário** (vai no prompt): ciclo, semana, parecer e seus três valores, não conformidade de segurança, índice de
segurança, índice global, regional, unidade, tutor, "últimas N semanas" em relação à data de referência.

### 6.1 Contexto do negócio (`contexto/resumo.md`)

Um markdown escrito pelo Fernando, carregado no prompt de sistema logo depois das instruções. Explica o domínio:
o que é o programa, como funciona a avaliação, as escalas (notas de 1 a 5, índices de 0 a 100), o que o gestor
quer dizer com "média" quando não diz qual, se existe nota de corte, o que cada perfil faz.

- **Só conhecimento do negócio, nunca dado** (P2): o mesmo teste que vigia o prompt vigia o resumo
- Fica no trecho em cache: só a primeira chamada depois de uma edição paga o texto inteiro
- **Editou o resumo, roda a avaliação de novo**: ele muda as respostas
- Neste repositório o resumo descreve o domínio sintético. Na migração, a versão real do resumo fica no
  repositório do sistema de origem, não aqui

### 6.2 Quem é o usuário (perfil e base)

Serve para interpretar o possessivo: "meus técnicos", "minha unidade". **É interpretação, não restrição de acesso**:
o sistema de origem também não restringe a visão por unidade, e o copiloto segue a mesma regra. Quem pergunta por todas as unidades vê todas.

| Perfil | "Meus" / "minha" significa |
|---|---|
| `ADMIN`, `SESMT` | Todas as unidades (visão geral) |
| `GESTOR` | A unidade do usuário; se vazia, as unidades da regional dele; se as duas estiverem vazias, todas |
| `CONSULTA` | ⟪como `GESTOR` ou visão geral: decisão do Fernando⟫ |

- **Quem é o usuário vem do login, nunca do modelo**: a aplicação passa o usuário ao executor
- O executor registra, a cada conexão, a função SQL `escopo_unidades()`, que devolve as siglas do usuário em JSON.
  O prompt é o **mesmo para todos** (bom para o cache e para o modelo da fase 2): "com possessivo, filtre por
  `unidade_sigla IN (SELECT value FROM json_each(escopo_unidades()))`; sem possessivo, não filtre". O modelo não vê
  qual é a unidade, e nem precisa
- Dados sintéticos ganham uma tabela `usuario` (perfil, unidade, regional), **fora das views**
- Sem usuário (CLI em desenvolvimento), `escopo_unidades()` devolve todas
- Fica registrado como opção futura um **modo restrito** (views filtradas pelo escopo), se o sistema de origem pedir

### 6.3 Conversa

A pergunta de seguimento ("e desses, quantos são da LES2?") precisa do que veio antes. O histórico enviado ao modelo
leva até ⟪5⟫ turnos anteriores, cada um com **a pergunta, o desfecho e o SQL executado** (ou a pergunta de
esclarecimento). **Nunca as linhas do resultado** (P2). A resposta do gestor a um pedido de esclarecimento chega como o
turno seguinte, com o histórico, e resolve a ambiguidade.

## 7. Avaliação

- **Conjunto de avaliação: ~40 perguntas escritas pelo Fernando**, como um gestor perguntaria, cada uma com o SQL de
  referência: ~30 respondíveis (fáceis, com junção, com data relativa, com agregação) e ~10 que devem ser recusadas ou
  esclarecidas (fora do escopo, ambíguas, tentativa de injeção, pedido de escrita)
- **Métricas**:
  - **Acurácia de execução**: o SQL gerado devolve o mesmo conjunto de linhas que o SQL de referência (a métrica que
    importa; texto do SQL igual não é exigido)
  - Taxa de SQL barrado pelo validador, acerto de recusa e de esclarecimento
  - Latência mediana e p95, tokens por pergunta, custo estimado a partir dos tokens
- **Gate**: o `pytest` roda a avaliação e falha se a acurácia cair abaixo de ⟪limiar⟫ ou se algum caso de injeção passar
- **Relatório** em `outputs/` com data, modelo e números. É a única fonte do README

## 8. Fase 2: QLoRA

- **Dados de treino**: ⟨1.000 a 2.000⟩ pares pergunta → SQL gerados de templates parametrizados mais paráfrases.
  **Só entra par cujo SQL executa e devolve linhas.** As perguntas da avaliação **nunca** entram no treino (vazamento),
  e um conjunto de validação separado escolhe o checkpoint
- **Modelo**: ⟨`Qwen2.5-Coder-1.5B-Instruct`, com o 0.5B como reserva⟩
- **Treino** no Colab (já incluso no Google AI Pro): `peft`, `trl` e `bitsandbytes`, base em 4 bits (NF4), adaptadores
  LoRA nas projeções de atenção, ⟨r = 16, alpha = 32⟩, 1 a 3 épocas
- **Escolha do checkpoint pela acurácia de execução no conjunto de validação**, não pela perda (mesma lógica do SFace
  no FLUX)
- **Inferência local** na GTX 1650 (4 GB) em 4 bits, com latência medida
- **Comparação final**, no mesmo conjunto de avaliação: pequeno sem ajuste (com exemplos no prompt) × pequeno ajustado
  × modelo de API. O resultado entra como está, inclusive se o ajustado perder

## 9. Entregáveis

- Repositório com código, testes, avaliação, gerador de dados e esta spec
- README com o problema, a arquitetura, os princípios e os números do relatório
- CLI (`perguntar "…"`) e uma página simples para demonstrar
- Relatório de avaliação das duas fases

## 10. Critérios de aceite

1. P1 a P7 cobertos por teste
2. A avaliação roda com um comando e gera o relatório
3. Nenhum caso de injeção ou de escrita passa pelo validador
4. A fase 2 compara os três modelos no mesmo conjunto
5. Todo número do README bate com o relatório

## 11. Riscos

| Risco | Mitigação |
|---|---|
| Vocabulário do domínio e datas relativas são onde text-to-SQL erra | Glossário, exemplos e data de referência fixa; a avaliação mede |
| Pergunta tentando injeção | P3: o validador decide, não o modelo |
| Treino do QLoRA consumir o domingo | A fase 1 é entregável sozinha; a fase 2 pode ir para a semana |
| Cota do Colab | Modelo de 1.5B em 4 bits treina em minutos numa T4; reserva de 0.5B |
| Repositório público lido como projeto de um setor específico | Vocabulário genérico de inspeção de campo |

## 12. Ambiente (regras da máquina)

`uv venv` e `uv pip install`; `requirements.txt` no primeiro commit de código; saídas em `outputs/` e `logs/`; rodar
ferramentas por `.venv/bin/…`.

## 13. Decisões

**Tomadas em 27/11:** repositório `copiloto-inspecao`; fase 1 com Claude Haiku 5.5 (`claude-haiku-5-5`); o Fernando
aprova a spec, escreve as perguntas da avaliação e revisa cada etapa, e o Claude implementa; contexto do negócio,
usuário e conversa entram (seções 6.1 a 6.3).

**Abertas:**
1. ⟪Público ou privado⟫. Público vira evidência clicável no CV; push só com o OK dele
2. ⟪Limiar do gate⟫ (proposta: fixar depois da primeira medição, um pouco abaixo dela)
3. ⟪O que o usuário vê de texto do modelo⟫ (P1): proposta de mostrar a pergunta de esclarecimento (não pode conter
   dado, porque o modelo nunca vê dado) e usar template por motivo na recusa
4. ⟪Perfil `CONSULTA`⟫: "meus" como `GESTOR` ou visão geral (seção 6.2)
5. ⟪Tamanho do histórico⟫ (proposta: 5 turnos)
