"""rolo print (tags print/<produto>) / rolo albums (pick label): exporta JPGs do digiKam e envia."""
import re
import shlex
import shutil
import subprocess

from . import ficha as F
from .campos import TAG_AI, album_de, montar_quadros
from .ia import CAMPOS_KW, _vocabulario
from .util import (RAIZES_FLUXO, TAGS_HIER, TAGS_PICK, pick, Erro, exif_gravar, exif_ler, imagens, ligado, numeros,
                   para_jpg, precisa, rodar, tags_hierarquicas, trava, versao_mais_recente)

CORES = {"red": "Red", "orange": "Orange", "yellow": "Yellow", "green": "Green", "blue": "Blue",
         "purple": "Magenta", "gray": "Gray", "grey": "Gray", "black": "Black", "white": "White",
         "vermelho": "Red", "laranja": "Orange", "amarelo": "Yellow", "verde": "Green", "azul": "Blue",
         "magenta": "Magenta", "roxo": "Magenta", "cinza": "Gray", "preto": "Black", "branco": "White"}
DIGIKAM_ID = {"1": "Red", "2": "Orange", "3": "Yellow", "4": "Green", "5": "Blue", "6": "Magenta",
              "7": "Gray", "8": "Black", "9": "White"}

# Tags copiadas do original para o JPG exportado (sem tags técnicas de DNG/TIFF e sem Orientation,
# porque a versão editada pode já estar girada).
COPIAR = ["-IFD0:Make", "-IFD0:Model", "-IFD0:Artist", "-IFD0:Copyright", "-IFD0:ImageDescription",
          "-ExifIFD:all", "-GPS:all", "-XMP:all", "-IPTC:all", "--Orientation", "--XMP-tiff:all",
          "--XMP-crs:all", "--XMP-xmpMM:all"]

OBRIGATORIOS = ["Make", "Model", "Artist", "Copyright", "DateTimeOriginal", "Description"]


def _cor(etiqueta):
    return CORES.get(etiqueta.lower(), etiqueta.capitalize())


# ------------------------------------------------------------------ rolo print

# Lidas de cada foto para saber o que vai para a gráfica: etiqueta de cor (legado) e tags print/<produto>.
LER_PRINT = ("XMP-xmp:Label", "XMP-digiKam:ColorLabel", *TAGS_HIER)
TOLERANCIA = 0.03  # diferença relativa de proporção aceita antes de avisar


def proporcao(tamanho):
    """Lado maior / lado menor de um papel: '10x15' → 1.5, 'A3' → 1.414…; None se não entender."""
    t = str(tamanho).strip().lower().replace(",", ".")
    if re.fullmatch(r"a\d{1,2}", t):
        return 2 ** 0.5
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*x\s*(\d+(?:\.\d+)?)", t)
    if m and float(m[1]) and float(m[2]):
        a, b = float(m[1]), float(m[2])
        return max(a, b) / min(a, b)
    return None


def produtos_print(eq):
    """({produto: tamanho} de conventions.print_products, produto da etiqueta de cor legada ou None)."""
    prods = eq.conv.get("print_products") or {}
    legado = eq.conv.get("print_label_product")
    if legado and legado not in prods:
        raise Erro(f"conventions.print_label_product '{legado}' não está em print_products ({', '.join(prods)})")
    for nome, tamanho in prods.items():
        if proporcao(tamanho) is None:
            raise Erro(f"print_products.{nome}: tamanho '{tamanho}' não reconhecido (use LxA em cm, ex. 10x15, ou A4, A3…)")
    return prods, legado


def _tags_print(d):
    """Nomes depois de print/ nas tags do digiKam (TagsList usa /, HierarchicalSubject usa |)."""
    nomes = set()
    for t in tags_hierarquicas(d):
        raiz, _, resto = t.partition("/")
        if raiz.lower() == "print" and resto:
            nomes.add(resto)
    return nomes


