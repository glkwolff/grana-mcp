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
| Série filmada de um exercício do plano do dia (bônus) | 1, até 2 séries por pessoa por dia, com ou sem alerta |
| Série filmada sem alerta (bônus) | 1, **desligado** (`CLEAN_POINTS = False`) até a calibração e o "ok" do Gabriel |

Os valores ficam em `src/grana_mcp/workout/score.py` (`PTS_SESSION`, `PTS_FULL_WEEK`, `PTS_FILMED`, `FILMED_CAP`, `PTS_CLEAN`, `CLEAN_POINTS`). O bônus de filmagem soma no placar da casa (linha "séries filmadas (bônus)"), mas **fica fora do máximo e da nota** de cada pessoa: a barra do placar para em 100% e a tela mostra "+N de bônus".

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

## Filmar uma série: análise por vídeo (Fases 4 e 5, ampliada para mais exercícios)

No card "Hoje", um exercício do plano com análise mostra "🎥 filmar uma série". O catálogo (`catalog.json`, campo `analysis`) diz qual análise cada exercício usa, e o plano lê isso na hora: um plano salvo antes de uma análise existir passa a ter o botão sem precisar ser refeito.

| Análise (`exercises.toml`) | Exercícios do catálogo | Conta pelo | Alertas (todos chute inicial) |
|---|---|---|---|
| `rosca_halter` | rosca com halteres, alternada, martelo, direta com barra, barra W, na polia, martelo na corda, Zottman | cotovelo | extensão incompleta, ombro ajudando, tronco balançando |
| `flexao` | flexão de braço, fechada, inclinada, com pés elevados | cotovelo | descida curta (cotovelo > 110°), quadril fora da linha (> 15°), não esticou em cima |
| `agachamento` | livre, com barra, goblet, com halteres, frontal, Smith, com elástico, sumô | joelho | agachou pouco (coxa > 20° acima da horizontal), tronco inclinado (> 55°), não terminou de subir |
| `terra_romeno` | terra romeno com barra, stiff com barra, stiff com halteres | quadril | joelho dobrando (> 40°), não terminou de subir |
| `elevacao_pelvica` | elevação pélvica com barra, ponte de glúteo com barra, ponte unilateral | quadril | subiu pouco (quadril abaixo de 155° em cima) |
| `desenvolvimento` | com halteres, militar em pé, sentado com barra, kettlebells, elástico, máquina | cotovelo | não esticou em cima, tronco balançando (> 12°) |
| `remada` | curvada com barra ou halteres, serrote, unilateral com kettlebell, remada baixa | cotovelo | tronco balançando (> 15°), não esticou na volta |
| `supino` | reto, inclinado e declinado (barra ou halteres), fechado, Smith | cotovelo | descida curta, não esticou em cima |
| `triceps_polia` | tríceps na polia com corda ou barra | cotovelo | não esticou embaixo, ombro ajudando |

Ficaram de fora, por não serem um "dobra e estica" que dê para ler de lado com 12 pontos: prancha e outros isométricos, abdominais, elevações laterais e frontais, puxadas e barra fixa (o braço fica acima da cabeça e de frente), afundo e búlgaro (duas pernas trabalhando diferente), máquinas.

**Como cada exercício é lido** (cabeçalho do `exercises.toml`): a articulação que conta (`joint`), se a repetição começa esticada ou dobrada (`starts`), qual metade é o esforço (`lift`, que a régua mede), o ponto que a régua acompanha (`track`), os nomes das fases no app (`phases`) e as medidas (`metrics`). O arquivo é conferido ao carregar: uma regra só usa medida declarada, e uma medida exige as configurações de que precisa (por exemplo, `flexion_gap` exige `depth_ref`).

### Como acrescentar um exercício ou uma medida

