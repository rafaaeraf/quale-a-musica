# Plano de implementação — Qualé a Música?

## Objetivo

Construir um jogo presencial em que cada participante usa o navegador do
próprio celular, enquanto um computador na mesma rede Wi-Fi hospeda o servidor e
reproduz as faixas no Spotify. A pessoa que configura e inicia o jogo no
computador também participa pelo celular; durante a partida não há papel de
organizador, somente o líder diferente em cada rodada.

## Princípios e proposta técnica inicial

- O servidor no computador é a fonte oficial do estado do jogo.
- Os celulares enviam comandos e recebem atualizações em tempo real; nenhuma
  tela deve depender de atualização manual.
- A reprodução continua centralizada no Spotify Connect do computador, conforme
  validado no POC.
- O jogo deve funcionar na rede local. A integração Spotify ainda precisa de
  internet.
- O estado da partida precisa durar apenas enquanto o servidor estiver
  executando; recuperação após reinício e persistência em banco não são
  requisitos da primeira versão.
- O servidor usa FastAPI com Uvicorn e WebSockets para as atualizações em
  tempo real.
- O POC existente continua como referência de reprodução; a integração será
  separada das regras do jogo.

## Entregas intermediárias

### 0. Fechar regras e decisões de produto — concluída

- As regras de produto foram respondidas e consolidadas na seção
  **Decisões confirmadas**.
- Definir apenas as escolhas técnicas de implementação necessárias para a
  primeira entrega.

**Pronto quando:** as decisões abaixo estiverem representadas no modelo de
estado e nas telas; escolhas técnicas não precisam bloquear o início.

### 1. Preparar a base do projeto — concluída

- Preservar o POC funcional como referência.
- Separar a integração Spotify do estado e das regras do jogo.
- Definir configuração, logs, tratamento de erros e testes automatizados.
- Registrar como iniciar o servidor no Windows e conectar celulares na rede.
- Manter os dados da partida em memória, sem recuperação após reiniciar.
- Usar um ambiente virtual local e dependências declaradas no `pyproject.toml`.
- Executar com FastAPI/Uvicorn; usar WebSockets para sincronizar as telas.
- Expor uma verificação de saúde e configurar a quantidade padrão de músicas
  para cinco por jogador.

**Pronto quando:** o servidor iniciar de forma reproduzível e os testes básicos
rodarem em uma instalação limpa.

### 2. Criar sala e conectar jogadores — concluída

- Criar uma partida no computador e gerar QR code de entrada.
- Permitir que cada celular entre pelo navegador e informe seu nome.
- No computador, permitir configurar quantas músicas cada jogador deve enviar.
- Mostrar no computador os jogadores conectados e quantas músicas cada um já
  enviou.
- Permitir iniciar a partida no computador depois que todos tiverem enviado a
  quantidade configurada.
- Após o início, todos os participantes, inclusive quem iniciou a partida,
  jogam pelo celular; não existe papel permanente de organizador.
- Rejeitar nomes duplicados e recuperar sessões válidas após reconexão. Se o
  servidor reiniciar, descartar a sessão antiga e permitir que o jogador entre
  novamente.
- Restringir configuração e início ao navegador local do computador; apresentar
  o endereço privado da rede e um QR code que abre `/play`.

**Pronto quando:** vários celulares entrarem na mesma sala e todos virem a
mesma lista de participantes. Validado com dois jogadores no navegador.

### 3. Receber e validar as músicas — concluída

- Permitir o envio da quantidade configurada de links por jogador (padrão:
  cinco).
- Validar o formato do link ou URI de faixa Spotify compatível com o POC.
- Associar cada faixa ao jogador que a enviou.
- Mostrar progresso de envio sem revelar as respostas aos jogadores.
- Não permitir envio acima do limite configurado; cada envio aceito permanece
  na partida. Links duplicados representam envios separados.
- Bloquear a alteração da quantidade depois do primeiro envio e habilitar o
  início apenas quando houver pelo menos dois jogadores e todos completarem.
- O servidor valida o formato e o identificador do link, mas ainda não consulta
  a API do Spotify para confirmar existência ou disponibilidade da faixa.

**Pronto quando:** o servidor guardar as faixas e seus autores sem revelar os
links no estado público, e o computador puder iniciar após todos completarem.
Validado por testes e pelo fluxo de navegador.

### 4. Montar a ordem e escolher o líder — concluída

- Embaralhar as faixas no servidor uma única vez por partida.
- Manter a associação faixa–autor durante toda a partida.
- Definir como líder da rodada o autor da faixa escolhida. A primeira faixa e
  seu líder já são definidos ao iniciar a partida.
