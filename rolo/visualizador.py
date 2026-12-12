"""Janela do `rolo classify` (PyQt5): zoom, movimento para gravar a tela e classificação pelo teclado.

O que gravar e como fica em `classificar.py`; aqui só a interface.

Atalhos
  ← / →  ou  PgUp / PgDn      foto anterior / próxima (scroll sem Ctrl não faz nada)
  Espaço                      tirar o zoom (para qualquer movimento e volta
                              à foto inteira)
  V / X  durante o movimento  segurando: acelera / desacelera (cada vez
                              mais quanto mais tempo segurar); na elipse,
                              X faz voltar; ao soltar, volta ao normal
  V / X  sem movimento        próxima / foto anterior
  Ctrl + scroll               zoom (ancorado no cursor); tirando o zoom, para
                              na foto inteira, na posição inicial
  segurar botão do meio       arrastar a foto (pode sair da tela)
  botão direito               ping: anéis no ponto clicado, para destacar
  F  ou  duplo clique         encaixar na tela
  C                           elipse: entra no zoom pela esquerda, fica no
                              zoom máximo passando pelo centro, sai pela
                              direita e volta à foto inteira
                              · durante o movimento: pausar / continuar
  Enter                       começa a elipse · de novo (com movimento ou
                              zoom): volta à foto inteira
  1:1  →  tecla Z             zoom 100 %
  1…5                         nota (estrelas)   · 0 remove
  Ctrl + 1…N                  liga/desliga a tag print/<produto> (ordem de
                              print_products) · Ctrl + 0 tira todas
  E                           liga/desliga a tag todo/edit
  P / Ctrl+X / U              aceitar / recusar / limpar
  H                           mostrar/ocultar informações
  R                           janela no formato Reels 9:16, sem bordas
  M                           levar a janela para o próximo monitor
  F11                         tela cheia        · Esc sai da tela cheia
"""
import math
import queue
import subprocess
import sys
import threading
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

from PyQt5.QtCore import (Qt, QTimer, QPointF, QRectF, QPropertyAnimation,
                          QEasingCurve, QObject, pyqtSignal,
                          QByteArray, QVariantAnimation, QElapsedTimer)
from PyQt5.QtGui import (QPixmap, QImageReader, QPainter, QFont, QImage,
                         QCursor, QGuiApplication, QTransform, QPen, QColor)
from PyQt5.QtWidgets import (QApplication, QGraphicsView, QGraphicsScene,
                             QGraphicsPixmapItem, QLabel, QWidget,
                             QGraphicsOpacityEffect, QHBoxLayout)

from .classificar import CORES, RAW, args_nota, args_pick
from .util import TAG_EDITAR, args_tag

# elipse da tecla C (ou Enter)
CIRCULO_DURACAO = 18.0  # duração total, em segundos
CIRCULO_RAMPA = 0.2     # fração do tempo para entrar (e para sair) do zoom
# os extremos da elipse ficam nas linhas dos terços (1/3 e 2/3 da foto),
# já com zoom máximo; as bordas da foto quase não aparecem

# velocidade do movimento (teclas V, X e Espaço)
# segurando V: 3× no 1º segundo, 4× no 2º, 5× no 3º... até 10×
V_INICIAL, V_POR_SEGUNDO, V_LIMITE = 3.0, 1.0, 10.0
# segurando X: 1/2 no 1º segundo, 1/2,5 no 2º, 1/3 no 3º... até 1/6
X_INICIAL, X_POR_SEGUNDO, X_LIMITE = 2.0, 0.5, 6.0
# na elipse, segurando X: volta na velocidade normal (para no começo)
X_VOLTA = 1.0
VELOCIDADE_SUAVIDADE = 0.45      # segundos para trocar de velocidade
COR_TAG = '#7dd3fc'          # tags print/ e todo/edit no aviso e no rodapé

# --------------------------------------------------------------- gravação
class Gravador(QObject):
    """Grava numa thread de fundo, em ordem, juntando o que se acumulou numa
    execução só do exiftool: a interface nunca espera o disco."""
    erro = pyqtSignal(str)

    def __init__(self, gravar):
        super().__init__()
        self.gravar = gravar
        self.q = queue.Queue()
        self.t = threading.Thread(target=self._worker, daemon=True)
        self.t.start()

    def put(self, arquivo, args):
        self.q.put((arquivo, args))

    def _worker(self):
        while True:
            item = self.q.get()
            if item is None:
                return
            lotes = [item]
            while not self.q.empty():
                nxt = self.q.get()
                if nxt is None:
                    self.q.put(None)
                    break
                lotes.append(nxt)
            try:
                self.gravar(lotes)
            except Exception as e:  # noqa: BLE001 — aparece na tela, não derruba a janela
                self.erro.emit(str(e).splitlines()[-1][:120])

    def fechar(self):
        self.q.put(None)
        self.t.join()


