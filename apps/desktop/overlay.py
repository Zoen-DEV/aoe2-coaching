"""Overlay de AoE2 Coaching: la guía de apertura para AoE2 DE.

Ventana translúcida, siempre encima y que deja pasar los clics, que dibuja la
guía a partir del archivo que escribe el script XS del mapa (ver lector.py).
Se controla desde su icono en la bandeja del sistema (posición y salir).

Se abre con aoe2c.py (el programa único; ver allí las opciones). También:
    py overlay.py --demo        partida simulada, para ver el diseño sin jugar
    py overlay.py --captura DIR imágenes de prueba (sobre una captura del juego si existe fondo.png)
"""

import logging
import os
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (QAction, QColor, QFont, QFontMetricsF, QGuiApplication, QIcon, QImage, QPainter,
                           QBrush, QLinearGradient, QPainterPath, QPen, QPixmap, QRadialGradient)
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QWidget

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config as C  # noqa: E402
import logo  # noqa: E402
import iconos_juego  # noqa: E402
import repeticiones  # noqa: E402
import ritmo as R  # noqa: E402
import rutas  # noqa: E402
import textos  # noqa: E402
import tierlist as TL  # noqa: E402
import vigilante as V  # noqa: E402
from atajos import AtajoGlobal  # noqa: E402
from match_ui import ALTURA as ALTURA_MATCH, MARGEN as MARGEN_MATCH, PanelMatch  # noqa: E402
from aldeanos_overlay import Calculadora  # noqa: E402
from estilo import (ACENTO, APAGADO, ATENCION, BANDERAS_CLIC, BIEN, BORDE, EMOJI, FONDO, MAL, PISTA,  # noqa: E402
                    SECUNDARIO, TARJETA, TEXTO, color, fuente)
from estilo import (ORO, ORO_CLARO, P_BORDE_FUERTE, P_FONDO, P_SECUNDARIO, P_TARJETA,  # noqa: E402
                    cargar_fuentes, titulo as fuente_titulo)
from historial import Historial, Seguimiento, comparacion_final, historial_de_ejemplo  # noqa: E402
from historial_ui import VentanaHistorial  # noqa: E402
from lector import Estado, Lector, cargar_guias, mapas_de  # noqa: E402
from textos import de, t  # noqa: E402

HERE = Path(__file__).resolve().parent
CONFIG = rutas.CONFIG  # %APPDATA%\AoE2Coaching\config.json
log = logging.getLogger("aoe2c")

# --- Estilo ------------------------------------------------------------------

ANCHO = 368
MARGEN = 14  # espacio alrededor de la tarjeta para la sombra
PAD = 18
BOTON = 26  # botón de menú, arriba a la derecha de la tarjeta
DURACION_PLIEGUE = 0.28  # segundos que tarda en plegarse o desplegarse
SIN_DATOS = 4.0  # segundos sin datos nuevos para dar la partida por terminada
CAMBIO_TIERLIST = 10.0  # segundos que se ve el resumen final antes de pasar a la tierlist
COLORES_NIVEL = {"S": ATENCION, "A": BIEN, "B": ACENTO, "C": APAGADO}
ICONOS = {
    "casa": "🏠", "oveja": "🐑", "campamento_maderero": "🪓", "jabali": "🐗", "molino": "🫐",
    "campamento_minero": "⛏️", "centro_urbano": "🏛️", "granja": "🌾", "mercado": "⚖️",
    "herreria": "🔨", "castillo": "🏰", "aldeano": "👤", "cuartel": "⚔️",
    "establo": "🐴", "explorador": "🐎", "galeria_tiro": "🎯", "arquero": "🏹", "miliciano": "🗡️",
    "hombre_armas": "🛡️", "aguila": "🦅",
}


def reloj(seg: int) -> str:
    seg = max(0, seg)
    return f"{seg // 60}:{seg % 60:02d}"


def duracion(seg: int) -> str:
    return f"{seg} s" if seg < 60 else reloj(seg)


# --- Qué se muestra ------------------------------------------------------------


@dataclass
class Condicion:
    etiqueta: str
    valor: str
    fraccion: float
    hecha: bool


@dataclass
class Vista:
    nombre: str
    tiempo: int
    paso: int
    total: int
    hechos: int
    ritmo: tuple[str, QColor] | None
    terminada: bool
    titulo: str = ""
    texto: str = ""
    icono: str = ""
    referencia: int = 0
    condiciones: list[Condicion] = field(default_factory=list)
    siguientes: list[tuple[int, str, int]] = field(default_factory=list)
    aviso: str = ""
    resumen: str = ""
    final: str = ""
    comparacion: str = ""  # esta partida frente al historial (tarjeta final)
    titulo_final: str = ""
    icono_final: str = "castillo"
    tierlist: TL.Tierlist | None = None  # tecnologías para esta civilización y este mapa
    ver_tierlist: bool = False  # la tarjeta final ya pasó del resumen a la tierlist


def ritmo(diferencia: int, margen: int) -> tuple[str, QColor]:
    if diferencia > margen:
        return f"+{duracion(diferencia)}", ATENCION
    if diferencia < -margen:
        return f"−{duracion(-diferencia)}", ACENTO
    return t("ov_a_tiempo"), BIEN


_iconos_en_camino: set[str] = set()


def cargar_iconos_tierlist(tier: TL.Tierlist) -> None:
    """Lee en segundo plano los iconos de la tierlist que falten (la primera vez salen del
    juego; luego, de la copia en %APPDATA%). Mientras, la ficha deja el hueco vacío."""
    rutas_ = {iconos_juego.ruta_tecnologia(t.id) for _, techs in tier.niveles for t in techs if t.id is not None}
    pendientes = [r for r in rutas_ if r and not iconos_juego.leido(r) and r not in _iconos_en_camino]
    if not pendientes:
        return
    _iconos_en_camino.update(pendientes)

    def trabajo():
        for r in pendientes:
            iconos_juego.icono(r)
            _iconos_en_camino.discard(r)
    threading.Thread(target=trabajo, daemon=True).start()


def construir_vista(guia: dict, e: Estado, siguientes: int | None = None, aviso_casas: bool = True) -> Vista:
    """siguientes: pasos de «A continuación» (None = los de la guía). aviso_casas: False lo quita."""
    pasos = guia["pasos"]
    total = len(pasos)
    hechos = sum(1 for h in e.horas if h >= 0)
    ultimo = max((i for i in range(min(e.paso, total)) if e.horas[i] >= 0), default=None)
    r = ritmo(e.horas[ultimo] - pasos[ultimo]["referencia"], guia["margen_segundos"]) if ultimo is not None else None
    v = Vista(guia["nombre"], e.tiempo, e.paso, total, hechos, r, e.paso >= total)
    v.titulo_final = de(guia, "titulo_final") or t("ov_titulo_final")
    v.icono_final = guia.get("icono_final", v.icono_final)

    if v.terminada:
        ult = total - 1
        if e.horas[ult] >= 0:
            texto, _ = ritmo(e.horas[ult] - pasos[ult]["referencia"], guia["margen_segundos"])
            v.resumen = t("ov_resumen", paso=de(pasos[ult], "titulo"), hora=reloj(e.horas[ult]),
                          ref=reloj(pasos[ult]["referencia"]), ritmo=texto.lower())
        saltados = [de(p, "titulo") for p, h in zip(pasos, e.horas) if h == -2]
        if saltados:
            v.resumen += "\n" + t("ov_sin_hacer", pasos=", ".join(saltados))
        v.final = de(guia, "mensaje_final")
        v.tierlist = TL.construir(guia, e, textos.idioma() == "en")
        if v.tierlist:
            cargar_iconos_tierlist(v.tierlist)
        return v

    p = pasos[e.paso]
    v.titulo, v.texto, v.icono, v.referencia = de(p, "titulo"), de(p, "texto"), p["icono"], p["referencia"]
    for c in p["condiciones"]:
        if c["tipo"] == "contador":
            n = e.datos[c["indice"]]
            v.condiciones.append(Condicion(de(c, "etiqueta"), f"{min(n, c['min'])}/{c['min']}", min(1.0, n / c["min"]), n >= c["min"]))
        else:
            estado = e.techs[c["indice"]]
            hecha = (e.edad >= c["objetivo"]) if c["tipo"] == "edad" else estado >= c["objetivo"]
            texto = t("ov_hecha") if hecha else (t("ov_en_curso") if estado >= 1 else t("ov_pendiente"))
            v.condiciones.append(Condicion(de(c, "etiqueta"), texto, 1.0 if hecha else (0.5 if estado >= 1 else 0.0), hecha))
    n_siguientes = guia["pasos_siguientes_visibles"] if siguientes is None else siguientes
    for i in range(e.paso + 1, min(total, e.paso + 1 + n_siguientes)):
        v.siguientes.append((i + 1, de(pasos[i], "titulo"), pasos[i]["referencia"]))
    if aviso_casas and guia["aviso_casas"] and e.tiempo >= 20 and e.libre <= 2 and e.casas_en_obra == 0:
        v.aviso = t("ov_aviso_casas", pob=e.poblacion, max=e.poblacion + e.libre)
    return v


def vista_ritmo(e: R.EstadoRitmo, siguientes: int | None = None) -> Vista:
    """La tarjeta de la guía de ritmo (clasificatorias): el paso que toca a esta hora, con
    su hora objetivo, y los siguientes. Sin condiciones: nada se marca como hecho. La
    pastilla, si se sabe, cómo va el jugador en el último clic de edad."""
    guia, pasos = e.guia, e.guia["pasos"]
    total = len(pasos)
    paso = min(e.paso, total - 1)  # pasados todos los objetivos, el último sigue un rato
    r = ritmo(e.diferencia, guia["margen_segundos"]) if e.diferencia is not None else None
    v = Vista(guia["nombre"], int(e.tiempo), paso, total, min(e.paso, total), r, False)
    p = pasos[paso]
    v.titulo, v.texto, v.icono, v.referencia = de(p, "titulo"), de(p, "texto"), p["icono"], e.objetivos[paso].segundos
    n_siguientes = guia["pasos_siguientes_visibles"] if siguientes is None else siguientes
    for i in range(paso + 1, min(total, paso + 1 + n_siguientes)):
        v.siguientes.append((i + 1, de(pasos[i], "titulo"), e.objetivos[i].segundos))
    return v


# --- Dibujo ------------------------------------------------------------------


