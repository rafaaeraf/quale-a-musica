# Qualé a Música? 🎵

Jogo presencial de adivinhação musical. Todos os jogadores usam seus próprios
celulares, inclusive quem configura e inicia a partida. Um computador na mesma
rede Wi-Fi hospeda o servidor, permite configurar/iniciar o jogo e toca as
faixas pelo Spotify.

Depois que a partida começa, não há organizador com privilégios especiais: o
autor da música da rodada é o líder, que controla a rodada e registra quem
pontuou.

## Estado atual

O POC de reprodução foi validado: um link enviado pelo celular iniciou a música
no Spotify do computador. Os arquivos do POC estão identificados com o sufixo
`_poc`.

A primeira versão do servidor já oferece a tela de configuração no computador,
QR code para entrar, configuração da quantidade de músicas por jogador,
entrada de jogadores e envio de links pelo celular, com progresso atualizado
em tempo real. Antes do início, cada jogador pode conferir em uma tabela o
artista e o nome das próprias músicas enviadas e remover uma faixa para
corrigir a seleção. O envio só é liberado depois que o computador confirma as
regras da partida, a conexão Spotify e o dispositivo de reprodução. O computador
também conecta a conta Spotify e seleciona o dispositivo Spotify que tocará a
faixa. O líder da rodada vê os dados da música no celular, controla a
reprodução, acompanha a fila de palpites e apura quem acertou artista e título.
Depois da apuração, o jogo avança para a próxima faixa e, ao terminar a
playlist, mostra os pontos e vencedores. O placar é compartilhado em tempo real.
Antes do primeiro envio de música, o painel do computador permite configurar os
pontos para artista, título e acerto de ambos pela mesma pessoa.
Também é possível configurar se cada música começa do início ou em um ponto
aleatório da primeira metade de sua duração.
O painel e os celulares compartilham uma tabela de jogadores com conexão,
ordem dos palpites, desistência e pontuação; durante a coleta ela também mostra
o progresso de envio das músicas. Após o início da partida, as mensagens de
entrada e progresso de envio somem, e os botões de palpite ficam visíveis mas
desabilitados fora da janela de palpites.
Os comandos de tocar, retomar e pausar tratam uma resposta HTTP de sucesso como
sucesso sem exigir corpo JSON; o Spotify pode retornar texto mesmo quando a
ação foi executada.
O painel do computador permite encerrar a partida entre rodadas, preservando o
placar, e iniciar uma nova sala. Uma nova sala limpa jogadores, músicas,
pontuação e configurações da partida; os celulares precisam entrar novamente.
A autorização Spotify e o dispositivo selecionado são mantidos.

- [Plano de implementação](IMPLEMENTATION_PLAN.md)
- [Instruções do POC Spotify](README_POC.md)

## Executar localmente

No Spotify Developer Dashboard, adicione este Redirect URI ao mesmo app usado
pelo POC:

`http://127.0.0.1:8000/spotify/callback`

Mantenha também o Redirect URI do POC (`http://127.0.0.1:8765/callback`).
O servidor principal usa Authorization Code com PKCE e não precisa de Client
Secret. Ao abrir o painel no computador, informe o Client ID na seção “Spotify”
e salve. Ele será gravado em `.spotify_client_id` na pasta do projeto, arquivo
ignorado pelo Git e não enviado aos celulares. Como alternativa para execução
sem interface, o servidor ainda aceita `SPOTIFY_CLIENT_ID` como variável de
ambiente; um valor salvo no arquivo tem precedência.

```powershell
Set-Location C:\quale_a_musica
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[test]"
.\.venv\Scripts\python.exe -m quale_a_musica.app
```

Abra `http://127.0.0.1:8000/` no computador, salve o Client ID, conecte o Spotify
e selecione o dispositivo de computador. Depois use o QR code para os celulares
na mesma rede Wi-Fi. Permita o acesso do Python na rede privada pelo Windows
Firewall, se solicitado. Os logs do servidor são gravados em
`quale_a_musica.log` na pasta atual de onde o comando foi executado; o arquivo
é limpo quando o servidor inicia. O terminal mostra apenas os endereços de
acesso e a instrução para encerrar o servidor.

Rode os testes com:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```
