# Plano de implementação — Qual é a música?

## Objetivo

Construir um jogo presencial em que cada participante usa o navegador do
celular, enquanto um notebook na mesma rede Wi-Fi hospeda o servidor, coordena
as rodadas e reproduz as faixas no Spotify.

## Princípios e proposta técnica inicial

- O servidor no notebook é a fonte oficial do estado do jogo.
- Os celulares enviam comandos e recebem atualizações em tempo real; nenhuma
  tela deve depender de atualização manual.
- A reprodução continua centralizada no Spotify Connect do notebook, conforme
  validado no POC.
- O jogo deve funcionar na rede local. A integração Spotify ainda precisa de
  internet.
- Proposta para avaliar na primeira entrega: manter Python, migrar o servidor
  do POC para uma aplicação estruturada com WebSockets e usar SQLite somente
  se for necessário recuperar uma partida após reiniciar o servidor. A escolha
  final de framework e persistência fica para a etapa inicial.

## Entregas intermediárias

### 0. Fechar regras e decisões de produto

- Responder as dúvidas listadas no fim deste documento.
- Definir o que o organizador pode fazer e quais ações cabem ao líder.
- Confirmar o fluxo e os estados de uma rodada.

**Pronto quando:** as regras não tiverem ambiguidades que alterem o modelo de
estado, a interface ou a pontuação.

### 1. Preparar a base do projeto

- Preservar o POC funcional como referência.
- Separar a integração Spotify do estado e das regras do jogo.
- Definir configuração, logs, tratamento de erros e testes automatizados.
- Registrar como iniciar o servidor no Windows e conectar celulares na rede.

**Pronto quando:** o servidor iniciar de forma reproduzível e os testes básicos
rodarem em uma instalação limpa.

### 2. Criar sala e conectar jogadores

- Criar uma partida no notebook e gerar um código ou QR code de entrada.
- Permitir que cada celular entre pelo navegador e informe seu nome.
- Mostrar lista de participantes e permitir ao organizador iniciar a coleta de
  músicas.
- Tratar nomes duplicados, saída e reconexão de um celular.

**Pronto quando:** vários celulares entrarem na mesma sala e todos virem a
mesma lista de participantes.

### 3. Receber e validar as músicas

- Permitir envio do número configurado de links por jogador (padrão: cinco).
- Validar que o link corresponde a uma faixa Spotify compatível com o POC.
- Associar cada faixa ao jogador que a enviou.
- Mostrar progresso de envio sem revelar as respostas aos jogadores.
- Impedir alterações após o organizador fechar a coleta.

**Pronto quando:** o organizador puder fechar a coleta e o servidor tiver as
faixas e seus autores sem duplicar envios acidentalmente.

### 4. Montar a ordem e escolher o líder

- Embaralhar as faixas no servidor uma única vez por partida.
- Manter a associação faixa–autor durante toda a partida.
- Definir como líder da rodada o autor da faixa escolhida.
- Excluir o líder da disputa de palpites daquela rodada.
- Informar a próxima rodada a todos os celulares.

**Pronto quando:** cada faixa tocar no máximo uma vez, exceto quando uma regra
explícita de repetição for aplicada, e o líder correto for mostrado.

### 5. Integrar rodada, líder e reprodução

- Apresentar uma tela de líder diferente da tela dos demais jogadores.
- Permitir ao líder iniciar/reiniciar a reprodução e encerrar a rodada,
  conforme as regras aprovadas.
- Enviar a URI da faixa ao dispositivo Spotify Connect do notebook usando a
  integração validada no POC.
- Tratar faixa indisponível, dispositivo desconectado, autorização expirada e
  perda de Wi-Fi sem avançar silenciosamente o jogo.

**Pronto quando:** comandos feitos no celular do líder controlarem o Spotify
do notebook, e falhas forem exibidas de forma clara a quem pode agir.

### 6. Implementar palpites, desistências e fila

