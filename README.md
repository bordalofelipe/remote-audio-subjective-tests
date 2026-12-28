# Remote Audio Subjective Tests

Interface para testes subjetivos de áudio na qual **o computador toca o áudio** e **um tablet (ou celular) controla o teste** pela rede local.

É baseada no [web-audio-subjective-tests](https://github.com/pedrohlopes/web-audio-subjective-tests) e lê o mesmo `subjective_test_config.json`. Há uma diferença importante: o navegador do tablet não recebe nem toca os áudios. Ele só manda comandos (tocar, pausar, mudar a posição) para um servidor que roda no computador, e o som sai pela placa de som do PC.

Além do formato original, a interface oferece:
- escala **`direction`** (azimute + elevação) para testes de localização;
- ordem aleatória e repetições;
- ID do participante e resultados salvos no computador;
- escolha do dispositivo de áudio.

---

## Uso rápido (versão empacotada, sem Python)

1. Baixe o `.zip` da versão mais recente em [Releases](https://github.com/bordalofelipe/remote-audio-subjective-tests/releases) e descompacte. Como o `.exe` não é assinado, o Windows pode mostrar um aviso na primeira vez: clique em **Mais informações → Executar assim mesmo**.
2. Edite `subjective_test_config.json` e coloque seus áudios em `test_signals/` (ou em outra pasta referenciada pela config).
3. Dê dois cliques em `RemoteAudioTest.exe`. A janela mostra os endereços do teste:
   ```
    Abra o teste no navegador:

      Local:  http://localhost:8000
      Rede:   http://192.168.0.15:8000
   ```
   - **Rede:** abra esse endereço no tablet ou em outro dispositivo na mesma rede.
   - **Local:** abra esse endereço no navegador deste computador.

   Nos dois casos **o áudio sai pelo computador**: o navegador só controla o teste.
4. Na primeira execução o **Firewall do Windows** pede permissão. Marque **Redes privadas** e permita. Se o tablet não conectar, confirme que a rede Wi-Fi do PC está como *Privada* (Configurações → Rede → propriedades da rede).

Os resultados ficam em `results/`, ao lado do `.exe`. Para encerrar, use Ctrl+C ou feche a janela.

**Uma config por vez.** O programa usa o arquivo `.json` de configuração que estiver na pasta dele, seja qual for o nome. Se houver mais de um, ele avisa quais encontrou: deixe na pasta só a config do teste atual.

**Opções.** As opções de execução ficam na própria config (seções `server` e `audio`, ver abaixo), então o duplo clique basta. A linha de comando continua disponível e tem prioridade sobre a config:

```
RemoteAudioTest.exe --list-devices                 lista as saídas de áudio
RemoteAudioTest.exe --config outra_pasta\teste.json
RemoteAudioTest.exe --device "Focusrite"           escolhe a saída (índice ou parte do nome)
RemoteAudioTest.exe --device "Focusrite" --host-api WASAPI   escolhe também a API de áudio
RemoteAudioTest.exe --port 8080
RemoteAudioTest.exe --results D:\resultados
```

**Retomar um teste interrompido.** Digite o mesmo ID do participante na tela inicial: se houver um teste pela metade, a página mostra quantas questões foram respondidas e oferece **Continuar de onde parou** ou **Começar de novo**. Funciona mesmo depois de reiniciar o programa, em outro tablet ou com outro endereço de rede, porque a sessão é lida dos arquivos em `results/`. A ordem sorteada, as respostas e o contador de reproduções são mantidos. Só vale para o mesmo teste: se `questions` mudar na config, a sessão antiga não é oferecida.

**Uma cópia por vez.** Se o programa já estiver aberto, uma segunda cópia avisa que a porta está em uso, em vez de dividir as conexões com a primeira.

---

## Configuração

Todos os campos do projeto original continuam valendo:

| Campo | Significado |
|---|---|
| `homeInfo` | `title`, `message`, `buttonText` |
| `questions[]` | `name`, `description`, `id` |
| estímulos | `references`, `testSignals`, `anchors` |
| `prompts` | textos por estímulo: `"0"`, `"reference0"`, `"anchor0"`… |
| `scale` | `discrete`, `dropdown`, `continuous` |
| flags | `shuffleTestSignals`, `referenceEvaluated`, `anchorEvaluated`, `submitButtonText` |

As chaves no singular `anchor`/`reference`, que o original ignorava, também são aceitas.

Os caminhos dos áudios são relativos à pasta do arquivo de config. Formatos aceitos: WAV, FLAC, OGG, MP3, AIFF, W64 e RF64. AAC, M4A, WMA e Opus não são aceitos: converta para WAV ou FLAC (ex.: `ffmpeg -i som.aac som.wav`). Um estímulo que não é caminho de áudio aparece como texto, como no original.

Na escala `continuous`, só aparece na tela o que estiver em `labels`; os números de `values` não são mostrados. Com um rótulo por valor, cada rótulo fica sobre o seu valor. Com menos rótulos que valores, os valores são os limites das faixas, e cada rótulo fica no centro da sua: 5 rótulos com `"values": [0, 20, 40, 60, 80, 100]` ficam em 10, 30, 50, 70 e 90.

Os rótulos da `continuous` (`labels` e `borderLabels`) não quebram de linha sozinhos: use `\n` para escolher onde quebrar (ex.: `"Maior\ninteligibilidade"`). Em `labels`, o texto continua centralizado no seu valor, então um rótulo longo na ponta da escala pode ser cortado em telas estreitas. Em `borderLabels`, os textos ficam nas pontas e encurtam a linha: quanto mais largos, menor ela fica. Confira no tablet antes do teste.

Na escala `discrete`, o `\n` também quebra a linha, e todos os botões ficam com a mesma altura. Nos resultados, a coluna `label` recebe um espaço no lugar do `\n`.

### Campos novos (todos opcionais)

```jsonc
{
  "server": {
    "port": 8000,               // porta HTTP
    "results": null             // pasta dos resultados (relativa à config); null = results/ ao lado do programa
  },
  "audio": {
    "device": "Focusrite",      // índice ou parte do nome; null = saída padrão
    "hostApi": "WASAPI",        // MME, DirectSound, WASAPI, WDM-KS, ASIO; sem device, usa a saída padrão da API
    "channels": 2,              // canais de saída (2 = par de caixas)
    "channelMap": [1, 2],       // saídas físicas da interface (ex.: [3, 4])
    "exclusive": false,         // WASAPI exclusivo
    "rampMs": 5                 // rampa só ao interromper/retomar (0 = nenhuma); ver "Reprodução de áudio"
  },
  "homeInfo": { "askParticipantId": true, "participantIdLabel": "ID do participante" },
  "finishInfo": { "title": "Obrigado!", "message": "Teste concluído." },
  "randomization": {
    "shuffleQuestions": true,   // embaralha a ordem das páginas
    "repetitions": 2,           // cada questão é repetida N vezes
    "seed": null                // null = sorteada (e salva nos resultados)
  },
  "showProgress": true,         // mostra "Questão 3 de 15" e a barra; sem isso, não aparece, como no original
  "uiText": { "play": "Tocar", "progress": "Questão {current} de {total}" },   // textos da interface
  "questions": [{
    "testSignals": ["test_signals/az30_el0.wav", "test_signals/az90_el0.wav"],   // igual ao original
    "splitTestSignals": true,     // cada sinal de teste vira uma página própria
    "mustPlayBeforeAnswer": true, // a escala só libera depois de tocar o estímulo
    "maxPlays": 3,                // limite de reproduções desde o início (retomar após pausa não conta)
    "repetitions": 3              // sobrescreve randomization.repetitions nesta questão
  }]
}
```

Em testes de localização, ponha a posição no nome do arquivo (ex.: `az30_el0.wav`): é o nome que identifica o sinal nos resultados.

### Escala `direction` (localização)

```jsonc
"scale": {
  "type": "direction",
  "azimuth":   { "range": [-180, 180], "step": 5, "positions": null, "ticks": [-90, 0, 90, 180] },
  "elevation": { "range": [-30, 90],   "step": 5, "positions": [-30, 0, 30, 60, 90], "ticks": null },
  "showValue": false,
  "convention": "ccw",
  "showLoudspeakers": [{ "azimuth": 30, "elevation": 0 }, { "azimuth": -30, "elevation": 0 }],
  "pairs": null,
  "labels": { "front": "Frente", "back": "Trás", "left": "Esq.", "right": "Dir.", "up": "Cima", "down": "Baixo" }
}
```

- **Duas vistas.** O participante toca (ou arrasta) num círculo com a cabeça vista de cima para dar o azimute, e num arco com a cabeça vista de lado para dar a elevação. A resposta só vale com as duas marcadas.
- **Uma vista só.** Para avaliar apenas o azimute (ex.: lateralização com VBAP entre duas caixas), use `"elevation": false`. Para avaliar apenas a elevação, use `"azimuth": false`. A coluna desligada fica vazia no CSV. A vista de elevação só cobre a frente (de −90° a 90°): se os sons puderem parecer vir de trás, mantenha o azimute.
- **`convention`.** Com `"ccw"` (padrão, SOFA/AES69), 0° é a frente, +90° a esquerda e 180° trás. Com `"cw"`, +90° é a direita.
- **`range`.** Para só o semicírculo frontal, use `"range": [-90, 90]`.
- **`step` e `positions`.** Com `positions: null` o ângulo é livre e arredondado ao `step`. Com uma lista, a resposta encaixa na posição mais próxima.
- **`ticks` e `showValue`.** Como na escala `continuous`, nenhum número aparece se a config não pedir, para não influenciar a resposta. `ticks` é a lista de ângulos marcados e numerados na figura. `"showValue": true` mostra embaixo o ângulo escolhido (ex.: `Az 39°`).
- **`labels`.** Textos em volta das figuras. Um texto vazio (`"front": ""`) some da tela.
- **`pairs`.** Lista de `{azimuth, elevation}` permitidos. A resposta encaixa no par mais próximo do que foi tocado, então o ponto de uma figura pode se mover quando a outra é tocada; serve para grades que não combinam todos os azimutes com todas as elevações. Não pode ser usado com `"azimuth": false`; nesse caso, use `elevation.positions`.
- **`showLoudspeakers`.** Desenha as caixas como referência visual. É opcional: omita se isso puder enviesar as respostas.

`examples/spatial_test_config.json` é um teste completo de exemplo. Para rodá-lo: `RemoteAudioTest.exe --config examples\spatial_test_config.json` (os caminhos dos áudios são relativos à pasta da config, por isso ela fica em `examples/`). Os sinais dele são **apenas ruído com pan estéreo** (não são auralizações) e podem ser gerados de novo com `python examples/make_example_signals.py`.

---

## Resultados

Cada sessão cria dois arquivos em `results/`, atualizados a cada resposta para não perder nada se algo travar:

| Arquivo | Conteúdo |
|---|---|
| `<ID>_<data-hora>.csv` | Uma linha por estímulo respondido, pronta para análise. |
| `<ID>_<data-hora>.json` | Registro completo da sessão. É dele que o programa lê para retomar um teste. |

A interface só registra a posição respondida: nenhuma métrica de erro espacial é calculada.

### CSV

As colunas são sempre as mesmas, e as que não se aplicam à escala ficam vazias. O separador é `;`, o decimal é ponto e a codificação é UTF-8 com BOM.

```
participant;page;question;repetition;position;file;score;label;azimuth;elevation
Ana;1;loc;2;1;spatial_signals/az90_el0.wav;;;85;0
```

| Coluna | Conteúdo |
|---|---|
| `participant` | ID do participante |
| `page` | número da página na ordem em que o participante a viu, a partir de 1 |
| `question` | `id` da questão na config (ou a posição dela, a partir de 1) |
| `repetition` | número da repetição |
| `position` | posição do sinal de teste na tela, a partir de 1; vazia em referências e âncoras |
| `file` | áudio tocado, como está na config (ou o texto, em estímulos de texto) |
| `score` | valor da escala contínua, ou o de `values` para o rótulo escolhido (sem `values`, a posição do rótulo, a partir de 0) |
| `label` | rótulo escolhido (`discrete` e `dropdown`) |
| `azimuth`, `elevation` | posição respondida, em graus (`direction`) |

Se o CSV estiver aberto no Excel durante o teste, o programa avisa no console e continua. O arquivo é refeito por inteiro na resposta seguinte.

### JSON

`questions` espelha a config: `questions[i]` do resultado corresponde a `questions[i]` da config. Cada questão traz em `pages` as telas que gerou: uma por repetição ou, com `splitTestSignals`, uma por som e por repetição.

```jsonc
{
  "participant": "Ana",
  "started": "2026-12-14T11:09:15",
  "finished": null,                           // null = o teste não terminou
  "runs": [{                                  // uma entrada no início e outra a cada retomada
    "since": "2026-12-14T11:09:15", "version": "v1.0.0",
    "device": "Focusrite USB", "hostApi": "Windows WASAPI",
    "outputs": [1, 2], "exclusive": false, "sampleRates": [48000],
    "userAgent": "…"                          // navegador que controlou o teste
  }],
  "questions": [{
    "id": "loc",
    "name": "De onde vem o som?",
    "pages": [{
      "page": 1,                              // ordem em que o participante viu, no teste inteiro
      "repetition": 2,
      "answeredAt": "2026-12-14T11:09:40",    // null = ainda não respondida
      "seconds": 24.0,                        // tempo na página
      "stimuli": [{                           // na ordem da tela
        "role": "test", "index": 4,           // testSignals[4] desta questão
        "file": "spatial_signals/az90_el0.wav",
        "plays": 1,                           // quantas vezes foi tocado
        "answer": { "azimuth": 85, "elevation": 0 }
      }]
    }]
  }],
  "seed": 1440497833, "sessionId": "…", "configFile": "…",
  "config": { }                               // cópia da config usada
}
```

- `runs` mostra em que condições cada trecho do teste foi feito: uma página pertence à última entrada com `since` anterior ao `answeredAt` dela. Conta como retomada continuar o teste pela tela inicial, recarregar a página ou reabrir o programa com a página ainda aberta no tablet.
- `version` é a versão do programa, que também aparece na janela ao abrir. Ela vem da tag do Git: `v1.0.0-3-g1a2b3c4` significa 3 commits depois da `v1.0.0`, e `-dirty` indica que havia alterações sem commit.
- `role` é `test`, `reference` ou `anchor`.
- `answer` só traz os campos da escala: `score` (contínua), `score` e `label` (rótulos) ou `azimuth` e `elevation` (direção). Numa página respondida, `null` indica um estímulo que não era avaliado.
- Com `shuffleQuestions`, as páginas de questões diferentes se intercalam. Para ler na ordem em que aconteceu, ordene por `page` ou use o CSV.

---

## Reprodução de áudio

- **Sem reamostragem.** O stream é aberto na taxa de amostragem de cada arquivo, e as amostras vão intactas ao driver.
- **Do início ao fim, o arquivo sai idêntico (bit a bit).** Não há rampa nem ganho: o estímulo toca exatamente como foi gerado. Inclua no próprio arquivo os fades que o seu desenho experimental pedir.
- **Rampa só em interrupções.** Uma rampa curta (`audio.rampMs`, padrão 5 ms) é aplicada apenas quando a reprodução é interrompida ou começa no meio do arquivo: pausar, trocar de estímulo, mudar a posição ou retomar após pausa. Nesses casos o corte geraria um clique. Com `"rampMs": 0` nem isso é feito, e o comportamento fica igual ao do player HTML do original (que corta seco).
- **Players.** Cada estímulo tem seu player (tocar/pausar, posição e tempo). Tocar um estímulo pausa o anterior, e cada um lembra onde parou.
- **Canais.** Arquivos mono vão para todos os canais de saída. Arquivos com mais canais que a saída geram erro ao iniciar.
- **Escolha da API.** O MME e o DirectSound (padrão do Windows) passam pelo mixer do Windows, que converte a taxa se preciso. O WASAPI compartilhado exige a mesma taxa do mixer. Para o áudio chegar intacto ao hardware, use WASAPI exclusivo (`"exclusive": true`) ou WDM-KS. Se a taxa de algum arquivo não for aceita, o programa avisa ao iniciar.
- **ASIO.** Precisa do driver ASIO da placa. Para ver as saídas ASIO, use `--list-devices --host-api ASIO`: o ASIO só é carregado quando pedido, e com ele os números dos dispositivos mudam. Por isso, prefira indicar o `device` pelo nome.

---

## Tablets antigos (Nexus 7 com LineageOS 14.1 e similares)

A interface foi escrita para rodar em navegadores antigos: JavaScript ES2015 sem módulos, CSS sem recursos recentes e toque funcionando mesmo sem Pointer Events. O alvo é o WebView do Android 7 (Chromium ≥ 51). A tela foi dimensionada para ~600×960 px, o tamanho do Nexus 7 em retrato: player, as duas vistas da escala de direção e o botão cabem sem rolar.

- **Navegador.** Use o navegador que vem no LineageOS (Jelly, baseado no WebView do sistema). Não é preciso instalar nada.
- **Erros aparecem no computador.** O tablet não tem ferramentas de desenvolvedor, então erros de JavaScript são enviados ao console do servidor como `[tablet] ERRO: ...`, junto com o navegador. O navegador usado também é registrado no JSON de resultados, em `runs`.
- **Retrato.** Trave a rotação em retrato.
- **Tela sempre ligada.** Em *Opções do desenvolvedor → Permanecer ativo*, a tela não apaga enquanto carrega.
- **Prender o participante no navegador.** *Configurações → Segurança → Fixação de tela* (screen pinning) impede o participante de sair dele.
- **Ícone na tela inicial.** No menu do navegador, *Adicionar à tela inicial*.
- **Endereço fixo.** Reserve um IP fixo para o computador no roteador (reserva DHCP), assim o endereço do teste não muda.

---

## Desenvolvimento

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python main.py
```

A interface fica em `web/` e é feita em HTML/JS puro (ES2015, scripts clássicos, sem build): basta recarregar a página. Mantenha esse nível de JavaScript/CSS para não quebrar os tablets antigos. O servidor usa só a biblioteca padrão do Python, mais `sounddevice`, `soundfile` e `numpy`.

| Arquivo | Função |
|---|---|
| `main.py` | linha de comando e inicialização |
| `app/config.py` | leitura e validação da config |
| `app/trials.py` | ordem das páginas, embaralhamento e repetições |
| `app/audio_engine.py` | reprodução |
| `app/results.py` | gravação dos resultados (CSV/JSON) e retomada de sessões |
| `app/http_api.py` | servidor HTTP e API |
| `app/version.py` | versão do programa |
| `web/scales/*.js` | escalas (`discrete`, `dropdown`, `continuous`, `direction`) |

### Empacotar para quem não tem Python

```powershell
powershell -ExecutionPolicy Bypass -File build.ps1
```

O script gera `dist\RemoteAudioTest\` (com o `.exe`, a config, os exemplos e os sinais) e `dist\RemoteAudioTest.zip`.

As versões das dependências são fixas em `requirements.txt` e `requirements-build.txt`, para que todo build use as mesmas bibliotecas de áudio. Ao atualizar uma delas, teste a reprodução antes de publicar.

Para personalizar o visual sem recompilar, edite o `theme.css` ao lado do `.exe`. Ele usa as mesmas variáveis do projeto original.

### Registrar mudanças

Toda mudança no funcionamento do programa ganha uma linha na seção **Não lançado** do `CHANGELOG.md`, no mesmo commit. Refatorações e ajustes internos não entram.

### Publicar uma versão

1. No `CHANGELOG.md`, renomeie **Não lançado** para a versão e a data, como `## v1.1.0 (2027-01-31)`, e abra uma seção **Não lançado** vazia acima dela. Faça o commit e o push.
2. Crie a tag:
   ```powershell
   git tag v1.1.0
   git push origin v1.1.0
   ```

O GitHub Actions (`.github/workflows/release.yml`) gera o pacote e o publica em Releases como `RemoteAudioTest-v1.1.0.zip`, com o texto dessa seção. Se a seção não existir ou estiver vazia, ele para com erro e nada é publicado.

Uma tag com hífen, como `v1.1.0-rc.1`, sai como pré-lançamento: serve para testar antes da versão final. Nesse caso, pule o passo 1: o texto publicado é o que estiver em **Não lançado**.

Para só conferir se o pacote é gerado, rode o workflow **Build and release** manualmente na aba Actions: o zip fica anexado à execução, sem publicar nada.
