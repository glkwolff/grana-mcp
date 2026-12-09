# Treino: plano semanal e placar

Estado: plano + placar (Fase 1) e o assistente montando o plano a partir de um perfil, com validador (Fase 2). A análise por vídeo está descrita mais abaixo.

## O que existe

- **Plano por pessoa:** um modelo semanal (segunda = 0 … domingo = 6) com os exercícios de cada dia, séries e faixa de reps. Dia sem exercício é descanso. É combinado no chat (`set_workout_plan`, que substitui o plano inteiro; lista vazia apaga) e aparece na aba Treino.
- **Treino feito:** o botão "Fiz o treino de hoje" (só aparece em dia do plano, para quem está usando o app) ou `log_workout` no chat (hoje ou até 7 dias atrás; `done=false` desmarca). Um registro por pessoa e dia.
- **Placar da semana da casa:** cooperativo, todos somam no mesmo total, de segunda até hoje.
- **Nota de cada pessoa:** % dos pontos possíveis até hoje, sempre com o detalhamento. Não é nota técnica de execução.
- **Sequência:** semanas seguidas cumprindo todos os dias do plano.
- **Retrato da casa:** o modelo recebe o plano resumido e o placar da semana (`context.workout_lines`).

## Pontos

| O quê | Pontos |
|---|---|
| Dia do plano marcado como feito | 3 por pessoa |
| Semana completa (todos os dias do plano feitos) | 5 por pessoa |
| Treino em dia fora do plano | 0 |

Os valores ficam em `src/grana_mcp/workout/score.py` (`PTS_SESSION`, `PTS_FULL_WEEK`).

## Regras que não podem ser quebradas

1. **Mais treino que o planejado não vale ponto.** Cumprir o plano conta; exagerar não.
2. **A sequência é em semanas, não em dias.** Dia de descanso não quebra nada.
3. **A nota é "% dos pontos possíveis"**, com o detalhamento visível.
4. **Sem ranking.** A tela mostra as pessoas na ordem do cadastro e não as compara; a descrição da ferramenta pede o mesmo ao modelo.

## Como o placar é calculado (escolhas desta implementação)

- **Máximo até hoje:** dias do plano de segunda até hoje × 3. O bônus de semana completa só entra no máximo **quando o último dia planejado da semana chega**; antes disso ninguém conseguiria alcançá-lo, e a nota ficaria presa abaixo de 100.
- **Hoje conta no máximo** desde cedo: se hoje é dia do plano e ainda não foi marcado, a nota fica mais baixa até marcar (igual ao placar da Cozinha).
- **Dia fora do plano** pode ser marcado; fica guardado, vale 0 e não entra no máximo.
- **Pessoa sem plano:** sem nota, com o texto "combine um plano no chat". Com plano cujo primeiro dia da semana ainda não chegou, também não há nota.
- **Semana em andamento não quebra a sequência:** ela só conta quando já está completa; enquanto isso, vale a sequência até a semana passada.
- **Plano alterado no meio da semana:** vale o plano **atual**, também para ler as semanas passadas. Consequência: mudar os dias do plano pode zerar pontos já feitos na semana e a sequência antiga. O histórico do plano não é guardado.
- **Sequência** olha até 26 semanas para trás.
- **Semana e "hoje"** usam o fuso de São Paulo.

## O assistente monta o plano (Fase 2)

O chat roda sem internet (`--tools ""`), então a evidência mora no repositório e chega ao modelo por ferramentas. O modelo propõe; o código confere.