class Pintor:
    """Dibuja (o solo mide, si painter es None) la tarjeta. Devuelve la altura."""

    def __init__(self, painter: QPainter | None, ancho: float):
        self.p = painter
        self.w = ancho

    def texto(self, x, y, w, t, f, c, alinear=Qt.AlignmentFlag.AlignLeft, envolver=False, h=None) -> float:
        fm = QFontMetricsF(f)
        modo = Qt.TextFlag.TextWordWrap if envolver else Qt.TextFlag.TextSingleLine
        flags = int(alinear.value) | int(modo.value)
        if not envolver:
            t = fm.elidedText(t, Qt.TextElideMode.ElideRight, w)
        rect = fm.boundingRect(QRectF(x, y, w, 10000), flags, t)
        alto = h if h is not None else rect.height()
        if self.p:
            self.p.setFont(f)
            self.p.setPen(c)
            vertical = int(Qt.AlignmentFlag.AlignVCenter.value) if h is not None else int(Qt.AlignmentFlag.AlignTop.value)
            self.p.drawText(QRectF(x, y, w, alto), flags | vertical, t)
        return alto

    def caja(self, r: QRectF, radio: float, relleno: QColor, borde: QColor | None = None):
        if not self.p:
            return
        path = QPainterPath()
        path.addRoundedRect(r, radio, radio)
        self.p.fillPath(path, relleno)
        if borde:
            self.p.setPen(QPen(borde, 1))
            self.p.drawPath(path)

    def icono(self, r: QRectF, ruta: str, opacidad: float = 1.0):
        """Icono del juego con las esquinas redondeadas (nada si aún no está leído)."""
        img = iconos_juego.en_memoria(ruta)
        if not self.p or img is None:
            return
        self.p.save()
        self.p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        path = QPainterPath()
        path.addRoundedRect(r, 4, 4)
        self.p.setClipPath(path)
        self.p.setOpacity(self.p.opacity() * opacidad)
        self.p.drawImage(r, img)
        self.p.restore()

    def barra(self, x, y, w, h, fraccion, c):
        self.caja(QRectF(x, y, w, h), h / 2, PISTA)
        if fraccion > 0:
            self.caja(QRectF(x, y, max(h, w * fraccion), h), h / 2, c)

    def pastilla(self, x_derecha, y, t, c) -> float:
        f = fuente(9.5, QFont.Weight.DemiBold)
        w = QFontMetricsF(f).horizontalAdvance(t) + 18
        r = QRectF(x_derecha - w, y, w, 22)
        self.caja(r, 11, color(c, 38), color(c, 90))
        self.texto(r.x(), r.y(), r.width(), t, f, c, Qt.AlignmentFlag.AlignHCenter, h=22)
        return w

    def dibujar(self, v: Vista, aviso_paso: tuple[str, float] | None, entrada: float) -> float:
        x0, w = PAD, self.w - 2 * PAD
        y = PAD - 2

        # Cabecera: nombre de la guía y reloj de la partida.
        # El reloj deja sitio a la derecha para el botón de menú (otra ventana encima), y el
        # nombre se corta antes del reloj.
        f_reloj = fuente(9.5, QFont.Weight.DemiBold)
        ancho_reloj = QFontMetricsF(f_reloj).horizontalAdvance(reloj(v.tiempo))
        self.texto(x0, y, w - 2 * BOTON - 16 - ancho_reloj - 10, v.nombre.upper(), fuente(8.5, QFont.Weight.Bold, 1.4),
                   APAGADO)
        self.texto(x0, y, w - 2 * BOTON - 16, reloj(v.tiempo), f_reloj, SECUNDARIO, Qt.AlignmentFlag.AlignRight)
        y += 22

        # Paso y ritmo.
        tier = v.tierlist if v.terminada and v.ver_tierlist else None
        if tier:
            self.texto(x0, y, w, t("ov_tierlist"), fuente(14, QFont.Weight.Bold), TEXTO, h=24)
        elif v.terminada:
            self.texto(x0, y, w, t("ov_completada"), fuente(14, QFont.Weight.Bold), TEXTO, h=24)
        else:
            f1, f2 = fuente(14, QFont.Weight.Bold), fuente(14, QFont.Weight.Normal)
            t1 = t("ov_paso", n=v.paso + 1)
            self.texto(x0, y, w, t1, f1, TEXTO, h=24)
            self.texto(x0 + QFontMetricsF(f1).horizontalAdvance(t1) + 4, y, w, t("ov_de", total=v.total), f2, APAGADO,
                       h=24)
        if tier:
            self.pastilla(x0 + w, y + 1, f"{tier.hechas}/{tier.total}", BIEN if tier.hechas == tier.total else SECUNDARIO)
        elif v.ritmo:
            self.pastilla(x0 + w, y + 1, *v.ritmo)
        y += 32
        if tier:
            self.barra(x0, y, w, 4, tier.hechas / tier.total, BIEN)
        else:
            self.barra(x0, y, w, 4, v.hechos / v.total, BIEN if v.terminada else ACENTO)
        y += 16

        # Aviso breve del paso que se acaba de completar.
        if aviso_paso:
            texto, alpha = aviso_paso
            if self.p:
                self.p.setOpacity(alpha)
            r = QRectF(x0, y, w, 32)
            self.caja(r, 10, color(BIEN, 34), color(BIEN, 80))
            self.texto(r.x() + 12, r.y(), r.width() - 24, "✓  " + texto, fuente(9.5, QFont.Weight.DemiBold), BIEN, h=32)
            if self.p:
                self.p.setOpacity(1.0)
            y += 42

        if tier:
            y = self._tierlist(tier, x0, y, w, entrada)
        elif v.terminada:
            y = self._final(v, x0, y, w)
        else:
            y = self._actual(v, x0, y, w, entrada)
            if v.siguientes:
                y = self._siguientes(v, x0, y, w)
        if v.aviso:
            r = QRectF(x0, y, w, 34)
            self.caja(r, 10, color(MAL, 40), color(MAL, 110))
            self.texto(r.x() + 12, r.y(), r.width() - 24, "⚠  " + v.aviso, fuente(9.5, QFont.Weight.DemiBold), QColor(255, 196, 196), h=34)
            y += 44
        return y + PAD - 10

    def _actual(self, v: Vista, x0, y, w, entrada) -> float:
        dy = (1 - entrada) * 10
        if self.p:
            self.p.setOpacity(0.25 + 0.75 * entrada)
        y0 = y
        y += dy
        ix, iy = x0 + 14, y + 14
        tx = ix + 40 + 12
        tw = x0 + w - 14 - tx
        alto = self._cuerpo_actual(v, ix, iy, tx, tw, medir=True)
        r = QRectF(x0, y, w, alto + 28)
        self.caja(r, 12, TARJETA, BORDE)
        if self.p:
            self.caja(QRectF(x0, y + 12, 3, r.height() - 24), 1.5, ACENTO)
        self._cuerpo_actual(v, ix, iy, tx, tw, medir=False)
        if self.p:
            self.p.setOpacity(1.0)
        return y0 + r.height() + 14

    def _cuerpo_actual(self, v: Vista, ix, iy, tx, tw, medir: bool) -> float:
        p = self.p
        if medir:
            self.p = None
        # Icono.
        self.caja(QRectF(ix, iy, 40, 40), 11, color(ACENTO, 40), color(ACENTO, 70))
        self.texto(ix, iy, 40, ICONOS.get(v.icono, "•"), fuente(16, familia=EMOJI), TEXTO, Qt.AlignmentFlag.AlignHCenter, h=40)
        # Título y objetivo.
        self.texto(tx, iy - 1, tw, v.titulo, fuente(12, QFont.Weight.Bold), TEXTO, h=22)
        restante = v.referencia - v.tiempo
        if restante >= 0:
            sub, c = t("ov_faltan", ref=reloj(v.referencia), resto=reloj(restante)), APAGADO
        else:
            sub, c = t("ov_tarde", ref=reloj(v.referencia), tarde=duracion(-restante)), ATENCION
        self.texto(tx, iy + 21, tw, sub, fuente(9, QFont.Weight.Medium), c, h=18)
        y = iy + 50
        # Instrucción.
        y += self.texto(ix, y, tx + tw - ix, v.texto, fuente(9.5), SECUNDARIO, envolver=True) + 12
        # Condiciones.
        for cond in v.condiciones:
            fv = fuente(9, QFont.Weight.DemiBold)
            self.texto(ix, y, tx + tw - ix, cond.etiqueta, fuente(9, QFont.Weight.Medium), SECUNDARIO, h=18)
            valor = ("✓ " if cond.hecha else "") + cond.valor
            self.texto(ix, y, tx + tw - ix, valor, fv, BIEN if cond.hecha else TEXTO, Qt.AlignmentFlag.AlignRight, h=18)
            y += 21
            self.barra(ix, y, tx + tw - ix, 4, cond.fraccion, BIEN if cond.hecha else ACENTO)
            y += 12
        self.p = p
        return y - iy - 4

    def _siguientes(self, v: Vista, x0, y, w) -> float:
        self.texto(x0 + 2, y, w, t("ov_a_continuacion"), fuente(8, QFont.Weight.Bold, 1.3), APAGADO, h=16)
        y += 22
        for n, titulo, ref in v.siguientes:
            if self.p:
                self.p.setPen(QPen(color(TEXTO, 60), 1.2))
                self.p.setBrush(Qt.BrushStyle.NoBrush)
                self.p.drawEllipse(QRectF(x0 + 2, y + 3, 22, 22))
            self.texto(x0 + 2, y + 3, 22, str(n), fuente(8, QFont.Weight.Bold), SECUNDARIO, Qt.AlignmentFlag.AlignHCenter, h=22)
            self.texto(x0 + 36, y, w - 36 - 48, titulo, fuente(9.5, QFont.Weight.Medium), SECUNDARIO, h=28)
            self.texto(x0, y, w, reloj(ref), fuente(9, QFont.Weight.Medium), APAGADO, Qt.AlignmentFlag.AlignRight, h=28)
            y += 32
        return y + 6

    def _final(self, v: Vista, x0, y, w) -> float:
        tw = w - 28
        alto = 22 + self._medir_envuelto(v.resumen, tw) + 10 + self._medir_envuelto(v.final, tw)
        if v.comparacion:
            alto += 10 + self._medir_envuelto(v.comparacion, tw)
        r = QRectF(x0, y, w, alto + 28)
        self.caja(r, 12, color(BIEN, 26), color(BIEN, 80))
        yy = y + 14
        self.texto(x0 + 14, yy, tw, f"{ICONOS.get(v.icono_final, '🏁')}  {v.titulo_final}", fuente(11.5, QFont.Weight.Bold),
                   TEXTO, h=22)
        yy += 26
        yy += self.texto(x0 + 14, yy, tw, v.resumen, fuente(9.5), SECUNDARIO, envolver=True) + 10
        if v.comparacion:
            yy += self.texto(x0 + 14, yy, tw, v.comparacion, fuente(9.5, QFont.Weight.DemiBold), TEXTO,
                             envolver=True) + 10
        self.texto(x0 + 14, yy, tw, v.final, fuente(9.5, QFont.Weight.Medium), TEXTO, envolver=True)
        return y + r.height() + 14

    def _tierlist(self, tier: TL.Tierlist, x0, y, w, entrada) -> float:
        """Una fila por nivel: la letra y las tecnologías en fichas que bajan de línea si no
        caben. Las ya investigadas, apagadas y tachadas; las que se investigan, en azul."""
        if self.p:
            self.p.setOpacity(0.25 + 0.75 * entrada)
        y += (1 - entrada) * 10
        contexto = " · ".join(x for x in (tier.civilizacion, tier.mapa) if x)
        if contexto:
            self.texto(x0 + 2, y, w, contexto.upper(), fuente(8, QFont.Weight.Bold, 1.3), APAGADO, h=16)
            y += 24
        f_ficha = fuente(8.5, QFont.Weight.DemiBold)
        f_hecha = fuente(8.5, QFont.Weight.Medium)
        f_hecha.setStrikeOut(True)
        alto, sep, letra, icono_lado = 24, 5, 24, 18
        cx0 = x0 + letra + 10
        for nivel, techs in tier.niveles:
            c = COLORES_NIVEL[nivel]
            self.caja(QRectF(x0, y, letra, alto), 7, color(c, 46), color(c, 120))
            self.texto(x0, y, letra, nivel, fuente(10, QFont.Weight.Bold), c, Qt.AlignmentFlag.AlignHCenter, h=alto)
            cx, cy = cx0, y
            for tech in techs:
                hecha = tech.estado == TL.HECHA
                en_curso = tech.estado == TL.EN_CURSO
                f = f_hecha if hecha else f_ficha
                texto = ("✓ " if hecha else "") + tech.nombre
                ruta = iconos_juego.ruta_tecnologia(tech.id) if tech.id is not None else None
                icono = ruta is not None  # el hueco se guarda aunque el icono aún no esté leído
                extra = (8 if en_curso else 0) + (icono_lado + 6 if icono else 0) + 18  # punto azul, icono
                ancho = min(x0 + w - cx0, QFontMetricsF(f).horizontalAdvance(texto) + extra)
                if cx + ancho > x0 + w and cx > cx0:
                    cx, cy = cx0, cy + alto + sep
                r = QRectF(cx, cy, ancho, alto)
                if hecha:
                    self.caja(r, 7, color(TEXTO, 6), color(TEXTO, 16))
                elif en_curso:
                    self.caja(r, 7, color(ACENTO, 40), color(ACENTO, 150))
                else:
                    self.caja(r, 7, color(c, 22), color(c, 64))
                tx = r.x() + 9
                if icono:  # el icono a la izquierda; el punto azul de la que se investiga, detrás
                    self.icono(QRectF(r.x() + 3, r.y() + (alto - icono_lado) / 2, icono_lado, icono_lado), ruta,
                               0.35 if hecha else 1.0)
                    tx = r.x() + 3 + icono_lado + 6
                if en_curso:
                    self.caja(QRectF(tx, r.y() + alto / 2 - 3, 6, 6), 3, ACENTO)
                    tx += 8
                self.texto(tx, r.y(), r.right() - 9 - tx, texto, f, color(APAGADO, 150) if hecha else TEXTO, h=alto)
                cx += ancho + sep
            y = cy + alto + 8
        if self.p:
            self.p.setOpacity(1.0)
        return y + 6

    @staticmethod
    def _medir_envuelto(t: str, w: float) -> float:
        fm = QFontMetricsF(fuente(9.5))
        return fm.boundingRect(QRectF(0, 0, w, 10000), int(Qt.TextFlag.TextWordWrap.value), t).height()


