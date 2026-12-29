# TermChat

Chat exclusivamente no terminal, com servidor de retransmissão em uma VPS. Cada instalação gera um ID aleatório de 16 caracteres hexadecimais e um segredo, salvos em `~/.termchat/identity.json`. Compartilhe somente o ID. Faça backup do arquivo de identidade: ele é necessário para usar o mesmo ID em outro computador. O servidor guarda apenas o hash do segredo; mensagens são entregues somente quando o destinatário está conectado.

Requer Python 3.10 ou superior. Não há dependências externas.

## Teste local

Em um terminal:

```sh
python termchat.py server
```

Para encerrar o servidor, digite `/quit` no terminal dele e pressione Enter. `Ctrl+C` também deve funcionar.

Em outros dois terminais, use identidades separadas para simular duas pessoas:

```sh
python termchat.py chat --insecure-local --identity alice.json
python termchat.py chat --insecure-local --identity bob.json
```

Use `/id` para ver o seu ID. Passe o ID para a outra pessoa e digite `/conectar ID`. Ela receberá um convite e poderá usar `/aceitar` ou `/recusar` (com o ID se houver vários convites). Após aceitar, ambos podem simplesmente digitar as mensagens e pressionar Enter. Use `/sair` para encerrar a conversa e `/quit` para fechar o programa. Na primeira conexão, o servidor registra o ID e o segredo. Depois, exige o mesmo segredo.

## Uso pela internet com sua VPS

Configure um domínio apontando para a VPS e obtenha um certificado TLS válido para esse domínio. No servidor, execute:

```sh
python3 termchat.py server --host 0.0.0.0 --port 8765 --cert /caminho/fullchain.pem --key /caminho/privkey.pem --db /caminho/termchat.sqlite3
```

Libere a porta TCP 8765 no firewall da VPS. Em cada computador:

```sh
python3 termchat.py chat --host chat.exemplo.com --port 8765
```

O cliente valida o certificado TLS do servidor. Para uma autoridade certificadora privada, adicione `--ca-file /caminho/ca.pem`. O modo sem TLS (`--insecure-local`) aceita apenas localhost.

### Instância em `chat.rittech.com.br`

O servidor está configurado como `termchat.service` na VPS e usa a porta TCP 8765. Para conectar pelo terminal:

```sh
python termchat.py chat --host chat.rittech.com.br --port 8765
```

Os arquivos da unidade systemd e do hook de renovação do certificado estão em `deploy/`. Na VPS, verifique o serviço com `systemctl status termchat.service` e os logs com `journalctl -u termchat.service -n 50 --no-pager`.

Esta primeira versão não tem mensagens offline, histórico, busca de usuários ou criptografia de ponta a ponta. A VPS consegue ler as mensagens durante a retransmissão. Não compartilhe `identity.json` nem inclua o banco de dados e a chave TLS no repositório.

## Testes

```sh
python -m unittest discover -s tests -v
```
