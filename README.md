# Qual é a música?

Jogo presencial de adivinhação musical. Todos os jogadores usam seus próprios
celulares, inclusive quem configura e inicia a partida. Um notebook na mesma
rede Wi-Fi hospeda o servidor, permite configurar/iniciar o jogo e toca as
faixas pelo Spotify.

Depois que a partida começa, não há organizador com privilégios especiais: o
autor da música da rodada é o líder, que controla a rodada e registra quem
pontuou.

## Estado atual

O POC de reprodução foi validado: um link enviado pelo celular iniciou a música
no Spotify do notebook. Os arquivos do POC estão identificados com o sufixo
`_poc`.

A primeira versão do servidor já oferece a tela de configuração no notebook,
QR code para entrar, configuração da quantidade de músicas por jogador,
entrada de jogadores e envio de links pelo celular, com progresso atualizado
em tempo real. As opções e o início da partida só podem ser acionados na tela
local do notebook. O controle das rodadas e a reprodução integrada ao jogo
ainda serão implementados nas próximas entregas.

- [Plano de implementação](IMPLEMENTATION_PLAN.md)
- [Instruções do POC Spotify](README_POC.md)

## Próximos passos

As decisões de produto já estão registradas no
[plano de implementação](IMPLEMENTATION_PLAN.md). Vamos desenvolver por
entregas pequenas; o POC fica como referência funcional da reprodução pelo
Spotify.

## Executar localmente

No PowerShell:

```powershell
Set-Location C:\quale_a_musica
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[test]"
.\.venv\Scripts\python.exe -m quale_a_musica.app
```

Abra `http://127.0.0.1:8000/` no notebook. O terminal informa o endereço `/play`
para os celulares na mesma rede Wi-Fi. Permita o acesso do Python na rede
privada pelo Windows Firewall, se solicitado.

Rode os testes com:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```
