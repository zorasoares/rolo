# rolo

Fluxo de fotografia (filme e digital) num comando só. O mesmo código roda no **servidor** e no **PC**; muda só `~/.config/rolo/config.yaml`.

```
rolo import [PASTA]       → menu (câmera/filme/lente de equipment.yaml, ordem dos scans) → AAAA/MM-mes/AAAAMMDD-CAM-filme-titulo/
rolo classify [PASTA]     → janela para classificar pelo teclado: nota, pick (recusadas ficam de fora), tags print/<produto> e todo/edit; zoom e movimentos para gravar a tela
  digiKam: classificar      (ou lá) nota, pick, tags print/<produto> e todo/edit
  RapidRAW: editar          as com todo/edit; exporta NOME_edited.jpg na pasta do rolo (classificação só no digiKam)
rolo print [PASTA]        → tags print/<produto> em JPG → Drive da gráfica, uma pasta por produto
rolo sheet PASTA --exifnotes _inbox/x.json   → roll.yaml
  Claude + skill roll-sheet completa locais/lentes no roll.yaml
rolo apply PASTA          → grava roll.yaml nos arquivos (sem .xmp) + reindex PhotoPrism
rolo albums PASTA         → não recusadas ainda não enviadas, JPG em resolução cheia, um álbum por sessão → Immich + Google Photos
rolo ai PASTA             → (opcional) título/descrição/keywords por IA local onde falta, exceto recusadas (tag ai:generated)
  digiKam: revisar ai:generated
rolo backup               → rclone sync do acervo (cron noturno no servidor)
rolo check [PASTA]        → pastas/arquivos/EXIF fora do padrão
rolo status [PASTA]       → em que etapa cada rolo está e qual o próximo comando
rolo adopt PASTA          → pasta organizada à mão (sem roll.yaml) entra no fluxo: roll.yaml do EXIF existente + apply (padroniza, reindexa o PhotoPrism)
```

`rolo status` deduz a etapa sozinho, sem marcação manual: roll.yaml, EXIF (pick, etiqueta, tags `print/` e `todo/edit`, GPS, `ai:generated`), `_outbox/` e `PASTA/.rolo-history.yaml`, onde `rolo apply`, `rolo print` e `rolo albums` anotam quando terminaram e quais fotos (e álbuns) foram enviados. O apply fica pendente quando o EXIF (GPS, data, lente, cidade, número do quadro) não bate com o roll.yaml. Sem PASTA (e fora de uma pasta de rolo), mostra só os rolos com algo pendente e as pastas em `_inbox/`.

Arquivos:

| Arquivo | O que é |
|---|---|
| `$FOTOS_ROOT/_workflow/equipment.yaml` | base de câmeras, lentes e filmes (única fonte de nomes) |
| `$FOTOS_ROOT/_workflow/tags.yaml` | vocabulário de tags do `rolo ai` (a IA só escolhe daqui) |
| `$FOTOS_ROOT/_workflow/tags-suggested.txt` | termos que a IA quis marcar fora do vocabulário, para promover ao `tags.yaml` |
| `PASTA/roll.yaml` | ficha do rolo: dados do rolo, faixas (skill/manual) e quadros (Exif Notes) |
| `$FOTOS_ROOT/_inbox/` | opcional: pastas de scans para o menu do `rolo import` e JSON do Exif Notes |
| `$FOTOS_ROOT/_outbox/` | JPGs gerados (`print/<produto>/<rolo>/`, `albuns/<álbum>/`; `albuns/_staging/` durante o envio e no `--dry-run`) |

**De onde importar**: `rolo import` sem argumento mostra as pastas de `_inbox/`; com PASTA, aceita qualquer pasta (`rolo import .`, `rolo import ~/Downloads/rolo12`). Dentro de `_inbox/` os arquivos são **movidos** e a pasta vazia é apagada; fora, são **copiados** e a origem fica intacta, para você apagar depois de conferir. Caminho relativo sem `./` procura primeiro em `_inbox/`, depois no diretório atual; `.`, `./x` e `../x` são sempre do diretório atual.