# --------------------------------------------------------------- carregamento
ROTACAO = {3: 180, 6: 90, 8: 270}  # Orientation do EXIF


def load_image(path, orientation=None):
    if Path(path).suffix.lower() in RAW:
        # DNG/ORF: a prévia JPEG embutida, girada pela Orientation do raw
        for tag in ('-PreviewImage', '-JpgFromRaw'):
            dados = subprocess.run(['exiftool', '-b', tag, path],
                                   capture_output=True).stdout
            if dados:
                break
        img = QImage.fromData(QByteArray(dados))
        graus = ROTACAO.get(int(orientation or 1))
        return img.transformed(QTransform().rotate(graus)) if graus else img
    r = QImageReader(path)
    r.setAutoTransform(True)  # respeita a orientação EXIF
    return r.read()


class _Sig(QObject):
    done = pyqtSignal(str, QImage)


# --------------------------------------------------------------- toast
# ping do botão direito
PING_DURACAO = 0.9   # segundos
PING_ONDAS = 2       # anéis que se expandem, um atrás do outro


class Pings(QWidget):
    """Anéis que se expandem e somem onde se clica com o botão direito. Presos
    ao ponto da foto: acompanham o movimento da elipse e o zoom."""

    def __init__(self, view):
        super().__init__(view.viewport())
        self.view = view
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.pings = []  # (ponto na cena, relógio)
        self.timer = QTimer(self, interval=16, timeout=self._passo)

    def add(self, ponto_cena):
        t = QElapsedTimer()
        t.start()
        self.pings.append((ponto_cena, t))
        self.timer.start()

    def _passo(self):
        self.pings = [(p, t) for p, t in self.pings
                      if t.elapsed() < PING_DURACAO * 1000]
        if not self.pings:
            self.timer.stop()
        self.update()

    def paintEvent(self, e):
        if not self.pings:
            return
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        g.setBrush(Qt.NoBrush)
        raio_max = max(40, self.width() * 0.09)
        for ponto, t in self.pings:
            c = self.view.mapFromScene(ponto)
            u = t.elapsed() / (PING_DURACAO * 1000)
            # ponto central: aparece cheio e some
            a = max(0.0, 1 - u * 1.4)
            g.setPen(Qt.NoPen)
            g.setBrush(QColor(255, 255, 255, int(230 * a)))
            g.drawEllipse(c, 5, 5)
            g.setBrush(Qt.NoBrush)
            for i in range(PING_ONDAS):
                v = u - i * 0.18
                if not 0 <= v <= 1:
                    continue
                r = raio_max * (1 - (1 - v) ** 3)  # sai rápido, desacelera
                alpha = (1 - v) ** 1.5
                # contorno escuro por baixo: aparece em foto clara e escura
                g.setPen(QPen(QColor(0, 0, 0, int(110 * alpha)), 6))
                g.drawEllipse(c, r, r)
                g.setPen(QPen(QColor(255, 255, 255, int(255 * alpha)), 3))
                g.drawEllipse(c, r, r)
        g.end()


