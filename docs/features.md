# Features

Este documento explica a feature da tela de finalização de corrida indo detalhe a detalhe do funcionamento desse bloco

### Final da Corrida Detecção

Ao finalizar a corrida irá aparecer essa tela

![Alt text](Captura de tela 2026-06-04 231330.png)

Com base nessa imagem, analisamos algumas informações importantes

1.posição do jogador
2.Nome da pista
3.Nome do carro
4.Classe do carro
5.Númeração da classe
6.Tempo final

Vou passar bloco por bloco do funcionamento dessa feature

#### Posição do Jogador

Na imagem abaixo está localizado o bloco de posição do jogador

![Alt text](posicao.png)

Nela pode ser analisado que possuimos 12 posições e ao lado dela tem um icone, os vencedores recebem um troféu de acordo com sua posição caso seja entre o 1 e o 3, caso contrario recebe um icone de bandeira quadriculada

Na imagem temos um exemplo de vitorioso com trofeu de 1 lugar e um jogador que não venceu

![Alt text](vencedor.png)
![Alt text](nao_vencedor.png)


#### Nome da Pista

Na imagem abaixo está localizado o bloco de nome da pista

![Alt text](pista.png)

Ele fica posicionado acima da tabela de classificação e sempre está com um bloco preto com opacidade, sempre possui o nome da pista

#### Nome do Jogador

Na imagem abaixo está localizado o bloco de nome do jogador

![Alt text](jogador.png)

Nele é escrito o nome do jogador da coluna posição, ele segue a ordem de acordo com a posição então o primeiro nome é do que ficou em 1 e o último do que ficou em 12. Ele sempre está em um bloco abaixo do nome da coluna Piloto que fica logo abaixo do nome da pista

#### Nome do Carro

Na imagem abaixo está localizado o bloco de nome do carro

![Alt text](carro.png)

Nele é escrito o nome do carro da coluna posição, ele segue a ordem de acordo com a posição então o primeiro nome é do que ficou em 1 e o último do que ficou em 12. Ele sempre está em um bloco abaixo do nome da coluna Carro. 

#### Classe do Carro

Na imagem abaixo está localizado o bloco de classe do carro

![Alt text](classe.png)

Nele é escrito a classe do carro da coluna posição, ele sempre segue a ordem de acordo com a posição então o primeiro nome é do que ficou em 1 e o último do que ficou em 12. Ele sempre está em um bloco abaixo do nome da coluna Classe. Ele sempre fica com um bloco de cor atrás dele uma cor de destaque e pode ser entre:

- Classe D (PI 100 - 500)
- Classe C (PI 501 - 600)
- Classe B (PI 601 - 700)
- Classe A (PI 701 - 800)
- Classe S1 (PI 801 - 900)
- Classe S2 (PI 901 - 999)
- Classe X (PI 999+)

#### Numeração da Classe

Na imagem abaixo está localizado o bloco de número da classe do carro

![Alt text](classe.png)

Ele sempre estará posicionado ao lado da classe do carro, enquanto a classe tem letra ele tem apenas número, podendo ser de 100 a 999

#### Tempo Final

Na imagem abaixo está localizado o bloco de tempo final do carro

![Alt text](tempo.png)

Ela é localizada sempre abaixo da coluna Tempo e segue a mesma padronização dos anteriores e sempre segue o padrão

MM:SS,ms

Onde o MM são os minutos, exemplo: 01, 10, 50

Onde o SS são os segundos, exemplo: 55, 23, 48

Onde o ms são os milissegundos, exemplo: 785, 256, 120

porém também possuimos corridas que tem voltas, e nele o padrão é:

Volta: MM:SS,ms

Onde a volta é a quantidade de voltas, exemplo: 01, 10, 50

Onde o MM são os minutos, exemplo: 01, 10, 50

Onde o SS são os segundos, exemplo: 55, 23, 48

Onde o ms são os milissegundos, exemplo: 785, 256, 120

![Alt text](volta.png)