Nenhum exercício tem código próprio. Tudo o que a análise sabe medir está num registro só, `workout/measures.py`:
- **sinais** (`@signal`): um valor por quadro, calculado a partir de pontos nomeados do lado analisado. Os que contam repetições são marcados `joint=True` (cotovelo, joelho, quadril). Os outros: braço em relação ao tronco, inclinação do tronco, linha ombro-quadril-tornozelo, ângulo da coxa.
- **medidas** (`@metric`): um valor por repetição, calculado dos sinais (`Rep.at`, `Rep.span`), com o texto da unidade que vai para o relatório escrito e as configurações que o exercício precisa declarar.

As regras (`rules.METRICS`, `rules.JOINTS`), a análise e o relatório leem esse registro.

- **Exercício novo com o que já existe** (o caso comum): um bloco em `exercises.toml` (articulação, medidas, limites e textos), o campo `analysis` nos exercícios do `catalog.json` que usam essa análise, e uma pose em `tests/workout_moves.py` com um "defeito" por regra. Não muda nenhum `.py` de `src/`; o teste `test_every_rule_has_a_fault_test` cobra a pose.
- **Medida nova:** um `@metric` em `measures.py` (e um `@signal`, se precisar de um sinal novo). Ela aparece sozinha nas regras, no relatório e na calibração (`workout_eval.py`), e fica guardada no JSON por repetição, sem migration.
- **Ponto do corpo novo** (por exemplo, a cabeça): exige mudar `pose.js` (`KEEP`), `LANDMARKS` em `measures.py` e a validação de `analysis.validate`. É a única mudança que não é só um registro.

Os testes (`tests/workout_moves.py`) geram cada movimento num boneco com as proporções do Winter, com um "defeito" para cada alerta: a série limpa não dispara nada e cada defeito dispara só o seu. `tests/test_workout_measures.py` confere o registro: nomes únicos, toda medida usada por algum exercício e um exercício novo declarado só em TOML.

1. **No celular:** o detector de pose roda sobre o vídeo (lite, CPU, 15 quadros por segundo) e guarda 12 pontos do corpo por quadro (ombros, cotovelos, punhos, quadris, joelhos e tornozelos). O vídeo não é enviado.
2. **`POST /api/workout/analyze`** recebe só `{exercise, fps, width, height, frames}`. O corpo tem limite de 1 MB, conferido antes de ler o JSON e de novo durante a leitura. A validação é estrita e todos os erros são 400 em pt-BR.
3. **No servidor** (Python puro, sem LLM, `workout/analysis.py`), em ordem:
   - escolhe o lado mais visível;
   - recusa vídeo filmado de frente (ombros afastados demais em relação ao tronco);
   - recusa vídeo em que o braço some em mais de 30% dos quadros;
   - interpola falhas de até 0,3 s e suaviza;
   - conta as repetições pelo ângulo da articulação do exercício, que precisa variar ≥ `min_travel` (30° na maioria) e durar ≥ `min_rep_seconds`;
   - mede a extensão e a flexão da articulação e as medidas do exercício (`analysis.rep_metrics`): na rosca, a extensão no fim, o quanto o braço sai do lado do tronco e o quanto o tronco balança.
   - **Câmera:** cada exercício declara onde o celular fica (`view`: `lateral`, `frontal` ou `costas`), e a instrução de filmagem vem daí. A análise mede a mediana do clipe da distância horizontal entre os ombros dividida pelo comprimento do tronco: perto de 0 é de lado, alto é de frente ou de costas, e no meio é diagonal. Os limites ficam em `[rosca_halter.camera]` (`side_max = 0.25`, `front_min = 0.7`), ambos chute inicial, não calibrado. Um exercício `lateral` recusa a diagonal ("Parece que o celular ficou na diagonal. Deixe bem de lado e grave de novo.") e a frente; um `frontal` ou `costas` recusa o lado e a diagonal.
4. **Alertas** (`workout/exercises.toml`, `rules_version = 1`). **Todos os limites são chute inicial, não calibrado:**

