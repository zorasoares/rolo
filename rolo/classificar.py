"""rolo classify: visualizador para classificar um rolo (nota, pick e tags de fluxo) pelo teclado.

Única parte do rolo que grava nota, pick e as tags print/<produto> e todo/edit, no mesmo formato do
digiKam, para o digiKam e o resto do rolo (status, print, albums) lerem igual. Etiqueta de cor só é lida. A janela (PyQt5) fica em `visualizador.py`,
importado só aqui: no servidor, sem PyQt5, os outros comandos continuam funcionando.
"""
import os
from pathlib import Path

from . import ficha as F
from .campos import montar_quadros, sessao_de
from .publicar import produtos_print
from .util import (Erro, RAIZES_FLUXO, TAGS_HIER, TAGS_PICK, exif_gravar, exif_ler, imagens, numeros, pick,
                   tags_hierarquicas, trava)

# (nome exibido, Label do XMP, cor na tela); a posição + 1 é o ColorLabel do digiKam. Só para mostrar
# a etiqueta que já existe (do digiKam ou do verde legado da gráfica): o classify não grava cor.
CORES = [
    ("Vermelho", "Red", "#e5484d"),
    ("Laranja", "Orange", "#f76b15"),
    ("Amarelo", "Yellow", "#ffc53d"),
    ("Verde", "Green", "#30a46c"),
    ("Azul", "Blue", "#0090ff"),
    ("Roxo", "Magenta", "#8e4ec6"),
    ("Cinza", "Gray", "#8b8d98"),
]
_POR_LABEL = {c[1].lower(): i for i, c in enumerate(CORES)}
_POR_LABEL["purple"] = 5  # Lightroom chama de Purple

LER = (*TAGS_PICK, *TAGS_HIER, "XMP-xmp:Rating", "XMP-xmp:Label", "XMP-digiKam:ColorLabel", "Orientation")
RAW = {".dng", ".orf"}  # mostrados pela prévia JPEG embutida


def args_nota(n):
    """Nota 0 (sem nota) a 5 estrelas: XMP do digiKam e o Rating do EXIF, que o Windows lê."""
    return [f"-XMP-xmp:Rating={n}", f"-IFD0:Rating={n}", f"-IFD0:RatingPercent={[0, 1, 25, 50, 75, 99][n]}"]


def args_pick(valor):
    """'accepted', 'rejected' ou None no PickLabel do digiKam (1 recusada, 3 aceita), que `util.pick` lê.
    O xmpDM:pick do Lightroom fica de fora: o exiftool 12.40 do PC não conhece a tag."""
    return [f"-XMP-digiKam:PickLabel={ {'accepted': 3, 'rejected': 1}.get(valor, '') }"]


def ler(dados):
    """Classificação de uma foto lida com exif_ler(..., *LER, numerico=True)."""
    try:
        cl = int(dados.get("ColorLabel") or 0)
    except ValueError:
        cl = 0
    cor = cl - 1 if 1 <= cl <= len(CORES) else _POR_LABEL.get(str(dados.get("Label", "")).lower())
    try:
        nota = max(0, min(5, int(dados.get("Rating") or 0)))
    except ValueError:
        nota = 0
    tags = {t for t in tags_hierarquicas(dados) if t.partition("/")[0].lower() in RAIZES_FLUXO}
    return {"rating": nota, "color": cor, "pick": pick(dados), "tags": tags, "orientation": dados.get("Orientation")}


def _chave(nome):
    return " ".join(str(nome).split()).lower()  # como o rolo albums: maiúsculas e espaços não separam


def sessoes(pasta, arqs):
    """{sessão do álbum: [arquivos]} na ordem do rolo, pelo roll.yaml (vazio sem roll.yaml)."""
    if not F.caminho(pasta).exists():
        return {}
    fi = F.ler(pasta)
    num = numeros(arqs)
    quadros = montar_quadros(fi, max(num.values(), default=0))
    grupos = {}
    for a in arqs:
        grupos.setdefault(sessao_de(fi["roll"], quadros.get(num[a], {})), []).append(a)
    return grupos


def executar(cfg, eq, args):
    pasta = cfg.resolver(args.folder) if args.folder else Path.cwd()
    if not pasta.is_dir():
        raise Erro(f"Pasta não encontrada: {args.folder}")
    arqs = imagens(pasta)  # só originais: nota e pick valem para o quadro, não para _vN/_edited
    if not arqs:
        raise Erro(f"Nenhuma foto em {cfg.relativo(pasta)}")
    grupos = sessoes(pasta, arqs)
    if args.album:
        if not grupos:
            raise Erro(f"{cfg.relativo(pasta)} não tem roll.yaml: sem álbuns para escolher.")
        achados = [s for s in grupos if _chave(s) == _chave(args.album)]
        if not achados:
            raise Erro(f"Álbum \"{args.album}\" não está no roll.yaml. Álbuns: "
                       + "; ".join(f"{s} ({len(fs)})" for s, fs in grupos.items()))
        arqs = grupos[achados[0]]
        print(f"Álbum {achados[0]}:", end=" ")
    elif len(grupos) > 1:
        print(f"Este rolo tem {len(grupos)} álbuns; para classificar um por vez:")
        for s, fs in grupos.items():
            print(f"  rolo classify {cfg.relativo(pasta)} --album \"{s}\"   ({len(fs)} fotos)")
        print("Abrindo todas as fotos.", end=" ")
    try:
        from . import visualizador
    except ImportError as e:
        raise Erro(f"O `rolo classify` precisa do PyQt5 nesta máquina ({e}). Veja o README (seção Instalação).")
    produtos = list(produtos_print(eq)[0])
    if len(produtos) > 9:
        print("[aviso] só os 9 primeiros produtos de print_products têm atalho (Ctrl+1…9).")
    exif = exif_ler(arqs, *LER, numerico=True)
    meta = {str(a): ler(exif.get(str(a), {})) for a in arqs}
    print(f"{len(arqs)} fotos em {cfg.relativo(pasta)}. Atalhos: README, seção `rolo classify`.")

    stderr = None
    if not args.debug:
        # libtiff enche o terminal de avisos inofensivos sobre tags desconhecidas dos scanners
        stderr = os.dup(2)
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, 2)
        os.close(devnull)
    if args.dry_run:
        print("--dry-run: nada é gravado nas fotos; a classificação some ao fechar.")
    try:
        if args.dry_run:  # sem gravar, sem trava: dá para gravar um react com `rolo apply` rodando
            visualizador.abrir([str(a) for a in arqs], meta, lambda lotes: None, produtos[:9],
                                reels=args.reels, react=args.react)
        else:
            with trava(pasta):  # a sessão inteira: nada de `rolo apply` gravando junto
                visualizador.abrir([str(a) for a in arqs], meta, gravar, produtos[:9],
                                reels=args.reels, react=args.react)
    finally:
        if stderr is not None:
            os.dup2(stderr, 2)
            os.close(stderr)


def gravar(lotes):
    """Chamado pela janela numa thread de fundo: [(arquivo, args)]."""
    exif_gravar(lotes, mostrar_erros=False)