# --- Ventana -----------------------------------------------------------------


ESTILO_MENU = """
QMenu { background: rgba(18, 22, 30, 250); color: #e8ecf2; border: 1px solid rgba(255,255,255,30);
        border-radius: 10px; padding: 6px; font-family: 'Segoe UI'; font-size: 10pt; }
QMenu::item { padding: 7px 18px 7px 26px; border-radius: 6px; }
QMenu::item:selected { background: rgba(94, 164, 255, 60); }
QMenu::indicator { width: 12px; height: 12px; left: 8px; }
QMenu::separator { height: 1px; background: rgba(255,255,255,24); margin: 5px 8px; }
"""

def ventana_en_primer_plano_es_aoe() -> bool | None:
    """True si la ventana activa es la del juego; None si es una del propio AoE2C (el menú
    de la tarjeta, por ejemplo): no cambia lo que hubiera antes."""
    try:
        import ctypes
        from ctypes import wintypes
        user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return False
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == os.getpid():
            return None
        proceso = kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not proceso:
            return False
        try:
            buf = ctypes.create_unicode_buffer(1024)
            n = wintypes.DWORD(1024)
            if not kernel32.QueryFullProcessImageNameW(proceso, 0, buf, ctypes.byref(n)):
                return False
            return buf.value.lower().endswith("aoe2de_s.exe")
        finally:
            kernel32.CloseHandle(proceso)
    except (OSError, AttributeError):
        return True  # fuera de Windows no se filtra


class VentanaClic(QWidget):
    """Ventana pequeña que sí recibe clics (la de la tarjeta los deja pasar al juego),
    sin quitarle el foco al juego."""

    def __init__(self, al_pulsar, consejo: str):
        super().__init__()
        self.al_pulsar = al_pulsar
        self.encima = False
        self.setWindowFlags(BANDERAS_CLIC)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(consejo)

    def enterEvent(self, _):
        self.encima = True
        self.update()

    def leaveEvent(self, _):
        self.encima = False
        self.update()

    def mousePressEvent(self, evento):
        if evento.button() == Qt.MouseButton.LeftButton:
            if os.environ.get("GUIA_DEBUG"):
                print("CLIC", type(self).__name__, flush=True)
            self.al_pulsar(self)