def separar_print(dados, eq):
    """dados: {arquivo: EXIF lido com LER_PRINT}, na ordem das fotos.
    Devolve ({produto: [arquivos]}, {tag print/ fora de print_products: [arquivos]})."""
    prods, legado = produtos_print(eq)
    cor = _cor(eq.conv.get("print_label", "green")) if legado else None
    por_prod, desconhecidas = {}, {}
    for a, d in dados.items():
        nomes = _tags_print(d)
        if cor and cor in (str(d.get("Label", "")).capitalize(), DIGIKAM_ID.get(str(d.get("ColorLabel", "")))):
            nomes.add(legado)
        for n in sorted(nomes):
            (por_prod if n in prods else desconhecidas).setdefault(n, []).append(a)
    return {p: por_prod[p] for p in prods if p in por_prod}, desconhecidas


def ja_impressas(cfg, pasta, hist, produto, legado):
    """Nomes (sem extensão) das fotos da pasta já enviadas à gráfica neste produto. O histórico antigo,
    de antes dos produtos (`files`, ou só os JPGs em _outbox/print/<rolo>/), conta para o produto legado."""
    h = hist.get("print") or {}
    feitas = set((h.get("products") or {}).get(produto) or [])
    if produto == legado:
        feitas |= set(h.get("files") or [])
        antiga = cfg.outbox / "print" / pasta.name
        if not h and antiga.is_dir():
            feitas |= {p.stem for p in antiga.iterdir()}
    return feitas


def _proporcoes(jpgs):
    """{jpg: lado maior / lado menor}."""
    dados = exif_ler(jpgs, "ImageWidth", "ImageHeight", numerico=True)
    saida = {}
    for j in jpgs:
        d = dados.get(str(j), {})
        w, h = d.get("ImageWidth"), d.get("ImageHeight")
        if w and h:
            saida[j] = max(w, h) / min(w, h)
    return saida


def _fmt_prop(r):
    return "1:" + f"{r:.2f}".replace(".", ",")


def para_portfolio(pasta, modo):
    """Originais da pasta pela pick label do digiKam.
    modo None (padrão): tudo menos as recusadas. modo "accepted": só as aceitas."""
    if modo not in (None, "accepted"):
        raise Erro(f"conventions.portfolio_pick inválido: '{modo}' (use accepted ou remova a chave)")
    arquivos = imagens(pasta)
    dados = exif_ler(arquivos, *TAGS_PICK)
    picks = {a: pick(dados.get(str(a), {})) for a in arquivos}
    if modo == "accepted":
        return [a for a in arquivos if picks[a] == "accepted"]
    return [a for a in arquivos if picks[a] != "rejected"]


def exportar(original, destino, lado_maior, qualidade):
    fonte = versao_mais_recente(original)
    if fonte.suffix.lower() in (".jpg", ".jpeg") and not lado_maior:
        shutil.copy2(fonte, destino)  # já é JPG: sem recompressão
    else:
        para_jpg(fonte, destino, lado_maior=lado_maior, qualidade=qualidade)
    rodar(["exiftool", "-q", "-q", "-overwrite_original", "-charset", "filename=utf8",
           "-tagsFromFile", str(original), *COPIAR, str(destino)], capture_output=True)
    exif_gravar([(destino, args_sem_fluxo(exif_ler([destino], *CAMPOS_KW).get(str(destino), {})))])
    return fonte


def args_sem_fluxo(d):
    """Argumentos do exiftool que tiram de um JPG exportado as tags de fluxo (print/…, todo/…) e a folha
    que o digiKam copia delas para dc:Subject e IPTC:Keywords. d: EXIF lido com exif_ler(..., *CAMPOS_KW)."""
    tags = tags_hierarquicas(d)
    fluxo = {t for t in tags if t.partition("/")[0].lower() in RAIZES_FLUXO}
    folhas = {t.rsplit("/", 1)[-1] for t in fluxo} - {t.rsplit("/", 1)[-1] for t in tags - fluxo}
    args = []
    for t in sorted(fluxo):
        args += [f"-XMP-digiKam:TagsList-={t}", f"-XMP-lr:HierarchicalSubject-={t.replace('/', '|')}"]
    for f in sorted(folhas):
        args += [f"-XMP-dc:Subject-={f}", f"-IPTC:Keywords-={f}"]
    return args


def _enviar_rclone(local, remoto):
    precisa("rclone")
    print(f"  enviando para {remoto} …")
    rodar(["rclone", "copy", str(local), remoto, "--progress"])