| Alerta | Quando |
|---|---|
| `extensao_incompleta` | extensão 15° abaixo da referência (160° padrão; vira a referência da própria pessoa depois de 3 séries rotuladas "boa") |
| `ombro_ajudando` | o braço se afasta do tronco mais de 25° durante a repetição |
| `tronco_balancando` | a inclinação do tronco varia mais de 10° durante a repetição |

   - **Variantes declaradas:** um movimento feito de um jeito de propósito, por exemplo a `rosca_halter_roubada`. A variante herda tudo da rosca e desliga regras (`ignores`); não pode mudar limites, e a herança tem um nível só, conferido ao carregar o TOML. A pessoa escolhe a variante antes de filmar ("Como vai ser a série?"). A variante nunca é detectada sozinha. Para o plano e para o bônus, ela conta como a rosca. Com o `CLEAN_POINTS` ligado, as regras ignoradas simplesmente não contam. A referência de extensão é por exercício gravado: a variante não usa as séries "boa" da rosca normal.
5. **O que fica guardado:** a série (dia, lado, quadros, % faltando, referência usada, se era do plano, rótulo) e, por repetição, as medidas e os alertas (`workout_set`, `workout_rep`, migration 0023). Desde a migration 0024, também as fases de cada repetição e o relatório escrito, quando pedido. Desde a 0026, as medidas de cada exercício vão num JSON por repetição (`workout_rep.metrics`); as colunas da rosca continuam preenchidas, e `scripts/workout_eval.py --exercise <análise>` lê as duas.
   - Os pontos do corpo são descartados depois da análise; não existe coluna para eles e os logs têm só contagens e ids.
   - Um teste procura um valor-sentinela em todas as tabelas, no arquivo do banco e nos logs.
6. **Quem vê:** só a própria pessoa ("Minhas séries filmadas", "só você vê").
   - Ninguém da casa vê, apaga ou rotula a série de outra pessoa; a resposta é igual à de uma série que não existe.
   - Alertas e medidas não entram no retrato da casa nem nas ferramentas do chat; o retrato só ganha o total de bônus no placar.
   - Exceções, sempre por pedido da própria pessoa (aceitas pelo Gabriel no C2/C3): o relatório escrito (item 11) e o botão "explicar no chat" (item 12).
7. **Pontos:** a série ganha o bônus quando a rosca está no plano **daquele dia**. Isso é guardado no momento da filmagem.
   - Filmar uma série do plano também marca o dia como treinado (origem `video`), sem trocar uma marcação que já existia.
   - Apagar a série não desmarca o dia: use "desfazer".
8. **Próxima sessão: até 3 coisas.** Cada regra tem `priority` e `tip` (dica curta, no imperativo).
   - Depois da análise, as regras que dispararam viram até 3 dicas, ordenadas por (reps afetadas × prioridade), com desempate pela ordem no TOML. Sem LLM; sem alerta, sem dica.
   - O card "Próximo treino" (só para a própria pessoa) mostra, para cada exercício com análise do próximo dia do plano, as dicas da última série dela daquele exercício ou de uma variante.
   - As dicas são calculadas na hora a partir das flags guardadas, sem tabela nova. Sem alerta, aparece "Nada a corrigir na última série". Regras ignoradas por uma variante não viram dica.