def chevron(p: QPainter, cx: float, cy: float, hacia_derecha: bool, c: QColor, tam: float = 4.0):
    p.setPen(QPen(c, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.setBrush(Qt.BrushStyle.NoBrush)
    d = tam if hacia_derecha else -tam
    p.drawPolyline([QPointF(cx - d / 2, cy - tam), QPointF(cx + d / 2, cy), QPointF(cx - d / 2, cy + tam)])


class BotonRedondo(VentanaClic):
    """Botón redondo de la cabecera: "puntos" (menú) o "plegar"."""

    def __init__(self, icono: str, al_pulsar, consejo: str, lado_derecho):
        super().__init__(al_pulsar, consejo)
        self.icono = icono
        self.lado_derecho = lado_derecho  # función: True si el overlay está a la derecha
        self.setFixedSize(BOTON, BOTON)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(color(TEXTO, 70 if self.encima else 34), 1))
        p.setBrush(color(TEXTO, 34 if self.encima else 14))
        p.drawEllipse(QRectF(0.5, 0.5, BOTON - 1, BOTON - 1))
        tinta = TEXTO if self.encima else SECUNDARIO
        if self.icono == "puntos":
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(tinta)
            for dx in (-5.5, 0, 5.5):
                p.drawEllipse(QPointF(BOTON / 2 + dx, BOTON / 2), 1.7, 1.7)
        else:  # plegar: apunta hacia el borde de la pantalla
            chevron(p, BOTON / 2, BOTON / 2, self.lado_derecho(), tinta)
        p.end()


class Pestana(VentanaClic):
    """Pestaña pegada al borde de la pantalla cuando la tarjeta está plegada."""

    ANCHO, ALTO = 34, 82

    def __init__(self, al_pulsar, lado_derecho):
        super().__init__(al_pulsar, t("ov_mostrar_guia"))
        self.lado_derecho = lado_derecho
        self.texto = ""
        self.setFixedSize(self.ANCHO, self.ALTO)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        derecha = self.lado_derecho()
        r = QRectF(0.5, 0.5, self.ANCHO + 14, self.ALTO - 1)
        if not derecha:
            r.moveLeft(-14.5)
        path = QPainterPath()
        path.addRoundedRect(r, 12, 12)
        p.fillPath(path, QColor(22, 28, 38, 252) if self.encima else FONDO)
        p.setPen(QPen(color(ACENTO, 140) if self.encima else BORDE, 1))
        p.drawPath(path)
        p.fillRect(QRectF(self.ANCHO - 3 if derecha else 0, 16, 3, self.ALTO - 32), ACENTO)
        chevron(p, self.ANCHO / 2, 22, not derecha, TEXTO if self.encima else SECUNDARIO, 4.5)
        p.setFont(fuente(10, QFont.Weight.Bold))
        p.setPen(TEXTO)
        p.drawText(QRectF(0, 36, self.ANCHO, 20), int(Qt.AlignmentFlag.AlignCenter.value), self.texto)
        p.setFont(fuente(7.5, QFont.Weight.DemiBold))
        p.setPen(APAGADO)
        p.drawText(QRectF(0, 54, self.ANCHO, 16), int(Qt.AlignmentFlag.AlignCenter.value), t("ov_pestana_paso"))
        p.end()


class PestanaHistorial(VentanaClic):
    """Pestaña en el borde de la pantalla, fuera de partida, que abre el historial."""

    ANCHO, ALTO = 34, 128

    def __init__(self, al_pulsar, lado_derecho):
        super().__init__(al_pulsar, t("ov_ver_historial"))
        self.lado_derecho = lado_derecho
        self.setFixedSize(self.ANCHO, self.ALTO)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        derecha = self.lado_derecho()
        r = QRectF(0.5, 0.5, self.ANCHO + 14, self.ALTO - 1)
        if not derecha:
            r.moveLeft(-14.5)
        path = QPainterPath()
        path.addRoundedRect(r, 12, 12)
        p.fillPath(path, QColor(22, 28, 38, 252) if self.encima else FONDO)
        p.setPen(QPen(color(ACENTO, 140) if self.encima else BORDE, 1))
        p.drawPath(path)
        p.fillRect(QRectF(self.ANCHO - 3 if derecha else 0, 16, 3, self.ALTO - 32), ACENTO)
        # Icono: tres barras que bajan (tiempos que mejoran).
        tinta = TEXTO if self.encima else SECUNDARIO
        for k, h in enumerate((12, 9, 6)):
            p.fillRect(QRectF(self.ANCHO / 2 - 7 + k * 5, 30 - h, 3.4, h), tinta)
        # Texto vertical.
        p.save()
        p.translate(self.ANCHO / 2, 80)
        p.rotate(90 if derecha else -90)
        p.setFont(fuente(7.5, QFont.Weight.Bold, 1.2))
        p.setPen(TEXTO if self.encima else APAGADO)
        p.drawText(QRectF(-44, -9, 88, 18), int(Qt.AlignmentFlag.AlignCenter.value), t("ov_pestana_historial"))
        p.restore()
        p.end()


def cargar_config() -> dict:
    return C.cargar(CONFIG)


class Overlay(QWidget):
    def __init__(self, fuente_estado, solo_con_juego: bool = True, historial: Historial | None = None,
                 seguimiento: Seguimiento | None = None, config: dict | None = None,
                 vigilante: V.Vigilante | None = None):
        super().__init__()
        self.historial = historial
        self.seguimiento = seguimiento
        self.fuente_estado = fuente_estado  # función que devuelve (guia, estado, frescura en s)
        self.solo_con_juego = solo_con_juego
        self.config = config if config is not None else cargar_config()  # compartido con el panel
        self.al_abrir_panel = None  # función que abre el panel de AoE2C (la pone main)
        self.al_abrir_historial = None  # abre el panel en la página Historial (la pone main)
        self.panel_activo = lambda: False  # True con el panel delante (la pone main)
        self.vista: Vista | None = None
        self.paso_anterior: int | None = None
        self.aviso_paso: tuple[str, float] | None = None  # (texto, hora de inicio)
        self.inicio_entrada = 0.0
        self.fin_desde: float | None = None
        self.tierlist_desde: float | None = None  # cuándo la tarjeta final pasó a la tierlist
        self.opacidad = 0.0
        self.pliegue = 1.0 if self.config["plegado"] else 0.0  # 0 = desplegada, 1 = plegada
        self.anim_desde = self.pliegue
        self.anim_inicio = 0.0
        self.pix: QPixmap | None = None
        self.pix_clave = None
        self.alto_cache: float | None = None
        self.ultima_geometria = None
        self.juego_delante = True
        self.ultima_comprobacion = 0.0
        self.bandeja = None
        self.estado_bandeja = ""
        self.menu_bandeja: QMenu | None = None
        self.menu_abierto: QMenu | None = None
        self.guia: dict | None = None
        self._alto_max: dict[tuple, float] = {}
        self.setWindowFlags(BANDERAS_CLIC | Qt.WindowType.WindowTransparentForInput)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setWindowOpacity(0.0)
        derecha = lambda: self.config["posicion"] != "izquierda"  # noqa: E731
        self.boton_menu = BotonRedondo("puntos", self.abrir_menu, t("ov_menu"), derecha)
        self.boton_plegar = BotonRedondo("plegar", lambda _: self.plegar(True), t("ov_plegar"), derecha)
        self.pestana = Pestana(lambda _: self.plegar(False), derecha)
        # Historial: la ventana y la pestaña que la abre fuera de partida.
        self.ventana_historial = (VentanaHistorial(historial, self.cerrar_historial, self.perfil_propio)
                                  if historial else None)
        self.idioma = textos.idioma()  # para rehacer los textos fijos si el panel cambia el idioma
        self.pestana_historial = PestanaHistorial(lambda _: self.abrir_historial(), derecha)
        self.historial_abierto = False
        self.historial_manual = False  # abierto desde el menú: no se cierra al reanudar (se ve al volver al menú)
        self.opacidad_historial = 0.0
        self.en_partida = False
        self.ultimo_raise = 0.0
        # Match Info: jugadores y elo de la partida clasificatoria en curso (vigilante.py).
        self.vigilante = vigilante
        self.panel_match = PanelMatch(self.config) if vigilante else None
        self.opacidad_match = 0.0
        self.match_oculto = False  # ocultado con el atajo (hasta la partida siguiente)
        self.ultima_individual = None  # repetición de la última partida contra la IA vista
        self.ultima_vigilancia = 0.0
        self.ultimo_raise_match = 0.0
        self.perfil_detectado: int | None = None  # lo pone detectar_perfil (en otro hilo)
        # Guía de ritmo en las clasificatorias (ritmo.py). main pone las guías instaladas y
        # de dónde salen los clics en Feudal de las ranked terminadas.
        self.ritmo = R.GuiaRitmo(historial, {}, self.config) if vigilante else None
        self.en_ritmo = False
        # Calculadora de aldeanos en las clasificatorias (aldeanos_overlay.py), debajo de Match Info.
        self.aldeanos = Calculadora(self.config, lambda: self.guardar_config()) if vigilante else None
        self.opacidad_aldeanos = 0.0
        if self.aldeanos:
            self.aldeanos.al_cambiar = lambda: self.tick_aldeanos(inmediato=True)
        self.atajo: AtajoGlobal | None = None  # lo pone main (poner_atajo)
        if vigilante:
            vigilante.perfil = self.perfil_propio
            vigilante.al_empezar = self._match_empieza
            vigilante.al_terminar = self._match_termina
        self.temporizador = QTimer(self, interval=33, timeout=self.tick)
        self.temporizador.setTimerType(Qt.TimerType.PreciseTimer)  # fotogramas regulares en las animaciones
        self.temporizador.start()

    # Menú y acciones.
    def crear_menu(self) -> QMenu:
        menu = QMenu()
        menu.setStyleSheet(ESTILO_MENU)
        menu.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.llenar_menu(menu)
        return menu

    def llenar_menu(self, menu: QMenu):
        """Opciones del menú (⋯ de la tarjeta y clic derecho en la bandeja). Se rellena
        cada vez que se abre, así las marcas siguen lo que se cambie en el panel."""
        menu.clear()
        if self.al_abrir_panel:
            accion = menu.addAction(t("menu_abrir_panel"), self.al_abrir_panel)
            f = accion.font()
            f.setBold(True)
            accion.setFont(f)
            menu.addSeparator()
        menu.addAction(t("menu_mostrar_guia"), lambda: self.plegar(not self.config["plegado"]))
        if self.historial:
            menu.addAction(t("menu_ver_historial"), self.ver_historial)
            accion = QAction(t("menu_pestana"), menu, checkable=True, checked=self.config["pestana_historial"])
            accion.triggered.connect(self.cambiar_pestana_historial)
            menu.addAction(accion)
        menu.addSeparator()
        for clave, valor in (("menu_derecha", "derecha"), ("menu_izquierda", "izquierda")):
            accion = QAction(t(clave), menu, checkable=True, checked=self.config["posicion"] == valor)
            accion.triggered.connect(lambda _=False, v=valor: self.cambiar_posicion(v))
            menu.addAction(accion)
        menu.addSeparator()
        menu.addAction(t("menu_cerrar"), QApplication.instance().quit)

    def ver_historial(self):
        """«Ver historial» del menú: dentro del juego, la ventana flotante; fuera, el panel."""
        if self.solo_con_juego and not self.juego_delante and self.al_abrir_historial:
            self.al_abrir_historial()
        else:
            self.abrir_historial(manual=True)

    def abrir_historial(self, seleccion: str | None = None, fin_de_partida: bool = False, manual: bool = False):
        if not self.ventana_historial:
            return
        self.ventana_historial.abrir(seleccion, fin_de_partida)
        self.historial_abierto = True
        self.historial_manual = manual

    def cerrar_historial(self):
        self.historial_abierto = False
        self.historial_manual = False

    def cambiar_pestana_historial(self, valor: bool):
        self.config["pestana_historial"] = bool(valor)
        self.guardar_config()

    def abrir_menu(self, boton: QWidget):
        # popup() no bloquea: el overlay sigue actualizándose con el menú abierto.
        self.menu_abierto = self.crear_menu()
        if os.environ.get("GUIA_DEBUG"):
            self.menu_abierto.aboutToShow.connect(lambda: print("MENU ABIERTO", flush=True))
        esquina = boton.mapToGlobal(QPoint(boton.width(), boton.height()))
        self.menu_abierto.popup(QPoint(esquina.x() - self.menu_abierto.sizeHint().width(), esquina.y() + 6))

    def plegar(self, plegado: bool, guardar: bool = True):
        if plegado != self.config["plegado"]:
            # Animación por tiempo: parte de donde esté ahora, aunque se pulse a mitad.
            self.anim_desde = self.pliegue
            self.anim_inicio = time.monotonic()
            self.temporizador.setInterval(16)  # arranca ya a 60 fps, sin esperar al siguiente ciclo
        self.config["plegado"] = plegado
        if guardar:
            self.guardar_config()

    def reiniciar(self):
        """Estado inicial, para cuando el jugador sale de la partida."""
        self.vista = self.guia = None
        self.paso_anterior = self.aviso_paso = self.fin_desde = self.tierlist_desde = None
        self.pix_clave = self.alto_cache = self.ultima_geometria = None
        if self.config["plegado"]:
            self.config["plegado"] = False
            self.guardar_config()
        self.pliegue = self.anim_desde = 0.0

    def pliegue_actual(self, ahora: float) -> float:
        objetivo = 1.0 if self.config["plegado"] else 0.0
        t = (ahora - self.anim_inicio) / DURACION_PLIEGUE
        if t >= 1:
            return objetivo
        t = 4 * t ** 3 if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2  # aceleración y frenado suaves
        return self.anim_desde + (objetivo - self.anim_desde) * t

    def cambiar_posicion(self, valor: str):
        self.config["posicion"] = valor
        self.guardar_config()

    def guardar_config(self):
        C.guardar(self.config, CONFIG)

    def aplicar_idioma(self):
        """El panel cambió el idioma: rehace los textos fijos (consejos y ventana del historial)."""
        self.idioma = textos.idioma()
        self.boton_menu.setToolTip(t("ov_menu"))
        self.boton_plegar.setToolTip(t("ov_plegar"))
        self.pestana.setToolTip(t("ov_mostrar_guia"))
        self.pestana_historial.setToolTip(t("ov_ver_historial"))
        self.alto_cache = None
        for w in (self.pestana, self.pestana_historial, self.panel_match):
            if w:
                w.update()
        if self.aldeanos:
            self.aldeanos.pestana.setToolTip(t("ald_ov_desplegar"))
            self.aldeanos.panel.datos = None  # se vuelve a dibujar con los textos nuevos
            self.aldeanos.refrescar()
        if self.ventana_historial:
            self.ventana_historial.hide()
            self.ventana_historial.deleteLater()
            self.ventana_historial = VentanaHistorial(self.historial, self.cerrar_historial, self.perfil_propio)
            self.historial_abierto = self.historial_manual = False
            self.opacidad_historial = 0.0

    # Estado del juego -> vista.
    def tick(self):
        if textos.idioma() != self.idioma:
            self.aplicar_idioma()
        guia, estado, frescura = self.fuente_estado()
        ahora = time.monotonic()
        en_partida = guia is not None and estado is not None and frescura < SIN_DATOS
        vista_r = None if en_partida else self.vista_de_ritmo()
        if vista_r is not None:
            if not self.en_ritmo or self.vista is None or vista_r.paso != self.vista.paso:
                self.inicio_entrada = ahora  # el paso nuevo entra con la animación de siempre
            self.vista, self.guia = vista_r, self.ritmo.guia_elegida()
            self.paso_anterior = self.aviso_paso = self.fin_desde = self.tierlist_desde = None
        # Al acabar, la última tarjeta se desvanece y luego se reinicia (abajo).
        self.en_ritmo = vista_r is not None
        if not en_partida and not self.en_ritmo and self.vista is not None and self.opacidad == 0:
            self.reiniciar()  # salió de la partida: cuando ya no se ve, vuelve al estado inicial
        if en_partida:
            vista = construir_vista(guia, estado, self.config.get("pasos_siguientes"), self.config.get("aviso_casas", True))
            if self.paso_anterior is not None and vista.paso > self.paso_anterior:
                i = vista.paso - 1
                p = guia["pasos"][i]
                h = estado.horas[i]
                extra = ""
                if h >= 0:
                    texto, _ = ritmo(h - p["referencia"], guia["margen_segundos"])
                    extra = f" · {reloj(h)}" + ("" if texto == t("ov_a_tiempo") else f" ({texto})")
                self.aviso_paso = (f"{de(p, 'titulo')}{extra}", ahora)
                self.inicio_entrada = ahora
            self.paso_anterior = vista.paso
            self.vista = vista
            self.guia = guia
            if vista.terminada and self.fin_desde is None:
                self.fin_desde = ahora
            if not vista.terminada:
                self.fin_desde = self.tierlist_desde = None
            if vista.terminada and self.historial and self.seguimiento:
                vista.comparacion = comparacion_final(self.historial, self.seguimiento.actual)
            # A los 10 s, el resumen deja sitio a la tierlist de tecnologías (si la guía la trae).
            if vista.tierlist and self.fin_desde is not None and ahora - self.fin_desde >= CAMBIO_TIERLIST:
                if self.tierlist_desde is None:
                    self.tierlist_desde = self.inicio_entrada = ahora
                vista.ver_tierlist = True
        if self.solo_con_juego and ahora - self.ultima_comprobacion > 0.25:
            self.ultima_comprobacion = ahora
            delante = False if self.panel_activo() else ventana_en_primer_plano_es_aoe()
            if delante is not None:
                self.juego_delante = delante
        # En una clasificatoria (Match Info) la guía no se muestra.
        en_ranked = self.vigilante is not None and self.vigilante.partida is not None
        visible = en_partida and self.vista is not None and self.juego_delante and not en_ranked
        if self.en_ritmo:
            visible = self.juego_delante  # la guía de ritmo, en la clasificatoria
        if self.fin_desde is not None and ahora - self.fin_desde > 90 and not (self.vista and self.vista.tierlist):
            visible = False  # el resumen final se queda 90 s; la tierlist, hasta que acabe la partida
        self.opacidad = self.acercar(self.opacidad, 1.0 if visible else 0.0, 0.3)
        self.pliegue = self.pliegue_actual(ahora)
        self.actualizar_bandeja(guia, estado, frescura)
        self.en_partida = en_partida
        self.tick_historial(en_partida)
        self.tick_match(ahora)

        plegada = self.pliegue > 0.98
        o = self.opacidad * min(1.0, max(0.3, float(self.config.get("opacidad", 1.0))))  # preferencia del panel
        self.mostrar(self, o if not plegada else 0)
        self.mostrar(self.boton_menu, o if self.pliegue < 0.02 else 0)
        self.mostrar(self.boton_plegar, o if self.pliegue < 0.02 else 0)
        self.mostrar(self.pestana, o if self.pliegue > 0.6 else 0)
        if self.vista:
            texto = "✓" if self.vista.terminada else str(self.vista.paso + 1)
            if texto != self.pestana.texto:
                self.pestana.texto = texto
                self.pestana.update()
        if self.isVisible() or self.pestana.isVisible():
            self.renderizar(ahora)
            self.recolocar()
            if ahora - self.ultimo_raise > 5:
                for w in (self, self.boton_plegar, self.boton_menu, self.pestana):
                    if w.isVisible():
                        w.raise_()
                self.ultimo_raise = ahora
        # 60 fps solo mientras algo se anima; en reposo basta con 20 comprobaciones por segundo.
        animando = (0 < self.opacidad < 1) or (0 < self.pliegue < 1) or self.aviso_paso is not None \
            or ahora - self.inicio_entrada < 0.5 or 0 < self.opacidad_historial < 1 or 0 < self.opacidad_match < 1             or 0 < self.opacidad_aldeanos < 1
        intervalo = 16 if animando else 50
        if self.temporizador.interval() != intervalo:
            self.temporizador.setInterval(intervalo)

    def en_juego(self, en_partida: bool) -> bool:
        """Hay una partida en curso: la de una guía, una clasificatoria o cualquier otra
        cuya repetición se está escribiendo (el vigilante lo sabe)."""
        v = self.vigilante
        return en_partida or (v is not None and (v.partida is not None or v.en_curso))

    def tick_historial(self, en_partida: bool):
        """La ventana del historial solo se ve en el menú principal del juego: con el juego
        delante y sin ninguna partida en curso (fuera del juego, el historial está en el
        panel). Al acabar una partida de guía se abre sola en cuanto se vuelve al menú, y
        se cierra si la partida sigue; en el menú, la pestaña del borde la abre."""
        if not self.ventana_historial:
            return
        if self.seguimiento and self.seguimiento.terminada:
            id_ = self.seguimiento.terminada
            self.seguimiento.terminada = None
            if self.config.get("abrir_historial_al_terminar", True):
                self.abrir_historial(id_, fin_de_partida=True)
        if en_partida and self.historial_abierto and not self.historial_manual:
            self.historial_abierto = False  # se reanudó la partida
        en_menu = not self.en_juego(en_partida)
        visible = self.historial_abierto and self.juego_delante and en_menu
        self.opacidad_historial = self.acercar(self.opacidad_historial, 1.0 if visible else 0.0, 0.3)
        self.mostrar(self.ventana_historial, self.opacidad_historial)
        pestana = (self.config["pestana_historial"] and self.solo_con_juego and self.juego_delante
                   and en_menu and not self.historial_abierto)
        self.mostrar(self.pestana_historial, 1.0 if pestana else 0.0)
        if pestana:
            pantalla = (self.pestana_historial.screen() or QGuiApplication.primaryScreen()).geometry()
            derecha = self.config["posicion"] != "izquierda"
            x = pantalla.x() + pantalla.width() - PestanaHistorial.ANCHO if derecha else pantalla.x()
            y = pantalla.y() + int(pantalla.height() * 0.42)
            if self.pestana_historial.pos() != QPoint(x, y):
                self.pestana_historial.move(x, y)
                self.pestana_historial.update()

    # Match Info.
    def perfil_propio(self) -> int | None:
        """El ID de perfil del jugador: el elegido en Ajustes o, si no, el deducido de sus
        repeticiones (el último se guarda, para no esperar al abrir la app)."""
        manual = self.config.get("match_perfil")
        if isinstance(manual, int) and manual > 0:
            return manual
        guardado = self.config.get("match_perfil_detectado")
        return self.perfil_detectado or (guardado if isinstance(guardado, int) else None)

    def detectar_perfil(self, carpeta: Path | None):
        """Deduce el perfil propio en segundo plano (lee unas cuantas repeticiones: ~1 s)."""
        def trabajo():
            perfil = V.perfil_propio(carpeta)
            if perfil:
                self.perfil_detectado = perfil
        V.en_hilo(trabajo)

    def _match_empieza(self, _partida):
        self.match_oculto = False

    def _match_termina(self):
        if self.vigilante:
            self.detectar_perfil(self.vigilante.carpeta())  # con una partida más, se sabe mejor

    def alternar_match(self):
        """El atajo: oculta o vuelve a mostrar el panel durante la partida."""
        if self.vigilante and (self.vigilante.partida is not None or self.vigilante.individual is not None):
            self.match_oculto = not self.match_oculto

    def poner_atajo(self, texto: str) -> bool:
        if self.atajo is None:
            self.atajo = AtajoGlobal(self.alternar_match)
        return self.atajo.poner(texto)

    def tick_match(self, ahora: float):
        """El panel Match Info se ve durante las partidas clasificatorias, con el juego
        delante, salvo que se apague en Ajustes o se oculte con el atajo."""
        if not self.vigilante or not self.panel_match:
            return
        v = self.vigilante
        if ahora - self.ultima_vigilancia >= 1.0:
            self.ultima_vigilancia = ahora
            v.actualizar()
            individual = v.individual[0] if v.individual else None
            if individual is not None and individual != self.ultima_individual:
                self.match_oculto = False  # como al empezar una clasificatoria
            self.ultima_individual = individual
            if self.ritmo:
                activa = bool(self.config.get("ritmo", True)) and v.partida is not None
                self.ritmo.seguir(v.ruta if activa else None, v.cabecera, self.perfil_propio())
            if self.aldeanos:
                # En las clasificatorias y contra la IA (sin Match Info: solo la cabecera).
                ruta, cab = (v.ruta, v.cabecera) if v.partida is not None else (v.individual or (None, None))
                if not self.config.get("aldeanos_partida", True):
                    ruta = None
                self.aldeanos.seguir(ruta, cab, v.partida, self.perfil_propio())
            if self.perfil_detectado and self.perfil_detectado != self.config.get("match_perfil_detectado"):
                self.config["match_perfil_detectado"] = self.perfil_detectado
                self.guardar_config()
        if v.partida is not None:
            self.panel_match.poner(v.partida, v.estado, v.error)
        visible = (bool(self.config.get("match_info", True)) and v.partida is not None and not self.match_oculto
                   and self.juego_delante)
        self.opacidad_match = self.acercar(self.opacidad_match, 1.0 if visible else 0.0, 0.3)
        self.mostrar(self.panel_match, self.opacidad_match)
        self.tick_aldeanos()
        aldeanos_visibles = self.aldeanos and (self.aldeanos.pestana.isVisible() or self.aldeanos.panel.isVisible())
        if (self.panel_match.isVisible() or aldeanos_visibles) and ahora - self.ultimo_raise_match > 5:
            if self.panel_match.isVisible():
                self.panel_match.raise_()  # el juego a veces se pone delante
            if self.aldeanos:
                for w in (self.aldeanos.pestana, self.aldeanos.panel):
                    if w.isVisible():
                        w.raise_()
            self.ultimo_raise_match = ahora

    def tick_aldeanos(self, inmediato: bool = False):
        """La calculadora de aldeanos: en las clasificatorias (con Match Info, mismo atajo)
        y contra la IA, si no se apagó en Ajustes; con «Siempre visible», también fuera de
        la partida mientras el juego esté delante. Plegada se ve la pestaña; desplegada,
        el panel."""
        a, v = self.aldeanos, self.vigilante
        if not a or not v:
            return
        visible = (bool(self.config.get("aldeanos_partida", True))
                   and (v.partida is not None or v.individual is not None or bool(self.config.get("aldeanos_siempre")))
                   and not self.match_oculto and self.juego_delante)
        self.opacidad_aldeanos = 1.0 if inmediato and visible else self.acercar(
            self.opacidad_aldeanos, 1.0 if visible else 0.0, 0.3)
        if inmediato:
            a.refrescar()
        o = self.opacidad_aldeanos
        self.mostrar(a.pestana, o if not a.abierta else 0)
        self.mostrar(a.panel, o if a.abierta else 0)
        if not (a.pestana.isVisible() or a.panel.isVisible()):
            return
        # Debajo de la tarjeta de Match Info (o donde iría, si está apagada).
        pm = self.panel_match
        pantalla = (pm.screen() or QGuiApplication.primaryScreen()).geometry()
        if pm.isVisible() and pm.partida is not None:
            y = pm.y() + pm.height() - MARGEN_MATCH + 8
        else:
            altura = self.config.get("match_altura")
            if not isinstance(altura, (int, float)) or isinstance(altura, bool) or not 0 <= altura <= 1:
                altura = ALTURA_MATCH
            y = pantalla.y() + int(pantalla.height() * altura)
        a.colocar(y, pantalla)

    def vista_de_ritmo(self) -> Vista | None:
        """La tarjeta de la guía de ritmo si hay una clasificatoria en curso con guía (y no
        se apagó en Ajustes)."""
        if not self.ritmo or not self.ritmo.activa or not self.config.get("ritmo", True):
            return None
        partida = self.vigilante.partida if self.vigilante else None
        yo = partida.yo if partida else None
        e = self.ritmo.estado(yo.rating if yo else None)
        return vista_ritmo(e, self.config.get("pasos_siguientes")) if e else None

    def renderizar(self, ahora: float):
        """Dibuja la tarjeta en una imagen guardada y solo la rehace si cambia lo que se ve.
        Mover la ventana (al plegar) no necesita redibujar nada."""
        aviso = self.aviso_actual(ahora)
        entrada = self.entrada(ahora)
        clave = (repr(self.vista), aviso and (aviso[0], round(aviso[1] * 24)), round(entrada * 30))
        if clave == self.pix_clave:
            return
        self.pix_clave = clave
        alto = Pintor(None, ANCHO).dibujar(self.vista, aviso, 1.0)
        self.alto_cache = alto
        escala = self.devicePixelRatioF() or 1.0
        pix = QPixmap(int((ANCHO + 2 * MARGEN) * escala), int((alto + 2 * MARGEN) * escala))
        pix.setDevicePixelRatio(escala)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        self.pintar(p, ahora)
        p.end()
        self.pix = pix
        self.update()

    @staticmethod
    def acercar(valor: float, objetivo: float, paso: float) -> float:
        valor += (objetivo - valor) * paso
        return objetivo if abs(valor - objetivo) < 0.01 else valor

    @staticmethod
    def mostrar(w: QWidget, opacidad: float):
        if abs(w.windowOpacity() - opacidad) > 0.004:
            w.setWindowOpacity(opacidad)
        if opacidad > 0 and not w.isVisible():
            w.show()
        elif opacidad <= 0 and w.isVisible():
            w.hide()

    def actualizar_bandeja(self, guia, estado, frescura):
        if not self.bandeja:
            return
        if guia and estado:
            texto = t("ov_bandeja_paso", guia=guia["nombre"], n=min(estado.paso + 1, len(guia["pasos"])))
            if frescura >= 45:
                texto += t("ov_sin_partida")
        else:
            texto = t("bandeja_esperando")
        if texto != self.estado_bandeja:
            self.estado_bandeja = texto
            self.bandeja.setToolTip(texto)

    def aviso_actual(self, ahora: float):
        if not self.aviso_paso:
            return None
        texto, t0 = self.aviso_paso
        edad = ahora - t0
        if edad > 4.0:
            self.aviso_paso = None
            return None
        alpha = min(1.0, edad / 0.25) * (1.0 if edad < 3.4 else max(0.0, (4.0 - edad) / 0.6))
        return texto, alpha

    def entrada(self, ahora: float) -> float:
        t = min(1.0, (ahora - self.inicio_entrada) / 0.45)
        return 1 - (1 - t) ** 3

    def alto_tarjeta(self) -> float:
        if not self.vista:
            return 200
        if self.alto_cache is None:
            self.alto_cache = Pintor(None, ANCHO).dibujar(self.vista, self.aviso_actual(time.monotonic()), 1.0)
        return self.alto_cache

    def alto_maximo(self, guia: dict) -> float:
        """La tarjeta más alta posible en esta guía (con aviso de paso y de casas),
        para fijar su borde superior y que los botones no se muevan. En la guía de ritmo,
        la más alta de sus tarjetas (sin condiciones ni avisos: son más bajas)."""
        clave = (guia["nombre"], guia.get("civ_adaptada"), self.config.get("pasos_siguientes"), textos.idioma(),
                 self.en_ritmo)
        if self._alto_max.get(clave) is None and self.en_ritmo:
            objetivos = [R.O.Objetivo(i, p["referencia"], p["referencia"], R.O.ELO, 0) for i, p in enumerate(guia["pasos"])]
            self._alto_max[clave] = max(
                Pintor(None, ANCHO).dibujar(vista_ritmo(R.EstadoRitmo(guia, objetivos, 0, i, diferencia=600),
                                                        self.config.get("pasos_siguientes")), None, 1.0)
                for i in range(len(guia["pasos"])))
        if self._alto_max.get(clave) is None:
            altos = []
            for paso in range(len(guia["pasos"]) + 1):
                v = construir_vista(guia, estado_simulado(guia, paso, 30), self.config.get("pasos_siguientes"))
                v.aviso = v.aviso or t("ov_aviso_casas", pob=14, max=15)
                if v.terminada:
                    v.comparacion = t("hi_nueva_mejor", hora="16:40") + " · " + t("hi_media", hora="17:05", dif="−1:20")
                altos.append(Pintor(None, ANCHO).dibujar(v, ("Paso · 0:00 (+10 s)", 1.0), 1.0))
            # La tierlist más alta: sin civilización conocida no se quita ninguna tecnología.
            e = estado_simulado(guia, len(guia["pasos"]), 30)
            e.tier, e.civ, e.mapa = [0] * len(guia.get("tierlist", {}).get("techs", [])), 0, "[AoE2C] Black Forest"
            v = construir_vista(guia, e)
            if v.tierlist:
                v.ver_tierlist = True
                v.tierlist.civilizacion = "Civilización"
                altos.append(Pintor(None, ANCHO).dibujar(v, None, 1.0))
            self._alto_max[clave] = max(altos)
        return self._alto_max[clave]

    def recolocar(self):
        pantalla = (self.screen() or QGuiApplication.primaryScreen()).geometry()
        alto = int(self.alto_tarjeta()) + 2 * MARGEN
        ancho = ANCHO + 2 * MARGEN
        derecha = self.config["posicion"] != "izquierda"
        if derecha:  # encima del marcador de puntos; el borde de arriba queda fijo
            x = pantalla.x() + pantalla.width() - ancho - 4
            maximo = int(self.alto_maximo(self.guia)) + 2 * MARGEN if self.guia else alto
            y = pantalla.y() + int(pantalla.height() * 0.715) - maximo
        else:
            x, y = pantalla.x() + 6, pantalla.y() + int(pantalla.height() * 0.27)
        # Al plegar, la tarjeta se desliza hacia el borde.
        desplazamiento = int(self.pliegue * (ancho + 10))
        x += desplazamiento if derecha else -desplazamiento
        geometria = (x, y, ancho, alto)
        if geometria == self.ultima_geometria:
            return  # nada que mover
        self.ultima_geometria = geometria
        self.setGeometry(*geometria)
        by = y + MARGEN + PAD - 8
        bx = x + MARGEN + ANCHO - PAD - BOTON + 6
        self.boton_menu.move(bx, by)
        self.boton_plegar.move(bx - BOTON - 6, by)
        px = pantalla.x() + pantalla.width() - Pestana.ANCHO if derecha else pantalla.x()
        self.pestana.move(px, y + MARGEN + 10)

    def paintEvent(self, _):
        if not self.vista or self.pix is None:
            return
        p = QPainter(self)
        p.drawPixmap(0, 0, self.pix)
        p.end()

    def pintar(self, p: QPainter, ahora: float | None = None):
        ahora = time.monotonic() if ahora is None else ahora
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        aviso = self.aviso_actual(ahora)
        alto = Pintor(None, ANCHO).dibujar(self.vista, aviso, 1.0)
        tarjeta = QRectF(MARGEN, MARGEN, ANCHO, alto)
        # Sombra suave.
        for i in range(10, 0, -1):
            path = QPainterPath()
            path.addRoundedRect(tarjeta.adjusted(-i, -i + 3, i, i + 3), 18 + i, 18 + i)
            p.fillPath(path, QColor(0, 0, 0, int(5 * (11 - i) / 3)))
        path = QPainterPath()
        path.addRoundedRect(tarjeta, 18, 18)
        p.fillPath(path, FONDO)
        p.setPen(QPen(BORDE, 1))
        p.drawPath(path)
        p.translate(MARGEN, MARGEN)
        Pintor(p, ANCHO).dibujar(self.vista, aviso, self.entrada(ahora))

    # Bandeja del sistema.
    def crear_bandeja(self, app: QApplication):
        self.bandeja = QSystemTrayIcon(icono_app(), app)
        self.bandeja.setToolTip("AoE2 Coaching")
        self.menu_bandeja = self.crear_menu()
        self.menu_bandeja.aboutToShow.connect(lambda: self.llenar_menu(self.menu_bandeja))
        self.bandeja.setContextMenu(self.menu_bandeja)  # clic derecho: menú con «Cerrar AoE2C»
        self.bandeja.activated.connect(self.pulsar_bandeja)
        self.bandeja.show()

    def pulsar_bandeja(self, motivo):
        """Clic (o doble clic) en el icono de la bandeja: abre el panel."""
        if motivo in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            if self.al_abrir_panel:
                self.al_abrir_panel()


# --- Icono y aviso de inicio ---------------------------------------------------

def icono_app() -> QIcon:
    """El logo de AoE2C (logo.py): ventanas, bandeja y aviso de inicio."""
    return logo.icono()


def suave(t: float) -> float:
    """Curva de salida cúbica (rápida al principio, frena al final)."""
    t = min(1.0, max(0.0, t))
    return 1 - (1 - t) ** 3


class Bienvenida(QWidget):
    """Tarjeta breve en el centro de la pantalla al abrir el programa, para saber que
    se abrió. Entra con un leve zoom, se queda un momento y se desvanece. No recibe
    clics ni quita el foco."""

    W, H, SOMBRA = 320, 196, 16
    ENTRADA, FIJA, SALIDA = 0.45, 1.9, 0.6

    def __init__(self):
        super().__init__()
        self.setWindowFlags(BANDERAS_CLIC | Qt.WindowType.WindowTransparentForInput)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFixedSize(self.W + 2 * self.SOMBRA, self.H + 2 * self.SOMBRA)
        self.inicio = 0.0
        self.temporizador = QTimer(self, interval=16, timeout=self.update)
        self.temporizador.setTimerType(Qt.TimerType.PreciseTimer)

    def duracion(self) -> float:
        return self.ENTRADA + self.FIJA + self.SALIDA

    def mostrar(self):
        pantalla = QGuiApplication.primaryScreen().geometry()
        self.move(pantalla.center() - self.rect().center())
        self.inicio = time.monotonic()
        self.show()
        self.temporizador.start()

    def fotograma(self, t: float) -> tuple[float, float, float]:
        """(opacidad, escala, avance de la línea de acento) en el segundo t."""
        if t < self.ENTRADA:
            e = suave(t / self.ENTRADA)
            return e, 0.94 + 0.06 * e, e
        if t < self.ENTRADA + self.FIJA:
            return 1.0, 1.0, 1.0
        s = suave((t - self.ENTRADA - self.FIJA) / self.SALIDA)
        return 1.0 - s, 1.0 + 0.02 * s, 1.0

    def paintEvent(self, _):
        t = time.monotonic() - self.inicio
        if t >= self.duracion():
            self.temporizador.stop()
            self.close()
            self.deleteLater()
            return
        p = QPainter(self)
        self.pintar(p, t)
        p.end()

    def pintar(self, p: QPainter, segundo: float):
        # Con la marca del panel: negro cálido, oro del logo y títulos en Cinzel.
        cargar_fuentes()
        opacidad, escala, linea = self.fotograma(segundo)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.setOpacity(opacidad)
        c = QPointF(self.width() / 2, self.height() / 2)
        p.translate(c)
        p.scale(escala, escala)
        p.translate(-c)
        tarjeta = QRectF(self.SOMBRA, self.SOMBRA, self.W, self.H)
        radio = 14
        for i in range(12, 0, -1):  # sombra suave
            path = QPainterPath()
            path.addRoundedRect(tarjeta.adjusted(-i, -i + 4, i, i + 4), radio + i, radio + i)
            p.fillPath(path, QColor(0, 0, 0, int(4 * (13 - i) / 3)))
        path = QPainterPath()
        path.addRoundedRect(tarjeta, radio, radio)
        fondo = QLinearGradient(tarjeta.topLeft(), tarjeta.bottomLeft())
        fondo.setColorAt(0, P_TARJETA)
        fondo.setColorAt(1, P_FONDO)
        p.fillPath(path, fondo)
        p.setPen(QPen(P_BORDE_FUERTE, 1))
        p.drawPath(path)
        # Filo dorado arriba, que se abre desde el centro al entrar.
        cx = tarjeta.center().x()
        filo = (self.W - 2 * radio) / 2 * linea
        if filo > 1:
            brillo = QLinearGradient(cx - filo, 0, cx + filo, 0)
            brillo.setColorAt(0, color(ORO, 0))
            brillo.setColorAt(0.5, color(ORO_CLARO, 200))
            brillo.setColorAt(1, color(ORO, 0))
            p.setPen(QPen(QBrush(brillo), 1.2))
            p.drawLine(QPointF(cx - filo, tarjeta.top() + 0.5), QPointF(cx + filo, tarjeta.top() + 0.5))

        # Escudo con un resplandor dorado que se abre al entrar.
        lado = 64
        ic = QRectF(cx - lado / 2, tarjeta.top() + 24, lado, lado)
        halo = 30 + 16 * linea
        resplandor = QRadialGradient(ic.center(), halo)
        resplandor.setColorAt(0, color(ORO, int(70 * linea)))
        resplandor.setColorAt(1, color(ORO, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(resplandor))
        p.drawEllipse(ic.center(), halo, halo)
        p.drawPixmap(ic.toRect(), icono_app().pixmap(256, 256))

        y = ic.bottom() + 12
        p.setFont(fuente_titulo(15, 0.8))
        p.setPen(ORO_CLARO)
        p.drawText(QRectF(tarjeta.left(), y, self.W, 28), Qt.AlignmentFlag.AlignCenter, "AoE2 Coaching")
        # Separador con un rombo en medio; las alas crecen desde el centro.
        ys = y + 36
        ala = 46 * linea
        p.setPen(QPen(color(ORO, 150), 1))
        p.drawLine(QPointF(cx - 8 - ala, ys), QPointF(cx - 8, ys))
        p.drawLine(QPointF(cx + 8, ys), QPointF(cx + 8 + ala, ys))
        rombo = QPainterPath()
        d = 3.5
        rombo.moveTo(cx, ys - d)
        rombo.lineTo(cx + d, ys)
        rombo.lineTo(cx, ys + d)
        rombo.lineTo(cx - d, ys)
        rombo.closeSubpath()
        p.fillPath(rombo, ORO)
        p.setFont(fuente(9.5))
        p.setPen(P_SECUNDARIO)
        p.drawText(QRectF(tarjeta.left() + 24, ys + 10, self.W - 48, 36),
                   Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
                   t("ov_bienvenida"))


# --- Datos simulados (demo y capturas) ---------------------------------------


def estado_simulado(guia: dict, paso: int, tiempo: int, avance: float = 0.6) -> Estado:
    pasos = guia["pasos"]
    horas = [p["referencia"] + 12 + 6 * i if i < paso else -1 for i, p in enumerate(pasos)]
    datos = [0] * guia["num_datos"]
    techs = [0] * guia["num_techs"]
    edad = 0
    for i, p in enumerate(pasos):
        if i > paso:
            break
        for c in p["condiciones"]:
            if c["tipo"] == "contador":
                objetivo = c["min"] if i < paso else int(c["min"] * avance)
                datos[c["indice"]] = max(datos[c["indice"]], objetivo)
            else:
                techs[c["indice"]] = 2 if i < paso else 1
                if c["tipo"] == "edad" and i < paso:
                    edad = max(edad, c["objetivo"])
    tier = [0] * len(guia.get("tierlist", {}).get("techs", []))
    if paso >= len(pasos):  # guía terminada: avance = cuántas van investigadas (una de cada tres) y una en curso
        hechas = max(0, int(avance))
        tier = [2 if i % 3 == 0 and i // 3 < hechas else 0 for i in range(len(tier))]
        if len(tier) > 1:
            tier[1] = 1
    return Estado(tiempo, 1, paso, horas, datos, techs, edad, 14, 1 if paso == 4 else 6, 0, civ=2, tier=tier,
                  mapa="[AoE2C] Arena")


def preparar(config: dict, tocar_sistema: bool = True) -> rutas.Entorno:
    """Log, datos en %APPDATA%, inicio con Windows y carpetas del juego y del perfil.
    Es lo único que toca el sistema al arrancar (las pruebas lo sustituyen).
    tocar_sistema=False (demo de Match Info): no corrige el inicio con Windows."""
    rutas.configurar_log()
    from soporte import version_windows
    from version import VERSION
    log.info("AoE2C v%s · %s", VERSION, version_windows())
    from instalador import actualizar_inicio_con_windows
    if tocar_sistema and actualizar_inicio_con_windows():
        log.info("inicio con Windows corregido para apuntar a esta copia")
    entorno = rutas.resolver(config)
    log.info("juego: %s | perfil: %s%s", entorno.juego, entorno.perfil and entorno.perfil.carpeta,
             " (hay que elegir)" if entorno.preguntar else "")
    return entorno


def main():
    args = sys.argv[1:]
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(icono_app())

    if "--captura" in args:
        destino = Path(args[args.index("--captura") + 1])
        destino.mkdir(parents=True, exist_ok=True)
        if "--idioma" in args and args.index("--idioma") + 1 < len(args):
            textos.poner_idioma(args[args.index("--idioma") + 1])  # la tarjeta y el historial (el panel, abajo)
        guias = cargar_guias()
        guia = guia_elegida(args)
        fondo = Path(args[args.index("--fondo") + 1]) if "--fondo" in args else HERE / "fondo.png"
        ejemplo = historial_de_ejemplo(guia)
        fin = len(guia["pasos"])
        casos = [("inicio", 0, 18), ("paso5", 4, 352), ("feudal", 9, 640), ("final", fin, 975), ("tierlist", fin, 1010)]
        for nombre, paso, seg in casos:
            estado = estado_simulado(guia, paso, seg, avance=3 if nombre == "tierlist" else 0.6)
            w = Overlay(lambda: (guia, estado, 0), solo_con_juego=False)
            w.temporizador.stop()  # solo se dibuja en memoria: no se abre ninguna ventana
            w.vista, w.guia = construir_vista(guia, estado), guia
            if nombre == "tierlist":
                w.vista.ver_tierlist = True
            if nombre == "final":
                w.vista.comparacion = comparacion_final(ejemplo, ejemplo.registros[-1])
            if nombre == "paso5":
                w.aviso_paso = (f"{de(guia['pasos'][3], 'titulo')} · 3:52 (+22 s)", time.monotonic())
            alto = int(w.alto_tarjeta()) + 2 * MARGEN
            img = QImage(ANCHO + 2 * MARGEN, alto, QImage.Format.Format_ARGB32_Premultiplied)
            img.fill(Qt.GlobalColor.transparent)
            q = QPainter(img)
            w.pintar(q, ahora=time.monotonic() + 1.0)
            q.end()
            if fondo.exists():
                base = QImage(str(fondo))
                q = QPainter(base)
                x = base.width() - img.width() - 4
                y = int(base.height() * 0.715) - img.height()
                q.drawImage(x, y, img)
                q.end()
                base.save(str(destino / f"{nombre}.png"))
            else:
                img.save(str(destino / f"{nombre}.png"))
            print(destino / f"{nombre}.png")
        # El aviso de inicio, ya entrado del todo.
        b = Bienvenida()
        img = QImage(b.size(), QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(Qt.GlobalColor.transparent)
        q = QPainter(img)
        b.pintar(q, b.ENTRADA + 0.5)
        q.end()
        img.save(str(destino / "bienvenida.png"))
        print(destino / "bienvenida.png")
        # La ventana del historial, con datos inventados: resumen general, al acabar una partida y sin partidas.
        for nombre, hist, sel, fin in (("historial", ejemplo, None, False),
                                       ("historial_partida", ejemplo, ejemplo.registros[-1]["id"], True),
                                       ("historial_vacio", Historial(None), None, False)):
            v = VentanaHistorial(hist, lambda: None)
            v.abrir(sel, fin_de_partida=fin)
            v.resize(v.ANCHO + 2 * MARGEN, v.ALTO + 2 * MARGEN)  # tamaño real, sea cual sea la pantalla
            v.grab().save(str(destino / f"{nombre}.png"))
            print(destino / f"{nombre}.png")
        # El panel Match Info (partidas clasificatorias), con partidas inventadas.
        capturar_match(destino)
        capturar_aldeanos(destino)
        # El panel: cada página, con datos inventados y sin tocar config.json.
        capturar_panel(destino, guias, ejemplo, args)
        return

    # Datos de la versión anterior (junto al código) -> %APPDATA%\AoE2Coaching\, antes de leerlos.
    copiados = rutas.preparar_datos() if CONFIG == rutas.CONFIG else []
    config = cargar_config()
    entorno = preparar(config, tocar_sistema=False) if "--demo-match" in args else preparar(config)
    if copiados:
        log.info("datos copiados de la versión anterior: %s", ", ".join(copiados))
    perfil = entorno.perfil.carpeta if entorno.perfil else None
    repeticiones.poner_perfil(perfil)  # para vincular cada partida del historial con su repetición
    iconos_juego.poner_juego(entorno.juego)  # los iconos de la comparación de las ranked
    from instalador import Instalador
    instalador = Instalador(perfil=perfil, juego=entorno.juego)  # guías instaladas desde el catálogo

    if "--demo" in args:
        # Partida simulada con un historial inventado (no se guarda nada en disco). Al
        # acabar la guía, la "partida" deja de enviar datos y se abre el historial.
        guia = guia_elegida(args)
        historial = historial_de_ejemplo(guia)
        seguimiento = Seguimiento(historial)
        inicio = time.monotonic()
        fin_guia = 5 * len(guia["pasos"]) + 8 + int(CAMBIO_TIERLIST) + 12  # resumen y luego la tierlist

        def demo():
            s = time.monotonic() - inicio
            paso = min(len(guia["pasos"]), int(s // 5))
            if s > fin_guia + 25:
                app.quit()  # el demo se cierra solo
            # Al terminar, las tecnologías de la tierlist se van investigando (una cada 4 s).
            avance = (s - 5 * len(guia["pasos"])) / 4 if paso >= len(guia["pasos"]) else (s % 5) / 5
            estado = estado_simulado(guia, paso, int(min(s, fin_guia) * 12), avance=avance)
            frescura = 0 if s < fin_guia else s - fin_guia
            seguimiento.observar(guia, estado, frescura, "[AoE2C] Arena", time.time())
            return guia, estado, frescura

        fuente_estado = demo
        vigilante = None
    elif "--demo-match" in args:
        # Partida clasificatoria simulada (sin el juego ni la red): una repetición inventada
        # en una carpeta temporal, el vigilante y el panel de verdad. Dura 30 s; luego la
        # "partida" acaba, el panel se oculta y el demo se cierra. Nada se guarda en disco.
        import tempfile
        from estadisticas import Estadisticas
        tipo = next((a for a in args if a in ("1v1", "equipos", "sin_rating")), "1v1")
        carpeta_demo = Path(tempfile.mkdtemp(prefix="aoe2c-demo-match-"))
        repeticion, proveedor, yo = V.simular(carpeta_demo, tipo)
        vigilante = V.Vigilante(lambda: carpeta_demo, Estadisticas(proveedor), lambda: yo)
        # Prácticas inventadas con la guía activa, para la guía de ritmo.
        historial, seguimiento = historial_de_ejemplo(guia_elegida(["--guia", config.get("guia_activa") or ""])), None
        inicio_demo = time.monotonic()
        demo_juego = {"ms": 0, "clic": False, "carretilla": False}

        def escribir_juego(s: float):
            """El "juego" escribe la repetición: el reloj empieza en 4:30 y va a 10x, para ver
            pasar los pasos; a los 12 s de demo, el clic en Feudal del jugador 1 (el propio), y a
            los 22 s, la carretilla (la calculadora de aldeanos cambia la forma de recoger la comida)."""
            import struct
            import analisis as A
            objetivo = int((270 + 10 * 1.7 * s) * 1000)
            trozo = b""
            while demo_juego["ms"] < objetivo:
                inc = min(500, objetivo - demo_juego["ms"])
                trozo += A.sync_prueba(inc)
                demo_juego["ms"] += inc
            if s >= 12 and not demo_juego["clic"]:
                demo_juego["clic"] = True
                trozo += A.investigar_prueba(1, 101)
            if s >= 22 and not demo_juego["carretilla"]:
                demo_juego["carretilla"] = True
                trozo += A.investigar_prueba(1, 213)
            with open(repeticion, "ab") as f:
                f.write(trozo + struct.pack("<I", A.OP_VISTA) + bytes(12))

        def demo_match():
            s = time.monotonic() - inicio_demo
            if s < 30:
                escribir_juego(s)  # el "juego" sigue escribiendo la repetición
            elif repeticion.exists():
                repeticion.unlink()  # acabó (y otra partida ya no la toma por nueva)
            if s > 36:
                app.quit()
            return None, None, 99.0

        fuente_estado = demo_match
        config = dict(config)  # lo que se cambie (la posición) no se guarda
        config["match_perfil"] = yo  # el jugador propio es el de la partida simulada
        if not (config.get("aldeanos") or {}).get("lineas"):  # unidades para la calculadora de aldeanos
            config["aldeanos"] = {"lineas": [{"u": "archer", "n": 2}, {"u": "skirmisher", "n": 1}]}
    else:
        lector = Lector(perfil, instalador.guias())
        historial = Historial()
        seguimiento = Seguimiento(historial)

        def real():
            lector.actualizar()
            frescura = lector.segundos_sin_datos()
            mapa = lector.archivo.stem if lector.archivo else None
            seguimiento.observar(lector.guia, lector.estado, frescura, mapa, lector.mtime)
            return lector.guia, lector.estado, frescura

        fuente_estado = real
        from estadisticas import ApiOficial, Estadisticas
        vigilante = V.Vigilante(repeticiones.carpeta, Estadisticas(ApiOficial()), lambda: None)

    # Una sola copia del programa: si ya hay una abierta, se le pide que muestre su panel.
    # (El demo de Match Info no cuenta: se puede probar con AoE2C abierto.)
    if "--demo-match" not in args:
        servidor = instancia_unica(lambda: panel.mostrar(), app.quit)
        if servidor is None:
            return

    textos.poner_idioma(config.get("idioma", "es"))
    demo_match = "--demo-match" in args
    w = Overlay(fuente_estado, solo_con_juego="--demo" not in args and not demo_match, historial=historial,
                seguimiento=seguimiento, config=config, vigilante=vigilante)
    if demo_match:
        import shutil
        w.guardar_config = lambda: None
        app.aboutToQuit.connect(lambda: shutil.rmtree(carpeta_demo, ignore_errors=True))
    elif "--demo" not in args:
        w.detectar_perfil(repeticiones.carpeta())
    if vigilante:
        w.poner_atajo(config.get("match_atajo") or "")
        w.ritmo.guias = cargar_guias() if demo_match else instalador.guias()
        if not demo_match:
            import clasificatorias
            w.ritmo.clics_ranked = lambda yo: clasificatorias.clics_feudal(clasificatorias.leer(), yo)
    w.crear_bandeja(app)

    def ocultado():
        # La primera vez que la ✕ esconde el panel, un aviso de Windows dice dónde sigue.
        if w.bandeja:
            w.bandeja.showMessage(t("bandeja_titulo"), t("bandeja_texto"), icono_app(), 6000)

    def perfil_cambiado(carpeta: Path | None):
        repeticiones.poner_perfil(carpeta)
        if "--demo" not in args and not demo_match:
            lector.perfil, lector.archivo, lector.mtime = carpeta, None, 0.0
            # Otro perfil del juego puede ser otra cuenta: se vuelve a deducir el ID.
            w.perfil_detectado = None
            config["match_perfil_detectado"] = None
            w.detectar_perfil(repeticiones.carpeta())

    def guias_cambiadas(guias: dict):
        # Se instaló, actualizó o quitó una guía: el lector reconoce sus partidas desde ya.
        if "--demo" not in args and not demo_match:
            lector.guias, lector.mapas = guias, mapas_de(guias)
            lector.archivo, lector.mtime = None, 0.0
            if w.ritmo:
                w.ritmo.guias = guias

    from catalogo import fuente_por_defecto
    from dashboard import Panel
    panel = Panel(config, historial, instalador.guias(), instalador, overlay=w,
                  icono=icono_app(), al_salir=app.quit, al_ocultar=ocultado, guardar_config=w.guardar_config,
                  perfiles=entorno.perfiles, al_cambiar_perfil=perfil_cambiado,
                  preguntar_perfil=entorno.preguntar, fuente_catalogo=fuente_por_defecto(),
                  al_cambiar_guias=guias_cambiadas)
    w.al_abrir_panel = panel.mostrar
    w.al_abrir_historial = panel.mostrar_historial

    def panel_activo() -> bool:
        activa = QApplication.activeWindow()  # el panel o uno de sus diálogos
        return activa is not None and (activa is panel or activa.parent() is panel)

    w.panel_activo = panel_activo

    if "--inicio" in args:
        # Abierto por el inicio con Windows: espera en la bandeja, sin animación ni panel.
        sys.exit(app.exec())

    bienvenida = Bienvenida()  # para saber que el programa se abrió
    bienvenida.mostrar()

    def tras_bienvenida():
        # El panel se abre al acabar la animación, salvo que haya una partida en curso
        # (para no taparla ni quitarle el foco al juego). Si hay que elegir perfil, siempre.
        if (config.get("abrir_panel_al_iniciar", True) or entorno.preguntar) and not w.en_partida and not demo_match:
            panel.mostrar()

    QTimer.singleShot(int(bienvenida.duracion() * 1000), tras_bienvenida)
    sys.exit(app.exec())


def nombre_instancia() -> str:
    # AOE2C_INSTANCIA: otro nombre, para que las pruebas no hablen con la copia abierta.
    return os.environ.get("AOE2C_INSTANCIA") or "AoE2Coaching-" + (os.environ.get("USERNAME") or "usuario")


def instancia_unica(al_pedir_panel, al_pedir_salir=None):
    """Devuelve el servidor local de esta copia, o None si ya había otra abierta (a la
    que se le pide que muestre el panel). Si otra copia manda "salir" (el instalador,
    antes de poner una versión nueva o de desinstalar), se llama a al_pedir_salir."""
    from PySide6.QtNetwork import QLocalServer, QLocalSocket
    nombre = nombre_instancia()
    otro = QLocalSocket()
    otro.connectToServer(nombre)
    if otro.waitForConnected(300):
        otro.write(b"mostrar")
        otro.waitForBytesWritten(500)
        otro.disconnectFromServer()
        return None
    servidor = QLocalServer()
    if not servidor.listen(nombre):
        QLocalServer.removeServer(nombre)  # quedó de un cierre brusco
        servidor.listen(nombre)

    def conexion():
        s = servidor.nextPendingConnection()
        if s:
            s.waitForReadyRead(300)
            pedido = bytes(s.readAll().data())
            s.disconnectFromServer()
            if pedido == b"salir" and al_pedir_salir:
                al_pedir_salir()
            else:
                al_pedir_panel()

    servidor.newConnection.connect(conexion)
    return servidor


def pedir_salir(espera: float = 8.0) -> bool:
    """Pide a la copia abierta que se cierre y espera a que lo haga. True si ya no queda
    ninguna abierta (o no había). Lo usa `AoE2Coaching.exe --salir` (el instalador)."""
    from PySide6.QtNetwork import QLocalSocket
    otro = QLocalSocket()
    otro.connectToServer(nombre_instancia())
    if not otro.waitForConnected(500):
        return True
    otro.write(b"salir")
    otro.waitForBytesWritten(500)
    otro.disconnectFromServer()
    fin = time.monotonic() + espera
    while time.monotonic() < fin:
        time.sleep(0.2)
        prueba = QLocalSocket()
        prueba.connectToServer(nombre_instancia())
        if not prueba.waitForConnected(200):
            time.sleep(0.5)  # que termine de soltar sus archivos
            return True
        prueba.disconnectFromServer()
    return False


def guia_elegida(args: list[str]) -> dict:
    """La guía de --guia ID (para --demo y --captura) o la primera."""
    guias = cargar_guias()
    if "--guia" in args and args.index("--guia") + 1 < len(args):
        return guias.get(args[args.index("--guia") + 1]) or next(iter(guias.values()))
    return next(iter(guias.values()))


def capturar_match(destino: Path):
    """match_<caso>.png: el panel Match Info en 1v1, por equipos y en cada estado."""
    from match_ui import PanelMatch
    from partida_en_curso import partida_de_ejemplo
    from vigilante import BUSCANDO, CARGADO, ERROR
    casos = [("1v1", partida_de_ejemplo("1v1"), CARGADO), ("equipos", partida_de_ejemplo("equipos"), CARGADO),
             ("sin_rating", partida_de_ejemplo("sin_rating"), CARGADO),
             ("buscando", partida_de_ejemplo("1v1", cargada=False), BUSCANDO),
             ("error", partida_de_ejemplo("1v1", cargada=False), ERROR)]
    for nombre, partida, estado in casos:
        panel = PanelMatch(C.cargar(Path(os.devnull)))
        panel.poner(partida, estado, "la API respondió 503" if estado == ERROR else "")
        panel.imagen().save(str(destino / f"match_{nombre}.png"))
        print(destino / f"match_{nombre}.png")


def capturar_aldeanos(destino: Path):
    """aldeanos_<caso>.png: la calculadora de aldeanos de la partida, plegada, desplegada y
    con el selector abierto en cada pestaña (mayas en Castillos, con carretilla y
    ballestero investigados)."""
    import aldeanos_overlay as AO
    import aldeanos_partida as AP
    import arbol_civ
    config = C.cargar(Path(os.devnull))
    config["aldeanos"] = {"lineas": [{"u": "archer", "n": 2}, {"u": "skirmisher", "n": 1}, {"u": "villager", "n": 1}]}
    config["aldeanos_favoritos"] = ["archer", "skirmisher", "eagle scout", "villager", "spearman"]
    calc = AO.Calculadora(config)
    seg = calc.seguimiento
    seg.civ, seg.equipo, seg.arbol = 16, (16, 1), arbol_civ.cargar(16, iconos_juego.juego())
    seg.situacion = lambda: AP.situacion(16, (16, 1), {2: 500, 3: 900}, {213, 100}, 1100)
    for r in AO.todos_los_iconos():
        iconos_juego.icono(r)
    for nombre, selector, vista, categoria in (("desplegada", False, "todas", None),
                                               ("favoritas", True, "favoritas", None),
                                               ("todas", True, "todas", 2)):
        calc.selector, calc.vista, calc.categoria = selector, vista, categoria
        calc.refrescar()
        calc.panel.imagen().save(str(destino / f"aldeanos_{nombre}.png"))
        print(destino / f"aldeanos_{nombre}.png")
    d = calc.datos()
    AO.imagen_pestana(AO.total(d.resultado), recursos=AO.recursos_de(d.resultado)).save(str(destino / "aldeanos_plegada.png"))
    print(destino / "aldeanos_plegada.png")


def capturar_panel(destino: Path, guias: dict, ejemplo: Historial, args: list[str]):
    """panel_<página>.png de cada página del panel, en memoria y sin mostrar ventanas."""
    from dashboard import PAGINAS, Panel
    from instalador import Instalador
    config = C.cargar(Path(os.devnull))  # preferencias por defecto
    if "--idioma" in args and args.index("--idioma") + 1 < len(args):
        config["idioma"] = args[args.index("--idioma") + 1]
    panel = Panel(config, ejemplo, guias, Instalador(), icono=icono_app(), guardar_config=lambda: None,
                  comprobar_juego=False)
    panel.resize(1240, 800)
    for nombre in PAGINAS:
        panel.ir(nombre)
        panel.grab().save(str(destino / f"panel_{nombre}.png"))
        print(destino / f"panel_{nombre}.png")


if __name__ == "__main__":
    main()
