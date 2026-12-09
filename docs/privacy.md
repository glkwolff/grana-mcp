# Privacidade: o que fica no seu computador e o que vai para o LLM

## O grana-mcp é software, não serviço

Não existe servidor do projeto. Você roda tudo na sua máquina, com a sua conta da Pluggy. Os mantenedores não operam nada e não recebem nenhum dado.

## O que fica só no seu computador

| Dado | Onde | Proteção |
|---|---|---|
| Transações, contas, faturas | SQLite em `~/.local/share/grana-mcp/grana.db` (Linux) | Arquivo `0600`, pasta `0700` |
| Client ID / Client Secret da Pluggy | Keyring do sistema | Nunca em arquivo de configuração nem em log |
| CPF/CNPJ (titulares e contrapartes de Pix) | Banco local | **Só como hash** SHA-256 com sal local por instalação |
| Logs | Saída do terminal | Só contagens e ids; nunca valores, descrições, documentos ou tokens |

O `grana-mcp sync` é o único comando que acessa a rede, e só a API da Pluggy, só para **ler** (`POST /auth` e `GET`). Não existe código de pagamento, Pix ou transferência.

## O que vai para o provedor do LLM

O servidor MCP roda por stdio e **não abre porta de rede**. Mas tudo o que uma ferramenta devolve ao seu cliente MCP (Claude, Cursor etc.) é enviado ao provedor do modelo (Anthropic, OpenAI etc.), sob a política de privacidade dele. Por isso:

- **Por padrão, só agregados:** totais por categoria, estabelecimento, pessoa e mês.
- **Itens individuais** só pelo `find_transactions` (no máximo 50 linhas, exige um filtro) e pelo `excluded_items` (no máximo 50).
- **Pessoas de fora da casa** são mascaradas como `PIX → pessoa física`. Isso vale para nomes em Pix, TED e para MEIs com nome de pessoa.
- **Documentos** (CPF/CNPJ) nunca saem, nem em hash.
- **Recorrências** não listam Pix para pessoa física.
- O **nome e o final do número das suas contas** aparecem (ex.: `Nubank ****90-5`), para você saber de qual conta é cada valor.

## Notificações no celular (opcional)

Se você ativar `grana-mcp notify`, o PC manda avisos curtos (valor, categoria, nome do estabelecimento) pelo serviço de push do celular (Apple, Google ou Mozilla). O texto é criptografado para o aparelho antes de sair do PC, e o serviço de push só vê o endereço do aparelho, o tamanho e a hora. Pessoas físicas de fora da casa aparecem como "PIX → pessoa física", como no `find_transactions`.

## Retrato da casa e memória (chat web)

No chat web, o modelo recebe no início da conversa um resumo agregado da casa (totais, médias por categoria, orçamentos, recorrentes, faturas, dia típico da maior entrada) e as notas da memória da família. É o mesmo tipo de dado que as ferramentas já entregam, só que adiantado. As notas ficam no SQLite local e aparecem no painel, onde podem ser apagadas.

## Cozinha: dados de saúde

Peso, altura, ano de nascimento, sexo (só para a fórmula do metabolismo), restrições e metas são **dados sensíveis** (LGPD, art. 5º, II). Ficam só no SQLite local, nunca no repositório, e aparecem no retrato da casa que o modelo recebe no chat. Para listar os mercados por perto, o grana envia ao OpenStreetMap (Overpass API) só o centro de uma área de ~1 km e um raio. Nada de peso, nome, produto ou conta. Os preços do Menor Preço são consultados pelo celular de vocês, que envia ao serviço só o nome genérico do produto e a mesma área de ~1 km; os resultados e os preços anotados no chat ficam no SQLite.

## Treino

O plano de treino de cada pessoa (dias, exercícios, séries e faixa de reps), os dias marcados como feitos e o placar ficam só no SQLite local. Toda a casa vê o plano, os treinos feitos, a nota e o placar na aba Treino, e eles entram no retrato da casa que o modelo recebe no chat. Nada disso vai para outro serviço. O **perfil de treino** (objetivo, dias, tempo, equipamento, nível, preferências e restrições físicas) também fica só no SQLite local. As restrições são **dado de saúde** (LGPD, art. 5º, II): não entram no retrato da casa e só chegam ao modelo pela ferramenta `training_profile`, quando ele monta ou revisa o plano. Guarde só o necessário (ex.: "evitar agachamento profundo"), sem diagnóstico. Para apagar: `set_workout_plan` com a lista vazia (no chat, "apaga meu plano de treino") remove o plano; o treino de hoje se desmarca na própria aba, e o de até 7 dias atrás, pelo chat. Registros mais antigos só saem apagando o banco (veja "Apagar tudo").

**Detector de pose (filmar uma série).** O vídeo é analisado no próprio celular e nunca é enviado. O detector (MediaPipe Pose Landmarker, Apache-2.0) é baixado **uma vez pelo PC**, pelo comando `grana-mcp web modelo-treino`: o pacote `@mediapipe/tasks-vision` 1.3.0 vem do registry do npm (`registry.npmjs.org`) e o modelo vem do Google (`storage.googleapis.com`). Os endereços e os hashes SHA-256 estão fixados em `src/grana_mcp/workout/model.py`, e um arquivo com hash diferente é recusado. Depois disso, o celular só fala com o grana. A biblioteca tenta mandar estatísticas de uso para `odml.pa.googleapis.com` (visto no teste no navegador); a política de segurança (CSP, `connect-src`) bloqueia esse envio antes de sair do aparelho, e um teste garante que a política continua assim.

**Séries filmadas.** Do vídeo, o servidor recebe só a posição de 12 pontos do corpo por quadro, calcula as medidas de cada repetição e descarta os pontos: nunca são gravados nem aparecem nos logs. Ficam no SQLite as medidas por repetição (ângulos em graus, tempos), os alertas e o rótulo que a pessoa der. Dados de movimento são sensíveis: só a própria pessoa vê as suas séries, e elas não entram no retrato da casa nem nas ferramentas do modelo (o placar mostra só quantos pontos de bônus a casa fez). Para apagar uma série: "apagar esta série" na aba Treino.

## Texto de terceiros é dado, não instrução

A descrição de uma transação (por exemplo, a mensagem de um Pix) é escrita por outra pessoa e pode tentar dar ordens ao modelo. O grana-mcp:

- corta esses textos em 80 caracteres e remove caracteres de controle;
- nunca coloca esse texto dentro das instruções das ferramentas;
- avisa o modelo, na descrição de cada ferramenta, que `description`/`merchant` são dados não confiáveis.

## A única ferramenta que grava

`set_category_rule` grava uma regra de categoria **no banco local** e recategoriza o histórico. Ela não acessa a rede.

## Apagar tudo

```bash
rm -rf ~/.local/share/grana-mcp ~/.config/grana-mcp   # caminhos no Linux
```

Remova também a entrada `grana-mcp` do keyring do sistema e revogue o consentimento no Meu Pluggy.
