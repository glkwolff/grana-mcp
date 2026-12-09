# Treino: plano semanal e placar

Estado: **Fase 1** (plano + placar). Ainda não existem: o assistente montando o plano a partir de um perfil com validador, e a análise de execução por vídeo.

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

## Roteiro de teste manual (ainda não feito em aparelho real)

1. No chat: "quero combinar meu plano de treino". Conferir que o assistente pergunta, mostra o plano e só salva depois do "ok".
2. Aba Treino num dia do plano: aparece o treino de hoje e o botão "Fiz o treino de hoje". Tocar: vira "Treino de hoje feito ✓", o placar sobe 3 pontos e o dia fica marcado.
3. "desfazer": volta ao estado anterior.
4. Num dia de descanso: sem botão, com o aviso de que descanso não tira ponto.
5. No chat: "treinei ontem" num dia fora do plano. A resposta deve dizer que ficou anotado e não soma pontos.
6. Com a outra pessoa da casa: ela vê o plano, os dias feitos, a nota e a sequência de todos, mas o botão só marca o treino dela.
7. Conferir no celular (PWA instalado) que as cinco abas cabem na barra de baixo.