class Toast(QLabel):
    def __init__(self, parent):
        super().__init__(parent)
        self.setAlignment(Qt.AlignCenter)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.reels = False
        self.fx = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self.fx)
        self.fx.setOpacity(0)
        self.anim = QPropertyAnimation(self.fx, b'opacity', self)
        self.hold = QTimer(self, singleShot=True, timeout=self._fade_out)
        self.hide()

    def show_msg(self, text, accent='#ffffff'):
        p = self.parentWidget()
        f = QFont()
        f.setWeight(QFont.DemiBold)
        if self.reels:
            # maior, para ler no celular
            f.setPixelSize(max(26, round(p.width() * 0.052)))
        else:
            f.setPointSize(22)
        self.setFont(f)
        self.setText(text)
        self.setStyleSheet(
            f'color:{accent}; background:rgba(12,12,12,200);'
            'border-radius:18px; padding:18px 34px;')
        self.adjustSize()
        x = (p.width() - self.width()) // 2
        if self.reels:
            # faixa de cima: abaixo da interface do topo do Instagram (~15%)
            # e fora do centro, para não cobrir a foto
            y = max(round(p.height() * 0.15),
                    round(p.height() * 0.195 - self.height() / 2))
        else:
            y = (p.height() - self.height()) // 2
        self.move(x, y)
        self.show()
        self.raise_()
        self.anim.stop()
        self.anim.setDuration(120)
        self.anim.setStartValue(self.fx.opacity())
        self.anim.setEndValue(1.0)
        self.anim.setEasingCurve(QEasingCurve.OutCubic)
        self.anim.start()
        self.hold.start(900)

    def _fade_out(self):
        self.anim.stop()
        self.anim.setDuration(450)
        self.anim.setStartValue(self.fx.opacity())
        self.anim.setEndValue(0.0)
        self.anim.setEasingCurve(QEasingCurve.InCubic)
        self.anim.start()


