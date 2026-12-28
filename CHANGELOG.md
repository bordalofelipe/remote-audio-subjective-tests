# Changelog

O que muda em cada versão do programa. Cada mudança acrescenta sua linha em "Não lançado"; ao publicar, essa seção recebe o número da versão (ver "Publicar uma versão" no README).

## Não lançado

## v1.0.3 (2026-12-28)

### Corrigido
- Na escala `continuous`, o `\n` nos rótulos (`labels` e `borderLabels`) agora quebra a linha. Antes era ignorado, e um rótulo longo na ponta da escala podia ser cortado em telas estreitas.
- Na escala `discrete`, o `\n` nos rótulos também quebra a linha, e os botões ficam todos com a mesma altura.
- Um `\n` no rótulo escolhido é gravado como espaço no CSV e no JSON. Antes ia para dentro da célula do CSV.

## v1.0.2 (2026-12-17)

### Corrigido
- Na escala `direction` com `pairs`, arrastar a elevação podia mudar o azimute já marcado: passar pelo topo (90°) trocava trás por frente. Agora a interface lembra onde o participante tocou.
- Com `pairs`, tocar numa das figuras não mostra mais um ponto na outra antes de ela ser tocada.

## v1.0.1 (2026-12-17)

### Corrigido
- `hostApi` sem `device` era ignorado, e o som saía pela saída padrão do Windows. Agora usa a saída padrão da API pedida.
- Uma API que não existe no computador, ou um `device` por número que é de outra API, agora gera um erro claro.
- A saída por WASAPI, compartilhada ou exclusiva, dava erro ao tocar.
- A saída por ASIO não funcionava.

O WASAPI exclusivo e o ASIO foram testados com uma Alesis MultiMix 8 USB 2.0 (driver 2.9.64) e com uma placa Realtek.

## v1.0.0 (2026-12-16)

Primeira versão. O computador toca o áudio do teste e um tablet, celular ou outro navegador controla tudo pela rede local.

### Como usar
- Baixe o `.zip` abaixo, descompacte e dê dois cliques em `RemoteAudioTest.exe`. Não é preciso instalar o Python.
- As instruções completas estão no `README.md`, dentro do pacote.

### O que o programa faz
- **Configs do [web-audio-subjective-tests](https://github.com/pedrohlopes/web-audio-subjective-tests):** lê o mesmo `subjective_test_config.json`, com as escalas `discrete`, `dropdown` e `continuous`.
- **Testes de localização:** a escala `direction` registra azimute e elevação, ou só um dos dois.
- **Reprodução:** o programa não reamostra o arquivo nem aplica rampas no início e no fim. A saída, os canais e a API de áudio são escolhidos na config.
- **Desenho do teste:** ordem aleatória, repetições, uma página por sinal, limite de reproduções e obrigação de ouvir antes de responder.
- **Retomada:** um teste interrompido continua de onde parou, mesmo em outro dispositivo ou depois de reiniciar o programa.
- **Resultados:** cada sessão gera um CSV pronto para análise e um JSON com o registro completo. O formato é diferente do CSV do projeto original.
- **Tablets antigos:** testado em um Nexus 7 com Android 7.1 (Chrome 88).

### Limitações conhecidas
- Um teste por vez: dois tablets usando o programa ao mesmo tempo interrompem o som um do outro.
- AAC, M4A, WMA e Opus não são aceitos. Converta para WAV ou FLAC.
- As saídas por WASAPI e por ASIO não funcionam nesta versão, e `hostApi` sem `device` é ignorado. Corrigido na v1.0.1.