- Excluir o líder da disputa de palpites daquela rodada.
- Informar a liderança inicial a todos os celulares e no computador.
- Avançar pelas faixas restantes e escolher o líder de cada rodada seguinte.
  **Concluído:** a apuração leva à próxima faixa e atualiza o líder em todas as
  telas.
- Permitir faixas duplicadas; cada envio é uma rodada independente e seu
  remetente será o líder daquela rodada.

**Pronto quando:** cada envio aparecer uma vez na ordem sorteada e o líder
correspondente a cada rodada for mostrado. Playlist embaralhada, associação
faixa–remetente e mudança de líder entre rodadas foram implementadas.

### 5. Integrar rodada, líder e reprodução — concluída para a primeira rodada

- Apresentar uma tela de líder diferente da tela dos demais jogadores.
- Mostrar artista e faixa somente na tela do líder para consulta.
- Permitir ao líder iniciar a faixa, retomar do ponto pausado sem reiniciar e
  encerrar a primeira rodada; o encerramento pausa somente se a faixa ainda
  estiver tocando.
- Consultar o estado de reprodução do Spotify para desabilitar “Retomar música”
  enquanto a faixa estiver tocando; manter “Fim da rodada” disponível durante
  a rodada.
- Fazer do líder a única pessoa que registra quem pontuou ao fim da rodada.
  Ele não participa dos palpites nem recebe pontos nessa rodada.
- Enviar a URI da faixa ao dispositivo Spotify Connect do computador usando a
  integração validada no POC. OAuth usa Authorization Code com PKCE; o
  dispositivo controlável de computador é selecionado no painel do computador.
- Configurar o Spotify Client ID no painel local e persistir em
  `.spotify_client_id`, ignorado pelo Git; aceitar variável de ambiente como
  alternativa. Alterar o Client ID invalida a autorização e o dispositivo
  selecionado anteriormente.
- Configurar no app Spotify o Redirect URI
  `http://127.0.0.1:8000/spotify/callback`; manter também o URI do POC.
- Tratar faixa indisponível, dispositivo desconectado, autorização expirada e
  perda de Wi-Fi sem avançar silenciosamente o jogo.
- Se a faixa não tocar, permitir ao líder encerrar a rodada, marcar “ninguém”
  para artista e título e seguir para a próxima.

**Pronto quando:** comandos feitos no celular do líder controlarem o Spotify
do computador, e toda falha puder ser tratada pelo líder sem travar a partida.
A autorização, seleção do dispositivo, controles de iniciar/retomar/encerrar e
consulta do estado de reprodução para a rodada estão implementados. A
apuração também está implementada na etapa 7.

### 6. Implementar palpites, desistências e fila — concluída

- Exibir os botões de adivinhar e desistir aos jogadores elegíveis.
- Registrar a ordem dos palpites no servidor pela chegada dos comandos.
- Mostrar a todos, inclusive ao líder, a fila de quem apertou “adivinhar”, os
  desistentes e quem ainda não fez nada.
- Pausar a música no primeiro palpite recebido enquanto ela está tocando;
  liberar “Retomar música” para o líder quando a pausa for detectada.
- Registrar e transmitir o palpite antes do comando Spotify; manter o palpite
  mesmo se a pausa falhar e mostrar o erro ao jogador.
- Ao desistir, marcar o jogador como desistente desta rodada. Se depois apertar
  “adivinhar”, removê-lo da lista de desistentes e incluí-lo na fila de
  palpites.
- Não arbitrar respostas nem controlar tentativas; os jogadores conduzem os
  palpites presencialmente. O servidor só registra e mostra as ações.
- Excluir o líder da disputa e desses controles de jogador.

**Pronto quando:** dois ou mais celulares produzirem a mesma ordem oficial em
todas as telas e as três situações (aguardando, tentando adivinhar e
desistente) forem atualizadas em tempo real. A fila ordenada, desistência
reversível e atualização em tempo real estão implementadas; o líder também
acompanha os três estados.

### 7. Apurar respostas e calcular pontos — concluída

- Ao encerrar a rodada, permitir selecionar quem acertou o artista e quem
  acertou o título, incluindo “ninguém”. **Concluído.**
- Mostrar pontuação da rodada e placar acumulado. **Concluído.**
- Permitir que jogadores diferentes recebam os pontos de artista e de título.
  **Concluído.**
- Aplicar pontuação configurável antes do primeiro envio: padrão de um ponto
  por artista, um por título e três pontos no total quando a mesma pessoa acerta
  ambos. **Concluído.**
