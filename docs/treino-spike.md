# Treino: teste de desempenho do detector de pose (Fase 3)

Objetivo: saber se o MediaPipe Pose Landmarker roda rápido o bastante **no celular** para analisar o vídeo de uma série (~30-60 s) sem a pessoa desistir de esperar. A análise roda no aparelho e o vídeo nunca sai dele.

> **Ainda não medido em celular.** As medições abaixo são do Chromium headless do container de desenvolvimento, sem GPU de verdade e sem pessoa no vídeo. Servem só para provar que tudo carrega e mede, não para decidir. Os números que valem são os do roteiro com iPhone e Android, mais abaixo.

## O que é baixado e servido

| Arquivo | Origem | Tamanho |
|---|---|---|
| `vision_wasm_internal-1.3.0.js` + `.wasm` | tarball `@mediapipe/tasks-vision` 1.3.0 do npm (sha512 do registry conferido) | 0,3 MB + 14,9 MB |
| `pose_landmarker_lite-1.task` | `storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/` | 5,8 MB |
| `pose_landmarker_full-1.task` (opcional, `--full`) | idem, `pose_landmarker_full/float16/1/` | 9,4 MB |
| JS da biblioteca no app (`static/assets/vision_bundle-*.js`) | `npm run build`, carregado só quando a análise é usada | 153 kB (45 kB gzip) |

O modelo `heavy` (30,7 MB) ficou de fora. O PC baixa uma vez (`grana-mcp web modelo-treino`); o celular baixa do PC na primeira análise e guarda em cache (`Cache-Control: immutable`, nomes com versão).

## Medição no container (não é celular)

Vídeo sintético de 3 s, 640×360, 30 fps, VP9, **sem pessoa** (por isso 0% de frames com pose). "GPU" aqui é WebGL emulado por software (SwiftShader), então é mais lento que CPU; num celular o resultado pode inverter.

| combinação | carregar | frames | p50 | p95 | total |
|---|---|---|---|---|---|
| lite · CPU · seek (15 fps) | 286 ms | 45 | 20 ms | 39 ms | 2,2 s (0,7× o vídeo) |
| lite · CPU · rvfc | 199 ms | 48 | 22 ms | 32 ms | 3,0 s (tempo real) |
| lite · GPU · seek | 196 ms | 45 | 144 ms | 214 ms | 10,6 s |
| lite · GPU · rvfc | 181 ms | 3 | 174 ms | 2709 ms | 3,1 s (perdeu quase todos os frames) |
| full · CPU · seek | 200 ms | 45 | 23 ms | 36 ms | 2,3 s |
| full · CPU · rvfc | 160 ms | 48 | 21 ms | 34 ms | 3,0 s |
| full · GPU · seek | 197 ms | 45 | 162 ms | 240 ms | 11,0 s |
| full · GPU · rvfc | 170 ms | 3 | 190 ms | 2681 ms | 3,1 s |

O que deu para concluir aqui:

- Carrega e roda com a CSP real do app, servido pelo próprio app.
- **`seek` é o método certo para a análise:** processa exatamente 1 frame a cada 1/fps, em qualquer velocidade. O `rvfc` (`requestVideoFrameCallback` com o vídeo tocando) perde frames quando a inferência é mais lenta que o vídeo (veja as linhas GPU).
- **Telemetria da biblioteca:** o `tasks-vision` 1.3.0 tenta mandar estatísticas de uso para `https://odml.pa.googleapis.com/v1/log` (a cada 60 s e no `close()`). A API pública não tem como desligar. A CSP (`connect-src 'self' …`) bloqueia o envio no navegador, e `tests/test_workout_model.py` garante que nenhum endereço do Google entra no `connect-src`. Fora isso, nenhuma requisição saiu de `127.0.0.1` (só `blob:` locais do próprio vídeo).
- Não testado aqui: o esqueleto desenhado sobre um frame (sem pessoa no vídeo não há pose) e a análise dentro de um Web Worker. A análise roda na página, com barra de progresso; por isso a CSP não ganhou `worker-src`.

## Roteiro no celular (fazer com iPhone e com Android)

1. No PC: `grana-mcp web modelo-treino --full` e reiniciar o `grana-mcp web serve`.
2. No celular, filmar uma rosca com halter de lado, corpo inteiro no quadro, ~30 s, com a câmera normal do aparelho.
3. Abrir o grana no navegador do celular (ou no app instalado), logado, e ir para `…/#treino-teste` (digitar o endereço com `#treino-teste` no fim e recarregar).
4. Escolher o vídeo e tocar **Medir todas**. Esperar terminar (pode levar alguns minutos).
5. Anotar a tabela inteira, o modelo do aparelho e a linha do navegador no fim da tela. Conferir se o esqueleto desenhado bate com o corpo.
6. Repetir com fps 10 e 15 em "lite · CPU".

Decidir com os números:

- **Aceitável:** total ≤ 1,5× a duração do vídeo e ≥ 90% dos frames com pose.
- Se GPU for mais rápido e estável no Android, usar GPU lá.

## Recomendação inicial (a confirmar no celular)

- Modelo **lite**, **CPU** (no iOS, CPU como ponto de partida, como no handoff; GPU não foi testado em aparelho nenhum), **15 fps**, extração por **seek**.
- `full` só se o lite errar a pose com frequência nos vídeos reais.