9. **Gráfico da série.** A resposta da análise traz a curva do ângulo do cotovelo (suavizada, no máximo 300 pontos, tempo em ms). A tela desenha a curva abaixo do vídeo, com uma marca por repetição (verde sem alerta, vermelha com alerta) que aparece uma a uma; tocar numa repetição leva o vídeo ao começo dela. A curva só existe na resposta: **não é gravada** em nenhuma tabela (há teste conferindo isso).
10. **Fases de cada repetição (C2).** Cada repetição é dividida em base (braço esticado, antes de subir e depois de descer), subida, topo e descida, em segundos, mais os graus subidos e descidos (`analysis.phases`). Uma fase vai do seu primeiro quadro ao primeiro quadro da seguinte; "estar" numa ponta é ficar a menos de 10% da amplitude (mínimo 5°). **Só informação:** as fases não são métrica de regra, então nunca viram alerta nem ponto (diretrizes: cadência). Séries filmadas antes da 0024 não têm fases.
11. **Relatório escrito (C2), só quando a pessoa pede** ("pedir relatório escrito" na série):
   - O servidor marca a série como "gerando" e roda, em segundo plano, o mesmo Claude Code trancado do chat: `--tools ""`, só o MCP do grana, sem configurações da pessoa e sem sessão salva (`claude_runner.report_command`).
   - Nessa execução o MCP do grana sobe em modo relatório (`GRANA_WORKOUT_REPORT=1`) e oferece **só duas ferramentas de leitura**: `workout_set_detail(set_id)` (medidas, fases e alertas de uma série **da própria pessoa**; a de outra pessoa responde "série não encontrada") e `training_guidelines`. O chat normal não tem `workout_set_detail`.
   - O modelo recebe medidas e alertas, nunca vídeo nem pontos do corpo (não existem no banco). O prompt manda tratar como "observação" tudo o que não for alerta das regras, não falar de pontos e não comparar pessoas.
   - Conta nos limites de perguntas da pessoa (os mesmos do chat) e aparece em `chat_usage` como `treino`. Uma série tem um relatório por vez; um "gerando" de mais de 10 min (servidor reiniciou) aparece como erro e pode ser pedido de novo.
   - Quando termina, o texto fica na série e vai um aviso "Relatório da série pronto" para os celulares da pessoa (se as notificações estiverem ligadas). A tela confere a cada 4 s enquanto está gerando.
12. **"Explicar no chat" (C3):** monta um resumo da série (exercício, repetições, alertas, ângulos e média das fases; nunca vídeo nem pontos do corpo) e **coloca no campo do chat sem enviar**. A pessoa lê, edita e decide se manda.
13. **Vídeo com o desenho (C2):** "gravar o vídeo com o desenho" toca o vídeo de novo num canvas com o esqueleto e o gráfico por baixo e grava com `MediaRecorder` (`canvas.captureStream`). O arquivo fica só no celular, para baixar ou compartilhar; nada vai para o servidor. A opção só aparece quando o navegador sabe gravar um canvas (MP4 ou WebM, o primeiro que ele aceitar). **Não testado em iPhone nem Android:** se não funcionar no Safari do iOS, esconder lá.
14. **Régua em cm e velocidade (C1), só informação.** Com a altura da pessoa no perfil da dieta (`diet_people.height_cm`), cada repetição ganha o quanto o punho subiu, em cm (linha reta do braço esticado ao topo), e a velocidade de pico do punho na subida, em m/s; a série ganha a queda de velocidade, em % da repetição mais rápida para a última.
   - **Escala:** a soma de braço, antebraço, coxa e perna do lado analisado, em pixels, comparada com as proporções de Drillis & Contini (1966) reproduzidas em Winter, *Biomechanics and Motor Control of Human Movement*, 4ª ed. (Wiley, 2009), Figura 4.1, p. 83: braço 0,186 H, antebraço 0,146 H, coxa 0,245 H (quadril a 0,530 H menos joelho a 0,285 H) e perna 0,246 H (joelho a 0,285 H menos tornozelo a 0,039 H). Mediana entre os quadros. É aproximada: o ponto do quadril do detector não é exatamente o trocânter, e as proporções são médias.
   - **Quando sai vazia (sem erro):** sem altura; com joelho ou tornozelo do lado analisado escondidos ou fora do quadro em mais de 30% dos quadros; ou com a câmera fora de lado (`camera_ratio` sem valor ou ≥ `camera.side_max`).
   - **Nunca vira regra:** não é métrica de alerta, ponto nem estimativa de "repetições na reserva" (há teste conferindo). Guardada por repetição desde a migration 0025 (`wrist_travel_cm`, `peak_velocity_ms`); a queda de velocidade é calculada na hora. Aparece na série, no relatório escrito (`workout_set_detail`, com as unidades) e no "explicar no chat".
15. **Rótulos (Fase 5):** em cada série, "Como foi essa série?": boa / ruim / roubei de propósito / não sei. Toque de novo para limpar. Os rótulos alimentam a calibração (`scripts/workout_eval.py`) e a referência de extensão da pessoa.