**Pastas organizadas à mão** (`rolo adopt PASTA`): para rolos de antes do `rolo`, já no padrão `AAAAMMDD-CAMERA-filme-titulo` (códigos antigos como `sunny400` valem) e já enviados. Monta o `roll.yaml` com câmera, filme e data do nome da pasta e, quadro a quadro (`source: adopt`), com o que já está no EXIF: data (filme), lente (pelo `LensModel`, aceitando a marca na frente), distância focal de zoom, GPS, cidade/estado/país, `album` (de `Event`) e `personal`. Em seguida roda o `rolo apply`, que só padroniza (Artist, ISO, `ImageNumber`, tags `film:`/`camera:`, nome da lente) sem apagar título, descrição, pessoas, GPS nem a focal gravada, e reindexa o PhotoPrism; `--no-apply` só cria o `roll.yaml`. Quadro sem lente no EXIF recebe a lente mais usada no rolo (o adopt avisa quais). As fotos atuais ficam registradas como já enviadas (chave `portfolio` do `.rolo-history.yaml`), e o `rolo albums` só envia as que você aceitar depois; `--unsent` não registra. Com uma pasta acima (`rolo adopt 2026`), adota todas as que não têm `roll.yaml` e lista as puladas com o motivo: nome fora do padrão (renomeie pelo digiKam) ou sidecars `.xmp`/`.acr`, onde nota e pick podem estar sem o `rolo` ler. `--dry-run` mostra o que faria sem gravar nada. Não renomeia arquivos; depois: `rolo status` → `rolo ai`. Descrições do `rolo ai` ficam no acervo (digiKam, PhotoPrism), não nas cópias já enviadas ao Immich/Google.

**Scans em ordem invertida** (o lab escaneou do fim para o começo, último scan = quadro 1): o `rolo import` pergunta (ou `--reversed`) e renomeia na ordem do filme; a ficha registra `scan_order: reversed`. Para uma pasta já importada sem essa correção, `rolo sheet PASTA --reversed` grava `files_reversed: true` sem renomear nada: os quadros do Exif Notes são remapeados (arquivo = total + 1 − quadro), os horários das faixas correm do último arquivo para o primeiro e o `ImageNumber` recebe o quadro do filme. Se a ficha não disser a ordem, o `rolo sheet` pergunta.

**Tags do `rolo ai`**: só de `tags.yaml` (gênero, técnica, assunto forte, hora e luz, plano e, em filme, defeitos), de 0 a 8 por foto, em inglês e gravadas como `grupo:termo` (`light:blue-hour`, `framing:close-up`), no padrão de `camera:` e `film:`. Lugar, evento e pessoas já vão em outros campos e nunca viram tag; detalhes como roupas e objetos ficam na descrição, que continua buscável. `rolo ai PASTA --redo` refaz as fotos que ainda têm `ai:generated` e **troca** as keywords nos quatro campos que o digiKam espelha (Subject, TagsList, HierarchicalSubject, IPTC Keywords): apaga só as com prefixo de um grupo do `tags.yaml`, então suas tags simples, `projeto/…`, `People/…`, `camera:`, `film:` e `filter:` ficam. Exceção: fotos da versão antiga do `rolo ai` (sem nenhuma tag de grupo) perdem também as tags simples, menos as do roll.yaml. Depois, no digiKam: Item → Reread Metadata From Files.

**Impressão** (`rolo print [PASTA]`): cada produto da gráfica é uma entrada de `conventions.print_products` no `equipment.yaml`, com o tamanho do papel (`10x15` em cm, ou `A4`, `A3`…):

```yaml
print_products:
  fosco-10x15: 10x15
  brilho-10x15: 10x15
  a3-sulfite: A3
print_label: green                  # legado: etiqueta verde…
print_label_product: brilho-10x15   # …vale como este produto
```