- **Perfil de treino** (`set_training_profile`, `training_profile`): objetivo (`hipertrofia`, `forca`, `saude`), dias disponíveis, minutos por sessão, equipamento, nível, exercícios preferidos e evitados, grupos prioritários e restrições (texto curto). Fica no SQLite, uma linha por pessoa. As restrições são dado de saúde: não entram no retrato da casa e só chegam ao modelo por `training_profile`.
- **Catálogo** (`exercise_catalog`): 145 exercícios comuns de academia e de casa, curados do [free-exercise-db](https://github.com/yuhonas/free-exercise-db) (domínio público). Os músculos e o nível vêm de lá; a chave, o nome em pt-BR, o equipamento e o "mechanic" que faltava estão em `scripts/catalog_curation.toml`. Para regenerar: `python3 -I scripts/build_catalog.py <exercises.json baixado>`. **A curadoria foi feita pelo Claude e precisa de revisão humana** (nomes e equipamento).
- **Diretrizes** (`training_guidelines`): `workout/guidelines.md` (texto com as referências) e `workout/guidelines.toml` (os números que o validador usa, com a fonte em comentário; os chutes estão marcados).
- **Validador** (`check_workout_plan`, e o próprio `set_workout_plan` quando a pessoa tem perfil):
  - Erros, que impedem salvar: exercício fora do catálogo, equipamento que a pessoa não tem, dia fora dos disponíveis, tempo estimado acima do combinado + 10%.
  - Avisos, que o modelo explica: grupo principal com menos de 4 séries/semana ou abaixo do alvo do objetivo (~10 para hipertrofia), grupo treinado só 1x/semana, exercício evitado, mais de 20 séries/semana num grupo para iniciante (chute).
  - Séries por grupo: contagem fracionada (1 para músculo principal, 0,5 para secundário).
  - Tempo estimado (suposição nossa): aquecimento de 5 min + Σ séries × (reps médias × 3,5 s + descanso do objetivo). Num superset, o descanso é um por rodada.
- **Sem perfil**, o `set_workout_plan` continua aceitando nomes livres, como na Fase 1.
- **Fora do escopo:** plano "terapêutico". Com dor ou lesão, o assistente exclui os exercícios e sugere um profissional.

### Cenários conferidos (em `tests/test_workout_check.py`)

| Cenário | Plano de exemplo | Resultado |
|---|---|---|
| Hipertrofia, iniciante, 3x/semana (seg/qua/sex), 60 min, academia completa | Corpo inteiro A/B/A: leg press, supino com halteres, puxada, terra romeno, desenvolvimento, rosca (ou goblet, supino inclinado na máquina, remada baixa, mesa flexora, elevação pélvica, tríceps corda), 2-3 séries de 8-12 | sem erros, ~42 min por dia; avisos de volume um pouco abaixo do alvo de ~10 (8,5 a 9,5 séries) em seis grupos, para o modelo explicar ou ajustar |
| Saúde, 2x/semana (ter/sex), 30 min, só elásticos e peso corporal | Agachamento com elástico, flexão inclinada, remada baixa com elástico, ponte unilateral, flexão de joelho com elástico, desenvolvimento com elástico, 2 séries | sem erros, ~30 min por dia (dentro dos 30 min + 10%) |

A conversa em si (perguntar o que falta, mostrar, esperar o "ok") depende do modelo e só pode ser testada no chat.

## Detector de pose no celular (Fase 3)

Para filmar uma série, o PC precisa baixar o detector uma vez (~21 MB com o modelo lite; ~30 MB com `--full`):

```bash
grana-mcp web modelo-treino
```

Os arquivos ficam em `<pasta de dados>/workout-model/` (fora do git e do pacote) e o app os serve ao celular em `/workout-model/...`. Sem eles, a aba avisa o que rodar. A tela escondida `#treino-teste` mede o desempenho no aparelho: veja [treino-spike.md](treino-spike.md).

## Roteiro de teste manual (ainda não feito em aparelho real)

1. No chat: "quero combinar meu plano de treino". Conferir que o assistente pergunta o que falta do perfil (objetivo, dias, tempo, equipamento, nível), propõe usando exercícios do catálogo, mostra o tempo estimado e o porquê de cada escolha citando a diretriz, e só salva depois do "ok". Repetir dizendo "tenho dor no joelho": ele deve excluir os exercícios e sugerir um profissional, sem montar plano "terapêutico".
2. Aba Treino num dia do plano: aparece o treino de hoje e o botão "Fiz o treino de hoje". Tocar: vira "Treino de hoje feito ✓", o placar sobe 3 pontos e o dia fica marcado.
3. "desfazer": volta ao estado anterior.
4. Num dia de descanso: sem botão, com o aviso de que descanso não tira ponto.
5. No chat: "treinei ontem" num dia fora do plano. A resposta deve dizer que ficou anotado e não soma pontos.
6. Com a outra pessoa da casa: ela vê o plano, os dias feitos, a nota e a sequência de todos, mas o botão só marca o treino dela.
7. Conferir no celular (PWA instalado) que as cinco abas cabem na barra de baixo.