def grafica(cfg, eq, args):
    """Exporta, por produto (tag print/<produto> no digiKam), as fotos ainda não enviadas e envia à gráfica.
    Sem PASTA, junta as pendentes de todos os rolos."""
    precisa("exiftool")
    prods, legado = produtos_print(eq)
    if not prods:
        raise Erro("Nenhum produto em conventions.print_products do equipment.yaml")
    if args.folder:
        pastas = [cfg.resolver(args.folder)]
    else:
        from .status import _pastas_de_rolo
        pastas = _pastas_de_rolo(cfg)

    pedido = {p: [] for p in prods}  # produto → [(pasta, [arquivos])]
    marcadas = 0
    for pasta in pastas:
        arqs = imagens(pasta)
        dados = exif_ler(arqs, *LER_PRINT)
        por_prod, desconhecidas = separar_print({a: dados.get(str(a), {}) for a in arqs}, eq)
        for tag, fotos in desconhecidas.items():
            print(f"[aviso] {cfg.relativo(pasta)}: {len(fotos)} foto(s) com a tag print/{tag}, "
                  f"que não está em print_products (ficam de fora)")
        hist = F.historico(pasta)
        for prod, fotos in por_prod.items():
            marcadas += len(fotos)
            if not args.again:
                feitas = ja_impressas(cfg, pasta, hist, prod, legado)
                fotos = [a for a in fotos if a.stem not in feitas]
            if fotos:
                pedido[prod].append((pasta, fotos))

    total = sum(len(f) for grupos in pedido.values() for _, f in grupos)
    if not total:
        if not marcadas:
            onde = cfg.relativo(pastas[0]) if args.folder else "nenhum rolo"
            raise Erro(f"Nenhuma foto com tag print/<produto> em {onde} (produtos: {', '.join(prods)})")
        print(f"Gráfica: nada novo para enviar ({marcadas} foto(s) já enviada(s); --again reenvia).")
        return

    remoto = cfg["ROLO_RCLONE_PRINT"]
    enviar = not args.no_upload and remoto
    print(f"Gráfica: {total} foto(s) → {cfg.relativo(cfg.outbox / 'print')}")
    for prod, grupos in pedido.items():
        if not grupos:
            continue
        n = sum(len(f) for _, f in grupos)
        print(f"\n{prod} ({n})")
        alvo, fora = proporcao(prods[prod]), []
        i = 0
        for pasta, fotos in grupos:
            saida = cfg.outbox / "print" / prod / pasta.name
            saida.mkdir(parents=True, exist_ok=True)
            jpgs = []
            for a in fotos:
                i += 1
                fonte = exportar(a, saida / f"{a.stem}.jpg", None, 98)
                jpgs.append(saida / f"{a.stem}.jpg")
                print(f"  [{i}/{n}] {pasta.name}/{fonte.name}")
            fora += [j.name for j, r in _proporcoes(jpgs).items() if abs(r / alvo - 1) > TOLERANCIA]
            if enviar:
                _enviar_rclone(saida, f"{remoto.rstrip('/')}/{prod}/{pasta.name}")
                with trava(pasta):
                    F.registrar(pasta, "print", unir=True, produtos={prod: fotos})
        if fora:
            print(f"  [aviso] {len(fora)} foto(s) sem a proporção de {prods[prod]} ({_fmt_prop(alvo)}): "
                  f"peça \"sem corte\" à gráfica para não cortar a imagem")
            for nome in fora:
                print(f"    - {nome}")
    if not enviar:
        print("\nEnvio pulado (nada registrado como enviado).")
    print("Pronto.")


def _conferir(original, jpg):
    """Compara o EXIF do JPG com o do original; devolve lista de problemas."""
    tags = OBRIGATORIOS + ["LensModel", "FNumber", "ExposureTime", "ISO", "GPSLatitude", "Subject", "Title"]
    d = exif_ler([original, jpg], *tags)
    o, j = d[str(original)], d[str(jpg)]
    problemas = [f"faltou {t}" for t in tags if o.get(t) not in (None, "") and j.get(t) in (None, "")]
    problemas += [f"sem {t}" for t in OBRIGATORIOS if o.get(t) in (None, "")]
    subj = o.get("Subject") or []
    if TAG_AI in (subj if isinstance(subj, list) else [subj]):
        problemas.append(f"descrição da IA ainda não revisada (tag {TAG_AI})")
    return problemas