Marque a foto com a tag `print/<produto>` (ex.: `print/fosco-10x15`) no `rolo classify` (`Ctrl`+número, na ordem de `print_products`) ou no digiKam (dá para pôr atalho de teclado na tag). Uma foto pode ter vários produtos. O comando exporta a versão mais recente (`_edited`, `_vN` ou o original) em JPG, **sem cortar, redimensionar nem pôr borda**, para `_outbox/print/<produto>/<rolo>/` e envia cada pasta para `ROLO_RCLONE_PRINT/<produto>/<rolo>`. Quando a proporção da foto não é a do papel (ex.: 35 mm em A3, meio quadro em 10x15), avisa quais são, para você pedir "sem corte" à gráfica. **Cada foto vai uma vez por produto**: o `.rolo-history.yaml` guarda o que já foi (chave `print.products`; o histórico de antes dos produtos conta como `print_label_product`) e uma nova execução só envia o que você marcou depois; `--again` reenvia tudo (reimpressão). Sem PASTA, junta as pendentes de todos os rolos num pedido só. `--no-upload` só exporta, sem enviar nem registrar. Tag `print/x` com produto fora da lista fica de fora, com aviso (no comando e no `rolo status`).

**Álbuns por sessão** (`rolo albums PASTA`, antigo `rolo portfolio`, que continua como apelido): cada faixa ou quadro do `roll.yaml` pode ter `album` (a sessão, ex.: `album: 2026 Halloween`) e `personal: true` (foto de família). O nome do álbum é calculado por foto:

| Foto | Álbum |
|---|---|
| filme (com ou sem `personal`) | `Analog - <sessão>` |
| digital com lente marcada `vintage: true` no `equipment.yaml` (via `lens` na faixa/quadro) | `Vintage - <sessão>` |
| outro digital | `Photography - <sessão>` |
| digital com `personal: true` | `<sessão>` (sem prefixo) |

Sem `album`, a sessão é `<ano do rolo> <título do rolo>` (ex.: `Analog - 2026 paulista`). Para juntar rolos diferentes (duas câmeras no mesmo rolê) num álbum só, use o mesmo `album` nos dois. Maiúsculas e espaços não separam álbuns: se `_outbox/albuns/` já tem `Analog - 2026 Som do Bom`, um rolo com `album: 2026 Som do bom` vai para ele, com a grafia que já existe. `album` também vai no JPG como `XMP-iptcExt:Event`; `personal` vira a keyword `personal`. Lente vintage em câmera digital: a lente precisa listar a câmera em `cameras:` no `equipment.yaml` (senão o `rolo apply` dá erro) e o apply grava as tags de lente, que a câmera não registra.

O comando exporta para `_outbox/albuns/_staging/`, confere o EXIF, envia cada álbum ao Immich (`immich upload --album-name`, se `ROLO_IMMICH` não estiver vazio) e ao Google Photos (`rclone copy … <ROLO_GPHOTOS>album/<álbum>`, se `ROLO_GPHOTOS` não estiver vazio) e move os JPGs para `_outbox/albuns/<álbum>/`. **Cada foto é enviada uma vez só**: o `.rolo-history.yaml` guarda quais já foram (inclusive as do antigo `rolo portfolio`) e uma nova execução só envia as aceitas depois; sem fotos novas, diz "nada novo". Nada é apagado nem reenviado no Immich ou no Google. Foto ainda com `ai:generated` sai com aviso, mas sem o título, a descrição e as tags de grupo da IA (título/descrição do `roll.yaml` ficam); câmera, filme, lente, data e GPS vão sempre. Se o `rolo apply` rodar depois do envio, o `rolo status` avisa "dados antigos no Immich/Google", sem pedir reenvio. `--dry-run` deixa os JPGs no staging sem enviar nem registrar; `--force` exporta mesmo com EXIF incompleto. Rolo contratado: `share: false` na seção `roll` → só exporta para `_outbox/albuns/`, sem enviar (e registra como entregue). Configuração: `ROLO_GPHOTOS` (remoto base, ex. `gphotos:`) e `ROLO_IMMICH` (`on`; vazio, `off`, `false`, `no` ou `0` desliga — vale também para `share`) substituem `ROLO_RCLONE_GPHOTOS` e `ROLO_IMMICH_ALBUM`; as chaves antigas geram um aviso, e uma antiga vazia desliga a nova se ela não estiver definida. Sem nenhum destino ligado (e `share` ligado), os JPGs são exportados mas nada é registrado: ao ligar um destino, a próxima execução envia essas fotos.

