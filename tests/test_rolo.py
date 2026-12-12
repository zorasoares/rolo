"""Testes sem arquivos de imagem: rode com `python3 -m unittest discover tests` na pasta do repositório."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from rolo import ficha as F  # noqa: E402
from rolo.campos import args_quadro, faixa_numeros, montar_quadros, quadro_do_arquivo  # noqa: E402
from rolo.equip import Equipamentos  # noqa: E402

FIXTURE = RAIZ / "tests" / "fixtures" / "exifnotes_paulista.json"
EQUIP = RAIZ.parent / "equipment.yaml"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        shutil.copy(EQUIP, self.tmp / "equipment.yaml")
        self.eq = Equipamentos(self.tmp / "equipment.yaml")
        self.rolo = {"camera": "OM1n", "film": "kodakdoublex", "lens": "zuiko50", "date": "2026-11-15",
                     "iso": 250, "title": "paulista", "count": 36, "offset": 0}

    def tearDown(self):
        shutil.rmtree(self.tmp)


class TestExifNotes(Base):
    def test_sugestoes_usam_aliases(self):
        s = F.sugestoes_rolo(self.eq, F.ler_exifnotes(FIXTURE))
        self.assertEqual((s["camera"], s["film"], s["iso"], s["title"]), ("OM1n", "kodakdoublex", 250, "paulista"))

    def test_aliases_de_filmes_rebatizados(self):
        self.assertEqual(self.eq.procurar("films", "Sunny 400"), "kodakvision3-250d")
        self.assertEqual(self.eq.procurar("films", "Cosmos 800"), "kodakvision3-500t")

    def test_quadros(self):
        qs = F.quadros_exifnotes(self.eq, F.ler_exifnotes(FIXTURE), self.rolo, "ignore")
        q1, q8 = qs
        self.assertEqual((q1["n"], q1["lens"], q1["shutter"], q1["aperture"], q1["flash"]),
                         (1, "zuiko50", "1/60", "4.0", True))
        self.assertEqual(q1["filters"], ["Hoya Skylight 1B"])
        self.assertNotIn("date", q1)  # 17/11 está a mais de 1 dia do rolo (15/11)
        self.assertEqual((q8["n"], q8["lens"], q8["description"]), (8, "vivitar80-200", "maria"))

    def test_politica_rolo_hora(self):
        q1 = F.quadros_exifnotes(self.eq, F.ler_exifnotes(FIXTURE), self.rolo, "roll-time")[0]
        self.assertEqual(q1["date"], "2026-11-15 23:06")

    def test_offset(self):
        self.rolo["offset"] = 2
        self.assertEqual(F.quadros_exifnotes(self.eq, F.ler_exifnotes(FIXTURE), self.rolo, "ignore")[0]["n"], 3)

    def test_arquivos_invertidos(self):
        self.rolo["files_reversed"] = True
        q1, q8 = F.quadros_exifnotes(self.eq, F.ler_exifnotes(FIXTURE), self.rolo, "ignore")
        self.assertEqual((q1["n"], q8["n"]), (36, 29))  # quadro 1 do filme = último arquivo
        self.rolo["offset"] = 2
        self.assertEqual(F.quadros_exifnotes(self.eq, F.ler_exifnotes(FIXTURE), self.rolo, "ignore")[0]["n"], 34)

    def test_endereco(self):
        e = F.endereco("Av. Paulista, 1578 - Bela Vista, São Paulo - SP, 01310-200, Brazil")
        self.assertEqual(e, {"country": "Brazil", "city": "São Paulo", "state": "SP",
                             "location": "Av. Paulista, 1578", "sublocation": "Bela Vista"})


class TestFicha(Base):
    def test_prioridade_exifnotes(self):
        fi = {"roll": self.rolo,
              "ranges": [{"frames": "1-10", "source": "skill", "location": "MASP", "lat": -23.56, "lon": -46.65,
                          "lens": "zuiko28", "start": "2026-11-15 14:00", "end": "2026-11-15 15:00"}],
              "frames": [{"n": 1, "source": "exifnotes", "lens": "zuiko50", "lat": -23.54, "lon": -46.64},
                         {"n": 2, "source": "manual", "description": "x"}]}
        q = montar_quadros(fi, 36)
        self.assertEqual((q[1]["lens"], q[1]["lat"]), ("zuiko50", -23.54))
        self.assertEqual((q[2]["lens"], q[2]["description"], q[2]["location"]), ("zuiko28", "x", "MASP"))
        datas = [q[n]["date"] for n in range(1, 11)]
        self.assertEqual(datas, sorted(datas))
        self.assertTrue(datas[-1] <= "2026-11-15 15:00:00")
        self.assertNotIn("lens", q[11])

    def test_horarios_com_arquivos_invertidos(self):
        self.rolo["files_reversed"] = True
        fi = {"roll": self.rolo, "ranges": [{"frames": "27-36", "source": "skill",
                                             "start": "2026-11-15 14:00", "end": "2026-11-15 15:00"}]}
        q = montar_quadros(fi, 36)
        self.assertEqual(q[36]["date"], "2026-11-15 14:00:00")  # arquivo 36 = quadro 1 = primeiro horário
        datas = [q[n]["date"] for n in range(36, 26, -1)]
        self.assertEqual(datas, sorted(datas))
        self.assertEqual((quadro_do_arquivo(self.rolo, 1), quadro_do_arquivo(self.rolo, 36)), (36, 1))
        del self.rolo["files_reversed"]
        self.assertEqual(quadro_do_arquivo(self.rolo, 1), 1)

    def test_gravar_e_ler(self):
        fi = {"roll": self.rolo, "frames": [{"n": 3, "source": "manual", "people": ["Ana"]}]}
        F.gravar(self.tmp, fi)
        self.assertEqual(F.ler(self.tmp)["frames"][0]["people"], ["Ana"])
        self.assertEqual(F.ler(self.tmp)["roll"]["date"], "2026-11-15")  # data continua texto

    def test_faixa_numeros(self):
        self.assertEqual(faixa_numeros("1-3,7, 9-10"), [1, 2, 3, 7, 9, 10])

    def test_lente_de_outra_camera(self):
        self.rolo["camera"] = "PEN-EES2"
        args = args_quadro(self.eq, self.rolo, 1, {"lens": "zuiko50"})
        # lente fixa: sempre a dela, mesmo com outra lente no quadro
        self.assertIn("-LensModel=D.Zuiko 30mm f/2.8", args)
        self.assertIn("-FocalLength=30", args)
        self.assertFalse(any("Zuiko 50mm" in a for a in args))


class TestEquipamentos(Base):
    def test_adicionar_alias_preserva_comentarios(self):
        self.eq.adicionar_alias("lenses", "zuiko28", "28mm 2.8 Zuiko")
        self.assertEqual(self.eq.procurar("lenses", "28mm 2.8 Zuiko"), "zuiko28")
        self.assertIn("# Equipment database", (self.tmp / "equipment.yaml").read_text())



class TestConfig(Base):
    def test_resolver_prefere_inbox_ao_diretorio_atual(self):
        import os
        from unittest import mock
        from rolo.config import Config
        (self.tmp / "acervo" / "_inbox" / "rolo").mkdir(parents=True)
        (self.tmp / "cwd" / "rolo").mkdir(parents=True)
        (self.tmp / "acervo" / "rolo").mkdir()  # para "../rolo" a partir de _inbox/ existir e precisar ser ignorado
        with mock.patch.dict(os.environ, {"FOTOS_ROOT": str(self.tmp / "acervo")}):
            cfg = Config()
        anterior = os.getcwd()
        os.chdir(self.tmp / "cwd")
        try:
            self.assertEqual(cfg.resolver("rolo", cfg.inbox), (cfg.inbox / "rolo").resolve())
            self.assertEqual(cfg.resolver("rolo"), (self.tmp / "cwd" / "rolo").resolve())
            # explicitamente relativo: sempre o diretório atual, mesmo existindo em _inbox/
            self.assertEqual(cfg.resolver("./rolo", cfg.inbox), (self.tmp / "cwd" / "rolo").resolve())
            self.assertEqual(cfg.resolver(".", cfg.inbox), (self.tmp / "cwd").resolve())
            os.chdir(self.tmp / "cwd" / "rolo")
            self.assertEqual(cfg.resolver("../rolo", cfg.inbox), (self.tmp / "cwd" / "rolo").resolve())
        finally:
            os.chdir(anterior)


class TestImportar(Base):
    """Dentro de _inbox/ os scans são movidos e a subpasta vazia é apagada; fora, copiados e a origem fica."""

    def importar(self, origem, criar=True):
        import argparse
        import os
        from unittest import mock
        from rolo import importar
        from rolo.config import Config
        with mock.patch.dict(os.environ, {"FOTOS_ROOT": str(self.tmp / "acervo")}):
            cfg = Config()
        cfg.inbox.mkdir(parents=True, exist_ok=True)
        origem = origem(cfg)
        if criar:
            origem.mkdir(parents=True, exist_ok=True)
            for n in (1, 2):
                (origem / f"scan{n}.jpg").write_bytes(b"x")
        args = argparse.Namespace(inbox=str(origem), exifnotes=None, camera="OM1n", film="kodakgold200",
                                  lens=None, iso=None, date="2026-11-15", title="teste", reversed=False)
        with mock.patch.object(importar, "precisa"), mock.patch.object(importar, "interativo", return_value=False), \
             mock.patch.object(importar, "exif_gravar"):
            destino = importar.executar(cfg, self.eq, args)
        self.assertEqual(len(list(destino.glob("*.jpg"))), 2)
        return cfg, origem

    def test_fora_de_inbox_copia_e_mantem_origem(self):
        _, origem = self.importar(lambda cfg: self.tmp / "downloads" / "rolo12")
        self.assertEqual(sorted(p.name for p in origem.iterdir()), ["scan1.jpg", "scan2.jpg"])

    def test_subpasta_de_inbox_move_e_apaga(self):
        _, origem = self.importar(lambda cfg: cfg.inbox / "rolo12")
        self.assertFalse(origem.exists())

    def test_raiz_de_inbox_move_mas_nao_apaga(self):
        cfg, origem = self.importar(lambda cfg: cfg.inbox)
        self.assertTrue(cfg.inbox.is_dir())
        self.assertEqual(list(origem.glob("*.jpg")), [])

    def test_pasta_inexistente_e_erro(self):
        from rolo.util import Erro
        with self.assertRaises(Erro):
            self.importar(lambda cfg: self.tmp / "nao-existe", criar=False)


class TestPick(unittest.TestCase):
    def test_pick(self):
        from rolo.util import pick
        self.assertEqual(pick({"PickLabel": 3, "Pick": 1}), "accepted")
        self.assertEqual(pick({"Pick": 1}), "accepted")          # só o campo do Lightroom
        self.assertEqual(pick({"PickLabel": 1, "Pick": -1}), "rejected")
        self.assertEqual(pick({"PickLabel": 2}), "pending")
        self.assertIsNone(pick({}))

    def test_portfolio_modos(self):
        from unittest import mock
        from rolo import publicar
        arqs = [Path(f"/x/{n}.tif") for n in ("aceita", "recusada", "pendente", "sem")]
        dados = {"/x/aceita.tif": {"PickLabel": 3}, "/x/recusada.tif": {"PickLabel": 1},
                 "/x/pendente.tif": {"PickLabel": 2}, "/x/sem.tif": {}}
        with mock.patch.object(publicar, "imagens", return_value=arqs), \
             mock.patch.object(publicar, "exif_ler", return_value=dados):
            self.assertEqual([a.stem for a in publicar.para_portfolio("/x", None)], ["aceita", "pendente", "sem"])
            self.assertEqual([a.stem for a in publicar.para_portfolio("/x", "accepted")], ["aceita"])


class TestVersoes(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def criar(self, *nomes):
        for n in nomes:
            (self.tmp / n).touch()

    def test_edited_vence_versoes_do_digikam(self):
        from rolo.util import imagens, versao_mais_recente
        self.criar("rolo_01.tif", "rolo_01_v1.jpg", "rolo_01_v2.jpg", "rolo_01_edited.jpg", "rolo_011.tif")
        self.assertEqual([p.name for p in imagens(self.tmp)], ["rolo_01.tif", "rolo_011.tif"])
        self.assertEqual(versao_mais_recente(self.tmp / "rolo_01.tif").name, "rolo_01_edited.jpg")
        self.assertEqual(versao_mais_recente(self.tmp / "rolo_011.tif").name, "rolo_011.tif")

    def test_sem_edited_usa_maior_vN(self):
        from rolo.util import versao_mais_recente
        self.criar("rolo_02.tif", "rolo_02_v1.jpg", "rolo_02_v10.jpg", "rolo_02_v9.jpg")
        self.assertEqual(versao_mais_recente(self.tmp / "rolo_02.tif").name, "rolo_02_v10.jpg")

    def test_edited_n_do_rapidraw(self):
        from rolo.util import imagens, versao_mais_recente
        self.criar("rolo_03.tif", "rolo_03_v4.jpg", "rolo_03_edited.jpg", "rolo_03_edited_1.jpg", "rolo_03_edited_2.jpg")
        self.assertEqual([p.name for p in imagens(self.tmp)], ["rolo_03.tif"])
        self.assertEqual(versao_mais_recente(self.tmp / "rolo_03.tif").name, "rolo_03_edited_2.jpg")


class TestStatus(Base):
    def test_esperado_so_tags_conferidas(self):
        from rolo.status import _esperado
        q = {"lat": -23.5, "lon": -46.6, "city": "São Paulo", "description": "editável no digiKam"}
        e = _esperado(self.eq, self.rolo, 3, q)
        self.assertEqual((e["GPSLatitude"], e["City"], e["ImageNumber"]), ("23.5", "São Paulo", "3"))
        self.assertNotIn("ImageDescription", e)

    def test_igual(self):
        from rolo.status import _igual
        self.assertTrue(_igual("23.5530291", 23.55302909))
        self.assertTrue(_igual("2026:10:17 21:12:03", "2026:10:17 21:12:03"))
        self.assertFalse(_igual("SP", None))
        self.assertFalse(_igual("23.55", 23.56))

    def test_historico(self):
        F.registrar(self.tmp, "print", [self.tmp / "a_01.tif", self.tmp / "a_02.tif"])
        F.registrar(self.tmp, "apply")
        h = F.historico(self.tmp)
        self.assertEqual(h["print"]["files"], ["a_01", "a_02"])
        self.assertIn("at", h["apply"])


class TestIA(unittest.TestCase):
    VOCAB = {"genre": ["party", "concert"], "light": ["neon"], "subject": ["stage"]}

    def test_esquema_restringe_ao_vocabulario_com_prefixo(self):
        from rolo.ia import MAX_KW, _esquema
        kw = _esquema(self.VOCAB)["properties"]["keywords"]
        self.assertEqual(kw["items"]["enum"], ["genre:concert", "genre:party", "light:neon", "subject:stage"])
        self.assertEqual(kw["maxItems"], MAX_KW)

    def test_separar_manda_fora_da_lista_para_sugestoes(self):
        from rolo.ia import _separar
        kws, fora = _separar({"keywords": ["Genre:Party", "cups", "genre:party"], "other": ["witch-costume"]},
                             {"genre:party", "genre:concert"})
        self.assertEqual(kws, ["genre:party"])
        self.assertEqual(fora, ["cups", "witch-costume"])

    def test_redo_versao_antiga_remove_tags_simples(self):
        from rolo.ia import _keywords_ia_antigas
        atuais = ["ai:generated", "são paulo", "copos", "film:Kodak Vision3 250D", "camera:Olympus Pen EES-2",
                  "filter:amarelo", "People/Alex", "multiple-exposure", "halloween"]
        self.assertEqual(_keywords_ia_antigas(atuais, set(self.VOCAB), {"multiple-exposure", "halloween"}),
                         ["ai:generated", "são paulo", "copos"])

    def test_redo_com_prefixo_preserva_tags_simples(self):
        from rolo.ia import _keywords_ia_antigas
        atuais = ["ai:generated", "genre:party", "light:neon", "framing:old-term", "minha-tag",
                  "camera:Olympus Pen EES-2", "projeto/halloween"]
        self.assertEqual(_keywords_ia_antigas(atuais, set(self.VOCAB) | {"framing"}, set()),
                         ["ai:generated", "genre:party", "light:neon", "framing:old-term"])


class TestAlbuns(Base):
    def setUp(self):
        super().setUp()
        # vintage na cópia do equipment (independe do equipment.yaml real)
        for cod in ("zuiko28", "zuiko50"):
            self.eq.lenses[cod]["vintage"] = True
            self.eq.lenses[cod]["cameras"] = ["OM1n", "EM5II"]
        self.digital = {"camera": "EM5II", "date": "2026-10-31", "title": "festa", "count": 10}

    def test_prefixo_filme(self):
        from rolo.campos import album_de
        fi = {"roll": self.rolo, "ranges": [{"frames": "1-14", "album": "2026 Halloween"},
                                            {"frames": "15-36", "album": "2026 Eleições", "personal": True}]}
        q = montar_quadros(fi, 36)
        self.assertEqual(album_de(self.eq, self.rolo, 3, q[3]), "Analog - 2026 Halloween")
        self.assertEqual(album_de(self.eq, self.rolo, 20, q[20]), "Analog - 2026 Eleições")  # personal no filme: Analog

    def test_padrao_sem_album(self):
        from rolo.campos import album_de
        self.assertEqual(album_de(self.eq, self.rolo, 1, {}), "Analog - 2026 paulista")
        self.assertEqual(album_de(self.eq, self.digital, 1, {}), "Photography - 2026 festa")

    def test_digital_lentes_misturadas(self):
        from rolo.campos import album_de
        fi = {"roll": self.digital, "ranges": [{"frames": "1-4", "lens": "zuiko50", "album": "2026 Halloween"},
                                               {"frames": "5-10", "album": "2026 Halloween"}]}
        q = montar_quadros(fi, 10)
        self.assertEqual({album_de(self.eq, self.digital, n, q[n]) for n in q},
                         {"Vintage - 2026 Halloween", "Photography - 2026 Halloween"})
        self.assertEqual(album_de(self.eq, self.digital, 1, {**q[1], "personal": True}), "2026 Halloween")

    def test_digital_grava_lente_explicita(self):
        args = args_quadro(self.eq, self.digital, 1, {"lens": "zuiko50", "album": "2026 Halloween", "personal": True})
        self.assertIn("-LensModel=Zuiko 50mm f/1.4", args)
        self.assertIn("-XMP-iptcExt:Event=2026 Halloween", args)
        self.assertIn("-XMP-dc:Subject+=personal", args)
        self.assertFalse(any(a.startswith("-LensModel") for a in args_quadro(self.eq, self.digital, 2, {})))
        self.assertFalse(any(a.startswith("-DateTimeOriginal") for a in args))  # data continua a da câmera

    def test_digital_ignora_lente_do_rolo(self):
        self.digital["lens"] = "vivitar80-200"  # `rolo import --lens` num rolo digital
        self.eq.lenses["vivitar80-200"]["cameras"] = ["OM1n"]
        args = args_quadro(self.eq, self.digital, 1, {})
        self.assertFalse(any(a.startswith("-LensModel") for a in args))  # fica a lente gravada pela câmera
        from rolo.campos import album_de
        self.assertEqual(album_de(self.eq, self.digital, 1, {}), "Photography - 2026 festa")
        self.rolo["lens"] = "zuiko28"  # no filme, a lente do rolo continua valendo
        self.assertIn("-LensModel=Zuiko 28mm f/2.8", args_quadro(self.eq, self.rolo, 1, {}))

    def test_sem_album_nem_personal_limpa(self):
        args = args_quadro(self.eq, self.rolo, 1, {})
        self.assertIn("-XMP-iptcExt:Event=", args)
        self.assertIn("-XMP-dc:Subject-=personal", args)
        args = args_quadro(self.eq, self.rolo, 1, {"album": "2026 X", "personal": True})
        self.assertNotIn("-XMP-dc:Subject-=personal", args[-1:])
        self.assertIn("-XMP-dc:Subject+=personal", args)

    def test_numeros_pelo_nome(self):
        from rolo.util import numeros
        arqs = [Path(n) for n in ("x_20261114_01.tif", "x_20261114_29.tif", "x_20261114_29_1.jpg",
                                  "x_20261114_29_a.jpg", "x_20261114_30.tif")]
        self.assertEqual(list(numeros(arqs).values()), [1, 29, 29, 29, 30])
        # nome fora do padrão: numera pela posição
        self.assertEqual(list(numeros([Path("a.tif"), Path("b.tif")]).values()), [1, 2])

    def test_ligado(self):
        from rolo.util import ligado
        for v in ("", None, False, "false", "OFF", "No", "0", 0, " off "):
            self.assertFalse(ligado(v), v)
        for v in ("on", True, "gphotos:", "1", "yes"):
            self.assertTrue(ligado(v), v)

    def test_config_chave_antiga_vazia_desliga(self):
        import io
        import os
        from contextlib import redirect_stderr
        from unittest import mock
        from rolo.config import Config
        err = io.StringIO()
        with mock.patch.dict(os.environ, {"ROLO_IMMICH_ALBUM": "", "ROLO_RCLONE_GPHOTOS": "gphotos:album/X"}), \
             mock.patch("rolo.config.ARQUIVO", self.tmp / "sem-config.yaml"), redirect_stderr(err):
            os.environ.pop("ROLO_IMMICH", None)
            os.environ.pop("ROLO_GPHOTOS", None)
            cfg = Config()
        self.assertEqual(cfg["ROLO_IMMICH"], "")
        self.assertEqual(cfg["ROLO_GPHOTOS"], "gphotos:")  # antiga com valor: só avisa
        self.assertIn("use ROLO_IMMICH", err.getvalue())
        self.assertIn("use ROLO_GPHOTOS", err.getvalue())

    def test_lente_vintage_em_camera_nao_listada(self):
        from rolo.util import Erro
        self.eq.lenses["vivitar80-200"]["cameras"] = ["OM1n"]
        with self.assertRaises(Erro) as ctx:
            args_quadro(self.eq, self.digital, 1, {"lens": "vivitar80-200"})
        self.assertIn("EM5II", str(ctx.exception))

    def test_historico_une_arquivos_e_albuns(self):
        F.registrar(self.tmp, "albums", ["a_01", "a_02"], unir=True, albuns={"Analog - X": ["a_01", "a_02"]})
        F.registrar(self.tmp, "albums", ["a_03"], unir=True, albuns={"Analog - Y": ["a_03"]})
        h = F.historico(self.tmp)["albums"]
        self.assertEqual(h["files"], ["a_01", "a_02", "a_03"])
        self.assertEqual(h["albums"], {"Analog - X": ["a_01", "a_02"], "Analog - Y": ["a_03"]})
        F.registrar(self.tmp, "print", ["b_01"])
        F.registrar(self.tmp, "print", ["b_02"])  # sem unir: substitui
        self.assertEqual(F.historico(self.tmp)["print"]["files"], ["b_02"])

    def test_tira_campos_da_ia(self):
        from rolo.publicar import args_sem_ia
        d = {"Subject": ["ai:generated", "genre:party", "film:Kodak Gold 200", "halloween", "People/Ana"],
             "TagsList": ["ai:generated", "light:neon"], "HierarchicalSubject": "ai:generated", "Keywords": []}
        args = args_sem_ia(d, {"genre", "light"}, {"title": "Festa"})
        self.assertIn("-XMP-dc:Title=Festa", args)                # título do roll.yaml fica
        self.assertIn("-XMP-dc:Description=", args)               # descrição da IA sai
        self.assertIn("-XMP-dc:Subject-=ai:generated", args)
        self.assertIn("-XMP-dc:Subject-=genre:party", args)
        self.assertIn("-XMP-digiKam:TagsList-=light:neon", args)
        self.assertIn("-XMP-lr:HierarchicalSubject-=ai:generated", args)
        self.assertFalse(any(k in a for a in args for k in ("film:", "halloween", "People/")))

    def test_status_apply_depois_do_envio(self):
        from rolo.status import OK, PENDENTE, etapa_albuns
        eleg = [Path("/x/a_01.tif"), Path("/x/a_02.tif")]
        hist = {"albums": {"at": "2026-11-20 10:00", "files": ["a_01", "a_02"], "albums": {"Analog - X": ["a_01", "a_02"]}},
                "apply": {"at": "2026-11-20 11:00"}}
        e = etapa_albuns(hist, eleg, "r")
        self.assertEqual(e.estado, OK)
        self.assertIn("dados antigos no Immich/Google", e.detalhe)
        self.assertEqual(etapa_albuns({"portfolio": {"at": "2026-01-01 00:00", "files": ["a_01", "a_02"]}},
                                      eleg, "r").estado, OK)  # portfolio legado conta como enviado
        e = etapa_albuns({"albums": {"at": "2026-11-20 10:00", "files": ["a_01"]}}, eleg, "r")
        self.assertEqual((e.estado, e.detalhe.split()[0]), (PENDENTE, "1"))
        self.assertEqual(etapa_albuns({}, eleg, "r").estado, PENDENTE)

    def test_status_editar(self):
        from rolo.status import OK, PENDENTE, PULADO, etapa_editar
        arqs = [self.tmp / f"r_{n:02}.tif" for n in (1, 2, 3)]
        for a in arqs:
            a.touch()
        (self.tmp / "r_02_edited.jpg").touch()
        num = {a: n for n, a in enumerate(arqs, 1)}
        d = {arqs[0]: {"TagsList": "todo/edit"}, arqs[1]: {"HierarchicalSubject": ["todo|edit"]}, arqs[2]: {}}
        e = etapa_editar(d, num)
        self.assertEqual((e.estado, e.lateral, e.detalhe.split()[0]), (PENDENTE, True, "1"))
        (self.tmp / "r_01_v1.tif").touch()
        self.assertEqual(etapa_editar(d, num).estado, OK)
        self.assertEqual(etapa_editar({a: {} for a in arqs}, num).estado, PULADO)

    def test_remoto_gphotos(self):
        from rolo.publicar import _remoto_gphotos
        self.assertEqual(_remoto_gphotos("gphotos:", "Analog - X"), "gphotos:album/Analog - X")
        self.assertEqual(_remoto_gphotos("gphotos:fotos", "Y"), "gphotos:fotos/album/Y")


class TestEnvioAlbuns(Base):
    """rolo albums com exportação e envio simulados: o que é enviado, para onde e o que fica registrado."""

    class Cfg:
        def __init__(self, tmp, **valores):
            self.outbox = tmp / "_outbox"
            self.valores = {"ROLO_IMMICH": "on", "ROLO_GPHOTOS": "gphotos:", **valores}

        def __getitem__(self, chave):
            return self.valores[chave]

        def resolver(self, caminho, *bases):
            return Path(caminho)

        def relativo(self, caminho):
            return Path(caminho)

    def setUp(self):
        super().setUp()
        from unittest import mock
        from rolo import publicar
        self.pasta = self.tmp / "rolo"
        self.pasta.mkdir()
        self.arqs = [self.pasta / f"r_{n:02}.tif" for n in range(1, 5)]
        for a in self.arqs:
            a.touch()
        self.rolo["count"] = 4
        F.gravar(self.pasta, {"roll": self.rolo, "ranges": [{"frames": "1-2", "album": "2026 Halloween"},
                                                            {"frames": "3-4", "album": "2026 Eleições"}]})
        self.selecao = list(self.arqs)
        self.comandos = []
        for alvo, efeito in (("para_portfolio", lambda pasta, modo: list(self.selecao)),
                             ("exportar", lambda a, destino, lado, q: destino.touch()),
                             ("_conferir", lambda a, jpg: []),
                             ("precisa", lambda *p: None),
                             ("rodar", lambda cmd, **kw: self.comandos.append(cmd))):
            m = mock.patch.object(publicar, alvo, side_effect=efeito)
            m.start()
            self.addCleanup(m.stop)

    def rodar_albums(self, cfg=None, dry_run=False, force=False):
        from types import SimpleNamespace
        from rolo.publicar import albums
        self.comandos.clear()
        albums(cfg or self.Cfg(self.tmp), self.eq, SimpleNamespace(folder=self.pasta, dry_run=dry_run, force=force))

    def conferir(self, problemas):
        """_conferir devolve `problemas` para r_02 e nada para as outras."""
        from unittest import mock
        from rolo import publicar
        m = mock.patch.object(publicar, "_conferir", side_effect=lambda a, jpg: problemas if a.stem == "r_02" else [])
        m.start()
        self.addCleanup(m.stop)

    def test_destinos_desligados_por_off_false_no_0(self):
        for valor in ("off", "False", "no", "0", ""):
            self.selecao = list(self.arqs)
            (self.pasta / ".rolo-history.yaml").unlink(missing_ok=True)
            self.rodar_albums(self.Cfg(self.tmp, ROLO_IMMICH=valor))
            self.assertEqual({c[0] for c in self.comandos}, {"rclone"}, valor)

    def test_share_false_como_texto(self):
        self.rolo["share"] = "false"
        F.gravar(self.pasta, {"roll": self.rolo, "ranges": []})
        self.rodar_albums()
        self.assertEqual(self.comandos, [])

    def test_sem_destino_nao_registra(self):
        self.rodar_albums(self.Cfg(self.tmp, ROLO_IMMICH="", ROLO_GPHOTOS=""))
        self.assertEqual(self.comandos, [])
        self.assertNotIn("albums", F.historico(self.pasta))
        self.rodar_albums()  # destino ligado depois: envia tudo
        self.assertEqual(len([c for c in self.comandos if c[0] == "immich"]), 2)
        self.assertEqual(F.historico(self.pasta)["albums"]["files"], ["r_01", "r_02", "r_03", "r_04"])

    def test_ia_nao_revisada_sai_sem_campos_da_ia_e_e_enviada(self):
        from unittest import mock
        from rolo import publicar
        self.conferir(["descrição da IA ainda não revisada (tag ai:generated)"])
        gravados = []
        with mock.patch.object(publicar, "exif_ler", return_value={}) as ler, \
             mock.patch.object(publicar, "exif_gravar", side_effect=gravados.extend), \
             mock.patch.object(publicar, "_vocabulario", return_value={"genre": ["party"]}):
            ler.side_effect = lambda arqs, *t: {str(arqs[0]): {"Subject": ["ai:generated", "genre:party"]}}
            self.rodar_albums()
        self.assertEqual([jpg.name for jpg, _ in gravados], ["r_02.jpg"])
        self.assertIn("-XMP-dc:Subject-=ai:generated", gravados[0][1])
        self.assertIn("-XMP-dc:Subject-=genre:party", gravados[0][1])
        self.assertIn("r_02", F.historico(self.pasta)["albums"]["files"])
        final = self.tmp / "_outbox" / "albuns" / "Analog - 2026 Halloween"
        self.assertTrue((final / "r_02.jpg").exists())

    def test_exif_incompleto_bloqueia_ate_corrigir(self):
        self.conferir(["faltou GPSLatitude"])
        self.rodar_albums()
        self.assertNotIn("r_02", F.historico(self.pasta)["albums"]["files"])
        self.assertFalse((self.tmp / "_outbox" / "albuns" / "Analog - 2026 Halloween" / "r_02.jpg").exists())
        self.conferir([])
        self.rodar_albums()
        self.assertEqual([c[3] for c in self.comandos if c[0] == "immich"], ["Analog - 2026 Halloween"])
        self.assertIn("r_02", F.historico(self.pasta)["albums"]["files"])

    def test_exif_incompleto_com_force(self):
        self.conferir(["faltou GPSLatitude"])
        self.rodar_albums(force=True)
        self.assertIn("r_02", F.historico(self.pasta)["albums"]["files"])
        self.assertTrue((self.tmp / "_outbox" / "albuns" / "Analog - 2026 Halloween" / "r_02.jpg").exists())

    def test_envia_um_album_por_sessao(self):
        self.rodar_albums()
        albuns_immich = sorted(c[3] for c in self.comandos if c[0] == "immich")
        self.assertEqual(albuns_immich, ["Analog - 2026 Eleições", "Analog - 2026 Halloween"])
        remotos = sorted(c[3] for c in self.comandos if c[0] == "rclone")
        self.assertEqual(remotos, ["gphotos:album/Analog - 2026 Eleições", "gphotos:album/Analog - 2026 Halloween"])
        final = self.tmp / "_outbox" / "albuns" / "Analog - 2026 Halloween"
        self.assertEqual(sorted(p.name for p in final.iterdir()), ["r_01.jpg", "r_02.jpg"])
        self.assertEqual(F.historico(self.pasta)["albums"]["files"], ["r_01", "r_02", "r_03", "r_04"])

    def test_alternativa_vai_para_o_album_do_quadro(self):
        for a in self.arqs:
            a.unlink()
        nomes = ["r_20261114_01.tif", "r_20261114_02.tif", "r_20261114_02_a.jpg", "r_20261114_03.tif",
                 "r_20261114_04.tif"]
        self.selecao = [self.pasta / n for n in nomes]
        for a in self.selecao:
            a.touch()
        self.rodar_albums()
        final = self.tmp / "_outbox" / "albuns"
        self.assertEqual(sorted(p.name for p in (final / "Analog - 2026 Halloween").iterdir()),
                         ["r_20261114_01.jpg", "r_20261114_02.jpg", "r_20261114_02_a.jpg"])
        self.assertEqual(sorted(p.name for p in (final / "Analog - 2026 Eleições").iterdir()),
                         ["r_20261114_03.jpg", "r_20261114_04.jpg"])

    def test_segunda_execucao_envia_so_as_novas(self):
        self.selecao = self.arqs[:3]
        self.rodar_albums()
        self.selecao = list(self.arqs)
        self.rodar_albums()
        self.assertEqual([c[3] for c in self.comandos if c[0] == "immich"], ["Analog - 2026 Eleições"])
        enviados = [p.name for p in (self.tmp / "_outbox" / "albuns" / "Analog - 2026 Eleições").iterdir()]
        self.assertEqual(sorted(enviados), ["r_03.jpg", "r_04.jpg"])
        self.rodar_albums()
        self.assertEqual(self.comandos, [])  # nada novo

    def test_destino_desligado(self):
        self.rodar_albums(self.Cfg(self.tmp, ROLO_GPHOTOS=""))
        self.assertEqual({c[0] for c in self.comandos}, {"immich"})

    def test_share_false_so_exporta(self):
        self.rolo["share"] = False
        F.gravar(self.pasta, {"roll": self.rolo, "ranges": []})
        self.rodar_albums()
        self.assertEqual(self.comandos, [])
        self.assertTrue((self.tmp / "_outbox" / "albuns" / "Analog - 2026 paulista" / "r_01.jpg").exists())

    def test_album_com_outra_grafia_usa_a_existente(self):
        (self.tmp / "_outbox" / "albuns" / "Analog - 2026  halloween").mkdir(parents=True)
        F.gravar(self.pasta, {"roll": self.rolo, "ranges": [{"frames": "1", "album": "2026 Halloween"},
                                                            {"frames": "2-4", "album": "2026 HALLOWEEN"}]})
        self.rodar_albums()
        self.assertEqual([c[3] for c in self.comandos if c[0] == "immich"], ["Analog - 2026  halloween"])
        final = self.tmp / "_outbox" / "albuns" / "Analog - 2026  halloween"
        self.assertEqual(len(list(final.iterdir())), 4)
        self.assertFalse((self.tmp / "_outbox" / "albuns" / "Analog - 2026 Halloween").exists())

    def test_dry_run_nao_envia_nem_registra(self):
        self.rodar_albums(dry_run=True)
        self.assertEqual(self.comandos, [])
        self.assertNotIn("albums", F.historico(self.pasta))


class TestPrint(Base):
    """rolo print: produtos pelas tags print/<produto>, etiqueta verde legada, envio uma vez por produto."""

    class Cfg(TestEnvioAlbuns.Cfg):
        def __init__(self, tmp, **valores):
            super().__init__(tmp, **{"ROLO_RCLONE_PRINT": "drive:Gráfica", **valores})

    def setUp(self):
        super().setUp()
        from unittest import mock
        from rolo import publicar
        self.pasta = self.tmp / "20261115-OM1n-kodakgold200-teste"
        self.pasta.mkdir()
        self.arqs = [self.pasta / f"r_{n:02}.tif" for n in range(1, 5)]
        for a in self.arqs:
            a.touch()
        self.exif = {
            "r_01.tif": {"TagsList": ["print/fosco-10x15", "projeto/rua"]},
            "r_02.tif": {"TagsList": ["print/fosco-10x15", "print/a3-sulfite"]},
            "r_03.tif": {"ColorLabel": 4},  # verde (legado) → brilho-10x15
            "r_04.tif": {"HierarchicalSubject": "print|poster"},
        }
        self.props = {}  # nome do jpg → proporção; padrão 1.5
        self.comandos = []
        for alvo, efeito in (
                ("exif_ler", lambda arqs, *tags, **kw: {str(a): self.exif.get(Path(a).name, {}) for a in arqs}),
                ("exportar", lambda a, destino, lado, q: (destino.touch(), a)[1]),
                ("_proporcoes", lambda jpgs: {j: self.props.get(j.name, 1.5) for j in jpgs}),
                ("precisa", lambda *p: None),
                ("rodar", lambda cmd, **kw: self.comandos.append(cmd))):
            m = mock.patch.object(publicar, alvo, side_effect=efeito)
            m.start()
            self.addCleanup(m.stop)

    def rodar_print(self, cfg=None, folder=True, no_upload=False, again=False):
        from types import SimpleNamespace
        from rolo.publicar import grafica
        self.comandos.clear()
        grafica(cfg or self.Cfg(self.tmp), self.eq,
                SimpleNamespace(folder=self.pasta if folder else None, no_upload=no_upload, again=again))

    def remotos(self):
        return sorted(c[3] for c in self.comandos if c[:2] == ["rclone", "copy"])

    def test_proporcao(self):
        from rolo.publicar import proporcao
        self.assertEqual(proporcao("10x15"), 1.5)
        self.assertEqual(proporcao("15 x 10"), 1.5)
        self.assertAlmostEqual(proporcao("A3"), 2 ** 0.5)
        self.assertIsNone(proporcao("grande"))

    def test_separar_por_produto(self):
        from rolo.publicar import separar_print
        dados = {a: self.exif[a.name] for a in self.arqs}
        por_prod, desconhecidas = separar_print(dados, self.eq)
        nomes = {p: [a.name for a in v] for p, v in por_prod.items()}
        self.assertEqual(nomes, {"fosco-10x15": ["r_01.tif", "r_02.tif"], "brilho-10x15": ["r_03.tif"],
                                 "a3-sulfite": ["r_02.tif"]})
        self.assertEqual(list(desconhecidas), ["poster"])

    def test_envia_uma_pasta_por_produto_e_registra(self):
        self.rodar_print()
        rolo = self.pasta.name
        self.assertEqual(self.remotos(), [f"drive:Gráfica/a3-sulfite/{rolo}", f"drive:Gráfica/brilho-10x15/{rolo}",
                                          f"drive:Gráfica/fosco-10x15/{rolo}"])
        self.assertTrue((self.tmp / "_outbox" / "print" / "a3-sulfite" / rolo / "r_02.jpg").exists())
        h = F.historico(self.pasta)["print"]
        self.assertEqual(h["products"], {"a3-sulfite": ["r_02"], "brilho-10x15": ["r_03"],
                                         "fosco-10x15": ["r_01", "r_02"]})

    def test_segunda_execucao_so_as_novas_e_again_reenvia(self):
        self.rodar_print()
        self.exif["r_04.tif"] = {"TagsList": ["print/fosco-10x15"]}
        self.rodar_print()
        self.assertEqual(self.remotos(), [f"drive:Gráfica/fosco-10x15/{self.pasta.name}"])
        self.assertEqual(F.historico(self.pasta)["print"]["products"]["fosco-10x15"], ["r_01", "r_02", "r_04"])
        self.rodar_print()
        self.assertEqual(self.remotos(), [])
        self.rodar_print(again=True)
        self.assertEqual(len(self.remotos()), 3)

    def test_historico_antigo_conta_como_brilho(self):
        F.registrar(self.pasta, "print", [self.arqs[2]])  # r_03 enviada pela versão com etiqueta verde
        self.rodar_print()
        self.assertNotIn(f"drive:Gráfica/brilho-10x15/{self.pasta.name}", self.remotos())
        h = F.historico(self.pasta)["print"]
        self.assertEqual(h["files"], ["r_03"])  # preservado

    def test_no_upload_nao_registra(self):
        self.rodar_print(no_upload=True)
        self.assertEqual(self.remotos(), [])
        self.assertNotIn("print", F.historico(self.pasta))

    def test_avisa_proporcao_diferente(self):
        from contextlib import redirect_stdout
        from io import StringIO
        self.props = {"r_02.jpg": 1.5}  # 3:2 num A3
        out = StringIO()
        with redirect_stdout(out):
            self.rodar_print()
        texto = out.getvalue()
        self.assertIn("1 foto(s) sem a proporção de A3 (1:1,41)", texto)
        self.assertNotIn("sem a proporção de 10x15", texto)

    def test_sem_pasta_junta_todos_os_rolos(self):
        from unittest import mock
        with mock.patch("rolo.status._pastas_de_rolo", return_value=[self.pasta]):
            self.rodar_print(folder=False)
        self.assertEqual(len(self.remotos()), 3)

    def test_produto_legado_fora_da_lista_e_erro(self):
        from rolo.publicar import produtos_print
        from rolo.util import Erro
        self.eq.conv["print_label_product"] = "inexistente"
        with self.assertRaises(Erro):
            produtos_print(self.eq)


class TestAdotar(Base):
    """rolo adopt: roll.yaml a partir do nome da pasta e do EXIF existente, fotos dadas como já enviadas."""

    def setUp(self):
        super().setUp()
        import os
        from unittest import mock
        from rolo.config import Config
        with mock.patch.dict(os.environ, {"FOTOS_ROOT": str(self.tmp / "acervo")}):
            self.cfg = Config()
        self.pasta = self.cfg.root / "2026" / "08-agosto" / "20260801-OM1n-sunny400-serra-negra"
        self.pasta.mkdir(parents=True)
        self.arqs = [self.pasta / f"om1n-sunny400-serra-negra_20260801_{n:02}.jpg" for n in (1, 2, 3)]
        for a in self.arqs:
            a.touch()
        self.exif = {str(self.arqs[0]): {"DateTimeOriginal": "2026:08:01 10:15:00", "LensModel": "Zuiko 28mm f2.8",
                                         "GPSLatitude": -22.6, "GPSLongitude": -46.7, "City": "Serra Negra",
                                         "ISO": 400, "Subject": ["personal", "film:Sunny 400"]},
                     str(self.arqs[1]): {"LensModel": "Olympus Zuiko 50mm f1.4", "ISO": 400, "Event": "2026 Serra"},
                     str(self.arqs[2]): {"LensModel": "Zuiko 28mm f2.8", "ISO": 400}}
        self.aplicados = []

    def adotar(self, pasta=None, **kw):
        from unittest import mock
        from rolo import adotar
        with mock.patch.object(adotar, "exif_ler", return_value=self.exif), \
             mock.patch.object(adotar, "aplicar", side_effect=lambda cfg, eq, a: self.aplicados.append(a.folder)):
            adotar.adotar(self.cfg, self.eq, pasta or self.pasta, **kw)

    def test_nome_com_codigos_antigos(self):
        from rolo.manutencao import ler_nome
        n = ler_nome(self.eq, "20260510-PEN-EES-2-Sunny400-VoltaRio")
        self.assertEqual((n["camera"], n["film"], n["title"], n["camera_legado"], n["film_legado"]),
                         ("PEN-EES2", "kodakvision3-250d", "VoltaRio", True, True))
        n = ler_nome(self.eq, "20260913-E-M5MarkII-itororo")
        self.assertEqual((n["camera"], n["film"], n["title"]), ("EM5II", None, "itororo"))
        self.assertIsNone(ler_nome(self.eq, "2021025-OM1n-kodakdoublex-eleicoes"))

    def test_lente_aceita_marca_na_frente(self):
        from rolo.adotar import lente_do_exif
        self.assertEqual(lente_do_exif(self.eq, "OM1n", "Zuiko 50mm f1.4"), "zuiko50")
        self.assertEqual(lente_do_exif(self.eq, "OM1n", "Olympus Zuiko 28mm f2.8"), "zuiko28")
        self.assertEqual(lente_do_exif(self.eq, "OM1n", "Vivitar Vivitar 80-200mm f4.5"), "vivitar80-200")
        self.assertIsNone(lente_do_exif(self.eq, "OM1n", "D.Zuiko 30mm f2.8"))  # lente fixa da PEN

    def test_ficha_vem_do_exif_e_fotos_ficam_enviadas(self):
        self.adotar()
        fi = F.ler(self.pasta)
        rolo = fi["roll"]
        self.assertEqual((rolo["camera"], rolo["film"], rolo["lens"], rolo["iso"], rolo["date"], rolo["count"]),
                         ("OM1n", "kodakvision3-250d", "zuiko28", 400, "2026-08-01", 3))
        q = {x["n"]: x for x in fi["frames"]}
        self.assertEqual((q[1]["date"], q[1]["lat"], q[1]["city"], q[1]["personal"], q[1]["source"]),
                         ("2026-08-01 10:15:00", -22.6, "Serra Negra", True, "adopt"))
        self.assertEqual((q[2]["lens"], q[2]["album"]), ("zuiko50", "2026 Serra"))
        self.assertNotIn(3, q)  # nada além da lente do rolo
        h = F.historico(self.pasta)
        self.assertEqual(h["portfolio"]["files"], sorted(a.stem for a in self.arqs))
        self.assertEqual(self.aplicados, [str(self.pasta)])

    def test_zoom_guarda_focal_do_arquivo(self):
        self.exif[str(self.arqs[1])].update({"LensModel": "Vivitar Vivitar 80-200mm f4.5", "FocalLength": 80.0})
        self.exif[str(self.arqs[2])].update({"LensModel": "Vivitar 80-200mm f/4.5", "FocalLength": 200.0})
        self.adotar()
        fi = F.ler(self.pasta)
        q = {x["n"]: x for x in fi["frames"]}
        self.assertEqual((fi["roll"]["lens"], q[1]["lens"], q[2]["focal_length"]), ("vivitar80-200", "zuiko28", 80))
        self.assertNotIn(3, q)  # 200 é a focal padrão da lente do rolo

    def test_unsent_dry_run_e_sem_apply(self):
        self.adotar(enviadas=False, padronizar=False)
        self.assertNotIn("portfolio", F.historico(self.pasta))
        self.assertEqual(self.aplicados, [])
        F.caminho(self.pasta).unlink()
        self.adotar(simular=True)
        self.assertFalse(F.caminho(self.pasta).exists())
        self.assertEqual(self.aplicados, [])

    def test_recusa(self):
        from rolo.util import Erro
        self.adotar()
        with self.assertRaisesRegex(Erro, "já tem roll.yaml"):
            self.adotar()
        outra = self.pasta.parent / "20260815-EM5II-pessoais"
        outra.mkdir()
        (outra / "a.dng").touch()
        (outra / "a.xmp").touch()
        with self.assertRaisesRegex(Erro, "sidecar"):
            self.adotar(outra)
        torta = self.pasta.parent / "2021025-OM1n-kodakdoublex-eleicoes"
        torta.mkdir()
        (torta / "a.jpg").touch()
        with self.assertRaisesRegex(Erro, "fora do padrão"):
            self.adotar(torta)

    def test_varias_pastas_pula_as_que_nao_podem(self):
        from types import SimpleNamespace
        from unittest import mock
        from rolo import adotar
        lixeira = self.cfg.root / "2026" / ".dtrash" / "files"
        lixeira.mkdir(parents=True)
        (lixeira / "x.jpg").touch()
        torta = self.pasta.parent / "2021025-OM1n-kodakdoublex-eleicoes"
        torta.mkdir()
        (torta / "a.jpg").touch()
        with mock.patch.object(adotar, "exif_ler", return_value=self.exif), mock.patch.object(adotar, "aplicar"):
            adotar.executar(self.cfg, self.eq, SimpleNamespace(folder=str(self.cfg.root / "2026"),
                                                               unsent=False, dry_run=False, no_apply=False))
        self.assertTrue(F.caminho(self.pasta).exists())
        self.assertFalse(F.caminho(torta).exists())
        self.assertFalse(F.caminho(lixeira).exists())


class TestCheck(Base):
    def test_pasta_inexistente_e_erro_e_lixeira_ignorada(self):
        import os
        from types import SimpleNamespace
        from unittest import mock
        from rolo.config import Config
        from rolo.manutencao import checar, ignorada
        from rolo.util import Erro
        with mock.patch.dict(os.environ, {"FOTOS_ROOT": str(self.tmp / "acervo")}):
            cfg = Config()
        cfg.root.mkdir(parents=True)
        with self.assertRaisesRegex(Erro, "não encontrada"):
            checar(cfg, self.eq, SimpleNamespace(folder="2025", quick=True))
        self.assertTrue(ignorada(cfg, cfg.root / "2026" / ".dtrash" / "files" / "x.jpg"))
        self.assertTrue(ignorada(cfg, cfg.root / "_inbox" / "x.jpg"))
        self.assertFalse(ignorada(cfg, cfg.root / "2026" / "08-agosto" / "r" / "x.jpg"))


class TestClassificar(unittest.TestCase):
    """rolo classify grava no formato que o digiKam e o resto do rolo leem."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.foto = self.dir / "f.jpg"
        shutil.copy(next(Path(__file__).parent.glob("fixtures/*.jpg"), None) or self._jpg(), self.foto)

    def _jpg(self):
        p = self.dir / "base.jpg"
        # menor JPEG válido (1x1), sem depender de bibliotecas de imagem
        p.write_bytes(bytes.fromhex(
            "ffd8ffe000104a46494600010100000100010000ffdb004300080606070605080707070909080a0c140d0c0b0b0c1912130f"
            "141d1a1f1e1d1a1c1c20242e2720222c231c1c2837292c30313434341f27393d38323c2e333432ffc0000b080001000101"
            "011100ffc4001f0000010501010101010100000000000000000102030405060708090a0bffc400b5100002010303020403"
            "050504040000017d01020300041105122131410613516107227114328191a1082342b1c11552d1f02433627282090a1617"
            "18191a25262728292a3435363738393a434445464748494a535455565758595a636465666768696a737475767778797a83"
            "8485868788898a92939495969798999aa2a3a4a5a6a7a8a9aab2b3b4b5b6b7b8b9bac2c3c4c5c6c7c8c9cad2d3d4d5d6d7"
            "d8d9dae1e2e3e4e5e6e7e8e9eaf1f2f3f4f5f6f7f8f9faffda0008010100003f00fbd3ffd9"))
        return p

    def test_grava_e_le_como_o_digikam(self):
        from rolo.classificar import LER, args_nota, args_pick, ler
        from rolo.util import exif_gravar, exif_ler, pick
        exif_gravar([(self.foto, args_nota(4) + args_pick("rejected"))])
        d = exif_ler([self.foto], *LER, numerico=True)[str(self.foto)]
        self.assertEqual((d["Rating"], d["PickLabel"]), (4, 1))
        self.assertEqual(pick(d), "rejected")  # o que o rolo albums/ai usam
        self.assertEqual(ler(d)["rating"], 4)
        exif_gravar([(self.foto, args_nota(0) + args_pick(None))])
        d = exif_ler([self.foto], *LER, numerico=True)[str(self.foto)]
        self.assertEqual(ler(d), {"rating": 0, "color": None, "pick": None, "tags": set(), "orientation": None})

    def test_tags_de_fluxo_preservam_as_outras(self):
        from rolo.classificar import LER, ler
        from rolo.publicar import separar_print
        from rolo.util import TAG_EDITAR, args_tag, exif_gravar, exif_ler
        exif_gravar([(self.foto, ["-XMP-digiKam:TagsList=light:neon", "-XMP-dc:Subject=light:neon",
                                  "-XMP-dc:Subject=fosco-10x15"])])  # folha que o digiKam copia
        for _ in range(2):  # ligar duas vezes não duplica
            exif_gravar([(self.foto, args_tag("print/fosco-10x15", True) + args_tag(TAG_EDITAR, True))])
        d = exif_ler([self.foto], *LER, "XMP-dc:Subject")[str(self.foto)]
        self.assertEqual(sorted(d["TagsList"]), ["light:neon", "print/fosco-10x15", "todo/edit"])
        self.assertEqual(sorted(d["HierarchicalSubject"]), ["print|fosco-10x15", "todo|edit"])
        self.assertEqual(ler(d)["tags"], {"print/fosco-10x15", "todo/edit"})
        eq = SimpleNamespace(conv={"print_products": {"fosco-10x15": "10x15"}})
        self.assertEqual(separar_print({"f": d}, eq), ({"fosco-10x15": ["f"]}, {}))
        exif_gravar([(self.foto, args_tag("print/fosco-10x15", False))])
        d = exif_ler([self.foto], *LER, "XMP-dc:Subject")[str(self.foto)]
        self.assertEqual(sorted(d["TagsList"]), ["light:neon", "todo/edit"])
        self.assertEqual(d["Subject"], "light:neon")

    def test_albums_tira_tags_de_fluxo(self):
        from rolo.publicar import args_sem_fluxo
        d = {"TagsList": ["print/fosco-10x15", "todo/edit", "projeto/edit", "light:neon"],
             "HierarchicalSubject": ["print|fosco-10x15", "todo|edit"],
             "Subject": ["fosco-10x15", "edit", "light:neon"], "Keywords": ["fosco-10x15"]}
        args = args_sem_fluxo(d)
        self.assertIn("-XMP-digiKam:TagsList-=print/fosco-10x15", args)
        self.assertIn("-XMP-lr:HierarchicalSubject-=todo|edit", args)
        self.assertIn("-XMP-dc:Subject-=fosco-10x15", args)
        self.assertIn("-IPTC:Keywords-=fosco-10x15", args)
        self.assertNotIn("-XMP-dc:Subject-=edit", args)  # a folha também é de projeto/edit
        self.assertFalse(any("light:neon" in a or "projeto/" in a for a in args))
        self.assertEqual(args_sem_fluxo({"Subject": ["x"]}), [])

    def test_le_etiqueta_do_lightroom(self):
        from rolo.classificar import ler
        self.assertEqual(ler({"Label": "Purple"})["color"], 5)
        self.assertEqual(ler({"PickLabel": 3, "Rating": 9})["pick"], "accepted")
        self.assertEqual(ler({"Rating": 9})["rating"], 5)

    def test_sessoes_por_album(self):
        from rolo import ficha as F
        from rolo.classificar import sessoes
        arqs = []
        for n in range(1, 5):
            p = self.dir / f"x_20261101_{n:02d}.jpg"
            p.write_bytes(b"")
            arqs.append(p)
        F.gravar(self.dir, {"roll": {"date": "2026-11-01", "title": "halloween", "camera": "x", "film": "y"},
                            "ranges": [{"frames": "1-2", "album": "2026 Tatu Bola"}],
                            "frames": [{"n": 4, "album": "2026 Lula Lá"}]})
        g = sessoes(self.dir, arqs)
        self.assertEqual(list(g), ["2026 Tatu Bola", "2026 halloween", "2026 Lula Lá"])
        self.assertEqual([a.name for a in g["2026 Tatu Bola"]], ["x_20261101_01.jpg", "x_20261101_02.jpg"])
        self.assertEqual(sessoes(self.dir / "f.jpg", []), {})  # sem roll.yaml: sem álbuns

    def test_cli_nao_depende_do_pyqt(self):
        import subprocess
        codigo = ("import sys; sys.modules['PyQt5'] = None; sys.path.insert(0, %r); "
                  "from rolo import cli; cli.montar_parser().parse_args(['classify', '--reels'])"
                  % str(Path(__file__).parent.parent))
        r = subprocess.run([sys.executable, "-c", codigo], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)


class TestDocumentacao(unittest.TestCase):
    def test_cabecalho_lista_todos_os_campos(self):
        from rolo.campos import FIELDS
        faltando = [c for c in FIELDS + ["share"] if c not in F.CABECALHO]
        self.assertEqual(faltando, [], "campos de FIELDS ausentes do CABECALHO do roll.yaml")


if __name__ == "__main__":
    unittest.main()