def args_sem_ia(d, grupos, q):
    """Argumentos do exiftool que tiram de um JPG o que a IA gravou e ninguém revisou (foto com ai:generated):
    título e descrição (voltam ao do roll.yaml, se houver), as keywords com prefixo de grupo do tags.yaml e
    a própria ai:generated, nos quatro campos de keyword. d: EXIF do JPG lido com exif_ler(..., *CAMPOS_KW)."""
    titulo, desc = q.get("title") or "", q.get("description") or ""
    args = [f"-XMP-dc:Title={titulo}", f"-IPTC:ObjectName={titulo[:64]}",
            f"-XMP-dc:Description={desc}", f"-ImageDescription={desc}", f"-UserComment={desc}",
            f"-IPTC:Caption-Abstract={desc[:2000]}"]
    for campo in CAMPOS_KW:
        v = d.get(campo.split(":")[1]) or []
        atuais = [str(x) for x in v] if isinstance(v, list) else [str(v)]
        args += [f"-{campo}-={k}" for k in atuais
                 if k == TAG_AI or (":" in k and k.partition(":")[0] in grupos)]
    return args


def _remoto_gphotos(base, album):
    base = base if base.endswith((":", "/")) else base + "/"
    return f"{base}album/{album}"


def _chave_album(nome):
    return " ".join(nome.split()).casefold()


def _grafia_existente(cfg):
    """Nome de cada álbum já exportado em _outbox/albuns/, pela chave sem maiúsculas: a pasta guarda a grafia
    com que o álbum foi criado no Immich e no Google Photos."""
    base = cfg.outbox / "albuns"
    nomes = sorted(p.name for p in base.iterdir() if p.is_dir() and not p.name.startswith("_")) if base.is_dir() else []
    grafia = {}
    for nome in nomes:
        grafia.setdefault(_chave_album(nome), nome)
    return grafia