Seleção pelo digiKam ou pelo `rolo classify`:

| Comando | O que entra |
|---|---|
| `rolo print` | tags `print/<produto>` (e a etiqueta de cor `conventions.print_label`, que vale como `print_label_product`) |
| `rolo albums` | todas menos as com pick **recusada**; com `portfolio_pick: accepted` em `conventions`, só as **aceitas** |
| `rolo ai` | todas menos as recusadas (e só onde falta descrição) |

Tags de fluxo: `print/<produto>` (gráfica) e `todo/edit` (para editar). O `rolo status` mostra, como ramo lateral, quantas fotos com `todo/edit` ainda não têm `_edited`/`_vN` ao lado do original; o rolo não tira a tag sozinho. Nenhuma tag `print/…` ou `todo/…` (nem a folha que o digiKam copia para as keywords, como `fosco-10x15` ou `edit`) vai nos JPGs exportados pelo `rolo albums` e `rolo print`.

Prioridade dos metadados: **Exif Notes > roll.yaml (skill/manual) > base do rolo**. A nota, o pick e as tags `print/`/`todo/` do digiKam nunca são tocados, exceto pelo `rolo classify`; a etiqueta de cor só é lida.

## Classificar pelo teclado (`rolo classify`)

`rolo classify [PASTA] [--album SESSÃO]` (padrão: a pasta atual) abre uma janela com as fotos originais da pasta (sem `_vN`/`_edited`; DNG/ORF pela prévia embutida) para classificar só com o teclado, do jeito que dá para gravar a tela e postar. Grava nota, pick e as tags `print/<produto>` e `todo/edit` **nos arquivos, no formato do digiKam** (`XMP-xmp:Rating` + Rating do EXIF, `PickLabel`, `TagsList` + `HierarchicalSubject`, sem mexer nas outras tags), então `rolo status`, `rolo print`, `rolo albums` e `rolo ai` leem igual. Etiqueta de cor não é gravada; a que já existe (do digiKam) aparece no rodapé. Depois, no digiKam: Item → Reread Metadata From Files. A pasta fica travada (`.rolo.lock`) enquanto a janela estiver aberta. Cada atalho mostra por um instante o que foi feito ("★★★★☆ Nota 4", "🖨 + fosco-10x15", "✎ + editar"). Precisa do PyQt5 (só no PC).

