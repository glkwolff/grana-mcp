# grana numa VPS (usuário `grana`, Podman rootless, só no Tailscale)

Tudo roda da mesma imagem (`podman build -f deploy/Containerfile -t grana-web .`):
o chat web, o sync (olha a Pluggy a cada 15 min) e os avisos. Nenhuma porta pública: o web escuta em
127.0.0.1 e o `tailscale serve` publica `https://<máquina>.<tailnet>.ts.net`.

Segredos como `podman secret` do usuário `grana` (arquivo 0600 no home dele):

    grana-claude-token   claude setup-token
    grana-pluggy-id      client_id da Pluggy
    grana-pluggy-secret  client_secret da Pluggy
    grana-vapid          chave privada VAPID (PEM) das notificações
    grana-voicemonkey    (opcional) token do Voice Monkey: a Alexa fala o lembrete de água

Para a Alexa: ative a skill Voice Monkey no app Alexa, crie um "Speaker" no console
(voicemonkey.io) e copie o token da API e o id do speaker. Depois descomente as duas
linhas no `grana-notify.container`, troque ALEXA_DEVICE pelo id (vários: separados por
vírgula) e teste com `grana-mcp notify alexa`. Vai para o Voice Monkey só a frase
falada (primeiro nome e quanto falta de água), nunca valores ou dados financeiros.

Arquivos: `~grana/grana/config` (config.json, web_tailscale.json, push_public_key)
e `~grana/grana/data` (grana.db, salt). Copie estes Quadlets para
`~grana/.config/containers/systemd/`, troque PROXY_IP pelo endereço de onde o
`tailscale serve` conecta (veja docs/web.md) e rode `systemctl --user daemon-reload`.
