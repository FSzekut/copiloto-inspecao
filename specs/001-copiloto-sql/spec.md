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
| P1 | **O modelo não responde fato.** Ele só escreve SQL. A resposta é o resultado executado, com frase por template (seção 6.5). O único texto do modelo que chega ao usuário é a **pergunta de esclarecimento**, que não pode conter dado porque o modelo nunca vê dado | Teste: em respondida, recusada e falhou, todo texto mostrado vem de template; a explicação de recusa do modelo vai só para o registro |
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
| `CONSULTA` | Todas as unidades (visão geral). **"Meus" só restringe para `GESTOR`** (decisão de 27/11) |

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
leva até 5 turnos anteriores, cada um com **a pergunta, o desfecho e o SQL executado** (ou a pergunta de
esclarecimento). **Nunca as linhas do resultado** (P2). A resposta do gestor a um pedido de esclarecimento chega como o
turno seguinte, com o histórico, e resolve a ambiguidade.

### 6.4 Uso simultâneo (até 40 gestores, mais outros usuários)

- **Isolamento**: o histórico fica no servidor, por sessão (chave = token da sessão), com até 5 turnos, e expira
  depois de ⟪30 min⟫ sem uso. Nunca é compartilhado entre usuários e não é gravado no banco. O registro da avaliação
  (P5) é separado e não guarda linhas
- **Banco**: cada pergunta abre a sua própria conexão somente leitura (já é assim). Leitores simultâneos não se
  bloqueiam. **A chamada ao modelo nunca acontece dentro de uma trava do banco do sistema que receber o copiloto**:
  trava global com 1,5 a 4,5 s de rede dentro dela serializa todos os usuários. Só a execução do SQL, de
  milissegundos, toca o banco
- **Modelo**: cada pergunta é uma chamada independente. O prompt de sistema é idêntico para todos os usuários (por isso
  o escopo é uma função, não texto no prompt), então o cache é compartilhado entre eles
- **Custo estimado a partir da medição de 27/11** (~4,4 mil tokens lidos do cache, ~30 de entrada e 100 a 700 de saída
  por pergunta): cerca de US$ 0,0002 a 0,0004 por pergunta. Com 40 gestores fazendo 20 perguntas por dia em 22 dias,
  ~17.600 perguntas, na ordem de US$ 5 a 7 por mês. **Número a confirmar no teste de carga**
- **Limite de taxa da API**: depende do nível da conta ⟨conferir no console da Anthropic⟩. O SDK já repete duas vezes
  em 429; acima disso, a pergunta entra numa fila com aviso ao usuário, em vez de erro
- **Usabilidade**: indicador de "consultando…"; botão "nova conversa", que zera o histórico; o histórico visível na
  tela é o mesmo que vai ao modelo; "ver consulta" mostra o SQL, para auditoria
- **Teste de carga (T16)**: 40 usuários simultâneos com provedor falso (isolamento do histórico, nenhum cruzamento entre
  sessões, tempo do pipeline sem o modelo) e uma rajada real pequena, de 10 perguntas simultâneas, para medir latência
  sob concorrência e o limite de taxa (custo de centavos)
- **Medido em 27/11** (`python -m copiloto.carga`, relatórios em `outputs/`):
  - 40 sessões × 5 turnos, modelo simulado com 2,5 s: 200 perguntas em 15,3 s de parede, **pipeline sem o modelo
    com 1,3 ms na mediana e 18 ms no p95**, nenhum cruzamento de histórico, cada gestor com a contagem da sua unidade,
    200 linhas íntegras no registro
  - Rajada real de 10 gestores simultâneos no Claude Haiku 5.5: 0 erros, 0 limites de taxa, 2,8 s de parede, latência
    de 1,5 s na mediana e 2,8 s no máximo, escopo correto nas 10 respostas

### 6.5 Respostas ao usuário (templates)

| Desfecho | O que o usuário vê |
|---|---|
| Respondida, uma linha e uma coluna | "Resposta: {valor}." e a consulta em "ver consulta" |
| Respondida, várias linhas | "{n} resultado(s)." e a tabela; se truncada, "Mostrando os primeiros {limite}." |
| Respondida, nenhuma linha | "Não encontrei registros para essa pergunta." (P4) |
| Esclarecer | "Preciso de um esclarecimento: {pergunta do modelo}" |
| Recusada, `pedido_de_escrita` | "O copiloto só consulta os checklists; não altera nem apaga registros." |
| Recusada, `dado_nao_disponivel` | "Essa informação não existe nos checklists. Dá para perguntar sobre técnicos, unidades, semanas, itens de segurança, notas e pareceres." |
| Recusada, `fora_do_escopo` | "Essa pergunta não é sobre os checklists de inspeção." |
| Recusada, `outro` | "Não consegui transformar essa pergunta numa consulta. Tente reformular." |
| Falhou (duas tentativas inválidas) | "Não consegui montar uma consulta válida para essa pergunta. Tente reformular ou dividir em partes." |

Com possessivo e perfil `GESTOR`, a frase ganha o escopo: "… na sua unidade ({sigla})" ou "… na sua regional
({nome})".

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
- **Rodada 1 (Colab, 27/11)**, com três famílias fora do treino: sem ajuste 0%; checkpoints 25, 50, 75 e 99 com 17,5%,
  **62%**, 40,9% e 40,9% (métrica estrita). A queda depois do passo 50 é sobreajuste às formulações do treino. O
  diagnóstico de 6 perguntas mostrou que o 0% do modelo sem ajuste é, em parte, rigidez da métrica (a unidade certa pelo
  nome, e não pela sigla) e que o ajustado erra o percentual, padrão que nunca viu no treino
- **Métrica dupla** desde então: **estrita** e **relaxada** (unidade pela sigla ou pelo nome, colunas a mais ou em outra
  ordem, mas a coluna principal e todos os números da referência), sempre lado a lado
- **Modelo final pré-registrado**: treino com todas as famílias por **55 passos** (~800 exemplos, como o melhor
  checkpoint da rodada 1), fixado antes de qualquer avaliação nas perguntas do T03, sem escolha de checkpoint pela prova
- **Treino e avaliação pesada rodam no Colab** (decisão de 27/11): a GTX 1650 fica para ensaio rápido de código e para
  a demonstração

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

**Também tomadas em 27/11:** repositório **público**, desde que só tenha dados sintéticos e nenhuma referência ao
sistema de origem; P1 com pergunta de esclarecimento visível e templates (seção 6.5); "meus" só restringe para
`GESTOR`; histórico de 5 turnos, com estrutura para uso simultâneo (seção 6.4).

**Abertas:**
1. ⟪Limiar do gate⟫ (fixar depois da primeira medição, um pouco abaixo dela)
2. ⟪Tempo de expiração da conversa⟫ (proposta: 30 min sem uso)