- Exibir os botões de adivinhar e desistir aos jogadores elegíveis.
- Registrar a ordem dos palpites no servidor pela chegada dos comandos.
- Impedir palpites duplicados e excluir o líder da fila.
- Mostrar a fila e os desistentes a todos, inclusive ao líder.
- Aplicar a regra de reinício da música sem apagar indevidamente as ações já
  feitas.

**Pronto quando:** dois ou mais celulares produzirem a mesma ordem oficial em
todas as telas e as regras de elegibilidade forem respeitadas.

### 7. Apurar respostas e calcular pontos

- Ao encerrar a rodada, permitir selecionar quem acertou o cantor e quem
  acertou o título, incluindo “ninguém”.
- Mostrar pontuação da rodada e placar acumulado.
- Usar valores configuráveis: padrão de um ponto por cantor, um por título e
  três por ambos, depois de esclarecer se “ambos” é pontuação total ou soma.
- Garantir que o placar seja atualizado uma única vez por rodada.

**Pronto quando:** os resultados forem iguais em todas as telas e repetição ou
reenvio da confirmação não duplicar pontos.

### 8. Fechar partida e exibir resultado final

- Avançar automaticamente após a apuração.
- Encerrar quando todas as faixas tiverem sido usadas ou quando o organizador
  cancelar a partida.
- Exibir pontuação final, vencedores e empates.
- Oferecer uma forma simples de iniciar uma nova partida.

**Pronto quando:** a partida terminar no momento correto e o placar final
corresponder à soma das rodadas.

### 9. Robustez e experiência presencial

- Testar em navegadores móveis e em diferentes tamanhos de tela.
- Testar reconexão, recarregamento, latência e desconexão do notebook.
- Evitar que botões sejam enviados duas vezes por toque repetido.
- Mostrar o endereço local do servidor e orientar sobre firewall e Wi-Fi.
- Fazer uma partida completa de teste com vários celulares.

**Pronto quando:** uma partida completa puder ser conduzida sem intervenção
técnica fora dos controles previstos na interface.

## Dúvidas em aberto

1. **Participação do organizador:** o organizador joga e tenta adivinhar? Se
   sim, usa o notebook ou entra também pelo próprio celular?
2. **Autoridade na rodada:** o líder inicia/reinicia e encerra a rodada, ou só
   controla a música e o organizador confirma o fim?
3. **Tentativas:** quem aperta “adivinhar” ganha uma tentativa única? Se errar,
   o próximo da fila tenta automaticamente? Há limite de tempo para responder?
4. **Palpites simultâneos:** a ordem do servidor é suficiente para decidir
   quem foi primeiro?
5. **Desistência:** desistir remove o jogador apenas da rodada atual? Pode
   voltar após a música ser reiniciada?
6. **Pontuação:** “ambos” vale três pontos no total ou três além dos pontos de
   cantor e título? Cantor e título podem ser atribuídos a pessoas diferentes?
7. **Apuração:** quem escolhe os jogadores que acertaram — organizador,
   líder, ou ambos? O líder conhece a faixa porque foi quem a enviou; isso é
   aceitável para a apuração?
8. **Envio de faixas:** o número de faixas é configurável por partida? Jogadores
   podem enviar mais tarde, editar ou remover faixas antes do início?
9. **Links repetidos:** faixas duplicadas são permitidas? Se uma mesma faixa
   for enviada por duas pessoas, quem será o líder?
10. **Falha de faixa:** o que fazer se o Spotify não conseguir reproduzir uma
    faixa — pular, tentar novamente ou cancelar a partida?
11. **Tamanho da partida:** existe um mínimo ou máximo desejado de jogadores?
12. **Persistência:** é necessário recuperar a partida se o notebook ou o
    servidor reiniciar, ou basta manter os dados enquanto o processo estiver
    rodando?
13. **Privacidade da resposta:** o título/artista pode aparecer no notebook
    durante a rodada? Deve ser ocultado também da interface do líder?
14. **Encerramento antecipado:** o organizador pode cancelar uma partida em
    andamento? Deve haver pausa geral?

As respostas podem ser decididas etapa por etapa; não é necessário resolver
todas antes da primeira entrega.