# --------------------------------------------------------------- visualizador
class Viewer(QGraphicsView):
    def __init__(self, files, meta, gravar, produtos=()):
        super().__init__()
        self.setWindowTitle('rolo classify')
        self.setStyleSheet('background:#0e0e0e; border:0;')
        self.setRenderHints(QPainter.Antialiasing |
                            QPainter.SmoothPixmapTransform)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setTransformationAnchor(QGraphicsView.NoAnchor)
        self.setResizeAnchor(QGraphicsView.NoAnchor)
        self.setViewportUpdateMode(QGraphicsView.FullViewportUpdate)
        self.setFocusPolicy(Qt.StrongFocus)

        self.scene_ = QGraphicsScene(self)
        self.setScene(self.scene_)
        self.item = QGraphicsPixmapItem()
        self.item.setTransformationMode(Qt.SmoothTransformation)
        self.scene_.addItem(self.item)

        self.files = files
        self.meta = meta
        self.produtos = list(produtos)  # Ctrl + 1…N
        self.gravador = Gravador(gravar)
        self.idx = 0

        # cache e pré-carregamento
        self.cache = {}
        self.pending = set()
        self.pool = ThreadPoolExecutor(max_workers=2)
        self.closing = False
        self.sig = _Sig()
        self.sig.done.connect(self._loaded)

        # zoom suave
        self.scale_cur = 1.0
        self.scale_target = 1.0
        self.zoom_anchor_view = self.viewport().rect().center()
        self.zoom_anchor_scene = QPointF()
        self.zoom_timer = QTimer(self, interval=8, timeout=self._zoom_step)
        # transição animada de zoom + posição (F, Espaço)
        self.move_anim = QVariantAnimation(self, startValue=0.0, endValue=1.0,
                                           duration=420)
        self.move_anim.setEasingCurve(QEasingCurve.InOutCubic)
        self.move_anim.valueChanged.connect(self._move_step)
        self.move_anim.finished.connect(self._move_done)
        self.anim_then = None
        self.circle_anim = QVariantAnimation(self, startValue=0.0,
                                             endValue=1.0)
        self.circle_anim.setEasingCurve(QEasingCurve.Linear)
        self.circle_anim.valueChanged.connect(self._circle_step)
        # as animações ficam pausadas e este relógio avança o tempo delas,
        # com velocidade variável e trocas de velocidade suaves
        self.driven = None
        self.drive_gen = 0
        self.anim_t = 0.0
        self.speed = self.speed_target = 1.0
        self.paused = False
        self.held_key = None  # V ou X apertado durante o movimento
        self.held_clock = QElapsedTimer()
        self.clock = QElapsedTimer()
        self.drive_timer = QTimer(self, interval=8, timeout=self._tick)

        self.panning = False
        self.pan_last = None

        # HUD
        self.hud = QWidget(self)
        self.hud.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.hud.setStyleSheet('background:transparent;')
        lay = QHBoxLayout(self.hud)
        lay.setContentsMargins(18, 10, 18, 12)
        lay.setSpacing(16)
        self.hud_name = QLabel()
        self.hud_info = QLabel()
        for w in (self.hud_name, self.hud_info):
            w.setStyleSheet('color:rgba(255,255,255,150); font-size:13px;'
                            'background:transparent;')
            lay.addWidget(w)
        lay.addStretch()
        self.hud_visible = True
        self.reels = False
        self.normal_geom = None

        self.pings = Pings(self)
        self.toast = Toast(self)
        self.resize(1400, 900)

        if self.files:
            self.show_index(0)
        else:
            self.toast.show_msg('Nenhuma foto nesta pasta')

    # ---------- navegação
    def _request(self, path):
        if path in self.cache or path in self.pending:
            return
        self.pending.add(path)
        self.pool.submit(self._load_job, path)

    def _load_job(self, path):
        # roda numa thread de fundo; pula fotos que já saíram da vizinhança
        if self.closing or path not in self._wanted():
            self.pending.discard(path)
            return
        img = load_image(path, self.meta.get(path, {}).get('orientation'))
        if not self.closing:
            self.sig.done.emit(path, img)

    def _wanted(self):
        n = len(self.files)
        return {self.files[(self.idx + d) % n] for d in (-2, -1, 0, 1, 2)}

    def _loaded(self, path, img):
        self.pending.discard(path)
        self.cache[path] = QPixmap.fromImage(img)
        if self.files and self.files[self.idx] == path:
            self._display(path)
        self._trim_cache()

    def _trim_cache(self):
        keep = self._wanted()
        for p in list(self.cache):
            if p not in keep:
                del self.cache[p]

    def show_index(self, i):
        self.idx = i % len(self.files)
        path = self.files[self.idx]
        if path in self.cache:
            self._display(path)
        else:
            self._request(path)
        for d in (1, -1, 2):
            self._request(self.files[(self.idx + d) % len(self.files)])
        self._update_hud()

    def _display(self, path):
        pm = self.cache[path]
        self.item.setPixmap(pm)
        r = QRectF(pm.rect())
        big = max(r.width(), r.height()) * 20
        # cena enorme: dá para arrastar a foto para fora da tela
        self.scene_.setSceneRect(r.adjusted(-big, -big, big, big))
        self.fit()

    def fit(self, animate=False):
        pm = self.item.pixmap()
        if pm.isNull():
            return
        s, c = self._fit_params()
        if animate:
            self._reset_speed()  # voltar à foto inteira sempre desfaz a pausa
        self._go(s, c, animate)

    def _fit_params(self):
        pm = self.item.pixmap()
        vw, vh = self.viewport().width(), self.viewport().height()
        # no Reels a foto fica de 24% a 98% da altura: a faixa de cima
        # (abaixo da interface do Instagram) fica livre para o aviso
        top, bottom = (0.24, 0.98) if self.reels else (0.015, 0.985)
        s = min(vw * 0.97 / pm.width(), vh * (bottom - top) / pm.height())
        dy = vh * ((top + bottom) / 2 - 0.5)
        return s, self.item.boundingRect().center() - QPointF(0, dy / s)

    def toggle_circle(self):
        if self.item.pixmap().isNull():
            return
        if self.circle_anim.state() != QVariantAnimation.Stopped:
            self.fit(animate=True)
            return
        self.fit()  # sempre parte da foto inteira
        vw, vh = self.viewport().width(), self.viewport().height()
        r = self.item.boundingRect()
        s0, c0 = self._fit_params()
        s1 = max(vh / r.height(), s0 * 1.0001)  # auge: preenche a altura
        # centraliza nas linhas dos terços, sem mostrar fora da foto
        amp = min(r.width() / 6, max(0.0, r.width() / 2 - vw / 2 / s1))
        self.circle = (s0, c0, s1, r.center(), amp)
        self.circle_anim.setDuration(int(CIRCULO_DURACAO * 1000))
        self._reset_speed()
        self._drive(self.circle_anim)

    @staticmethod
    def _circle_zoom(t):
        """0 → 1 na entrada, fica em 1 no meio, 1 → 0 na saída; com
        início e fim suaves (smootherstep)."""
        def ss(u):
            u = max(0.0, min(1.0, u))
            return u * u * u * (u * (u * 6 - 15) + 10)
        return ss(t / CIRCULO_RAMPA) * ss((1 - t) / CIRCULO_RAMPA)

    def _circle_step(self, t):
        s0, c0, s1, cc, amp = self.circle
        z = self._circle_zoom(t)
        s = s0 * (s1 / s0) ** z
        # lado: terço esquerdo no 1º quarto, centro na metade, terço direito
        # no 3º quarto; multiplicado pelo zoom para não andar com a foto
        # inteira
        x = cc.x() - amp * math.sin(2 * math.pi * t) * z
        y = c0.y() + (cc.y() - c0.y()) * z
        self.scale_cur = self.scale_target = s
        self.setTransform(self.transform().fromScale(s, s))
        self.centerOn(QPointF(x, y))

    def _go(self, s, center, animate, duration=420,
            easing=QEasingCurve.InOutCubic, then=None):
        self.circle_anim.stop()
        self.zoom_timer.stop()
        self.anim_then = None
        self.move_anim.stop()
        if not animate:
            self.scale_cur = self.scale_target = s
            self.setTransform(self.transform().fromScale(s, s))
            self.centerOn(center)
            return
        self.anim_from = (self.scale_cur,
                          self.mapToScene(self.viewport().rect().center()))
        self.anim_to = (s, center)
        self.move_anim.setDuration(duration)
        self.move_anim.setEasingCurve(easing)
        self.anim_then = then
        self._drive(self.move_anim)

    def _move_done(self):
        then, self.anim_then = self.anim_then, None
        if then:
            then()

    def stop_anim(self):
        self.anim_then = None
        for a in (self.circle_anim, self.move_anim):
            if a.state() != QVariantAnimation.Stopped:
                a.stop()
                self.scale_target = self.scale_cur

    # ---------- velocidade (sem aviso na tela: não aparece na gravação)
    def _reset_speed(self):
        self.paused = False
        self._update_speed()
        self.speed = self.speed_target

    def _update_speed(self):
        if self.held_key is not None:  # vale até durante a pausa
            secs = self.held_clock.elapsed() // 1000
            if self.held_key == Qt.Key_V:
                self.speed_target = min(V_LIMITE, V_INICIAL + V_POR_SEGUNDO * secs)
            elif self.driven is self.circle_anim:
                self.speed_target = -X_VOLTA
            else:
                self.speed_target = 1 / min(X_LIMITE,
                                            X_INICIAL + X_POR_SEGUNDO * secs)
        elif self.paused:
            self.speed_target = 0.0
        else:
            self.speed_target = 1.0

    def _drive(self, anim):
        anim.start()
        anim.pause()
        self.driven = anim
        self.drive_gen += 1
        self.anim_t = 0.0
        self.clock.restart()
        self.drive_timer.start()

    def _tick(self):
        dt = self.clock.restart() / 1000.0
        if self.held_key is not None:
            self._update_speed()
        k = min(1.0, dt / (VELOCIDADE_SUAVIDADE / 4))
        self.speed += (self.speed_target - self.speed) * k
        a = self.driven
        if a is None or a.state() == QVariantAnimation.Stopped:
            self.drive_timer.stop()
            return
        self.anim_t += dt * 1000 * self.speed
        if self.anim_t <= 0:
            # voltando (X na elipse): para no começo, sem encerrar; soltar
            # o X segue em frente
            self.anim_t = 0.0
            a.setCurrentTime(0)
        elif self.anim_t >= a.duration():
            gen = self.drive_gen
            a.setCurrentTime(a.duration())  # o Qt para e emite finished
            # se o finished não encadeou outra animação e ela não parou
            # sozinha, encerra aqui
            if gen == self.drive_gen and a.state() != QVariantAnimation.Stopped:
                a.stop()
                if a is self.move_anim:
                    self._move_done()
        else:
            a.setCurrentTime(int(self.anim_t))

    def toggle_pause(self):
        self.paused = not self.paused
        self._update_speed()

    def moving(self):
        return (self.driven is not None
                and self.driven.state() != QVariantAnimation.Stopped)

    def keyReleaseEvent(self, e):
        if (e.key() in (Qt.Key_V, Qt.Key_X) and not e.isAutoRepeat()
                and self.held_key == e.key()):
            self.held_key = None
            self._update_speed()
            return
        super().keyReleaseEvent(e)

    def focusOutEvent(self, e):
        # se a janela perde o foco com a tecla apertada, não fica preso
        self.held_key = None
        self._update_speed()
        super().focusOutEvent(e)

    def _move_step(self, t):
        (s0, c0), (s1, c1) = self.anim_from, self.anim_to
        # interpola o zoom em escala logarítmica: fica mais natural
        s = s0 * (s1 / s0) ** t
        self.scale_cur = self.scale_target = s
        self.setTransform(self.transform().fromScale(s, s))
        self.centerOn(c0 + (c1 - c0) * t)

    # ---------- zoom
    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier:
            self.stop_anim()
            steps = e.angleDelta().y() / 120.0
            if steps == 0:
                return
            alvo = min(40.0, self.scale_target * (1.25 ** steps))
            if self.item.pixmap().isNull():
                return
            s_fit, c_fit = self._fit_params()
            if alvo <= s_fit * 1.001:
                # o mínimo é a foto inteira, e na posição inicial
                centro = self.mapToScene(self.viewport().rect().center())
                ja_esta = (abs(self.scale_cur - s_fit) < s_fit * 0.002
                           and (centro - c_fit).manhattanLength() * s_fit < 2)
                if not ja_esta:
                    self.fit(animate=True)
                return
            self.scale_target = alvo
            self.zoom_anchor_view = e.pos()
            self.zoom_anchor_scene = self.mapToScene(e.pos())
            if not self.zoom_timer.isActive():
                self.zoom_timer.start()

    def _zoom_step(self):
        diff = self.scale_target - self.scale_cur
        if abs(diff) < self.scale_target * 0.002:
            self.scale_cur = self.scale_target
            self.zoom_timer.stop()
        else:
            self.scale_cur += diff * 0.28
        self._apply_scale()

    def _apply_scale(self):
        s = self.scale_cur
        self.setTransform(self.transform().fromScale(s, s))
        # mantém o ponto sob o cursor parado
        now = self.mapToScene(self.zoom_anchor_view)
        delta = now - self.zoom_anchor_scene
        c = self.mapToScene(self.viewport().rect().center())
        self.centerOn(c - delta)

    def zoom_100(self):
        self.zoom_anchor_view = self.viewport().rect().center()
        self.zoom_anchor_scene = self.mapToScene(self.zoom_anchor_view)
        self.scale_target = 1.0
        self.zoom_timer.start()

    # ---------- arrastar
    def mousePressEvent(self, e):
        if e.button() == Qt.RightButton:
            self.pings.add(self.mapToScene(e.pos()))
            e.accept()
            return
        if e.button() in (Qt.MiddleButton, Qt.LeftButton):
            self.stop_anim()
            self.panning = True
            self.pan_last = e.pos()
            self.viewport().setCursor(Qt.ClosedHandCursor)
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self.panning:
            d = e.pos() - self.pan_last
            self.pan_last = e.pos()
            s = self.scale_cur
            c = self.mapToScene(self.viewport().rect().center())
            self.centerOn(c - QPointF(d.x() / s, d.y() / s))
            e.accept()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self.panning:
            self.panning = False
            self.viewport().unsetCursor()
            return
        super().mouseReleaseEvent(e)

    def mouseDoubleClickEvent(self, e):
        self.fit()

    # ---------- classificação
    def _cur(self):
        p = self.files[self.idx]
        return p, self.meta.setdefault(p, {'rating': 0, 'color': None,
                                           'pick': None, 'tags': set()})

    def set_rating(self, n):
        p, m = self._cur()
        m['rating'] = n
        self.gravador.put(p, args_nota(n))
        if n:
            self.toast.show_msg(f'{"★" * n}{"☆" * (5 - n)}   Nota {n}',
                                '#ffd166')
        else:
            self.toast.show_msg('Nota removida')
        self._update_hud()

    def toggle_tag(self, tag):
        p, m = self._cur()
        ligar = tag not in m['tags']
        (m['tags'].add if ligar else m['tags'].discard)(tag)
        self.gravador.put(p, args_tag(tag, ligar))
        nome = 'editar' if tag == TAG_EDITAR else tag.partition('/')[2]
        icone = '✎' if tag == TAG_EDITAR else '🖨'
        if ligar:
            self.toast.show_msg(f'{icone}  + {nome}', COR_TAG)
        else:
            self.toast.show_msg(f'{icone}  − {nome}')
        self._update_hud()

    def set_print(self, digit):
        """Ctrl + 1…N: liga/desliga print/<produto N>; Ctrl + 0 tira todas as print/."""
        if digit:
            if digit > len(self.produtos):
                self.toast.show_msg(f'Sem produto {digit} em print_products', '#f87171')
            else:
                self.toggle_tag(f'print/{self.produtos[digit - 1]}')
            return
        p, m = self._cur()
        tirar = sorted(t for t in m['tags'] if t.startswith('print/'))
        m['tags'] -= set(tirar)
        self.gravador.put(p, [a for t in tirar for a in args_tag(t, False)])
        self.toast.show_msg('🖨  Sem gráfica')
        self._update_hud()

    def set_pick(self, v):
        p, m = self._cur()
        m['pick'] = v
        self.gravador.put(p, args_pick(v))
        if v == 'accepted':
            self.toast.show_msg('✓  Aceita', '#4ade80')
        elif v == 'rejected':
            self.toast.show_msg('✕  Recusada', '#f87171')
        else:
            self.toast.show_msg('Aceite/recusa removido')
        self._update_hud()

    # ---------- HUD
    def _update_hud(self):
        if not self.files:
            return
        p, m = self._cur()
        self.hud_name.setText(
            f'{Path(p).name}   ·   {self.idx + 1}/{len(self.files)}')
        parts = []
        if m['rating']:
            parts.append(f'<span style="color:#ffd166">'
                         f'{"★" * m["rating"]}</span>')
        if m['color'] is not None:
            parts.append(f'<span style="color:{CORES[m["color"]][2]}">●</span>')
        prints = sorted(t.partition('/')[2] for t in m['tags']
                        if t.startswith('print/'))
        if prints:
            parts.append(f'<span style="color:{COR_TAG}">🖨 '
                         f'{", ".join(prints)}</span>')
        if TAG_EDITAR in m['tags']:
            parts.append(f'<span style="color:{COR_TAG}">✎ editar</span>')
        if m['pick'] == 'accepted':
            parts.append('<span style="color:#4ade80">✓ aceita</span>')
        elif m['pick'] == 'rejected':
            parts.append('<span style="color:#f87171">✕ recusada</span>')
        self.hud_info.setText('&nbsp;&nbsp;&nbsp;'.join(parts))
        self.hud.adjustSize()
        self._place_hud()

    def _place_hud(self):
        self.hud.setFixedWidth(self.width())
        self.hud.move(0, self.height() - self.hud.sizeHint().height())
        self.hud.setVisible(self.hud_visible)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.pings.setGeometry(self.viewport().rect())
        self._place_hud()
        self.fit()

    # ---------- teclado
    def keyPressEvent(self, e):
        k, mod = e.key(), e.modifiers()
        ctrl = bool(mod & Qt.ControlModifier)
        alt = bool(mod & Qt.AltModifier)
        # usa o código nativo para pegar o dígito mesmo com Alt/Shift
        digit = None
        if Qt.Key_0 <= k <= Qt.Key_9:
            digit = k - Qt.Key_0
        else:
            t = e.text()
            if t.isdigit():
                digit = int(t)

        if not self.files:
            if k == Qt.Key_Escape:
                self.close()
            return

        if ctrl and not alt and digit is not None:
            self.set_print(digit)
        elif not ctrl and not alt and digit is not None and digit <= 5:
            self.set_rating(digit)
        elif not ctrl and k == Qt.Key_E:
            self.toggle_tag(TAG_EDITAR)
        elif ctrl and k == Qt.Key_X:
            self.set_pick('rejected')
        elif k == Qt.Key_Space:
            self.stop_anim()
            self.fit(animate=True)
        elif k in (Qt.Key_V, Qt.Key_X):
            # decide na hora de apertar: se havia movimento, é velocidade
            # (e soltar depois do fim do movimento não troca de foto);
            # senão, troca de foto uma vez só, sem repetir ao segurar
            if e.isAutoRepeat():
                pass
            elif self.moving():
                self.held_key = k
                self.held_clock.restart()
                self._update_speed()
            else:
                self.show_index(self.idx + (1 if k == Qt.Key_V else -1))
        elif k in (Qt.Key_Right, Qt.Key_PageDown):
            self.show_index(self.idx + 1)
        elif k in (Qt.Key_Left, Qt.Key_PageUp, Qt.Key_Backspace):
            self.show_index(self.idx - 1)
        elif k == Qt.Key_Home:
            self.show_index(0)
        elif k == Qt.Key_End:
            self.show_index(len(self.files) - 1)
        elif k == Qt.Key_P:
            self.set_pick('accepted')
        elif k == Qt.Key_U:
            self.set_pick(None)
        elif k == Qt.Key_F:
            self.fit(animate=True)
        elif k == Qt.Key_C:
            if self.moving():
                self.toggle_pause()
            else:
                self.toggle_circle()
        elif k in (Qt.Key_Return, Qt.Key_Enter):
            # liga/desliga: começa a elipse; com movimento ou zoom, volta à foto inteira
            s0, _ = self._fit_params() if not self.item.pixmap().isNull() else (0, 0)
            if self.moving() or abs(self.scale_cur - s0) > s0 * 0.01:
                self.stop_anim()
                self.fit(animate=True)
            else:
                self.toggle_circle()
        elif k == Qt.Key_Z:
            self.zoom_100()
        elif k == Qt.Key_H:
            self.hud_visible = not self.hud_visible
            self._place_hud()
        elif k == Qt.Key_R:
            self.toggle_reels()
        elif k == Qt.Key_M:
            self.next_monitor()
        elif k == Qt.Key_F11:
            self.showNormal() if self.isFullScreen() else self.showFullScreen()
        elif k == Qt.Key_Escape:
            if self.isFullScreen():
                self.showNormal()
            else:
                self.close()
        else:
            super().keyPressEvent(e)

    def toggle_reels(self):
        """Janela 9:16 sem bordas, centralizada, ocupando a altura da tela:
        a gravação já sai no formato do Reels, sem precisar cortar."""
        if self.isFullScreen():
            self.showNormal()
        if not self.reels:
            self.normal_geom = self.geometry()
            # usa o monitor onde está o mouse
            screen = QGuiApplication.screenAt(QCursor.pos()) or self.screen()
            self.setWindowFlag(Qt.FramelessWindowHint, True)
            self._place_reels(screen)
            self.reels = self.toast.reels = True
            # a legenda do Instagram cobre o rodapé de qualquer jeito
            self.hud_before_reels = self.hud_visible
            self.hud_visible = False
            self._place_hud()
            self.show()
            self.toast.show_msg('Reels 9:16')
        else:
            self.setWindowFlag(Qt.FramelessWindowHint, False)
            self.reels = self.toast.reels = False
            self.hud_visible = getattr(self, 'hud_before_reels', True)
            self._place_hud()
            if self.normal_geom:
                self.setGeometry(self.normal_geom)
            self.show()
            self.toast.show_msg('Janela normal')
        self.activateWindow()

    def _place_reels(self, screen):
        area = screen.availableGeometry()
        # margem: o Qt não enxerga a barra do topo do Pop!_OS, e uma janela
        # da altura exata da tela é empurrada para outro monitor
        h = int(area.height() * 0.94) // 16 * 16
        w = h * 9 // 16
        x = area.x() + (area.width() - w) // 2
        y = area.y() + (area.height() - h) // 2
        self.move(x, y)
        self.resize(w, h)

    def next_monitor(self):
        screens = QGuiApplication.screens()
        if len(screens) < 2:
            self.toast.show_msg('Só há um monitor')
            return
        cur = QGuiApplication.screenAt(self.geometry().center()) or self.screen()
        nxt = screens[(screens.index(cur) + 1) % len(screens)]
        if self.isFullScreen():
            self.showNormal()
            self.windowHandle().setScreen(nxt)
            self.move(nxt.geometry().topLeft())
            self.showFullScreen()
        elif self.reels:
            # alguns gerenciadores de janela ignoram mover janela sem borda
            # entre monitores; esconder e mostrar de novo resolve
            self.hide()
            self.windowHandle().setScreen(nxt)
            self._place_reels(nxt)
            self.show()
        else:
            a = nxt.availableGeometry()
            self.move(a.x() + (a.width() - self.width()) // 2,
                      a.y() + (a.height() - self.height()) // 2)
        self.activateWindow()
        self.toast.show_msg(f'Monitor {screens.index(nxt) + 1}')

    def closeEvent(self, e):
        self.closing = True
        self.pool.shutdown(wait=True, cancel_futures=True)
        self.gravador.fechar()  # termina de gravar antes de soltar a trava
        super().closeEvent(e)


def abrir(files, meta, gravar, produtos=(), reels=False):
    """Abre a janela e só volta quando ela fecha, com tudo gravado."""
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    if hasattr(QImageReader, 'setAllocationLimit'):
        QImageReader.setAllocationLimit(0)  # scans grandes passam do limite padrão
    app = QApplication.instance() or QApplication(sys.argv[:1])
    v = Viewer(files, meta, gravar, produtos)
    v.gravador.erro.connect(lambda msg: v.toast.show_msg(f'Erro ao gravar: {msg}', '#f87171'))
    v.show()
    if reels:
        QTimer.singleShot(0, v.toggle_reels)
    app.exec_()