| Tecla | O que faz |
|---|---|
| `1`…`5` · `0` | nota · tira a nota |
| `Ctrl`+`1`…`N` · `Ctrl`+`0` | liga/desliga a tag `print/<produto>`, na ordem de `print_products` (hoje: 1 fosco-10x15, 2 brilho-10x15, 3 a3-sulfite, 4 a4-sulfite; até 9) · tira todas as `print/` |
| `E` | liga/desliga a tag `todo/edit` |
| `P` · `Ctrl`+`X` · `U` | aceita · recusa · limpa o pick |
| `V` · `X` (parado) ou `→` · `←` | próxima · anterior; o `V` mostra a foto inteira por 1 s (`PASSEIO_ESPERA`) e já começa a elipse do `C`; as setas e o `X` não. Nesse 1 s, tecla que mexe na foto (setas, `C`, `Espaço`, `F`, `Z`…), arrastar ou Ctrl + scroll cancela; dar nota, pick ou tag não |
| `C` ou `Enter` | elipse: entra no zoom pelo terço esquerdo, fica no zoom máximo passando pelo centro até o terço direito e volta à foto inteira; de novo, com movimento (mesmo pausado) ou zoom, tira o zoom, voltando devagar (1,2 s, `VOLTA_DURACAO`) à foto inteira |
| segurar `V` · `X` (em movimento) | acelera (3×, 4×… até 10×) · desacelera (½, 1/2,5… até 1/6); na elipse do `C`, o `X` faz voltar na velocidade normal (até o começo); ao soltar, volta ao normal |
| `Espaço` | durante o movimento, pausa/continua (com suavidade) |
| `Ctrl`+scroll · segurar o botão do meio | zoom no cursor (tirando o zoom, para na foto inteira, na posição inicial) · arrasta a foto (pode sair da tela) |
| botão direito | ping: anéis que se expandem no ponto clicado, para destacar algo na gravação (acompanham a foto durante o movimento); no Reels, o 1º clique só acende o laser |
| `F` ou duplo clique · `Z` | encaixa na tela · zoom 100% |
| `R` · `M` · `H` · `F11` · `Esc` | janela 9:16 (Reels) sem bordas, sem o mouse: o botão direito acende um ponto de laser, que segue o mouse e some depois de 1,5 s parado (`LASER_PARADO`); só mexer o mouse não acende; no monitor do mouse · próximo monitor · esconde o rodapé · tela cheia · sai |
| `G` | fundo verde puro (#00ff00) / preto, para chroma key: na edição, a gravação da tela vai por cima do seu vídeo, que aparece fora da foto e some quando o zoom cobre a tela. No Reels, a foto sobe para 8%–66% da altura (a vertical começa em 3%, a horizontal para por volta de 44%) e o aviso vai na borda de baixo dela, entre a foto e o rosto, sem fade para não sair esverdeado |

`--album "2026 Halloween"` abre só as fotos desse álbum do `roll.yaml` (o nome da sessão, sem prefixo; maiúsculas e espaços não importam). Sem `--album`, num rolo com mais de um álbum, o comando lista um `rolo classify … --album` por álbum e abre todas; a skill roll-sheet também sugere classificar álbum por álbum. `--reels` já abre em 9:16: a foto cabe entre 24% e 98% da altura, encostada em cima, e o aviso fica na faixa de cima, abaixo da interface do Instagram; na foto horizontal sobra uma faixa preta embaixo para a legenda do vídeo. `--react` é o `--reels` já com o fundo verde (`G`): a foto fica entre 8% e 66% da altura (a vertical começa em 3%, para ganhar largura; a horizontal, limitada pela largura, para por volta de 44%), logo abaixo da interface do Instagram, o aviso de nota/pick/tag fica na borda de baixo dela e o resto da tela é seu vídeo, sem precisar mover nada no editor. `--dry-run` não grava nada nas fotos nem trava a pasta: nota, pick e tags aparecem na tela mas somem ao fechar, para gravar um react sem mexer na classificação. Duração e aceleração dos movimentos: constantes no começo de `rolo/visualizador.py`. `--debug` mostra os avisos do libtiff, que ficam escondidos.

## Instalação

### Servidor (Debian)

```bash
sudo apt install python3-yaml libimage-exiftool-perl rclone libvips-tools nfs-kernel-server
ln -s /srv/data/fotos/_workflow/rolo/bin/rolo ~/.local/bin/rolo
mkdir -p ~/.config/rolo && cp /srv/data/fotos/_workflow/rolo/config.example.yaml ~/.config/rolo/config.yaml
rclone config     # remoto "drive" (Google Drive)
```

NFS: `/etc/exports` libera o PC na LAN e a rede Tailscale, sempre gravando como o seu usuário (aqui, uid 1000):
```
/srv/data/fotos IP-DO-PC(rw,sync,no_subtree_check,all_squash,anonuid=1000,anongid=1000) 100.64.0.0/10(rw,sync,no_subtree_check,all_squash,anonuid=1000,anongid=1000)
```
Depois de editar: `sudo exportfs -ra`. Reserve um IP fixo para o PC no DHCP do roteador.

Backup noturno (`crontab -e`):
```
30 3 * * * $HOME/.local/bin/rolo backup >> $HOME/.cache/rolo-backup.log 2>&1
```

PhotoPrism: monte `/srv/data/fotos` como `originals` em modo somente leitura (`PHOTOPRISM_READONLY: "true"`). Crie `/srv/data/fotos/.ppignore` com a linha `_*` para ele ignorar `_inbox`, `_outbox` e `_workflow`.

### PC (Linux)

```bash
sudo apt install python3-yaml python3-pyqt5 libimage-exiftool-perl rclone libvips-tools nfs-common digikam darktable
# dnglab (ORF → DNG): baixe o .deb em https://github.com/dnglab/dnglab/releases e instale com apt
curl -fsSL https://ollama.com/install.sh | sh && ollama pull qwen2.5vl:7b
sudo npm i -g @immich/cli && immich login https://SEU-IMMICH/api SUA-API-KEY

mkdir -p ~/fotos
# IP-DO-SERVIDOR: o da LAN em casa; fora de casa, o do Tailscale
echo "IP-DO-SERVIDOR:/srv/data/fotos  $HOME/fotos  nfs  defaults,_netdev,noatime,nofail,x-systemd.automount  0 0" | sudo tee -a /etc/fstab
sudo systemctl daemon-reload
sudo mount ~/fotos

ln -s ~/fotos/_workflow/rolo/bin/rolo ~/.local/bin/rolo
mkdir -p ~/.config/rolo && cp ~/fotos/_workflow/rolo/config.example.yaml ~/.config/rolo/config.yaml
rclone config     # remotos "drive" e "gphotos" (Google Photos)
mkdir -p ~/.claude/skills && ln -s ~/fotos/_workflow/rolo/skill/roll-sheet ~/.claude/skills/roll-sheet
rolo config       # confere
```

Google Photos: a API só deixa o rclone enviar para álbuns criados por ele mesmo. Deixe o `rolo albums` criar cada álbum (não crie à mão no app).

### digiKam (PC)

- Configurações → Metadados → **Comportamento**: marque gravar nota, etiquetas (cor/escolha), tags e legendas **nos arquivos**. **Desmarque** "gravar em arquivos sidecar". Marque "gravar metadados em arquivos RAW" (necessário para os DNG).
- Configurações → Editor → **Versionamento**: ative. O original nunca é alterado e a edição vira `nome_v1.jpg`. `rolo print` e `rolo albums` usam a versão mais recente.

### RapidRAW (PC, edição)

- Só edição: nota, pick e etiqueta continuam no digiKam, no arquivo original. As do RapidRAW ficam no `.rrdata` e não chegam ao export de forma confiável.
- Exportar: JPG, na própria pasta do rolo, com o nome do original + `_edited` (ex.: `..._02_edited.jpg`). O export copia os metadados do original.
- `rolo print` e `rolo albums` usam `NOME_edited.jpg` quando existe; senão a maior `NOME_vN` do digiKam; senão o original.
- Alternativa de um quadro (outro tratamento que também deve ser publicado): salve como `NOME_a.jpg` (ex.: `..._29_a.jpg`; `_b`, `_1`… também valem). Ela recebe os metadados do quadro 29 no `rolo apply`, vai para o mesmo álbum e tem pick e `_edited` próprios. O número do quadro sai sempre do nome do arquivo (`_AAAAMMDD_NN`), não da posição na pasta.
- Coleções: adicione `~/fotos/2026` (e anos seguintes) como coleção de **rede**. O banco fica no disco local do PC.

## Testes

```bash
cd ~/fotos/_workflow/rolo && python3 -m unittest discover tests
```