Testes: `tests/workout_synth.py` gera uma rosca sintética e as variantes. A correta não dispara alerta; cada uma destas dispara exatamente o seu: (a) pouca extensão, (b) ombro, (c) tronco. Também são cobertos o (d) vídeo em pé, quadros faltando, 30 fps, repetições rápidas, vídeo de frente e braço invisível.

## Ao vivo: contar em voz alta durante a série

Na tela de filmar, "📷 Ao vivo: contar em voz alta" abre a câmera em vez de pedir um vídeo (`web-ui/src/workout/Live.jsx`).

1. Antes de começar, a pessoa escolhe a **câmera** (frontal, o padrão, para ver a tela; ou traseira) e o **som**:
   - **bipe** (padrão): um bipe agudo por repetição e um bipe duplo grave quando ela tem alerta;
   - **voz**: os números falados, com a melhor voz em português que o aparelho oferece ao navegador (a voz do sistema; não dá para escolher uma voz melhor pelo site);
   - **mudo**.
   As escolhas ficam guardadas no celular (`localStorage`, só conveniência).
2. "Começar" abre a série em **tela cheia**: a câmera inteira (espelhada na frontal), o esqueleto, o número grande de repetições, "te vejo"/"não estou vendo o seu cotovelo" no topo e, embaixo, a última repetição com ✓ ou o texto do alerta, as anteriores em bolinhas verdes ou vermelhas e o botão "Terminei". Há 5 s para ficar em posição; nesse tempo os quadros só desenham o esqueleto, não contam. O detector roda a 15 quadros por segundo e o contador do celular (`livecount.js`, sem DOM) conta quando a articulação volta 75% do caminho até o início. A tela fica acesa (`wakeLock`, quando o navegador tem).
3. **Cara de jogo** (só apresentação; os únicos pontos mostrados são os reais do placar):
   - a cada repetição lida pelo servidor, "BOA!" pula na tela (ou "QUASE!" quando ela tem alerta), e o número dá um "pulo";
   - repetições sem alerta seguidas formam um combo ("🔥 combo ×3"), que zera num alerta; no bipe, um acorde toca em 3, 5, 10, 15, 20 e 30;
   - "3, 2, 1, VAI!" animado na contagem regressiva;
   - **tela de fim**: estrelas pela proporção de repetições sem alerta (≥ 90%: 3, ≥ 60%: 2, senão 1; `stars` em `livecount.js`, testada), o maior combo, "Novo recorde" quando a série tem mais repetições que as últimas séries da pessoa nesse exercício, os pontos reais da série no placar e, enquanto os alertas estão em calibração, um aviso de que as estrelas são só para acompanhar. "Ver os detalhes" abre o resultado completo.
   - Com "reduzir movimento" ligado no aparelho, as animações viram um simples aparecer e sumir.
4. **Na tela, durante a série:**
   - "✓ te vejo" ou "não vejo o cotovelo/joelho/quadril" (os três pontos da articulação nos últimos ~0,5 s), já na contagem regressiva, para a pessoa ajustar o celular;
   - o ângulo da articulação agora;
   - **cada repetição com ✓ ou o alerta, na hora:** depois de cada repetição contada e a cada 3 s, o celular manda os pontos até ali com `preview: true`, e o servidor roda **a mesma análise** (`WorkoutTools.preview_set`) sem gravar nada, sem pontos e sem marcar o dia. Assim não existe regra duplicada no celular, e o número grande usa a contagem do servidor quando ela for maior que a do celular;
   - os avisos de filmagem do servidor ("celular na diagonal", "filme de lado") assim que aparecem.
5. "Terminei" fecha a câmera e manda os mesmos 12 pontos por quadro para `POST /api/workout/analyze`, como um vídeo filmado. **O resultado que vale (repetições, alertas, pontos, régua) é o do servidor**; a contagem falada é só para acompanhar. Limite de 2 min (1800 quadros), como no vídeo.
6. A imagem da câmera não é gravada nem enviada. Não há vídeo para rever nem "vídeo com o desenho" numa série ao vivo; o resto do resultado é igual.

