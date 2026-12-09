# Set Pronto

Prepare suas músicas para o show: tire a voz (ou separe os instrumentos), ajuste o tom e o andamento, corte o
que não precisa, monte o setlist com o volume igualado e toque tudo num modo feito para o palco. Também escreve a
partitura com as cifras da música. Funciona no seu computador, sem conta e sem internet (só a primeira vez, para
baixar os modelos de IA).

![Modo show](docs/screenshots/5-modo-show.png)

## Como instalar

Baixe o instalador da versão mais nova:

- **Mac (Apple Silicon):** [Set-Pronto-mac.dmg](https://github.com/campos20/set-pronto/releases/latest/download/Set-Pronto-mac.dmg)
- **Windows:** [Set-Pronto-windows.exe](https://github.com/campos20/set-pronto/releases/latest/download/Set-Pronto-windows.exe)
- **Linux:** [Set-Pronto-linux.AppImage](https://github.com/campos20/set-pronto/releases/latest/download/Set-Pronto-linux.AppImage) ou [Set-Pronto-linux.deb](https://github.com/campos20/set-pronto/releases/latest/download/Set-Pronto-linux.deb)

Versões de teste ficam em [Releases](https://github.com/campos20/set-pronto/releases), marcadas como *Pre-release*.

**Mac (Apple Silicon: M1, M2, M3…).** Abra o arquivo `.dmg` e arraste o **Set Pronto** para **Aplicativos**.
Como o app ainda não é assinado pela Apple, na primeira vez o Mac pode dizer que ele "está danificado" ou "não
pode ser aberto". Nesse caso, abra o **Terminal** e cole:

```bash
xattr -cr "/Applications/Set Pronto.app"
```

Se ainda assim não abrir: **Ajustes do Sistema → Privacidade e Segurança → Abrir Mesmo Assim**.
Precisa do **macOS 14 (Sonoma) ou mais novo**: em versões antigas, a remoção de voz não funciona. Para atualizar: **Ajustes do Sistema → Geral → Atualização de Software**. Macs com processador Intel não são compatíveis.

**Windows.** Abra o `.exe`. Se aparecer "O Windows protegeu o computador", clique em **Mais informações →
Executar assim mesmo**.

**Linux.** Use o `.AppImage` ou o `.deb`.

## Como usar

### 1. Adicione músicas

Em **Músicas**, arraste arquivos (MP3, WAV, FLAC, M4A…) para a área tracejada, clique em **Escolher músicas…** ou
cole um link do YouTube e clique em **Baixar**. Na primeira vez que usar o YouTube, o app lembra que você é
responsável por ter o direito de usar o conteúdo.

### 2. Tire a voz

Na aba **Voz**, escolha **Remover toda a voz** (fica só o instrumental) ou **Remover só a voz principal**
(mantém os backing vocals) e clique em **Remover voz**. Na primeira vez, o app pede para baixar o modelo de IA
(59 MB). Depois, ouça o resultado: **Original**, **Sem voz** ou **Só a voz**.

![Tirar a voz](docs/screenshots/1-tirar-a-voz.png)

Num Mac com 8 GB de memória, cada música de 4 minutos deve levar uns 2 a 3 minutos. Você pode continuar usando o app
enquanto isso; ele avisa quando terminar.

#### Ou separe os instrumentos

Quer abaixar só a bateria, tirar o baixo para tocar por cima ou deixar a voz baixinha como guia? Escolha
**Separar os instrumentos** e clique em **Separar instrumentos**. A música é dividida em quatro partes: **Voz**,
**Bateria**, **Baixo** e **Outros instrumentos** (na primeira vez, o app baixa um modelo de 84 MB).

Depois, em **Volume de cada parte**, toque a música e mova a barra de cada parte. **Silenciar** tira a parte
da mistura e **Só esta** deixa ouvir uma parte sozinha (só para escutar; não muda o show). Os volumes ficam
salvos na música e valem para o show e para a exportação.

![Separar os instrumentos](docs/screenshots/6-instrumentos.png)

### 3. Ajuste o tom e o andamento

Na aba **Tom e andamento**, use **−** e **+** para mudar o tom (em semitons) e a barra para mudar o andamento.
Clique em **Ouvir prévia** para escutar 20 segundos antes de aplicar, e **Ouvir o original** para comparar.
Quando estiver bom, clique em **Aplicar**. Mudanças muito grandes deixam o som artificial; o app avisa.

![Tom e andamento](docs/screenshots/2-tom-e-andamento.png)

### 4. Edite

Na aba **Editar**:

- Clique na linha do tempo para posicionar o cursor e use **Começar aqui** e **Terminar aqui** para cortar o
  início e o fim.
- **Cortar** (tecla **S**) divide a música; arraste para selecionar um trecho e **Apagar** (tecla **Delete**)
  tira esse trecho.
- Para músicas que terminam em fade, posicione o cursor e use **Final com fade** ou **Final seco**.
- Arraste os quadradinhos azuis no topo para ajustar fades.
- **Grudar nas batidas** faz os cortes caírem no tempo da música.
- Errou? **Cmd+Z** (Mac) ou **Ctrl+Z** (Windows) desfaz.

Nada é apagado de verdade: as partes removidas ficam em cinza e podem voltar a qualquer momento. Clique em
**Gerar e ouvir** para escutar a versão final.

![Editar](docs/screenshots/3-editar.png)

### 5. Monte o setlist

Em **Setlists**, crie um setlist, adicione músicas e arraste para mudar a ordem. Escolha o que acontece entre as
músicas: **Parar e esperar** (a próxima só começa quando você apertar ▶) ou **Seguir automaticamente** (depois
de alguns segundos). Clique em **Preparar para o show**: o app faz tudo o que falta e deixa todas as músicas com
o mesmo volume.

![Setlist](docs/screenshots/4-setlist.png)

### 6. Toque o show

Com o setlist pronto, clique em **Tocar o show**. A tela mostra a música atual, quanto falta e qual é a próxima.

- **Espaço** toca e pausa; **→** vai para a próxima e **←** volta.
- Para não parar a música sem querer, o app pergunta antes de trocar de música ou sair.
- **Travar** deixa só tocar/pausar e próxima.
- A tela não apaga enquanto o modo show estiver aberto.
- Em músicas com instrumentos separados, **Volume de cada parte** aparece embaixo dos botões: dá para mexer
  no volume durante o show. Vale só para aquele show; da próxima vez volta o volume salvo na música.

![Volume de cada parte no show](docs/screenshots/7-volume-no-show.png)

### 7. Exporte (se quiser)

No setlist pronto, **Exportar arquivos…** cria uma pasta com as músicas numeradas (`01 - Música.wav`, …) em WAV ou
MP3, para usar em outro aparelho.

Se o setlist tem músicas com instrumentos separados, marque **Exportar também cada instrumento separado**: cada
uma dessas músicas ganha uma pasta com um arquivo por parte (`01 - Música/01 - Música - Bateria.wav`, …), no
volume do show. Partes silenciadas ficam de fora.

### 8. Crie a partitura com cifras (se quiser)

Na aba **Partitura**, clique em **Criar partitura** e escolha onde salvar. O app ouve a música e escreve os
acordes compasso por compasso, com o tom e o andamento, e marca com sinais de repetição e letras (A, B…) as partes
que se repetem. Na primeira vez, ele baixa um modelo de IA pequeno (29 MB); depois, uma música de 4 minutos costuma
levar menos de meio minuto.

A partitura segue o tom e o andamento que você escolheu, e as partes cortadas no editor ficam de fora. Mudou o tom?
Clique em **Criar de novo**: é quase instantâneo.

**Seus solos.** Depois da primeira partitura, aparecem os compassos da música com os acordes. Clique nos compassos
em que você faz solo (Shift+clique marca vários de uma vez; ▶ toca o compasso para você achar o trecho) e clique em
**Criar de novo**: só esses compassos ganham as notas, o resto continua só com os acordes. Na primeira vez, o app
baixa mais um modelo pequeno (menos de 1 MB). Se a música estiver separada em instrumentos, as notas saem da parte
dos outros instrumentos (guitarra, teclado…); em **Avançado** você escolhe outra parte. As notas também são um
rascunho: confira-as ouvindo o trecho.

O arquivo (`.musicxml`) abre no [MuseScore](https://musescore.org), que é gratuito. Lá você corrige o que precisar,
troca as letras das partes por nomes como "Refrão" e exporta em PDF
(**Arquivo → Exportar → PDF**). É um rascunho: confira os acordes ouvindo a música. Por enquanto, todas as músicas
são escritas em compasso 4/4.

![Partitura](docs/screenshots/8-partitura.png)

## Problemas comuns

| Problema | O que fazer |
|---|---|
| Os downloads do YouTube pararam de funcionar | **Sistema → Atualizar o baixador**. |
| O disco está ficando cheio | **Sistema → Liberar espaço** apaga só versões antigas que não estão em uso. |
| Remover a voz está muito lento | Use a qualidade **Rápida** (padrão). A "melhor qualidade" é bem mais lenta. |
| Mudei o volume de uma parte e o setlist deixou de estar pronto | É normal: clique em **Preparar para o show** de novo. É rápido, porque só a mistura é refeita. |
| **Abrir partitura** não faz nada | Instale o [MuseScore](https://musescore.org) (gratuito), que abre arquivos `.musicxml`. |
| Algo deu errado | **Sistema → Copiar informações de diagnóstico** e **Abrir logs**, e envie os dois para quem cuida do app. |
| Qual versão eu tenho? | Aparece no canto de baixo da barra lateral e em **Sistema → Sobre o Set Pronto**, onde também dá para **Verificar agora** se há versão nova. |
| Saiu uma versão nova | No Windows e no Linux, o app baixa sozinho e mostra **Reiniciar e atualizar**. No Mac, ele mostra **Baixar nova versão**; instale como da primeira vez. |

## Onde ficam os arquivos

| O quê | Mac | Windows | Linux |
|---|---|---|---|
| Músicas e setlists | `~/Library/Application Support/Set Pronto/library` | `%APPDATA%\Set Pronto\library` | `~/.config/Set Pronto/library` |
| Modelos de IA e baixador atualizado | `~/Library/Caches/Set Pronto` | `%LOCALAPPDATA%\Set Pronto\Cache` | `~/.cache/Set Pronto` |
| Logs | `~/Library/Logs/Set Pronto` | `%APPDATA%\Set Pronto\logs` | `~/.config/Set Pronto/logs` |

**Sistema → Abrir pasta das músicas** abre a primeira delas.

## Para desenvolvedores

Veja [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) (instalação do ambiente, testes, builds e releases) e
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Licença

[GPL-3.0](LICENSE). Programas de terceiros incluídos: [THIRD_PARTY_NOTICES.md](apps/desktop/resources/THIRD_PARTY_NOTICES.md).