def albums(cfg, eq, args):
    """Exporta as fotos ainda não enviadas, uma pasta por álbum, e envia uma única vez ao Immich e ao Google Photos."""
    pasta = cfg.resolver(args.folder)
    precisa("exiftool")
    fi = F.ler(pasta)
    rolo = fi["roll"]
    arqs = imagens(pasta)
    numero = numeros(arqs)
    quadros = montar_quadros(fi, max(numero.values(), default=0))
    modo = eq.conv.get("portfolio_pick")
    sel = para_portfolio(pasta, modo)
    if not sel:
        raise Erro(f"Nenhuma foto {'com pick aceita' if modo else 'não recusada'} em {cfg.relativo(pasta)}")
    hist = F.historico(pasta)
    enviadas = set((hist.get("albums") or {}).get("files") or []) | set((hist.get("portfolio") or {}).get("files") or [])
    novas = [a for a in sel if a.stem not in enviadas]
    if not novas:
        print(f"Álbuns: nada novo para enviar ({len(sel)} foto(s) já enviada(s)).")
        return
    # Mesmo álbum com outra grafia ("Som do bom" × "Som do Bom") usa a que já existe, para não criar outro.
    grafia = _grafia_existente(cfg)
    por_album = {}
    for a in novas:
        calculado = album_de(eq, rolo, numero[a], quadros[numero[a]])
        nome = grafia.setdefault(_chave_album(calculado), calculado)
        if nome != calculado and nome not in por_album:
            print(f"Álbum {calculado!r} → {nome!r} (já existe com essa grafia)")
        por_album.setdefault(nome, []).append(a)

    compartilhar = ligado(rolo.get("share", True))
    immich = compartilhar and ligado(cfg["ROLO_IMMICH"])
    gphotos = compartilhar and ligado(cfg["ROLO_GPHOTOS"])
    destinos = [d for d, sim in (("Immich", immich), ("Google Photos", gphotos)) if sim]
    staging = cfg.outbox / "albuns" / "_staging" / pasta.name
    criterio = "pick aceita" if modo else "todas menos as recusadas"
    print(f"Álbuns ({criterio}): {len(novas)} foto(s) nova(s)"
          + (f", {len(sel) - len(novas)} já enviada(s)" if len(sel) > len(novas) else ""))
    grupos = None
    bloqueadas = sem_revisao = 0
    enviados = 0
    with trava(pasta):
        if staging.exists():
            shutil.rmtree(staging)
        for nome, fotos in por_album.items():
            print(f"\n{nome}  ({len(fotos)})")
            pasta_album = staging / nome
            pasta_album.mkdir(parents=True)
            for a in list(fotos):
                jpg = pasta_album / f"{a.stem}.jpg"
                fonte = exportar(a, jpg, None, 95)
                todos = _conferir(a, jpg)
                problemas = [p for p in todos if TAG_AI not in p]
                graves = [p for p in problemas if p.startswith("faltou")]
                bloquear = graves and not args.force
                if len(problemas) < len(todos) and not bloquear:  # original com ai:generated
                    if grupos is None:
                        try:
                            grupos = set(_vocabulario(cfg))
                        except Erro as e:
                            print(f"  [aviso] {e} Só a tag {TAG_AI} sai das keywords.")
                            grupos = set()
                    d = exif_ler([jpg], *CAMPOS_KW).get(str(jpg), {})
                    exif_gravar([(jpg, args_sem_ia(d, grupos, quadros[numero[a]]))])
                    problemas.append("IA não revisada: vai sem título, descrição e tags da IA")
                    sem_revisao += 1
                print(f"  {a.name}" + (f" ← {fonte.name}" if fonte and fonte != a else "") + (f"  ⚠ {'; '.join(problemas)}" if problemas else "  ✓ EXIF completo"))
                if bloquear:
                    jpg.unlink()
                    fotos.remove(a)
                    bloqueadas += 1
        if bloqueadas:
            print(f"\n{bloqueadas} foto(s) não exportada(s) por EXIF incompleto (use --force).")
        if sem_revisao:
            print(f"{sem_revisao} foto(s) com {TAG_AI} saíram sem os campos da IA. Elas não serão reenviadas "
                  "depois da revisão.")
        if args.dry_run:
            print(f"\n(dry-run: JPGs em {cfg.relativo(staging)}, nada enviado nem registrado)")
            return
        if not compartilhar:
            print("\nroll.share: false → só exportando, sem enviar.")
        elif not destinos:
            print("\nNenhum destino configurado (ROLO_IMMICH e ROLO_GPHOTOS vazios): só exportando, sem registrar.")
        for nome, fotos in por_album.items():
            if not fotos:
                continue
            origem = staging / nome
            if immich:
                precisa("immich")
                print(f"  Immich: álbum {nome} …")
                rodar(["immich", "upload", "--album-name", nome, str(origem)])
            if gphotos:
                _enviar_rclone(origem, _remoto_gphotos(cfg["ROLO_GPHOTOS"], nome))
            final = cfg.outbox / "albuns" / nome
            final.mkdir(parents=True, exist_ok=True)
            for jpg in sorted(origem.iterdir()):
                shutil.move(str(jpg), str(final / jpg.name))
            enviados += bool(destinos)
            # registra álbum a álbum: se um envio falhar no meio, os já enviados não voltam.
            # Sem destino configurado (e share ligado) não registra: ligar um destino depois envia estas.
            if destinos or not compartilhar:
                F.registrar(pasta, "albums", fotos, unir=True, albuns={nome: fotos})
            print(f"  {len(fotos)} foto(s) → {cfg.relativo(final)}")
    shutil.rmtree(staging, ignore_errors=True)
    print("Pronto." + (f" Enviado para: {', '.join(destinos)}." if enviados else ""))


def reindexar_photoprism(cfg, pasta):
    modelo = cfg["ROLO_PHOTOPRISM_INDEX_CMD"]
    if not modelo:
        print("  PhotoPrism: ROLO_PHOTOPRISM_INDEX_CMD não configurado (reindexação automática dele vale).")
        return
    cmd = modelo.replace("{folder}", shlex.quote(str(cfg.relativo(pasta))))
    print(f"  PhotoPrism: {cmd}")
    if subprocess.run(cmd, shell=True).returncode != 0:
        print("  [aviso] reindexação do PhotoPrism falhou")
