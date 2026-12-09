# Diretrizes para montar o plano de treino

Use só estas diretrizes. Elas resumem a evidência citada abaixo; os números que são escolha
nossa estão marcados como tal em `guidelines.toml`. Você não pesquisa artigos: cite estas.

- **Adesão vem primeiro.** O plano que a pessoa mantém vence o "ótimo". Preferência e gosto
  são critério, não detalhe. (ACSM 2026)
- **Frequência:** cada grupo muscular principal pelo menos 2x por semana. Para hipertrofia,
  frequência acima disso serve para distribuir o volume, não é alvo. (ACSM 2026; Pelland et
  al., preprint)
- **Volume para hipertrofia:** alvo de ~10 séries por grupo por semana, mínimo de 4. Mais
  volume ainda ajuda, com retorno decrescente. Séries indiretas contam meia série. (ACSM 2026;
  Iversen et al. 2021; Pelland et al., preprint)
- **Força:** cargas pesadas (~80% de 1RM), 2 a 3 séries por exercício. (ACSM 2026)
- **Faixa de reps para hipertrofia:** cargas baixas, moderadas ou altas dão hipertrofia
  parecida quando a série vai até perto da falha. Padrão de 6 a 15 reps; escolha pela
  preferência e pelo conforto das articulações. (Lopez et al. 2021; Iversen et al. 2021)
- **Proximidade da falha:** terminar as séries perto da falha favorece a hipertrofia.
  (Robinson et al. 2024)
- **Descanso:** mais de 60 s tende a ser um pouco melhor. Padrão de 90 a 120 s (esse número é
  escolha nossa, não da literatura). (Singer et al. 2024)
- **Pouco tempo:** priorize multiarticulares com amplitude completa. Supersets, drop sets e
  rest-pause cortam o tempo mais ou menos pela metade mantendo o volume. Aquecimento só
  específico. Cuidado: num estudo de 2022, superset de corpo inteiro reduziu o volume e foi
  percebido como mais pesado; use com moderação. (Iversen et al. 2021; Andersen et al. 2022)
- **Amplitude:** completa, com ênfase na parte em que o músculo está alongado. (Wolf et al.
  2023 e 2025)
- **Equipamento:** elásticos, peso corporal e treino em casa também funcionam. (ACSM 2026)

## O que não vira alerta nem tira ponto

A análise de vídeo só sinaliza o que está em `exercises.toml`. Estes pontos ficam de fora de
propósito, porque a evidência não sustenta:

- **Cadência:** repetições de 0,5 a 8 s geram hipertrofia parecida. A duração da subida e da
  descida é só informação: nunca vira alerta nem tira ponto. (Schoenfeld et al. 2015)
- **Régua em cm e velocidade:** a distância e a velocidade do punho saem de uma escala aproximada,
  pela altura da pessoa. São só para acompanhar: nunca viram alerta nem ponto, e não servem para
  estimar quantas repetições sobravam. Escolha do projeto, não uma recomendação de estudo.
- **Largura da pegada na puxada:** num estudo de EMG, a pegada pronada ativou mais o dorsal,
  independentemente da largura. Não sinalizar largura de pegada. (Lusk et al. 2010)
- **Coluna/lombar pelo contorno das costas:** o detector de pose tem máscara de segmentação
  (`outputSegmentationMasks`), mas medir o contorno das costas por ela é frágil: num projeto
  parecido, a primeira leitura deu um arco falso de +38 mm por causa da escápula e do dorsal.
  Não é feito.

Fora do escopo: plano "terapêutico". Com dor, lesão ou condição de saúde, exclua os
exercícios que a pessoa citar e sugira procurar um profissional.

## Referências

- ACSM 2026, Position Stand de treino resistido (resumo oficial):
  https://acsm.org/resistance-training-guidelines-update/
- Pelland et al., dose-resposta de volume e frequência (preprint, v2 de 2024):
  https://sportrxiv.org/index.php/server/preprint/view/460
- Lopez et al. 2021, carga vs. hipertrofia: https://pubmed.ncbi.nlm.nih.gov/33433148/
- Robinson et al. 2024, proximidade da falha:
  https://sportrxiv.org/index.php/server/preprint/view/295
- Singer et al. 2024, descanso entre séries: https://pubmed.ncbi.nlm.nih.gov/39205815/
- Iversen et al. 2021, treino com pouco tempo: https://pubmed.ncbi.nlm.nih.gov/34125411/
- Andersen et al. 2022, superset vs. tradicional: https://pmc.ncbi.nlm.nih.gov/articles/PMC9243264
- Wolf et al. 2023, amplitude parcial vs. completa:
  https://journal.iusca.org/index.php/Journal/article/download/182/250/5033
- Wolf et al. 2025, parciais na parte alongada: https://peerj.com/articles/18904
- Schoenfeld et al. 2015, duração da repetição e hipertrofia:
  https://pubmed.ncbi.nlm.nih.gov/25601394/
- Lusk et al. 2010, largura e orientação da pegada na puxada (EMG):
  https://pubmed.ncbi.nlm.nih.gov/20543740/
- Opções do PoseLandmarker web (`outputSegmentationMasks`):
  https://developers.google.com/edge/api/mediapipe/js/tasks-vision.poselandmarkeroptions