- Permitir ao líder fazer a apuração; o líder não pode ser selecionado como
  pontuador na própria rodada. **Concluído.**
- Garantir que o placar seja atualizado uma única vez por rodada. **Concluído.**

**Pronto quando:** os resultados forem iguais em todas as telas e repetição ou
reenvio da confirmação não duplicar pontos. O líder confirma a apuração uma
vez; resultados e placar são transmitidos em tempo real, e reenvios são
rejeitados sem alterar a pontuação.

### 8. Fechar partida e exibir resultado final — concluída

- Avançar automaticamente após a apuração. **Concluído.**
- Encerrar quando todas as faixas tiverem sido usadas ou quando a pessoa que
  iniciou o jogo encerrar a partida no computador entre rodadas, antes do início
  da música. **Concluído.**
- Exibir pontuação final, vencedores e empates. **Concluído.**
- Oferecer uma forma simples de iniciar uma nova partida. **Concluído:** o
  painel do computador pede confirmação e cria uma sala vazia.
- Ao encerrar antecipadamente, manter os pontos já conquistados e exibir os
  vencedores como no encerramento normal. **Concluído.**
- Ao criar outra sala, limpar jogadores, músicas, placar e configurações da
  partida; manter a autorização Spotify e o dispositivo selecionado. Os
  celulares precisam entrar novamente com os nomes. **Concluído.**

**Pronto quando:** a partida terminar normalmente ou for encerrada
antecipadamente, e o placar final corresponder à soma das rodadas. A
progressão automática, encerramento antecipado, placar final e criação de uma
nova sala estão implementados.

### 9. Robustez e experiência presencial

- No painel e nos celulares, consolidar a lista de jogadores, a ordem de
  palpites, desistências e placar em uma tabela compartilhada, com jogadores
  ativos primeiro, aguardando em seguida e desistentes por último.
  **Concluído.**
- Ocultar a mensagem de entrada e o progresso de envio após o início; manter
  visíveis, mas desabilitados, os botões de palpite dos não líderes quando a
  rodada não estiver aceitando palpites. **Concluído.**
- Testar em navegadores móveis e em diferentes tamanhos de tela.
- Testar reconexão, recarregamento, latência e desconexão do computador.
- Evitar que botões sejam enviados duas vezes por toque repetido.
- Mostrar o endereço local do servidor e orientar sobre firewall e Wi-Fi.
- Fazer uma partida completa de teste com vários celulares.
- Exigir pelo menos dois jogadores e não impor limite máximo na primeira
  versão.

**Pronto quando:** uma partida completa puder ser conduzida sem intervenção
técnica fora dos controles previstos na interface.

## Decisões confirmadas

- **Nome:** o jogo é chamado **Qualé a Música?**
- **Papéis:** todos entram e jogam pelo próprio celular. A pessoa que inicia a
  partida configura o servidor no computador e também joga; ela não mantém
  privilégios de organizador depois de iniciar.
- **Configuração e início:** no computador, configurar opções da partida e a
  quantidade de músicas por jogador, acompanhar nomes e progresso de envio e
  iniciar quando todos completarem o envio.
- **Líder:** o remetente da faixa da rodada. Pode ver artista/título, iniciar ou
  reiniciar a reprodução, encerrar a rodada e atribuir quem pontuou. Não pode
  palpitar nem pontuar nessa rodada.
- **Palpites:** o servidor registra a ordem de chegada dos botões “adivinhar”,
  quem desistiu e quem ainda não fez nada. Os jogadores controlam os palpites
  presencialmente; o servidor não arbitra tentativas ou respostas. Quem
  desistiu pode apertar “adivinhar” depois e retornar à fila.
- **Pontuação:** artista e título podem ser atribuídos a jogadores diferentes.
  O acerto de apenas um vale um ponto; o acerto dos dois pela mesma pessoa vale
  três pontos no total.
- **Músicas:** número por jogador configurável no início. Não há envio tardio,
  edição ou remoção. Links repetidos são aceitos como rodadas independentes.
- **Erro de reprodução:** o líder encerra a rodada sem atribuir pontos por
  artista ou título, e o jogo segue.
- **Partida:** mínimo de dois jogadores, sem máximo definido. Pode ser
  encerrada no computador entre rodadas; o placar atual determina os vencedores.
- **Persistência e metadados:** não é necessário recuperar a partida após
  reiniciar o servidor. Artista/título devem aparecer para o líder; podem
  aparecer no computador, embora seja preferível não exibi-los ali.

Não há dúvidas de regra de produto pendentes. As escolhas técnicas que
aparecerem serão documentadas na entrega correspondente.