O celular recebe do servidor a articulação e os limites de cada exercício (`page().analyses[ex].live`, de `rules.live`), então os dois contam pelo mesmo critério. `tests/test_workout_live.py` roda o `livecount.js` no node com as mesmas séries sintéticas que o servidor analisa (todas as análises, 15 e 30 fps, repetições rápidas, ruído) e exige o mesmo número de repetições; quando não há node, o teste é pulado.

Uma série recusada pelo servidor agora fica no log do `grana-web` só com o motivo em pt-BR (nunca os pontos), para diagnosticar quando "não aconteceu nada". Correção falada (por exemplo "desça mais") ficou de fora de propósito: os limites dos alertas ainda são chute, e um aviso errado no meio da série atrapalha mais do que ajuda. Entra depois da calibração.

**Não testado em aparelho nem em navegador:** o ambiente de desenvolvimento não tinha navegador. Itens a conferir no celular estão no roteiro (passo 18).

## Calibração dos alertas (Fase 6)

Os limites dos alertas são chutes até haver séries reais rotuladas. Para medir:

```bash
uv run python scripts/workout_eval.py
uv run python scripts/workout_eval.py --set ombro_ajudando=30 --set tronco_balancando=12
```

O script lê o banco só para leitura e reaplica as regras sobre as medidas guardadas das séries rotuladas. "ruim" e "roubei" deveriam ter alerta, "boa" não, e "não sei" fica de fora. Para cada alerta ele mostra precisão, recall e falso alarme, e imprime só contagens. Com menos de 20 séries rotuladas, ele avisa que a amostra é pequena.

**Ainda não feito:**
- Nenhum limite mudou, porque não há rótulos reais. Mudar um limite é decisão de uma pessoa: em `workout/exercises.toml`, subindo `rules_version`.
- `CLEAN_POINTS` continua `False` até a calibração e o "ok" do Gabriel. O código do ponto por série sem alerta já está testado com a flag ligada.
- O dataset público com vídeos de exercícios (Mendeley Data) não respondeu do ambiente de desenvolvimento e não foi usado. Fica como próximo passo opcional.

Roteiro sugerido: filmar ~20 séries de rosca, metade certa e metade roubando de propósito de um jeito por vez, e rotular todas.

1. Rodar o script.
2. Ajustar um limite por vez com `--set` até o falso alarme em séries boas ficar baixo.
3. Só então propor o novo limite no `exercises.toml`.

## Roteiro de teste manual (ainda não feito em aparelho real)

1. No chat: "quero combinar meu plano de treino". Conferir que o assistente pergunta o que falta do perfil (objetivo, dias, tempo, equipamento, nível), propõe usando exercícios do catálogo, mostra o tempo estimado e o porquê de cada escolha citando a diretriz, e só salva depois do "ok". Repetir dizendo "tenho dor no joelho": ele deve excluir os exercícios e sugerir um profissional, sem montar plano "terapêutico".
2. Aba Treino num dia do plano: aparece o treino de hoje e o botão "Fiz o treino de hoje". Tocar: vira "Treino de hoje feito ✓", o placar sobe 3 pontos e o dia fica marcado.
3. "desfazer": volta ao estado anterior.
4. Num dia de descanso: sem botão, com o aviso de que descanso não tira ponto.
5. No chat: "treinei ontem" num dia fora do plano. A resposta deve dizer que ficou anotado e não soma pontos.
6. Com a outra pessoa da casa: ela vê o plano, os dias feitos, a nota e a sequência de todos, mas o botão só marca o treino dela.
7. Conferir no celular (PWA instalado) que as cinco abas cabem na barra de baixo.
8. Com a rosca no plano de hoje: "🎥 filmar uma série", gravar de lado ~8 repetições corretas. Esperar 8 repetições sem alerta, "+1 pt" e o esqueleto acompanhando o corpo no vídeo. Repetir roubando de propósito (cotovelo para a frente, balançar o tronco, descer pela metade) e rotular "roubei de propósito"; rotular as corretas como "boa".
9. Filmar de frente: deve pedir para filmar de lado. Filmar com o celular na diagonal (~45°): deve pedir "Deixe bem de lado e grave de novo". Terceira série no mesmo dia: "0 pt, já contaram 2".
10. Depois de uma série com alerta, num dia em que o plano tem rosca também em outro dia: o card "Próximo treino" mostra até 3 dicas da última série. Com uma série sem alerta, mostra "Nada a corrigir na última série".
11. Depois de filmar: o gráfico aparece abaixo do vídeo, com as repetições surgindo uma a uma. Tocar na repetição 2: o vídeo vai para o começo dela. Conferir que o número de marcas bate com o número de repetições contado.
12. Escolher "Rosca com halteres (roubada de propósito)" no seletor e roubar no ombro e no tronco: não devem aparecer esses dois alertas (a extensão incompleta continua valendo).
13. Numa série filmada: "pedir relatório escrito". Deve aparecer "Escrevendo o relatório…" e, em até ~1 min, o texto com resumo, alertas e observações, sem falar de pontos. Com as notificações ligadas e o app fechado, deve chegar "Relatório da série pronto"; tocar abre a aba Treino.
14. "explicar no chat": o chat abre com o resumo no campo, **sem enviar**. Enviar e conferir que a resposta usa os números do resumo.
15. "gravar o vídeo com o desenho" no Android (Chrome) e no iPhone (Safari): o vídeo baixado deve tocar na galeria, com o esqueleto e o gráfico. Se o iPhone não gravar, a opção deve ser escondida lá.
16. Régua (C1): com a altura no perfil da dieta ("minha altura é 1,75"), filmar de lado com o corpo inteiro, até os pés. Cada repetição deve mostrar "punho subiu ~40 cm · pico ~0,8 m/s" (valores típicos de uma rosca; conferir com uma fita métrica que os cm fazem sentido) e, abaixo, a queda de velocidade. Repetir com os pés fora do quadro: as medidas somem e aparece o aviso para filmar o corpo inteiro, sem erro. Os alertas e os pontos devem ser os mesmos com ou sem a régua.
17. Análises novas: com cada exercício abaixo no plano de hoje, filmar uma série certa e uma errando de propósito, e rotular as duas. Conferir o número de repetições, que a série certa não tem alerta e que a errada mostra o alerta esperado:
   - flexão (celular no chão, de lado): descer só até a metade → "Desceu pouco"; deixar o quadril cair → "O quadril saiu da linha";
   - agachamento: descer pouco → "Desceu pouco"; inclinar muito o tronco → "O tronco inclinou muito";
   - terra romeno/stiff: dobrar o joelho como num agachamento → "O joelho dobrou demais";
   - elevação pélvica/ponte (celular no chão): subir pela metade → "Não subiu até o fim";
   - desenvolvimento, remada, supino e tríceps na polia: parar antes de esticar → "Não esticou…"; balançar o tronco (desenvolvimento e remada) ou levar o cotovelo para a frente (tríceps).
   Conferir também que as fases aparecem com os nomes do exercício (na flexão: descida, embaixo, subida) e que um plano feito antes desta versão ganhou o botão de filmar.
18. Ao vivo: com um exercício com análise no plano de hoje, "filmar uma série" → "📷 Ao vivo". Conferir no iPhone (Safari e app instalado) e no Android (Chrome):
   - o navegador pede a câmera; recusando, aparece o aviso para liberar nas configurações;
   - "Começar": a câmera abre com o esqueleto por cima, a voz diz "Fique em posição", "3, 2, 1, vai", e a tela não apaga;
   - durante a série, cada repetição é falada e o número grande sobe; com a câmera da frente, a tela fica visível;
   - "Terminei": "Analisando" e o resultado aparece (repetições, alertas, fases, régua), sem vídeo para rever; o número de repetições do resultado bate com o falado;
   - o desempenho: se o esqueleto atrasar muito ou o celular esquentar, anotar o aparelho (é o mesmo detector "lite" da análise de vídeo).
