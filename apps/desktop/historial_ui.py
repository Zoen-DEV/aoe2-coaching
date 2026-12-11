"""Historial de partidas: el contenido (lo usan la página Historial del panel y la
ventana flotante) y la ventana flotante, que solo se ve en el menú principal del juego.

- Arriba, un filtro: Todas, Ranked, Práctica y, en las prácticas, por guía. Por defecto
  se ven todas las partidas. Las ranked salen de las repeticiones (clasificatorias.py).
- A la izquierda, «Resumen» y la lista de partidas.
- A la derecha, sin partida elegida, el resumen: con una guía, la media de cada hito
  frente a las partidas anteriores, la evolución y los pasos donde más tiempo se pierde;
  con varias guías, una fila por guía; con solo ranked, civilizaciones, mapas y rivales.
- Con una partida elegida: sus hitos frente a la media de su guía, su lugar en la
  evolución, el paso a paso y la carpeta de su repetición (ver repeticiones.py). Si es
  ranked, sus jugadores (con victorias, derrotas y últimas partidas, de la API), la
  duración, el gráfico de la partida con sus filtros (de los comandos de la repetición,
  ver analisis.py; la rueda del ratón acerca o aleja el tiempo) y, debajo, la comparación
  de los dos jugadores hasta el final o hasta el momento marcado con un clic en el gráfico (la marca se arrastra). Las dos con «Copiar nombre» (el de la repetición,
  para buscarla en el juego).

Los textos que explican algo van en puntos de información (InfoPunto), no a la vista.
"""

import copy
import threading
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

import analisis as A
import civilizaciones
import clasificatorias as R
import iconos_juego
import nombres_juego
import repeticiones
import textos

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QButtonGroup, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QToolTip,
                               QVBoxLayout, QWidget)

# Mismos colores que el panel (estilo.py, «Panel e historial»), no los del overlay.
from estilo import ATENCION, BANDERAS_CLIC, BIEN, MAL, ORO_CLARO, PISTA, SERIE_CASTILLOS, SERIE_FEUDAL
from estilo import ORO as ACENTO
from estilo import P_APAGADO as APAGADO
from estilo import P_BORDE as BORDE
from estilo import P_FONDO as FONDO
from estilo import P_SECUNDARIO as SECUNDARIO
from estilo import P_TARJETA as TARJETA
from estilo import P_TEXTO as TEXTO
from estilo import cargar_fuentes, color, fuente, titulo
from match_ui import COLORES_JUGADOR
from historial import (VENTANA_MEDIA, Historial, comparacion_final, duracion, nombre_hito, pasos_hechos, principal,
                       puntos_debiles, reloj, resumen_hito, tramos, valor_principal, vista)
from textos import t as tx

MARGEN = 14  # sombra alrededor de la tarjeta
RELEER_RANKED = 20.0  # segundos entre lecturas de la carpeta de repeticiones
RANKED, PRACTICA = "ranked", "practica"
RADIO = 5
PARTIDAS_GRAFICO = 20
IZQ = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
DER = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
CEN = Qt.AlignmentFlag.AlignCenter


def fecha_corta(iso: str) -> str:
    try:
        d = datetime.fromisoformat(iso)
    except ValueError:
        return iso
    return f"{d.day:02d} {tx('hi_meses').split()[d.month - 1]} {d.hour:02d}:{d.minute:02d}"


def mapa_corto(mapa: str) -> str:
    """«[AoE2C] Arena» -> «Arena»: en el historial todos los mapas son de AoE2C."""
    return mapa.split(" Guia")[0].removeprefix("[AoE2C] ")


def es_ranked(reg: dict | None) -> bool:
    return bool(reg) and reg.get("tipo") == RANKED


def nombre_civ(civ: int) -> str:
    return civilizaciones.nombre(civ, textos.idioma() == "en") or "?"


def resumen_rivales(reg: dict, yo: int | None) -> str:
    """«vs Rook» o, por equipos, «vs Rook +3»."""
    rivales = R.rivales(reg, yo)
    if not rivales:
        return ""
    otros = f" +{len(rivales) - 1}" if len(rivales) > 1 else ""
    return tx("hi_vs", nombre=rivales[0]["nombre"]) + otros


def cambio_elo(reg: dict, perfil: int | None) -> tuple[str, object]:
    """«+44» (verde) o «−42» (ámbar) del jugador en una ranked; "" si no se sabe."""
    par = R.elo_de(reg, perfil)
    if par is None:
        return "", APAGADO
    dif = par[1] - par[0]
    if dif == 0:
        return "±0", APAGADO
    return (f"+{dif}", BIEN) if dif > 0 else (f"−{-dif}", ATENCION)


def desfase(seg: int | float | None) -> tuple[str, object]:
    """Texto y color de una diferencia de tiempo (negativo = más rápido)."""
    if seg is None:
        return "", APAGADO
    seg = round(seg)
    if seg == 0:
        return "±0 s", APAGADO
    return (f"+{duracion(seg)}", ATENCION) if seg > 0 else (f"−{duracion(-seg)}", BIEN)


def texto(p: QPainter, r: QRectF, t: str, f: QFont, c, alinear=IZQ):
    p.setFont(f)
    p.setPen(c)
    t = QFontMetricsF(f).elidedText(t, Qt.TextElideMode.ElideRight, r.width())
    p.drawText(r, int(alinear.value), t)


def caja(p: QPainter, r: QRectF, radio: float, relleno, borde=None):
    path = QPainterPath()
    path.addRoundedRect(r, radio, radio)
    p.fillPath(path, relleno)
    if borde is not None:
        p.strokePath(path, QPen(borde, 1))  # drawPath rellenaría con la brocha que hubiera


def seleccion(p: QPainter, r: QRectF):
    """Fila elegida en la barra lateral: fondo dorado tenue y una franja a la izquierda."""
    caja(p, r, 3, color(ACENTO, 30))
    p.fillRect(QRectF(r.x(), r.y() + 6, 2, r.height() - 12), ACENTO)


def pintor(w: QWidget) -> QPainter:
    p = QPainter(w)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    return p


class InfoPunto(QWidget):
    """Punto de información: un «!» en un círculo que muestra su texto al pasar el ratón.
    Para lo que conviene saber pero no hace falta tener siempre a la vista."""

    def __init__(self, texto: str = "", padre: QWidget | None = None):
        super().__init__(padre)
        self.texto = texto
        self.encima = False
        self.setFixedSize(16, 16)
        self.setCursor(Qt.CursorShape.WhatsThisCursor)

    def poner(self, texto: str):
        self.texto = texto
        self.setVisible(bool(texto))

    def enterEvent(self, _):
        self.encima = True
        self.update()
        QToolTip.showText(self.mapToGlobal(QPoint(-6, self.height() + 6)), f"<qt>{self.texto}</qt>", self)

    def leaveEvent(self, _):
        self.encima = False
        self.update()
        QToolTip.hideText()

    def paintEvent(self, _):
        p = pintor(self)
        c = ORO_CLARO if self.encima else APAGADO
        p.setPen(QPen(color(c, 255 if self.encima else 170), 1))
        p.setBrush(color(ACENTO, 30) if self.encima else Qt.BrushStyle.NoBrush)
        p.drawEllipse(QRectF(1, 1, 14, 14))
        p.setFont(fuente(7.5, QFont.Weight.Bold))
        p.setPen(c)
        p.drawText(QRectF(0, 0, 16, 15.5), int(CEN.value), "!")
        p.end()


def junto_a(info: InfoPunto, x: float, texto_titulo: str, f: QFont, y: int = 12):
    """Coloca el punto de información a la derecha de un título pintado en (x, y)."""
    info.move(int(x + QFontMetricsF(f).horizontalAdvance(texto_titulo) + 8), y)


# --- Fichas de los hitos -----------------------------------------------------


class Ficha(QWidget):
    def __init__(self, nombre: str):
        super().__init__()
        self.nombre = nombre
        self.valor = None
        self.comparado = None
        self.sufijo = ""
        self.pie = ""
        self.setFixedHeight(92)

    def poner(self, valor, comparado, sufijo: str, pie: str):
        """valor grande, chip con la diferencia frente a `comparado` y una línea de pie."""
        self.valor, self.comparado, self.sufijo, self.pie = valor, comparado, sufijo, pie
        self.update()

    def paintEvent(self, _):
        p = pintor(self)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        caja(p, r, RADIO, TARJETA, BORDE)
        x, w = 14, r.width() - 28
        texto(p, QRectF(x, 10, w, 16), self.nombre.upper(), fuente(7.5, QFont.Weight.Bold, 1.2), APAGADO)
        grande = reloj(self.valor) if self.valor is not None else "—"
        f_grande = titulo(17)
        texto(p, QRectF(x, 26, w, 32), grande, f_grande, TEXTO)
        ancho_pie = w
        if self.valor is not None and self.comparado is not None:
            t, c = desfase(self.valor - self.comparado)
            t = f"{t} {self.sufijo}".strip()
            f = fuente(8.5, QFont.Weight.DemiBold)
            ancho = QFontMetricsF(f).horizontalAdvance(t) + 16
            chip = QRectF(x + w - ancho, 32, ancho, 20)
            if x + QFontMetricsF(f_grande).horizontalAdvance(grande) + 10 > chip.left():
                # Ficha estrecha: la diferencia baja a la línea de abajo para no pisar el tiempo.
                chip.moveTop(61)
                ancho_pie = w - ancho - 8
            caja(p, chip, 2, color(c, 24), color(c, 80))
            texto(p, chip, t, f, c, CEN)
        f_pie = fuente(8.5, QFont.Weight.Medium)
        pie = self.pie
        if QFontMetricsF(f_pie).horizontalAdvance(pie) > ancho_pie:
            pie = pie.split(" · ")[-1]  # si no cabe entero, la última parte
        texto(p, QRectF(x, 62, ancho_pie, 18), pie, f_pie, SECUNDARIO)
        p.end()


# --- Gráfico de evolución ----------------------------------------------------


COLORES_SERIE = (SERIE_FEUDAL, SERIE_CASTILLOS)


def series_de(registro: dict | None) -> list[tuple[str, str, QColor]]:
    """Líneas del gráfico de evolución de la guía de la partida: (clave, nombre, color)."""
    if registro is None:
        return []
    return [(clave, nombre_hito(registro, clave), c) for clave, c in zip(vista(registro)["series"], COLORES_SERIE)]


class Grafico(QWidget):
    """Llegada a cada edad (o a la meta de la guía) en las últimas partidas (más abajo = más rápido)."""

    def __init__(self, al_elegir):
        super().__init__()
        self.al_elegir = al_elegir
        self.SERIES: list[tuple[str, str, QColor]] = []
        self.registros: list[dict] = []
        self.seleccion = None
        self.encima: int | None = None
        self.setMouseTracking(True)
        self.setMinimumHeight(200)
        self.info = InfoPunto(tx("hi_evolucion_nota"), self)
        junto_a(self.info, 16, tx("hi_evolucion"), fuente(10.5, QFont.Weight.Bold))

    def poner(self, registros: list[dict], seleccion: str | None):
        self.registros, self.seleccion = registros, seleccion
        self.SERIES = series_de(registros[-1] if registros else None)
        self.update()

    def _zona(self) -> QRectF:
        return QRectF(48, 46, self.width() - 48 - 54, self.height() - 46 - 30)

    def _x(self, i: int, z: QRectF) -> float:
        n = len(self.registros)
        return z.center().x() if n == 1 else z.left() + z.width() * i / (n - 1)

    def _rango(self) -> tuple[float, float]:
        valores = [r["hitos"].get(k) for r in self.registros for k, *_ in self.SERIES]
        valores += [r["referencias"].get(k) for r in self.registros[-1:] for k, *_ in self.SERIES]
        valores = [v for v in valores if v is not None]
        if not valores:
            return 0, 900
        lo, hi = min(valores), max(valores)
        lo = (lo - 30) // 60 * 60
        hi = -(-(hi + 30) // 60) * 60
        return lo, max(hi, lo + 120)

    def paintEvent(self, _):
        p = pintor(self)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        caja(p, r, RADIO, TARJETA, BORDE)
        texto(p, QRectF(16, 10, 200, 20), tx("hi_evolucion"), fuente(10.5, QFont.Weight.Bold), TEXTO)
        # Leyenda (con nombre, así el color no es lo único que identifica la serie).
        lx = r.right() - 16
        for _, nombre, c in reversed(self.SERIES):
            f = fuente(8.5, QFont.Weight.DemiBold)
            tw = QFontMetricsF(f).horizontalAdvance(nombre)
            texto(p, QRectF(lx - tw, 12, tw, 18), nombre, f, SECUNDARIO, DER)
            p.setPen(QPen(c, 2))
            p.drawLine(QPointF(lx - tw - 24, 21), QPointF(lx - tw - 8, 21))
            lx -= tw + 40
        z = self._zona()
        if not self.registros:
            p.end()
            return
        lo, hi = self._rango()
        y = lambda v: z.bottom() - (v - lo) / (hi - lo) * z.height()  # noqa: E731
        # Rejilla discreta, en minutos.
        paso = next((s for s in (60, 120, 300, 600) if hi - lo <= 6 * s), 1200)
        v = lo
        while v <= hi:
            p.setPen(QPen(color(TEXTO, 16), 1))
            p.drawLine(QPointF(z.left(), y(v)), QPointF(z.right(), y(v)))
            texto(p, QRectF(0, y(v) - 8, z.left() - 8, 16), reloj(v), fuente(7.5, QFont.Weight.Medium), APAGADO, DER)
            v += paso
        # Referencias de la guía: línea discontinua de cada serie.
        ultimo = self.registros[-1]
        for clave, _, c in self.SERIES:
            ref = ultimo["referencias"].get(clave)
            if ref is None or not lo <= ref <= hi:
                continue
            p.setPen(QPen(color(c, 110), 1, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(z.left(), y(ref)), QPointF(z.right(), y(ref)))
        # Partida elegida: banda vertical.
        for i, reg in enumerate(self.registros):
            if reg["id"] == self.seleccion:
                caja(p, QRectF(self._x(i, z) - 9, z.top() - 4, 18, z.height() + 8), 3, color(TEXTO, 12))
        # Series.
        for clave, _, c in self.SERIES:
            puntos = [(i, reg["hitos"].get(clave)) for i, reg in enumerate(self.registros)]
            p.setPen(QPen(c, 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            previo = None
            for i, v in puntos:
                if v is None:
                    previo = None
                    continue
                punto = QPointF(self._x(i, z), y(v))
                if previo is not None:
                    p.drawLine(previo, punto)
                previo = punto
            for i, v in puntos:
                if v is None:
                    continue
                p.setPen(QPen(FONDO, 2))
                p.setBrush(c)
                radio = 5 if self.registros[i]["id"] == self.seleccion or i == self.encima else 4
                p.drawEllipse(QPointF(self._x(i, z), y(v)), radio, radio)
            # Etiqueta directa en el último punto.
            ultimos = [(i, v) for i, v in puntos if v is not None]
            if ultimos:
                i, v = ultimos[-1]
                texto(p, QRectF(self._x(i, z) + 8, y(v) - 8, 50, 16), reloj(v), fuente(8, QFont.Weight.Bold), TEXTO)
        # Eje x: primera y última fecha.
        f = fuente(7.5, QFont.Weight.Medium)
        texto(p, QRectF(z.left() - 20, z.bottom() + 8, 120, 16), fecha_corta(self.registros[0]["fecha"])[:6], f,
              APAGADO)
        if len(self.registros) > 1:
            texto(p, QRectF(z.right() - 100, z.bottom() + 8, 120, 16), fecha_corta(self.registros[-1]["fecha"])[:6],
                  f, APAGADO, DER)
        # Al pasar el ratón: línea vertical y los valores de esa partida.
        if self.encima is not None and self.encima < len(self.registros):
            reg = self.registros[self.encima]
            x = self._x(self.encima, z)
            p.setPen(QPen(color(TEXTO, 60), 1))
            p.drawLine(QPointF(x, z.top()), QPointF(x, z.bottom()))
            lineas = [fecha_corta(reg["fecha"]) + " · " + mapa_corto(reg["mapa"])]
            for clave, nombre, _ in self.SERIES:
                lineas.append(f"{nombre}  {reloj(reg['hitos'].get(clave))}")
            ancho, alto = 168, 16 + 17 * len(lineas)
            bx = x + 12 if x + 12 + ancho < r.right() else x - 12 - ancho
            caja(p, QRectF(bx, z.top(), ancho, alto), 4, color(FONDO, 250), color(ACENTO, 90))
            for k, linea in enumerate(lineas):
                peso = QFont.Weight.DemiBold if k == 0 else QFont.Weight.Medium
                texto(p, QRectF(bx + 10, z.top() + 8 + 17 * k, ancho - 20, 17), linea, fuente(8.5, peso),
                      TEXTO if k == 0 else SECUNDARIO)
                if k:
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(self.SERIES[k - 1][2])
                    p.drawEllipse(QPointF(bx + ancho - 14, z.top() + 8 + 17 * k + 8.5), 3.5, 3.5)
        p.end()

    def _indice(self, x: float) -> int | None:
        if not self.registros:
            return None
        z = self._zona()
        mejor = min(range(len(self.registros)), key=lambda i: abs(self._x(i, z) - x))
        return mejor if abs(self._x(mejor, z) - x) < 24 else None

    def mouseMoveEvent(self, e):
        i = self._indice(e.position().x())
        if i != self.encima:
            self.encima = i
            self.update()

    def leaveEvent(self, _):
        self.encima = None
        self.update()

    def mousePressEvent(self, e):
        i = self._indice(e.position().x())
        if i is not None and e.button() == Qt.MouseButton.LeftButton:
            self.al_elegir(self.registros[i]["id"])


# --- Puntos débiles ----------------------------------------------------------


class PuntosDebiles(QWidget):
    FILAS = 5

    def __init__(self):
        super().__init__()
        self.tramos: list[dict] = []
        self.partidas = 0
        self.setMinimumHeight(196)
        self.info = InfoPunto("", self)
        junto_a(self.info, 16, tx("hi_donde_pierdes"), fuente(10.5, QFont.Weight.Bold))

    def poner(self, tramos_: list[dict], partidas: int):
        self.tramos, self.partidas = tramos_, partidas
        n = min(partidas, VENTANA_MEDIA)
        self.info.poner(tx("hi_media_una") if n == 1 else tx("hi_media_n", n=n))
        self.update()

    def paintEvent(self, _):
        p = pintor(self)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        caja(p, r, RADIO, TARJETA, BORDE)
        texto(p, QRectF(16, 10, r.width() - 32, 20), tx("hi_donde_pierdes"), fuente(10.5, QFont.Weight.Bold), TEXTO)
        lentos = [t for t in self.tramos if t["media"] >= 1][: self.FILAS]
        y = 42
        if not lentos:
            texto(p, QRectF(16, y, r.width() - 32, 40), tx("hi_sin_tramos"),
                  fuente(9.5, QFont.Weight.Medium), BIEN)
            p.end()
            return
        maximo = max(t["media"] for t in lentos)
        alto = (r.height() - y - 12) / self.FILAS
        for t in lentos:
            w = r.width() - 32
            valor, c = desfase(t["media"])
            texto(p, QRectF(16, y, w - 60, 18), f"{t['n']}. {t['titulo']}", fuente(9, QFont.Weight.Medium), SECUNDARIO)
            texto(p, QRectF(16, y, w, 18), valor, fuente(9, QFont.Weight.Bold), TEXTO, DER)
            caja(p, QRectF(16, y + 21, w, 5), 2.5, PISTA)
            caja(p, QRectF(16, y + 21, max(5, w * t["media"] / maximo), 5), 2.5, c)
            y += alto
        p.end()


# --- Barra lateral: resumen y lista de partidas -------------------------------


class FilaResumen(QWidget):
    """Entrada fija arriba de la barra lateral: vuelve al resumen."""

    def __init__(self, al_pulsar):
        super().__init__()
        self.al_pulsar = al_pulsar
        self.elegida = True
        self.partidas = 0
        self.encima = False
        self.setFixedHeight(40)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def poner(self, elegida: bool, partidas: int):
        self.elegida, self.partidas = elegida, partidas
        self.update()

    def paintEvent(self, _):
        p = pintor(self)
        r = QRectF(self.rect()).adjusted(2, 1, -2, -1)
        if self.elegida:
            seleccion(p, r)
        elif self.encima:
            caja(p, r, 3, color(TEXTO, 10))
        zona = QRectF(12, 0, self.width() - 24, self.height())
        texto(p, zona, tx("hi_resumen"), fuente(9.5, QFont.Weight.Bold), TEXTO)
        texto(p, zona, str(self.partidas), fuente(9, QFont.Weight.DemiBold), SECUNDARIO if self.elegida else APAGADO,
              DER)
        p.end()

    def enterEvent(self, _):
        self.encima = True
        self.update()

    def leaveEvent(self, _):
        self.encima = False
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.al_pulsar()


class ListaPartidas(QWidget):
    """Partidas de la más reciente a la más antigua: fecha y tiempo del hito principal
    arriba; debajo, el mapa (y la guía, si se ven todas) y la diferencia con la media."""

    FILA = 52

    def __init__(self, al_elegir):
        super().__init__()
        self.al_elegir = al_elegir
        self.registros: list[dict] = []
        self.seleccion = None
        self.marcas: dict[str, tuple] = {}
        self.con_guia = False
        self.yo: int | None = None
        self.encima: int | None = None
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def poner(self, registros: list[dict], seleccion: str | None, marcas: dict[str, tuple], con_guia: bool,
              yo: int | None = None):
        """marcas: por guía, (media, mejor) de su hito principal. con_guia: escribe la
        guía en cada fila (cuando se ven partidas de varias). yo: perfil propio (ranked)."""
        self.registros, self.seleccion = registros, seleccion
        self.marcas, self.con_guia, self.yo = marcas, con_guia, yo
        self.setFixedHeight(self.FILA * len(registros) + 4)
        self.update()

    def _fila_ranked(self, p: QPainter, reg: dict, y: float, ancho: float, elegida: bool):
        """Ranked: fecha, modo («RM 1v1») y elo ganado o perdido arriba; debajo, mapa y
        rival, y la civilización propia."""
        texto(p, QRectF(12, y + 8, ancho - 60, 18), fecha_corta(reg["fecha"]), fuente(9.5, QFont.Weight.Bold), TEXTO)
        dif, c_dif = cambio_elo(reg, self.yo)
        f_dif = fuente(10, QFont.Weight.Bold)
        ancho_dif = QFontMetricsF(f_dif).horizontalAdvance(dif) + 8 if dif else 0
        if dif:
            texto(p, QRectF(12, y + 8, ancho, 18), dif, f_dif, c_dif, DER)
        texto(p, QRectF(12, y + 8, ancho - ancho_dif, 18), R.titulo(reg), fuente(8.5, QFont.Weight.Bold),
              APAGADO if dif else ACENTO, DER)
        mia = R.yo_en(reg, self.yo)
        civ = nombre_civ(mia["civ"]) if mia else ""
        f_civ = fuente(8.5, QFont.Weight.DemiBold)
        texto(p, QRectF(12, y + 27, ancho, 16), civ, f_civ, SECUNDARIO, DER)
        sub = " · ".join(x for x in (mapa_corto(reg["mapa"]), resumen_rivales(reg, self.yo)) if x)
        texto(p, QRectF(12, y + 27, ancho - QFontMetricsF(f_civ).horizontalAdvance(civ) - 10, 16), sub,
              fuente(8.5, QFont.Weight.Medium), SECUNDARIO if elegida else APAGADO)

    def paintEvent(self, _):
        p = pintor(self)
        w = self.width()
        y = 0
        for k, reg in enumerate(self.registros):
            fila = QRectF(2, y + 1, w - 4, self.FILA - 2)
            elegida = reg["id"] == self.seleccion
            if elegida:
                seleccion(p, fila)
            elif k == self.encima:
                caja(p, fila, 3, color(TEXTO, 10))
            ancho = w - 24
            if es_ranked(reg):
                self._fila_ranked(p, reg, y, ancho, elegida)
                y += self.FILA
                continue
            valor = valor_principal(reg)
            media_guia, mejor = self.marcas.get(reg["guia"], (None, None))
            texto(p, QRectF(12, y + 8, ancho - 60, 18), fecha_corta(reg["fecha"]), fuente(9.5, QFont.Weight.Bold),
                  TEXTO)
            texto(p, QRectF(12, y + 8, ancho, 18), reloj(valor), fuente(10, QFont.Weight.Bold),
                  TEXTO if valor is not None else APAGADO, DER)
            if valor is None:
                t, c = f"{pasos_hechos(reg)}/{len(reg['pasos'])}", APAGADO
            elif valor == mejor:
                t, c = "★", BIEN
            else:
                t, c = desfase(valor - media_guia) if media_guia is not None else ("", APAGADO)
            f_dif = fuente(8.5, QFont.Weight.DemiBold)
            texto(p, QRectF(12, y + 27, ancho, 16), t, f_dif, c, DER)
            sub = f"{reg['guia']} · {mapa_corto(reg['mapa'])}" if self.con_guia else mapa_corto(reg["mapa"])
            texto(p, QRectF(12, y + 27, ancho - QFontMetricsF(f_dif).horizontalAdvance(t) - 10, 16), sub,
                  fuente(8.5, QFont.Weight.Medium), SECUNDARIO if elegida else APAGADO)
            y += self.FILA
        p.end()

    def _fila(self, y: float) -> int | None:
        k = int(y // self.FILA)
        return k if y >= 0 and 0 <= k < len(self.registros) else None

    def mouseMoveEvent(self, e):
        k = self._fila(e.position().y())
        if k != self.encima:
            self.encima = k
            self.update()

    def leaveEvent(self, _):
        self.encima = None
        self.update()

    def mousePressEvent(self, e):
        k = self._fila(e.position().y())
        if k is not None and e.button() == Qt.MouseButton.LeftButton:
            self.al_elegir(self.registros[k]["id"])


# --- Resumen de todas las guías ----------------------------------------------


class TablaGuias(QWidget):
    """Una fila por guía: partidas, mejor marca y media de su hito principal, y la
    diferencia de la media con las partidas anteriores. Un clic filtra por esa guía."""

    CABECERA, FILA = 34, 56
    COLUMNAS = (("hi_col_partidas", 300), ("hi_col_mejor", 210), ("hi_col_media", 120))  # clave, borde derecho

    def __init__(self, al_elegir):
        super().__init__()
        self.al_elegir = al_elegir
        self.filas: list[dict] = []
        self.encima: int | None = None
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def poner(self, historial: Historial):
        self.filas = []
        for nombre, n in historial.guias():
            regs = historial.de_guia(nombre)
            self.filas.append({"guia": nombre, "partidas": n, "hito": nombre_hito(regs[-1], principal(regs[-1])),
                               **resumen_hito(regs, principal(regs[-1]))})
        self.setFixedHeight(self.CABECERA + self.FILA * len(self.filas) + 8)
        self.update()

    def paintEvent(self, _):
        p = pintor(self)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        caja(p, r, RADIO, TARJETA, BORDE)
        w = r.width()
        f_cab = fuente(7.5, QFont.Weight.Bold, 1.1)
        texto(p, QRectF(18, 6, 200, self.CABECERA - 6), tx("hi_col_guia"), f_cab, APAGADO)
        for clave, borde in self.COLUMNAS:
            texto(p, QRectF(w - borde - 90, 6, 90, self.CABECERA - 6), tx(clave), f_cab, APAGADO, DER)
        y = self.CABECERA
        for k, f in enumerate(self.filas):
            p.setPen(QPen(color(BORDE, 30), 1))
            p.drawLine(QPointF(18, y + 0.5), QPointF(w - 18, y + 0.5))
            if k == self.encima:
                caja(p, QRectF(4, y + 3, w - 8, self.FILA - 5), 3, color(ACENTO, 16))
            texto(p, QRectF(18, y + 9, w - 440, 20), f["guia"], titulo(10.5, 0.3), TEXTO)
            texto(p, QRectF(18, y + 30, w - 440, 16), f["hito"], fuente(8.5, QFont.Weight.Medium), APAGADO)
            fila = QRectF(0, y, 0, self.FILA)
            for valor, borde, c in ((str(f["partidas"]), 300, SECUNDARIO), (reloj(f["mejor"]), 210, TEXTO),
                                    (reloj(f["media"]), 120, TEXTO)):
                fila.setLeft(w - borde - 90)
                fila.setWidth(90)
                texto(p, fila, valor, fuente(10.5, QFont.Weight.DemiBold), c if valor != "—" else APAGADO, DER)
            if f["media"] is not None and f["media_anterior"] is not None:
                t, c = desfase(f["media"] - f["media_anterior"])
                chip = QRectF(w - 18 - 76, y + (self.FILA - 20) / 2, 76, 20)
                caja(p, chip, 2, color(c, 24), color(c, 80))
                texto(p, chip, t, fuente(8.5, QFont.Weight.DemiBold), c, CEN)
            y += self.FILA
        p.end()

    def _fila(self, y: float) -> int | None:
        k = int((y - self.CABECERA) // self.FILA)
        return k if y >= self.CABECERA and 0 <= k < len(self.filas) else None

    def mouseMoveEvent(self, e):
        k = self._fila(e.position().y())
        if k != self.encima:
            self.encima = k
            self.update()

    def leaveEvent(self, _):
        self.encima = None
        self.update()

    def mousePressEvent(self, e):
        k = self._fila(e.position().y())
        if k is not None and e.button() == Qt.MouseButton.LeftButton:
            self.al_elegir(self.filas[k]["guia"])


# --- Detalle paso a paso -----------------------------------------------------


class TablaPasos(QWidget):
    FILA = 30

    def __init__(self):
        super().__init__()
        self.filas: list[dict] = []

    def poner(self, registro: dict | None):
        self.filas = tramos(registro) if registro else []
        self.setFixedHeight(22 + self.FILA * len(self.filas) + 4)
        self.update()

    def paintEvent(self, _):
        p = pintor(self)
        w = self.width()
        f_cab = fuente(7.5, QFont.Weight.Bold, 1.1)
        texto(p, QRectF(8, 0, 200, 22), tx("hi_col_paso"), f_cab, APAGADO)
        texto(p, QRectF(w - 182, 0, 54, 22), tx("hi_col_hora"), f_cab, APAGADO, DER)
        texto(p, QRectF(w - 124, 0, 54, 22), tx("hi_col_ref"), f_cab, APAGADO, DER)
        texto(p, QRectF(w - 66, 0, 58, 22), tx("hi_col_tramo"), f_cab, APAGADO, DER)
        peor = max((f["tramo"] for f in self.filas if f["tramo"] is not None), default=None)
        y = 22
        for f in self.filas:
            if peor is not None and peor >= 10 and f["tramo"] == peor:
                caja(p, QRectF(2, y + 1, w - 4, self.FILA - 2), 3, color(ATENCION, 22), color(ATENCION, 70))
            hecho = f["hora"] is not None
            texto(p, QRectF(8, y, w - 196, self.FILA), f"{f['n']}. {f['titulo']}", fuente(9, QFont.Weight.Medium),
                  SECUNDARIO if hecho else APAGADO)
            if hecho:
                texto(p, QRectF(w - 182, y, 54, self.FILA), reloj(f["hora"]), fuente(9, QFont.Weight.DemiBold), TEXTO,
                      DER)
                t, c = desfase(f["desfase"])
                texto(p, QRectF(w - 124, y, 54, self.FILA), t, fuente(8.5, QFont.Weight.Medium), c, DER)
                t, c = desfase(f["tramo"])
                texto(p, QRectF(w - 66, y, 58, self.FILA), t, fuente(8.5, QFont.Weight.Bold), c, DER)
            else:
                texto(p, QRectF(w - 182, y, 174, self.FILA), tx("hi_sin_hacer") if f["saltado"] else tx("hi_no_llego"),
                      fuente(8.5, QFont.Weight.Medium), APAGADO, DER)
            y += self.FILA
        p.end()


# --- Ranked -------------------------------------------------------------------


def color_jugador(j: dict) -> QColor:
    return COLORES_JUGADOR[j["color"]] if 0 <= j["color"] < len(COLORES_JUGADOR) else APAGADO


class TablaJugadores(QWidget):
    """Jugadores de una partida ranked, por equipos (el propio primero): color, nombre
    y, debajo, un punto por cada una de sus últimas partidas (verde victoria, rojo
    derrota y gris las que faltan hasta R.ULTIMAS); civilización y, si la API lo dio,
    victorias y derrotas, el elo con el que empezó y lo que ganó o perdió."""

    FILA, CABECERA, HUECO = 44, 30, 10
    ELO = 110  # ancho de la columna del elo
    VD = 96  # ancho de la columna de victorias y derrotas
    PUNTO = 4.0  # radio de los puntos de forma

    def __init__(self):
        super().__init__()
        self.equipos: list[list[dict]] = []
        self.registro: dict | None = None
        self.yo: int | None = None
        self.rachas: list[tuple[QRectF, int]] = []  # zona de los puntos y racha, para el consejo
        self.info = InfoPunto(tx("hi_jugadores_nota"), self)
        junto_a(self.info, 16, tx("hi_jugadores"), fuente(10.5, QFont.Weight.Bold), 10)
        self.setMouseTracking(True)

    def poner(self, registro: dict | None, yo: int | None):
        self.equipos = R.equipos(registro, yo) if registro else []
        self.registro, self.yo = registro, yo
        self.info.setVisible(bool(registro and registro.get("jugadores_api")))
        filas = sum(len(e) for e in self.equipos)
        self.setFixedHeight(self.CABECERA + self.FILA * filas + self.HUECO * max(0, len(self.equipos) - 1) + 10)
        self.update()

    def paintEvent(self, _):
        p = pintor(self)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        caja(p, r, RADIO, TARJETA, BORDE)
        w = r.width()
        texto(p, QRectF(16, 8, 200, 20), tx("hi_jugadores"), fuente(10.5, QFont.Weight.Bold), TEXTO)
        con_elo = bool(self.registro and self.registro.get("elo"))
        con_vd = bool(self.registro and self.registro.get("jugadores_api"))
        col_elo = self.ELO if con_elo else 0
        col_vd = self.VD if con_vd else 0
        f_cab = fuente(7.5, QFont.Weight.Bold, 1.1)
        if con_elo:
            texto(p, QRectF(w - 16 - col_elo, 8, col_elo, 20), tx("hi_col_elo"), f_cab, APAGADO, DER)
        x_vd = w - 16 - col_elo - (24 if con_elo else 0) - col_vd
        if con_vd:
            texto(p, QRectF(x_vd, 8, col_vd, 20), tx("hi_col_vd"), f_cab, APAGADO, DER)
        self.rachas = []
        y = self.CABECERA
        for k, equipo in enumerate(self.equipos):
            if k:
                p.setPen(QPen(color(BORDE, 40), 1))
                p.drawLine(QPointF(16, y + self.HUECO / 2), QPointF(w - 16, y + self.HUECO / 2))
                y += self.HUECO
            for j in equipo:
                soy = j["perfil"] == self.yo
                if soy:
                    caja(p, QRectF(6, y + 2, w - 12, self.FILA - 4), 3, color(TEXTO, 9))
                p.fillRect(QRectF(14, y + 10, 3, self.FILA - 20), color_jugador(j))
                api = R.datos_api(self.registro, j["perfil"]) if self.registro else None
                # Puntos de forma: siempre R.ULTIMAS si la API dio el jugador; las partidas que
                # no hay (las más antiguas) van delante, en gris.
                ultimas = (api or {}).get("ultimas")
                ultimas = [None] * (R.ULTIMAS - len(ultimas)) + ultimas[-R.ULTIMAS:] if ultimas is not None else []
                f_civ = fuente(9, QFont.Weight.Medium)
                civ = nombre_civ(j["civ"])
                ancho_civ = QFontMetricsF(f_civ).horizontalAdvance(civ) + 4
                fin = x_vd - (24 if con_vd else 0) if con_vd else w - 16 - (col_elo + 24 if con_elo else 0)
                alto_nombre = 24 if ultimas else self.FILA
                texto(p, QRectF(28, y + (6 if ultimas else 0), fin - 40 - ancho_civ, alto_nombre), j["nombre"],
                      fuente(9.5, QFont.Weight.Bold if soy else QFont.Weight.DemiBold), TEXTO if soy else SECUNDARIO)
                if ultimas:
                    cy = y + 33
                    p.setPen(Qt.PenStyle.NoPen)
                    for n, res in enumerate(ultimas):
                        p.setBrush(color(APAGADO, 110) if res is None else BIEN if res == 1 else MAL)
                        p.drawEllipse(QPointF(28 + self.PUNTO + n * (2 * self.PUNTO + 5), cy), self.PUNTO, self.PUNTO)
                    ancho = len(ultimas) * (2 * self.PUNTO + 5)
                    if isinstance(api.get("racha"), int):
                        self.rachas.append((QRectF(24, cy - 8, ancho + 8, 16), api["racha"]))
                texto(p, QRectF(fin - ancho_civ, y, ancho_civ, self.FILA), civ, f_civ, SECUNDARIO, DER)
                if con_vd and api:
                    f_vd = fuente(9.5, QFont.Weight.DemiBold)
                    texto(p, QRectF(x_vd, y, col_vd, self.FILA), f"{api['victorias']} – {api['derrotas']}", f_vd,
                          SECUNDARIO, DER)
                par = R.elo_de(self.registro, j["perfil"]) if con_elo else None
                if par is not None:
                    dif, c_dif = cambio_elo(self.registro, j["perfil"])
                    f_dif = fuente(8.5, QFont.Weight.Bold)
                    ancho_dif = QFontMetricsF(f_dif).horizontalAdvance("−000") + 4
                    texto(p, QRectF(w - 16 - ancho_dif, y, ancho_dif, self.FILA), dif, f_dif, c_dif, DER)
                    texto(p, QRectF(w - 16 - col_elo, y, col_elo - ancho_dif - 8, self.FILA), str(par[0]),
                          fuente(9.5, QFont.Weight.DemiBold), TEXTO, DER)
                y += self.FILA
        p.end()

    def mouseMoveEvent(self, e):
        for zona, racha in self.rachas:
            if zona.contains(e.position()):
                n = f"+{racha}" if racha > 0 else str(racha)
                QToolTip.showText(e.globalPosition().toPoint(), tx("hi_racha", n=n), self)
                return
        QToolTip.hideText()


# --- Ranked: lo que pasó en la partida (de los comandos de la repetición) -------

METRICAS = (("aldeanos", "hi_f_aldeanos"), ("apm", "hi_f_apm"))
TIPOS_EVENTO = ((A.EDAD, "hi_f_edades"), (A.EDIFICIO, "hi_f_edificios"), (A.TECNOLOGIA, "hi_f_tecnologias"),
                (A.UNIDAD, "hi_f_unidades"))
TIPOS_DEFECTO = {A.EDAD, A.EDIFICIO, A.TECNOLOGIA}
AGRUPAR = 20  # segundos: lo mismo repetido dentro de este margen va en una fila («Casa ×3»)
ZOOM_MINIMO = 60.0  # segundos: lo menos que se ve del gráfico de la partida con zoom


def nombre_evento(tipo: str, id_: int) -> str:
    grupo = {A.EDIFICIO: nombres_juego.EDIFICIOS, A.UNIDAD: nombres_juego.UNIDADES}.get(tipo,
                                                                                       nombres_juego.TECNOLOGIAS)
    par = grupo.get(id_)
    if par is None:
        return f"#{id_}"
    return par[1] if textos.idioma() == "en" else par[0]


def nombre_edad(edad: int | str) -> str:
    return tx(f"hi_edad_{edad}")


def jugadores_analisis(registro: dict, analisis: dict | None, yo: int | None) -> list[dict]:
    """Jugadores de la partida que salen en el análisis, el propio primero."""
    if not analisis:
        return []
    return [j for e in R.equipos(registro, yo) for j in e if j["numero"] in analisis["jugadores"]]


def agrupar(eventos: list, tipos: set) -> list[list]:
    """[t, tipo, id, cantidad] de esos tipos, con lo igual seguido en una sola fila."""
    out: list[list] = []
    ultimo: dict[tuple, float] = {}
    for t, tipo, id_, n in eventos:
        if tipo not in tipos:
            continue
        if out and out[-1][1] == tipo and out[-1][2] == id_ and t - ultimo[(tipo, id_)] <= AGRUPAR:
            out[-1][3] += n
        else:
            out.append([t, tipo, id_, n])
        ultimo[(tipo, id_)] = t
    return out


def texto_evento(tipo: str, id_: int, n: int) -> str:
    nombre = nombre_edad(A.EDADES[id_]) if tipo == A.EDAD else nombre_evento(tipo, id_)
    return f"{nombre} ×{n}" if n > 1 else nombre


def marca(p: QPainter, c: QPointF, tipo: str, relleno: QColor, tam: float = 3.5):
    """La forma de cada tipo de evento: edificio cuadrado, investigación círculo, unidad
    triángulo y edad rombo."""
    p.setPen(QPen(color(FONDO, 230), 1))
    p.setBrush(relleno)
    if tipo == A.EDIFICIO:
        p.drawRect(QRectF(c.x() - tam, c.y() - tam, 2 * tam, 2 * tam))
    elif tipo == A.UNIDAD:
        p.drawPolygon([QPointF(c.x(), c.y() - tam - 0.5), QPointF(c.x() + tam + 0.5, c.y() + tam),
                       QPointF(c.x() - tam - 0.5, c.y() + tam)])
    elif tipo == A.EDAD:
        t = tam + 1.5
        p.drawPolygon([QPointF(c.x(), c.y() - t), QPointF(c.x() + t, c.y()), QPointF(c.x(), c.y() + t),
                       QPointF(c.x() - t, c.y())])
    else:
        p.drawEllipse(c, tam, tam)


def escala(maximo: float) -> tuple[float, float]:
    """(tope, paso) redondos para el eje vertical."""
    for paso in (5, 10, 20, 25, 50, 100):
        if maximo <= paso * 5:
            return max(paso, -(-maximo // paso) * paso), paso
    return -(-maximo // 100) * 100, 100


class LienzoPartida(QWidget):
    """Arriba, la línea de aldeanos o de eAPM de cada jugador a lo largo de la partida, con
    la subida de edad (barra del clic a la llegada y línea en la llegada). Debajo, un carril
    por jugador con sus edificios, investigaciones y unidades. Al pasar el ratón, los
    valores de ese momento o el nombre del evento."""

    ALTO = 190  # zona de las líneas
    CARRIL = 22
    IZQ, DER_ = 44, 16

    def __init__(self, al_marcar=lambda t: None):
        super().__init__()
        self.al_marcar = al_marcar  # recibe el segundo marcado (None al quitar la marca)
        self.analisis: dict | None = None
        self.jugadores: list[dict] = []
        self.metrica = "aldeanos"
        self.tipos: set = set(TIPOS_DEFECTO)
        self.mensaje = ""
        self.raton: QPointF | None = None
        self.puntos: list[tuple[QPointF, str, str, QColor]] = []  # marcas de los carriles, para el ratón
        self.vista: tuple[float, float] | None = None  # (inicio, fin) en segundos con zoom; None = toda
        self._arrastre: tuple[float, tuple[float, float]] | None = None  # (x del clic, vista al pulsar)
        self._pulsado: QPointF | None = None  # donde se pulsó: si se suelta ahí mismo, es un clic
        self.marca: float | None = None  # segundo marcado con un clic
        self._moviendo_marca = False  # se pulsó sobre la marca: arrastrar la mueve
        self.setMouseTracking(True)
        self._alto()

    def poner(self, analisis: dict | None, jugadores: list[dict], metrica: str, tipos: set, mensaje: str = ""):
        if analisis is not self.analisis:
            self.vista = self.marca = None
            self._moviendo_marca = False
        self.analisis, self.jugadores, self.metrica, self.tipos, self.mensaje = (analisis, jugadores, metrica,
                                                                                 tipos, mensaje)
        self._alto()
        self.update()

    def _alto(self):
        carriles = len(self.jugadores) if self.tipos else 0
        self.setFixedHeight(self.ALTO + 14 + self.CARRIL * carriles + 26)

    def _zona(self) -> QRectF:
        return QRectF(self.IZQ, 10, self.width() - self.IZQ - self.DER_, self.ALTO - 10)

    def _duracion(self) -> float:
        return max(60.0, float(self.analisis["duracion"])) if self.analisis else 60.0

    def _ventana(self) -> tuple[float, float]:
        return self.vista or (0.0, self._duracion())

    def _x(self, t: float, z: QRectF) -> float:
        ini, fin = self._ventana()
        return z.left() + (min(max(t, 0), self._duracion()) - ini) / (fin - ini) * z.width()

    def _t(self, x: float, z: QRectF) -> float:
        ini, fin = self._ventana()
        return ini + (x - z.left()) / z.width() * (fin - ini)

    def _poner_vista(self, ini: float, fin: float):
        """Encaja la ventana en la partida (mínimo un minuto); toda la partida = sin zoom."""
        dur = self._duracion()
        ancho = min(max(fin - ini, ZOOM_MINIMO), dur)
        ini = min(max(ini, 0.0), dur - ancho)
        self.vista = None if ancho >= dur else (ini, ini + ancho)
        self.update()

    def wheelEvent(self, e):
        """Rueda: acerca o aleja el tiempo alrededor del ratón. Rueda horizontal o con
        Mayús: mueve la ventana."""
        if not self.analisis:
            e.ignore()
            return
        z = self._zona()
        ini, fin = self._ventana()
        d = e.angleDelta()
        horizontal = d.x() if d.x() else (d.y() if e.modifiers() & Qt.KeyboardModifier.ShiftModifier else 0)
        if horizontal:
            if self.vista is None:
                e.ignore()
                return
            desplazar = -horizontal / 120 * (fin - ini) * 0.15
            self._poner_vista(ini + desplazar, fin + desplazar)
        elif d.y():
            factor = 0.8 ** (d.y() / 120)
            if self.vista is None and factor > 1:
                e.ignore()  # ya se ve toda: la rueda mueve la página
                return
            ancla = min(max(self._t(e.position().x(), z), ini), fin)
            self._poner_vista(ancla - (ancla - ini) * factor, ancla + (fin - ancla) * factor)
        e.accept()

    def poner_marca(self, t: float | None):
        self.marca = None if t is None else min(max(t, 0.0), float(self.analisis["duracion"]))
        self.update()
        self.al_marcar(self.marca)

    def _sobre_marca(self, pos: QPointF) -> bool:
        """El ratón está sobre la línea de la marca (o su tiempo, abajo)."""
        ini, fin = self._ventana()
        if self.marca is None or not ini <= self.marca <= fin:
            return False
        z = self._zona()
        return abs(pos.x() - self._x(self.marca, z)) <= 6 and z.top() <= pos.y() <= self.height()

    def _mover_marca(self, x: float):
        """Arrastrando la marca: sigue al ratón sin salir de lo que se ve."""
        ini, fin = self._ventana()
        t = min(max(self._t(x, self._zona()), ini), fin)
        if t != self.marca:
            self.poner_marca(t)

    def mousePressEvent(self, e):
        """Clic: marca ese momento (y arrastrar, con zoom, mueve la ventana). Pulsar sobre
        la marca y arrastrar la mueve. Clic derecho: quita la marca."""
        if not self.analisis:
            return
        if e.button() == Qt.MouseButton.RightButton:
            if self.marca is not None:
                self.poner_marca(None)
            return
        if e.button() == Qt.MouseButton.LeftButton:
            if self._sobre_marca(e.position()):
                self._moviendo_marca = True
                self.setCursor(Qt.CursorShape.SizeHorCursor)
                return
            self._pulsado = e.position()
            if self.vista is not None:
                self._arrastre = (e.position().x(), self.vista)

    def mouseReleaseEvent(self, e):
        pulsado, self._pulsado, self._arrastre = self._pulsado, None, None
        if self._moviendo_marca and e.button() == Qt.MouseButton.LeftButton:
            self._moviendo_marca = False
            self._mover_marca(e.position().x())
            if not self._sobre_marca(e.position()):
                self.unsetCursor()
            return
        self.unsetCursor()
        z = self._zona()
        if (pulsado is not None and e.button() == Qt.MouseButton.LeftButton
                and (e.position() - pulsado).manhattanLength() < 5
                and z.left() - 4 <= e.position().x() <= z.right() + 4):
            self.poner_marca(self._t(e.position().x(), z))

    def mouseDoubleClickEvent(self, _):
        self.vista = None
        self.update()

    def _serie(self, numero: int) -> list[tuple[float, float]]:
        datos = self.analisis["jugadores"][numero]
        dur = self._duracion()
        if self.metrica == "apm":
            return [(m * 60 + 30, n) for m, n in enumerate(datos["acciones"]) if m * 60 + 60 <= dur + 1]
        serie = [(0.0, 0.0)]
        for t, n in datos["aldeanos"]:
            serie += [(t, serie[-1][1]), (t, float(n))]  # escalones
        return serie + [(dur, serie[-1][1])]

    def _valor(self, numero: int, t: float) -> float | None:
        datos = self.analisis["jugadores"][numero]
        if self.metrica == "apm":
            m = int(t // 60)
            return datos["acciones"][m] if 0 <= m < len(datos["acciones"]) else None
        return A.aldeanos_en(datos["aldeanos"], t)

    def paintEvent(self, _):
        p = pintor(self)
        z = self._zona()
        if not self.analisis or not self.jugadores:
            texto(p, QRectF(0, 0, self.width(), self.ALTO), self.mensaje, fuente(9.5, QFont.Weight.Medium), APAGADO,
                  CEN)
            p.end()
            return
        series = {j["numero"]: self._serie(j["numero"]) for j in self.jugadores}
        maximo = max((v for s in series.values() for _, v in s), default=0)
        tope, paso_y = escala(max(maximo, 1))
        y = lambda v: z.bottom() - v / tope * z.height()  # noqa: E731
        f_eje = fuente(7.5, QFont.Weight.Medium)
        abajo = self.height() - 22
        # Rejilla: minutos en vertical (también en los carriles) y valores en horizontal.
        ini, fin = self._ventana()
        paso_x = next((s for s in (15, 30, 60, 120, 300, 600) if (fin - ini) / s <= 9), 1200)
        t = -(-ini // paso_x) * paso_x
        while t <= fin + 0.5:
            x = self._x(t, z)
            p.setPen(QPen(color(TEXTO, 12), 1))
            p.drawLine(QPointF(x, z.top()), QPointF(x, abajo))
            texto(p, QRectF(x - 30, abajo + 4, 60, 16), reloj(t), f_eje, APAGADO, CEN)
            t += paso_x
        v = 0
        while v <= tope:
            p.setPen(QPen(color(TEXTO, 16), 1))
            p.drawLine(QPointF(z.left(), y(v)), QPointF(z.right(), y(v)))
            texto(p, QRectF(0, y(v) - 8, z.left() - 8, 16), str(int(v)), f_eje, APAGADO, DER)
            v += paso_y
        # Con zoom, lo de fuera de la ventana no se pinta.
        p.save()
        p.setClipRect(QRectF(z.left() - 6, 0, z.width() + 12, self.height()))
        # Edades: barra del clic a la llegada arriba y línea discontinua en la llegada.
        if A.EDAD in self.tipos:
            for k, j in enumerate(self.jugadores):
                c = color_jugador(j)
                for edad, (clic, llegada) in self.analisis["jugadores"][j["numero"]]["edades"].items():
                    xl = self._x(llegada, z)
                    p.setPen(QPen(color(c, 130), 1, Qt.PenStyle.DashLine))
                    p.drawLine(QPointF(xl, z.top()), QPointF(xl, z.bottom()))
                    yb = z.top() + 2 + 6 * k
                    caja(p, QRectF(self._x(clic, z), yb, max(2.0, xl - self._x(clic, z)), 3), 1.5, color(c, 200))
                    texto(p, QRectF(xl + 3, yb - 5, 60, 14), nombre_edad(edad)[0], fuente(7.5, QFont.Weight.Bold), c)
        # Líneas.
        p.setClipRect(QRectF(z.left(), 0, z.width(), self.height()))
        for j in self.jugadores:
            s = series[j["numero"]]
            if len(s) < 2:
                continue
            path = QPainterPath(QPointF(self._x(s[0][0], z), y(s[0][1])))
            for t_, v_ in s[1:]:
                path.lineTo(QPointF(self._x(t_, z), y(v_)))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(color_jugador(j), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                          Qt.PenJoinStyle.RoundJoin))
            p.drawPath(path)
        p.restore()
        # Carriles.
        self.puntos = []
        if self.tipos:
            yc = z.bottom() + 14
            for j in self.jugadores:
                c = color_jugador(j)
                p.fillRect(QRectF(z.left() - 14, yc + 5, 3, self.CARRIL - 10), c)
                p.setPen(QPen(color(TEXTO, 10), 1))
                p.drawLine(QPointF(z.left(), yc + self.CARRIL / 2), QPointF(z.right(), yc + self.CARRIL / 2))
                for t_, tipo, id_, n in agrupar(self.analisis["jugadores"][j["numero"]]["eventos"], self.tipos):
                    if not ini <= t_ <= fin:
                        continue
                    centro = QPointF(self._x(t_, z), yc + self.CARRIL / 2)
                    marca(p, centro, tipo, c)
                    self.puntos.append((centro, f"{reloj(t_)} · {texto_evento(tipo, id_, n)}", tipo, c))
                yc += self.CARRIL
        self._pintar_marca(p, z, abajo)
        self._pintar_raton(p, z)
        p.end()

    def _pintar_marca(self, p: QPainter, z: QRectF, abajo: float):
        """El momento marcado: lo de después, apagado; una línea y su tiempo abajo."""
        ini, fin = self._ventana()
        if self.marca is None or not ini <= self.marca <= fin:
            return
        x = self._x(self.marca, z)
        p.fillRect(QRectF(x, z.top(), z.right() - x, abajo - z.top()), color(FONDO, 110))
        p.setPen(QPen(ACENTO, 1.5))
        p.drawLine(QPointF(x, z.top()), QPointF(x, abajo))
        f = fuente(7.5, QFont.Weight.Bold)
        ancho = QFontMetricsF(f).horizontalAdvance(reloj(self.marca)) + 12
        r = QRectF(min(max(x - ancho / 2, 0), self.width() - ancho), abajo + 2, ancho, 17)
        p.setPen(Qt.PenStyle.NoPen)
        caja(p, r, 3, ACENTO)
        texto(p, r, reloj(self.marca), f, FONDO, CEN)

    def _pintar_raton(self, p: QPainter, z: QRectF):
        if self.raton is None:
            return
        lineas: list[tuple[str, QColor | None]] = []
        if z.adjusted(0, 0, 0, 6).contains(self.raton):
            t = self._t(self.raton.x(), z)
            x = self._x(t, z)
            p.setPen(QPen(color(TEXTO, 60), 1))
            p.drawLine(QPointF(x, z.top()), QPointF(x, z.bottom()))
            lineas.append((reloj(t), None))
            for j in self.jugadores:
                v = self._valor(j["numero"], t)
                lineas.append((f"{j['nombre']}  {'—' if v is None else int(v)}", color_jugador(j)))
        else:
            cerca = min(self.puntos, key=lambda m: (m[0] - self.raton).manhattanLength(), default=None)
            if cerca is None or (cerca[0] - self.raton).manhattanLength() > 9:
                return
            lineas.append((cerca[1], cerca[3]))
            x = cerca[0].x()
        f = fuente(8.5, QFont.Weight.Medium)
        ancho = max(QFontMetricsF(f).horizontalAdvance(t_) for t_, _ in lineas) + 40
        alto = 14 + 17 * len(lineas)
        bx = x + 12 if x + 12 + ancho < self.width() - 4 else x - 12 - ancho
        by = min(max(4.0, self.raton.y() - alto / 2), self.height() - alto - 4)
        p.setBrush(Qt.BrushStyle.NoBrush)  # caja() dibuja el borde con el pincel activo
        caja(p, QRectF(bx, by, ancho, alto), 4, color(FONDO, 250), color(ACENTO, 90))
        for k, (t_, c) in enumerate(lineas):
            texto(p, QRectF(bx + 10, by + 7 + 17 * k, ancho - 34, 17), t_,
                  fuente(8.5, QFont.Weight.DemiBold if c is None else QFont.Weight.Medium),
                  TEXTO if c is None else SECUNDARIO)
            if c is not None:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(c)
                p.drawEllipse(QPointF(bx + ancho - 14, by + 7 + 17 * k + 8.5), 3.5, 3.5)

    def mouseMoveEvent(self, e):
        self.raton = e.position()
        if self._moviendo_marca:
            self._mover_marca(e.position().x())
            self.update()
            return
        if self._arrastre is None and self._pulsado is None:
            if self._sobre_marca(e.position()):
                self.setCursor(Qt.CursorShape.SizeHorCursor)
            else:
                self.unsetCursor()
        if self._arrastre is not None and (self._pulsado is None
                                           or abs(e.position().x() - self._pulsado.x()) >= 5):
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            x0, (ini, fin) = self._arrastre
            desplazar = -(e.position().x() - x0) / self._zona().width() * (fin - ini)
            self._poner_vista(ini + desplazar, fin + desplazar)
        self.update()

    def leaveEvent(self, _):
        self.raton = None
        self.update()


class GraficoPartida(QWidget):
    """El lienzo con sus filtros: aldeanos o eAPM, y qué eventos se ven."""

    def paintEvent(self, _):
        p = pintor(self)
        caja(p, QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), RADIO, TARJETA, BORDE)
        p.end()

    def __init__(self, al_marcar=lambda t: None):
        super().__init__()
        self.metrica = "aldeanos"
        self.tipos: set = set(TIPOS_DEFECTO)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 10, 12, 8)
        lay.setSpacing(8)
        cab = QHBoxLayout()
        cab.setSpacing(6)
        cab.addLayout(con_info(etiqueta(tx("hi_partida"), 10.5, QFont.Weight.Bold), InfoPunto(tx("hi_partida_nota"))))
        cab.addStretch(1)
        self.grupo_metrica = QButtonGroup(self)
        for clave, rotulo in METRICAS:
            b = self._chip(tx(rotulo), clave == self.metrica)
            b.clicked.connect(lambda _=False, c=clave: self._metrica(c))
            self.grupo_metrica.addButton(b)
            cab.addWidget(b)
        cab.addSpacing(12)
        for clave, rotulo in TIPOS_EVENTO:
            b = self._chip(tx(rotulo), clave in self.tipos)
            b.toggled.connect(lambda marcado, c=clave: self._tipo(c, marcado))
            cab.addWidget(b)
        lay.addLayout(cab)
        self.lienzo = LienzoPartida(al_marcar)
        lay.addWidget(self.lienzo)
        self._datos: tuple = (None, [], "")

    @staticmethod
    def _chip(texto_: str, marcado: bool) -> QPushButton:
        b = QPushButton(texto_)
        b.setObjectName("chip")
        b.setCheckable(True)
        b.setChecked(marcado)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        return b

    def _metrica(self, clave: str):
        self.metrica = clave
        self._repintar()

    def _tipo(self, clave: str, marcado: bool):
        if marcado:
            self.tipos.add(clave)
        else:
            self.tipos.discard(clave)
        self._repintar()

    def poner(self, analisis: dict | None, jugadores: list[dict], mensaje: str = ""):
        self._datos = (analisis, jugadores, mensaje)
        self._repintar()

    def _repintar(self):
        analisis, jugadores, mensaje = self._datos
        self.lienzo.poner(analisis, jugadores, self.metrica, set(self.tipos), mensaje)


TECH_EDAD = {edad: tech for tech, edad in A.EDADES.items()}


class ComparativaPartida(QWidget):
    """Debajo del gráfico, el propio jugador a la izquierda y el rival a la derecha (VS en
    medio): aldeanos, centro urbano parado (estimado, analisis.paradas_cu), militares (y
    cada tipo de unidad), eAPM medio, tecnologías (con su icono del juego) y edades, hasta el momento marcado en el gráfico o, sin marca, hasta
    el final. Todo es lo que cada uno mandó hacer, como en el gráfico."""

    PAD, CENTRO = 16, 130
    CAB, NOMBRES = 38, 40
    FILA, SUB = 34, 26
    ICONO, HUECO = 30, 5  # iconos de las tecnologías
    MINI = 20  # iconos de las listas
    BLOQUES = ("aldeanos", "cu", "militares", "apm", "tecnologias", "edades")

    iconos_listos = Signal()

    def __init__(self):
        super().__init__()
        self.analisis: dict | None = None
        self.jugadores: list[dict] = []
        self.marca: float | None = None
        self.estados: list[dict] = []  # A.estado_en de los dos jugadores
        self.consejos: list[tuple[QRectF, str]] = []  # zonas con su texto, para el ratón
        self.info = InfoPunto(tx("hi_vs_nota"), self)
        junto_a(self.info, self.PAD, tx("hi_comparativa"), fuente(10.5, QFont.Weight.Bold), 10)
        self.iconos_listos.connect(self.update)
        self.setMouseTracking(True)
        self.setFixedHeight(self.CAB)

    def poner(self, analisis: dict | None, jugadores: list[dict]):
        self.analisis, self.jugadores = analisis, jugadores[:2]
        self.marcar(None)
        self._cargar_iconos()

    def marcar(self, t: float | None):
        self.marca = t
        if self.analisis and len(self.jugadores) == 2:
            dur = self.analisis["duracion"]
            self.estados = [A.estado_en(self.analisis["jugadores"][j["numero"]], dur if t is None else t, dur)
                            for j in self.jugadores]
        else:
            self.estados = []
        self._ajustar()
        self.update()

    def _cargar_iconos(self):
        """Lee en otro hilo los iconos que puede necesitar la partida (los primeros salen
        del juego; luego, de la copia en %APPDATA%)."""
        if not self.analisis:
            return
        rutas_: set[str | None] = set()
        for j in self.jugadores:
            for _, tipo, id_, _n in self.analisis["jugadores"][j["numero"]]["eventos"]:
                rutas_.add(iconos_juego.ruta_unidad(id_) if tipo == A.UNIDAD
                           else iconos_juego.ruta_tecnologia(id_) if tipo in (A.TECNOLOGIA, A.EDAD) else None)
        pendientes = [r for r in rutas_ if not iconos_juego.leido(r)]
        if not pendientes:
            return

        def trabajo():
            for r in pendientes:
                iconos_juego.icono(r)
            try:
                self.iconos_listos.emit()
            except RuntimeError:  # la ventana ya se cerró
                pass
        threading.Thread(target=trabajo, daemon=True).start()

    # --- Medidas ---
    def _lado(self) -> float:
        return (self.width() - 2 * self.PAD - self.CENTRO) / 2

    def _por_fila(self) -> int:
        return max(1, int((self._lado() + self.HUECO) // (self.ICONO + self.HUECO)))

    def _alto_bloque(self, clave: str) -> float:
        a, b = self.estados
        if clave == "militares":
            n = max(len(a["militares"]), len(b["militares"]))
            return self.FILA + self.SUB * n + (6 if n else 0)
        if clave == "tecnologias":
            filas = max(-(-len(e["tecnologias"]) // self._por_fila()) for e in self.estados)
            return max(self.FILA, 7 + filas * (self.ICONO + self.HUECO) + 4)
        if clave == "edades":
            return max(self.FILA, 4 + self.SUB * max(len(a["edades"]), len(b["edades"])) + 4)
        return self.FILA

    def _ajustar(self):
        alto = self.CAB
        if self.estados:
            alto += self.NOMBRES + sum(self._alto_bloque(c) for c in self.BLOQUES) + 8
        if int(alto) != self.height():
            self.setFixedHeight(int(alto))

    def resizeEvent(self, e):
        self._ajustar()
        super().resizeEvent(e)

    # --- Pintar ---
    def paintEvent(self, _):
        p = pintor(self)
        caja(p, QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), RADIO, TARJETA, BORDE)
        texto(p, QRectF(self.PAD, 8, 200, 20), tx("hi_comparativa"), fuente(10.5, QFont.Weight.Bold), TEXTO)
        self.consejos = []
        if not self.estados:
            p.end()
            return
        w = self.width()
        dur = self.analisis["duracion"]
        hasta = dur if self.marca is None else self.marca
        momento = tx("hi_vs_final", t=reloj(dur)) if self.marca is None else tx("hi_vs_hasta", t=reloj(self.marca))
        texto(p, QRectF(w - self.PAD - 220, 8, 220, 20), momento, fuente(8.5, QFont.Weight.Bold),
              SECUNDARIO if self.marca is None else ACENTO, DER)
        lado = self._lado()
        xc = self.PAD + lado
        # Nombres y VS.
        y = self.CAB
        f_nombre = fuente(10.5, QFont.Weight.Bold)
        for k, j in enumerate(self.jugadores):
            barra = self.PAD if k == 0 else w - self.PAD - 3
            p.fillRect(QRectF(barra, y + 10, 3, self.NOMBRES - 20), color_jugador(j))
            zona = QRectF(self.PAD + 12, y, lado - 12, self.NOMBRES) if k == 0 else \
                QRectF(w - self.PAD - lado, y, lado - 12, self.NOMBRES)
            texto(p, zona, j["nombre"], f_nombre, TEXTO, IZQ if k == 0 else DER)
        texto(p, QRectF(xc, y, self.CENTRO, self.NOMBRES), "VS", titulo(15, 1.5), ACENTO, CEN)
        y += self.NOMBRES
        a, b = self.estados
        f_rotulo = fuente(7.5, QFont.Weight.Bold, 1.1)
        for clave in self.BLOQUES:
            alto = self._alto_bloque(clave)
            p.setPen(QPen(color(BORDE, 40), 1))
            p.drawLine(QPointF(self.PAD, y), QPointF(w - self.PAD, y))
            texto(p, QRectF(xc, y, self.CENTRO, self.FILA), tx(f"hi_vs_{clave}").upper(), f_rotulo, APAGADO, CEN)
            if clave in ("aldeanos", "apm"):
                self._numeros(p, y, a[clave], b[clave])
            elif clave == "cu":
                self._cu(p, y)
            elif clave == "militares":
                self._numeros(p, y, sum(a["militares"].values()), sum(b["militares"].values()))
                for k, e in enumerate(self.estados):
                    for n, (unidad, cant) in enumerate(e["militares"].items()):
                        self._fila_lista(p, k, y + self.FILA + n * self.SUB, iconos_juego.ruta_unidad(unidad),
                                         nombre_evento(A.UNIDAD, unidad), str(cant), SECUNDARIO)
            elif clave == "tecnologias":
                self._tecnologias(p, y)
            else:
                for k, e in enumerate(self.estados):
                    if not e["edades"]:
                        self._vacio(p, k, y)
                    for n, (edad, clic, llegada) in enumerate(e["edades"]):
                        llego = llegada <= hasta
                        self._fila_lista(p, k, y + 4 + n * self.SUB, iconos_juego.ruta_tecnologia(TECH_EDAD[edad]),
                                         nombre_edad(edad), reloj(llegada) if llego else "…",
                                         TEXTO if llego else APAGADO,
                                         tx("hi_vs_edad_consejo", clic=reloj(clic), llegada=reloj(llegada)))
            y += alto
        p.end()

    def _numeros(self, p: QPainter, y: float, izq: int, der: int):
        f = fuente(13, QFont.Weight.Bold)
        lado = self._lado()
        for k, v in enumerate((izq, der)):
            otro = der if k == 0 else izq
            c = TEXTO if v >= otro else SECUNDARIO
            zona = QRectF(self.PAD, y, lado, self.FILA) if k == 0 else \
                QRectF(self.width() - self.PAD - lado, y, lado, self.FILA)
            texto(p, zona, str(v), f, c, IZQ if k == 0 else DER)

    def _cu(self, p: QPainter, y: float):
        """El tiempo con el centro urbano parado (menos es mejor); el reparto por edad y
        lo que fue por casas, al pasar el ratón."""
        f = fuente(13, QFont.Weight.Bold)
        lado = self._lado()
        a, b = (e["cu"]["total"] for e in self.estados)
        for k, e in enumerate(self.estados):
            cu = e["cu"]
            otro = b if k == 0 else a
            zona = QRectF(self.PAD, y, lado, self.FILA) if k == 0 else                 QRectF(self.width() - self.PAD - lado, y, lado, self.FILA)
            texto(p, zona, reloj(cu["total"]), f, TEXTO if cu["total"] <= otro else SECUNDARIO, IZQ if k == 0 else DER)
            partes = [f"{nombre_edad(edad)} {reloj(s)}" for edad, s in sorted(cu["edades"].items())]
            if cu["casas"]:
                partes.append(f"{tx('hi_vs_cu_casas')} {reloj(cu['casas'])}")
            if partes:
                ancho = QFontMetricsF(f).horizontalAdvance(reloj(cu["total"])) + 8
                x = zona.left() if k == 0 else zona.right() - ancho
                self.consejos.append((QRectF(x, y, ancho, self.FILA), " · ".join(partes)))

    def _vacio(self, p: QPainter, k: int, y: float):
        lado = self._lado()
        zona = QRectF(self.PAD, y, lado, self.FILA) if k == 0 else \
            QRectF(self.width() - self.PAD - lado, y, lado, self.FILA)
        texto(p, zona, "—", fuente(10, QFont.Weight.Medium), APAGADO, IZQ if k == 0 else DER)

    def _icono(self, p: QPainter, r: QRectF, ruta: str | None, consejo: str = ""):
        img = iconos_juego.en_memoria(ruta)
        if img is None:
            caja(p, r, 3, color(TEXTO, 12))
        else:
            p.drawImage(r, img)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(color(BORDE, 120), 1))
            p.drawRect(r)
        if consejo:
            self.consejos.append((r, consejo))

    def _fila_lista(self, p: QPainter, k: int, y: float, ruta: str | None, nombre: str, valor: str, c_valor,
                    consejo: str = ""):
        """Una fila de lista: icono, nombre y valor; la del rival, en espejo (el valor
        siempre hacia el centro)."""
        lado, w, m = self._lado(), self.width(), self.MINI
        f_nombre, f_valor = fuente(9, QFont.Weight.Medium), fuente(9, QFont.Weight.Bold)
        ancho_valor = 44
        cy = y + (self.SUB - m) / 2
        if k == 0:
            icono = QRectF(self.PAD, cy, m, m)
            r_nombre = QRectF(self.PAD + m + 8, y, lado - m - 8 - ancho_valor - 6, self.SUB)
            r_valor = QRectF(self.PAD + lado - ancho_valor, y, ancho_valor, self.SUB)
        else:
            icono = QRectF(w - self.PAD - m, cy, m, m)
            r_nombre = QRectF(w - self.PAD - lado + ancho_valor + 6, y, lado - m - 8 - ancho_valor - 6, self.SUB)
            r_valor = QRectF(w - self.PAD - lado, y, ancho_valor, self.SUB)
        self._icono(p, icono, ruta, consejo or nombre)
        texto(p, r_nombre, nombre, f_nombre, SECUNDARIO, IZQ if k == 0 else DER)
        texto(p, r_valor, valor, f_valor, c_valor, DER if k == 0 else IZQ)

    def _tecnologias(self, p: QPainter, y: float):
        paso, por_fila, w = self.ICONO + self.HUECO, self._por_fila(), self.width()
        for k, e in enumerate(self.estados):
            if not e["tecnologias"]:
                self._vacio(p, k, y)
            for i, (t, tech) in enumerate(e["tecnologias"]):
                fila, col = divmod(i, por_fila)
                x = self.PAD + col * paso if k == 0 else w - self.PAD - self.ICONO - col * paso
                self._icono(p, QRectF(x, y + 7 + fila * paso, self.ICONO, self.ICONO),
                            iconos_juego.ruta_tecnologia(tech), f"{reloj(t)} · {nombre_evento(A.TECNOLOGIA, tech)}")

    def mouseMoveEvent(self, e):
        for zona, consejo in self.consejos:
            if zona.adjusted(-2, -2, 2, 2).contains(e.position()):
                QToolTip.showText(e.globalPosition().toPoint(), consejo, self)
                return
        QToolTip.hideText()


class Conteo(QWidget):
    """Una tarjeta con lo más repetido (civilizaciones, mapas, rivales) y una barra por fila."""

    FILAS = 6

    def __init__(self, clave_titulo: str):
        super().__init__()
        self.clave_titulo = clave_titulo
        self.filas: list[tuple[str, int]] = []
        self.setMinimumHeight(54 + 30 * self.FILAS)

    def poner(self, valores: list[str]):
        self.filas = Counter(v for v in valores if v).most_common(self.FILAS)
        self.update()

    def paintEvent(self, _):
        p = pintor(self)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        caja(p, r, RADIO, TARJETA, BORDE)
        texto(p, QRectF(16, 10, r.width() - 32, 20), tx(self.clave_titulo), fuente(10.5, QFont.Weight.Bold), TEXTO)
        if not self.filas:
            texto(p, QRectF(16, 42, r.width() - 32, 20), "—", fuente(9.5, QFont.Weight.Medium), APAGADO)
            p.end()
            return
        maximo = self.filas[0][1]
        y, w = 42, r.width() - 32
        for nombre, n in self.filas:
            texto(p, QRectF(16, y, w - 40, 18), nombre, fuente(9, QFont.Weight.Medium), SECUNDARIO)
            texto(p, QRectF(16, y, w, 18), str(n), fuente(9, QFont.Weight.Bold), TEXTO, DER)
            caja(p, QRectF(16, y + 21, w, 4), 2, PISTA)
            caja(p, QRectF(16, y + 21, max(4, w * n / maximo), 4), 2, ACENTO)
            y += 30
        p.end()


# --- Contenido ---------------------------------------------------------------


def _rgba(c: QColor, a: int) -> str:
    return f"rgba({c.red()},{c.green()},{c.blue()},{a})"


ESTILO = f"""
QLabel {{ color: {TEXTO.name()}; background: transparent; }}
QToolTip {{ color: {TEXTO.name()}; background: #25211b; border: 1px solid {_rgba(BORDE, 90)};
           padding: 6px 9px; font-family: 'Segoe UI'; font-size: 9pt; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {_rgba(TEXTO, 36)}; border-radius: 3px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {_rgba(TEXTO, 70)}; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ height: 0; background: none; }}
QPushButton {{ color: {SECUNDARIO.name()}; background: transparent; border: 1px solid {_rgba(BORDE, 60)};
              border-radius: 3px; padding: 5px 12px; font-family: 'Segoe UI'; font-size: 9pt; font-weight: 600; }}
QPushButton:hover {{ color: {ORO_CLARO.name()}; background: {_rgba(ACENTO, 22)}; border-color: {_rgba(ACENTO, 140)}; }}
QPushButton:disabled {{ color: {_rgba(APAGADO, 140)}; background: transparent; border-color: {_rgba(BORDE, 24)}; }}
QPushButton#filtro {{ padding: 5px 13px; }}
QPushButton#filtro:checked {{ color: {ORO_CLARO.name()}; background: {_rgba(ACENTO, 28)}; border-color: {ACENTO.name()}; }}
QPushButton#chip {{ padding: 3px 10px; font-size: 8.5pt; color: {APAGADO.name()}; }}
QPushButton#chip:checked {{ color: {ORO_CLARO.name()}; background: {_rgba(ACENTO, 22)}; border-color: {_rgba(ACENTO, 160)}; }}
QPushButton#cerrar {{ padding: 0; min-width: 26px; max-width: 26px; min-height: 26px; max-height: 26px;
                     font-size: 10pt; }}
QPushButton#borrar[confirmar="true"] {{ color: #ffc4c4; border-color: rgba(255,96,96,140);
                                       background: rgba(255,96,96,40); }}
"""


def etiqueta(t: str, tam: float, peso=QFont.Weight.Normal, c=TEXTO, espacio=0.0) -> QLabel:
    lab = QLabel(t)
    lab.setFont(fuente(tam, peso, espacio))
    lab.setStyleSheet(f"color: {c.name()};")
    return lab


def desplazable(contenido: QWidget) -> QScrollArea:
    s = QScrollArea()
    s.setWidget(contenido)
    s.setWidgetResizable(True)
    s.setFrameShape(QFrame.Shape.NoFrame)
    s.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    return s


def con_info(lab: QLabel, info: InfoPunto) -> QHBoxLayout:
    """Un rótulo con su punto de información al lado."""
    f = QHBoxLayout()
    f.setContentsMargins(0, 0, 0, 0)
    f.setSpacing(7)
    f.addWidget(lab)
    f.addWidget(info)
    f.addStretch(1)
    return f


class Panel(QWidget):
    """Caja con borde para la barra lateral y el detalle."""

    def paintEvent(self, _):
        p = pintor(self)
        caja(p, QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), RADIO, TARJETA, BORDE)
        p.end()


class FilaFichas(QWidget):
    """Una ficha por hito de la guía (cuatro en Fast Castle, tres en Scouts)."""

    def __init__(self):
        super().__init__()
        self.fila = QHBoxLayout(self)
        self.fila.setContentsMargins(0, 0, 0, 0)
        self.fila.setSpacing(10)
        self.fichas: dict[str, Ficha] = {}
        self.setFixedHeight(92)

    def preparar(self, claves: list[str], nombres: list[str]):
        if list(self.fichas) == claves and [f.nombre for f in self.fichas.values()] == nombres:
            return
        for f in self.fichas.values():
            f.setParent(None)
            f.deleteLater()
        self.fichas = {}
        for clave, nombre in zip(claves, nombres):
            self.fichas[clave] = Ficha(nombre)
            self.fila.addWidget(self.fichas[clave])

    def items(self):
        return self.fichas.items()


class ContenidoHistorial(QWidget):
    """El filtro por guía, la barra lateral con las partidas y el panel con los datos. Lo
    usan la página Historial del panel y la ventana flotante del juego.

    `tipo` es None (todas las partidas, lo normal), RANKED o PRACTICA; `filtro`, el nombre
    de una guía (solo prácticas) o None. perfil: el ID de perfil propio, si se sabe (para
    reconocer al jugador en las ranked)."""

    LATERAL = 268
    ranked_leidas = Signal(object)  # desde el hilo que lee las repeticiones
    analisis_leido = Signal(str, object)  # (id, análisis o None), desde el hilo que lee una repetición

    def __init__(self, historial: Historial, perfil=lambda: None):
        super().__init__()
        cargar_fuentes()
        self.historial = historial
        self.perfil = perfil
        self.seleccion: str | None = None  # None = resumen
        self.tipo: str | None = None  # None = ranked y prácticas
        self.filtro: str | None = None  # None = todas las guías
        self.ranked: list[dict] = []
        self._leyendo_ranked = False
        self._ranked_leidas_en = -RELEER_RANKED
        self.ranked_leidas.connect(self._poner_ranked)
        self.analisis: dict[str, dict | None] = {}  # por id de ranked (None = no se pudo leer)
        self._analizando: set[str] = set()
        self.analisis_leido.connect(self._poner_analisis)
        self.fin_de_partida = False
        self.repeticion = None  # Path de la repetición de la partida elegida
        self.mostrar_en_carpeta = repeticiones.mostrar_en_carpeta
        self.setStyleSheet(ESTILO)
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(0, 0, 0, 0)
        raiz.setSpacing(12)

        # Sin partidas.
        self.vacio = etiqueta(tx("hi_vacio"), 11, QFont.Weight.Medium, APAGADO)
        self.vacio.setAlignment(Qt.AlignmentFlag.AlignCenter)
        raiz.addWidget(self.vacio, 1)

        # Filtro por guía (solo si hay partidas de más de una).
        self.barra_filtros = QWidget()
        self.filtros = QHBoxLayout(self.barra_filtros)
        self.filtros.setContentsMargins(0, 0, 0, 0)
        self.filtros.setSpacing(8)
        self.grupo = QButtonGroup(self)
        self._firma_filtros = None
        raiz.addWidget(self.barra_filtros)

        # Contenido: barra lateral a la izquierda, panel a la derecha.
        self.contenido = QWidget()
        cuerpo = QHBoxLayout(self.contenido)
        cuerpo.setContentsMargins(0, 0, 0, 0)
        cuerpo.setSpacing(14)

        lateral = Panel()
        lateral.setFixedWidth(self.LATERAL)
        ll = QVBoxLayout(lateral)
        ll.setContentsMargins(8, 8, 4, 8)
        ll.setSpacing(6)
        self.resumen = FilaResumen(lambda: self.elegir(None))
        ll.addWidget(self.resumen)
        separador = QFrame()
        separador.setFixedHeight(1)
        separador.setStyleSheet(f"background: {_rgba(BORDE, 30)};")
        ll.addWidget(separador)
        self.lista = ListaPartidas(self.elegir)
        ll.addWidget(desplazable(self.lista), 1)
        cuerpo.addWidget(lateral)

        # Resumen de todas las guías (sin filtro y con partidas de varias).
        self.vista_guias = QWidget()
        vt = QVBoxLayout(self.vista_guias)
        vt.setContentsMargins(0, 0, 0, 0)
        self.tabla_guias = TablaGuias(self.filtrar)
        vt.addWidget(self.tabla_guias)
        vt.addStretch(1)
        cuerpo.addWidget(self.vista_guias, 1)

        # Resumen de una guía: medias, evolución y dónde se pierde tiempo.
        self.vista_ranked = QWidget()
        vr = QVBoxLayout(self.vista_ranked)
        vr.setContentsMargins(0, 0, 0, 0)
        vr.setSpacing(12)
        self.rotulo_ranked = etiqueta("", 7.5, QFont.Weight.Bold, APAGADO, 1.4)
        vr.addLayout(con_info(self.rotulo_ranked, InfoPunto(tx("hi_ranked_nota"))))
        fila_conteos = QHBoxLayout()
        fila_conteos.setSpacing(12)
        self.conteo_civs, self.conteo_mapas, self.conteo_rivales = (Conteo("hi_tus_civs"), Conteo("hi_mapas"),
                                                                    Conteo("hi_rivales"))
        for c in (self.conteo_civs, self.conteo_mapas, self.conteo_rivales):
            fila_conteos.addWidget(c, 1)
        vr.addLayout(fila_conteos)
        vr.addStretch(1)
        cuerpo.addWidget(self.vista_ranked, 1)

        self.vista_general = QWidget()
        vg = QVBoxLayout(self.vista_general)
        vg.setContentsMargins(0, 0, 0, 0)
        vg.setSpacing(12)
        self.rotulo_medias = etiqueta("", 7.5, QFont.Weight.Bold, APAGADO, 1.4)
        vg.addLayout(con_info(self.rotulo_medias, InfoPunto(tx("hi_medias_nota"))))
        self.fichas_general = FilaFichas()
        vg.addWidget(self.fichas_general)
        self.grafico_general = Grafico(self.elegir)
        vg.addWidget(self.grafico_general, 1)
        self.debiles = PuntosDebiles()
        vg.addWidget(self.debiles)
        cuerpo.addWidget(self.vista_general, 1)

        # Una partida: hitos frente a la media de su guía, su lugar en la evolución y el paso a paso.
        self.vista_partida = QWidget()
        vp = QVBoxLayout(self.vista_partida)
        vp.setContentsMargins(0, 0, 0, 0)
        vp.setSpacing(12)
        fila = QHBoxLayout()
        fila.setSpacing(8)
        self.titulo_detalle = QLabel("")
        self.titulo_detalle.setFont(titulo(13, 0.3))
        fila.addWidget(self.titulo_detalle)
        self.resultado_detalle = etiqueta("", 9, QFont.Weight.Bold)  # ranked: Victoria o Derrota
        fila.addWidget(self.resultado_detalle, 0, Qt.AlignmentFlag.AlignVCenter)
        self.guia_detalle = etiqueta("", 9.5, QFont.Weight.Medium, APAGADO)
        fila.addWidget(self.guia_detalle, 1, Qt.AlignmentFlag.AlignBottom)
        self.copiar = QPushButton(tx("hi_copiar"))
        self.en_carpeta = QPushButton(tx("hi_en_carpeta"))
        self.borrar = QPushButton(tx("hi_borrar"))
        self.borrar.setObjectName("borrar")
        for b, al_pulsar in ((self.copiar, self.pulsar_copiar), (self.en_carpeta, self.pulsar_en_carpeta),
                             (self.borrar, self.pulsar_borrar)):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(al_pulsar)
            fila.addWidget(b)
        vp.addLayout(fila)
        # Ranked: sus jugadores y el gráfico de la partida.
        self.cuerpo_ranked = QWidget()
        lr = QVBoxLayout(self.cuerpo_ranked)
        lr.setContentsMargins(0, 0, 0, 0)
        lr.setSpacing(12)
        self.jugadores = TablaJugadores()
        lr.addWidget(self.jugadores)
        self.grafico_partida = GraficoPartida(self._marcar)
        lr.addWidget(self.grafico_partida)
        self.comparativa = ComparativaPartida()
        lr.addWidget(self.comparativa)
        lr.addStretch(1)
        self.desplaza_ranked = desplazable(self.cuerpo_ranked)
        vp.addWidget(self.desplaza_ranked, 1)
        # Práctica: el resto.
        self.cuerpo_practica = QWidget()
        vp_practica = vp
        vp = QVBoxLayout(self.cuerpo_practica)
        vp.setContentsMargins(0, 0, 0, 0)
        vp.setSpacing(12)
        vp_practica.addWidget(self.cuerpo_practica, 1)
        # La partida que acaba de terminar, en una línea.
        self.aviso = etiqueta("", 10, QFont.Weight.DemiBold, BIEN)
        self.aviso.setWordWrap(True)
        self.aviso.setStyleSheet(f"color: {BIEN.name()}; background: {_rgba(BIEN, 26)}; "
                                 f"border-left: 2px solid {BIEN.name()}; padding: 8px 12px;")
        vp.addWidget(self.aviso)
        self.fichas = FilaFichas()
        vp.addWidget(self.fichas)
        self.grafico = Grafico(self.elegir)
        self.grafico.setFixedHeight(190)
        vp.addWidget(self.grafico)
        detalle = Panel()
        ld = QVBoxLayout(detalle)
        ld.setContentsMargins(12, 10, 6, 8)
        ld.addLayout(con_info(etiqueta(tx("hi_paso_a_paso"), 10.5, QFont.Weight.Bold), InfoPunto(tx("hi_pasos_nota"))))
        self.pasos = TablaPasos()
        ld.addWidget(desplazable(self.pasos), 1)
        vp.addWidget(detalle, 1)
        cuerpo.addWidget(self.vista_partida, 1)

        raiz.addWidget(self.contenido, 1)

    # Datos.
    def abrir(self, seleccion: str | None = None, fin_de_partida: bool = False):
        self.historial.cargar()
        self.fin_de_partida = fin_de_partida
        self.elegir(seleccion)

    def filtrar(self, guia: str | None):
        """Solo las prácticas de una guía (None = todas las partidas)."""
        self.tipo = PRACTICA if guia else None
        self.filtro = guia
        self.refrescar()

    def filtrar_tipo(self, tipo: str | None):
        """Solo las ranked, solo las prácticas o todas (None)."""
        self.tipo, self.filtro = tipo, None
        self.refrescar()

    def buscar(self, id_: str | None) -> dict | None:
        return self.historial.buscar(id_) or next((r for r in self.ranked if r["id"] == id_), None)

    def elegir(self, id_: str | None):
        self.seleccion = id_
        reg = self.buscar(id_)
        if reg and not self._se_ve(reg):
            self.tipo, self.filtro = None, None  # la partida pedida no está en el filtro elegido
        self.refrescar()

    def _se_ve(self, reg: dict) -> bool:
        if es_ranked(reg):
            return self.tipo in (None, RANKED)
        return self.tipo != RANKED and self.filtro in (None, reg["guia"])

    def yo(self) -> int | None:
        return self.perfil() or R.perfil_comun(self.ranked)

    # Ranked: se leen en otro hilo (la primera vez puede tardar unos segundos).
    def pedir_ranked(self):
        if self._leyendo_ranked or time.monotonic() - self._ranked_leidas_en < RELEER_RANKED:
            return
        if repeticiones.carpeta() is None:
            self.ranked = []
            return
        self._leyendo_ranked = True
        self._ranked_leidas_en = time.monotonic()
        perfil = self.perfil()

        def trabajo():
            try:
                lista = R.leer()
                self.ranked_leidas.emit(copy.deepcopy(lista))  # ya se pueden ver, sin esperar a la API
                if not R.completar(lista, perfil or R.perfil_comun(lista)):  # resultado y elo, de la API
                    return
            except Exception:  # noqa: BLE001 - un archivo raro no debe tumbar el historial
                lista = None
            self.ranked_leidas.emit(lista)
        threading.Thread(target=trabajo, daemon=True).start()

    @property
    def esperando_ranked(self) -> bool:
        """Primera lectura de las repeticiones en marcha: aún no se sabe si hay ranked."""
        return self._leyendo_ranked and not self.ranked

    def _poner_ranked(self, lista):
        self._leyendo_ranked = False
        if lista is None or lista == self.ranked:
            return
        self.ranked = lista
        self.refrescar()

    def pulsar_borrar(self):
        if self.seleccion is None or es_ranked(self.buscar(self.seleccion)):
            return
        if self.borrar.property("confirmar"):
            self.historial.quitar(self.seleccion)
            self.historial.guardar()
            self.seleccion = None
            self.refrescar()
        else:
            self.borrar.setText(tx("hi_borrar_confirmar"))
            self.borrar.setProperty("confirmar", True)
            self.borrar.style().polish(self.borrar)

    def pulsar_en_carpeta(self):
        if self.repeticion is not None:
            self.mostrar_en_carpeta(self.repeticion)

    def pulsar_copiar(self):
        """Copia el nombre de la repetición (sin la extensión), el que se ve en el juego."""
        if self.repeticion is None:
            return
        QGuiApplication.clipboard().setText(Path(self.repeticion).stem)
        self.copiar.setText(tx("hi_copiado"))
        QTimer.singleShot(1500, lambda: self.copiar.setText(tx("hi_copiar")))

    def _poner_repeticion(self, sel: dict):
        if es_ranked(sel):
            carpeta = repeticiones.carpeta()
            ruta = carpeta / sel["id"] if carpeta else None
            self.repeticion = ruta if ruta is not None and ruta.is_file() else None
        else:
            antes = sel.get("repeticion")
            self.repeticion = repeticiones.de_registro(sel)
            if sel.get("repeticion") != antes:
                self.historial.guardar()
        hay = self.repeticion is not None
        for b, consejo in ((self.en_carpeta, ""), (self.copiar, tx("hi_copiar_nota"))):
            b.setEnabled(hay)
            b.setToolTip(consejo if hay else tx("hi_sin_repeticion"))
        self.copiar.setText(tx("hi_copiar"))

    def _reiniciar_borrar(self):
        self.borrar.setText(tx("hi_borrar"))
        self.borrar.setProperty("confirmar", False)
        self.borrar.style().polish(self.borrar)

    def _pintar_filtros(self, guias: list[tuple[str, int]]):
        """Todas, Ranked y Práctica (si hay ranked) y una por guía (si hay varias)."""
        hay_ranked = bool(self.ranked)
        practicas = sum(n for _, n in guias)
        botones: list[tuple[str, int, object, bool]] = [
            (tx("hi_todas"), practicas + len(self.ranked), lambda: self.filtrar_tipo(None),
             self.tipo is None and self.filtro is None)]
        if hay_ranked:
            botones.append((tx("hi_ranked"), len(self.ranked), lambda: self.filtrar_tipo(RANKED), self.tipo == RANKED))
            botones.append((tx("hi_practica"), practicas, lambda: self.filtrar_tipo(PRACTICA),
                            self.tipo == PRACTICA and self.filtro is None))
        if len(guias) > 1 and self.tipo != RANKED:
            for nombre, n in guias:
                botones.append((nombre, n, lambda x=nombre: self.filtrar(x), self.filtro == nombre))
        self.barra_filtros.setVisible(len(botones) > 1)
        firma = tuple((t, n, marcado) for t, n, _, marcado in botones)
        if firma == self._firma_filtros:
            return
        self._firma_filtros = firma
        for b in self.grupo.buttons():
            self.grupo.removeButton(b)
            b.setParent(None)
            b.deleteLater()
        while self.filtros.count():
            self.filtros.takeAt(0)
        for k, (rotulo, n, al_pulsar, marcado) in enumerate(botones):
            if hay_ranked and k == 3:
                self.filtros.addSpacing(10)  # las guías, aparte
            b = QPushButton(f"{rotulo}   {n}")
            b.setObjectName("filtro")
            b.setCheckable(True)
            b.setChecked(marcado)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, f=al_pulsar: f())
            self.grupo.addButton(b)
            self.filtros.addWidget(b)
        self.filtros.addStretch(1)

    def refrescar(self):
        self.pedir_ranked()
        self._reiniciar_borrar()
        guias = self.historial.guias()
        if self.filtro not in dict(guias):
            self.filtro = None
        if self.tipo == RANKED and not self.ranked:
            self.tipo = None
        sel = self.buscar(self.seleccion)
        if sel and not self._se_ve(sel):
            sel = None
        self.seleccion = sel["id"] if sel else None
        practicas = self.historial.de_guia(self.filtro) if self.tipo != RANKED else []
        ranked = self.ranked if self.tipo in (None, RANKED) else []
        visibles = sorted(practicas + ranked, key=lambda r: r["fecha"])
        hay = bool(visibles)
        self.vacio.setVisible(not hay)
        self.contenido.setVisible(hay)
        self._pintar_filtros(guias)
        if not hay:
            return
        yo = self.yo()
        marcas = {}
        for nombre, _ in guias:
            de_la_guia = self.historial.de_guia(nombre)
            res = resumen_hito(de_la_guia, principal(de_la_guia[-1]))
            marcas[nombre] = (res["media"], res["mejor"])
        self.resumen.poner(sel is None, len(visibles))
        self.lista.poner(list(reversed(visibles)), self.seleccion, marcas, self.filtro is None and len(guias) > 1, yo)
        # Sin partida elegida y sin prácticas a la vista: el resumen de las ranked.
        solo_ranked = sel is None and not practicas
        # La guía del panel de la derecha: la de la partida elegida, la filtrada o la única que hay.
        if sel is not None:
            guia = None if es_ranked(sel) else sel["guia"]
        else:
            guia = self.filtro or (guias[0][0] if len(guias) == 1 else None)
        self.vista_ranked.setVisible(solo_ranked)
        self.vista_guias.setVisible(sel is None and not solo_ranked and guia is None)
        self.vista_general.setVisible(sel is None and not solo_ranked and guia is not None)
        self.vista_partida.setVisible(sel is not None)
        if solo_ranked:
            self._pintar_resumen_ranked(ranked, yo)
            return
        if sel is not None and es_ranked(sel):
            self._pintar_ranked(sel, yo)
            return
        if guia is None:
            self.tabla_guias.poner(self.historial)
            return
        regs = self.historial.de_guia(guia)
        claves = vista(regs[-1])["hitos"]
        nombres = [nombre_hito(regs[-1], k) for k in claves]
        if sel is None:
            self.fichas_general.preparar(claves, nombres)
            self._pintar_general(regs)
        else:
            self.cuerpo_ranked.hide()
            self.desplaza_ranked.hide()
            self.resultado_detalle.hide()
            self.cuerpo_practica.show()
            self.borrar.show()
            self.fichas.preparar(claves, nombres)
            self._pintar_partida(regs, sel, len(guias) > 1)

    def _pintar_resumen_ranked(self, regs: list[dict], yo: int | None):
        n = len(regs)
        partes = [tx("hi_ranked_una") if n == 1 else tx("hi_ranked_partidas", n=n)]
        resultados = [r.get("resultado") for r in regs]
        if any(resultados):
            partes.append(tx("hi_balance", v=resultados.count("victoria"), d=resultados.count("derrota")).upper())
        ultimo = next((par for r in reversed(regs) if (par := R.elo_de(r, yo))), None)
        if ultimo:
            partes.append(tx("hi_elo_actual", elo=ultimo[1]))
        self.rotulo_ranked.setText("  ·  ".join(partes))
        mias = [R.yo_en(r, yo) for r in regs]
        self.conteo_civs.poner([nombre_civ(j["civ"]) for j in mias if j])
        self.conteo_mapas.poner([mapa_corto(r["mapa"]) for r in regs])
        self.conteo_rivales.poner([j["nombre"] for r in regs for j in R.rivales(r, yo)])

    def _pintar_ranked(self, sel: dict, yo: int | None):
        self.aviso.hide()
        self.cuerpo_practica.hide()
        self.cuerpo_ranked.show()
        self.desplaza_ranked.show()
        self.borrar.hide()
        self.titulo_detalle.setText(f"{fecha_corta(sel['fecha'])} · {mapa_corto(sel['mapa'])}")
        resultado = sel.get("resultado")
        c = BIEN if resultado == "victoria" else ATENCION
        self.resultado_detalle.setText(tx(f"hi_{resultado}") if resultado else "")
        self.resultado_detalle.setStyleSheet(f"color: {c.name()}; background: {_rgba(c, 26)}; "
                                             f"border: 1px solid {_rgba(c, 90)}; border-radius: 2px; padding: 2px 8px;")
        self.resultado_detalle.setVisible(bool(resultado))
        self._poner_repeticion(sel)
        self.jugadores.poner(sel, yo)
        self._pintar_analisis(sel, yo)

    # Ranked: lo que pasó en la partida, de su repetición (se lee en otro hilo).
    def _pintar_analisis(self, sel: dict, yo: int | None):
        id_ = sel["id"]
        if id_ not in self.analisis:
            self._pedir_analisis(id_)
        analisis = self.analisis.get(id_)
        titulo_ = R.titulo(sel)
        if analisis:
            titulo_ += f"  ·  {reloj(analisis['duracion'])}"
        self.guia_detalle.setText(titulo_)
        jugadores = jugadores_analisis(sel, analisis, yo)
        mensaje = tx("hi_leyendo") if id_ not in self.analisis else tx("hi_sin_analisis")
        self.grafico_partida.poner(analisis, jugadores, mensaje)
        self.comparativa.poner(analisis, jugadores)
        self.comparativa.setVisible(bool(analisis) and len(jugadores) >= 2)

    def _marcar(self, t: float | None):
        """Clic en el gráfico de la partida: la comparación, hasta ese momento."""
        self.comparativa.marcar(t)

    def _pedir_analisis(self, id_: str):
        carpeta = repeticiones.carpeta()
        if id_ in self._analizando:
            return
        if carpeta is None or not (carpeta / id_).is_file():
            self.analisis[id_] = None
            return
        self._analizando.add(id_)

        def trabajo():
            try:
                resultado = A.analizar(carpeta / id_)
            except Exception:  # noqa: BLE001 - una repetición rara no debe tumbar el historial
                resultado = None
            self.analisis_leido.emit(id_, resultado)
        threading.Thread(target=trabajo, daemon=True).start()

    def _poner_analisis(self, id_: str, analisis):
        self._analizando.discard(id_)
        self.analisis[id_] = analisis
        sel = self.buscar(self.seleccion)
        if sel is not None and sel["id"] == id_ and self.vista_partida.isVisibleTo(self):
            self._pintar_analisis(sel, self.yo())

    def _pintar_general(self, regs: list[dict]):
        n = min(len(regs), VENTANA_MEDIA)
        self.rotulo_medias.setText(tx("hi_medias", n=n) if n > 1 else tx("hi_medias_una"))
        for clave, ficha in self.fichas_general.items():
            res = resumen_hito(regs, clave)
            ficha.poner(res["media"], res["media_anterior"], "",
                        tx("hi_mejor", hora=reloj(res["mejor"])) if res["mejor"] is not None else "")
        self.grafico_general.poner(regs[-PARTIDAS_GRAFICO:], None)
        self.debiles.poner(puntos_debiles(regs), len(regs))

    def _pintar_partida(self, regs: list[dict], sel: dict, con_guia: bool):
        # La partida que acaba de terminar: su tiempo y cómo queda frente a las anteriores.
        if self.fin_de_partida and sel is regs[-1]:
            valor = valor_principal(sel)
            if valor is not None:
                partes = [tx("hi_hito_a_las", hito=nombre_hito(sel, principal(sel)), hora=reloj(valor)),
                          comparacion_final(self.historial, sel).rstrip(".")]
            else:
                partes = [tx("hi_hasta_paso", n=pasos_hechos(sel), total=len(sel["pasos"]))]
            self.aviso.setText(" · ".join(x for x in partes if x))
            self.aviso.show()
        else:
            self.aviso.hide()

        self.titulo_detalle.setText(f"{fecha_corta(sel['fecha'])} · {mapa_corto(sel['mapa'])}")
        self.guia_detalle.setText(sel["guia"] if con_guia else "")
        self._poner_repeticion(sel)
        for clave, ficha in self.fichas.items():
            res = resumen_hito(regs, clave, excluir=sel["id"])
            pie = []  # si no cabe entero, la ficha deja la última parte (la media)
            if sel["referencias"].get(clave) is not None:
                pie.append(tx("hi_ref", hora=reloj(sel["referencias"][clave])))
            if res["media"] is not None:
                pie.append(tx("hi_media_de", hora=reloj(res["media"])))
            ficha.poner(sel["hitos"].get(clave), res["media"], "", " · ".join(pie))
        # El gráfico muestra la ventana de partidas que incluye la elegida.
        i = next(k for k, r in enumerate(regs) if r["id"] == sel["id"])
        inicio = min(max(0, len(regs) - PARTIDAS_GRAFICO), i)
        self.grafico.poner(regs[inicio:inicio + PARTIDAS_GRAFICO], sel["id"])
        self.pasos.poner(sel)


# --- Ventana flotante ----------------------------------------------------------


class VentanaHistorial(QWidget):
    """El historial encima del juego, sin quitarle el foco: solo en el menú principal del
    juego (nunca durante una partida); se abre solo al volver de una partida de guía.
    Fuera del juego no se ve: ahí el historial está en el panel."""

    ANCHO, ALTO = 1140, 800

    def __init__(self, historial: Historial, al_cerrar, perfil=lambda: None):
        super().__init__()
        self.historial = historial
        self.setWindowFlags(BANDERAS_CLIC)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setStyleSheet(ESTILO)
        self.setWindowTitle(tx("hi_titulo"))

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(MARGEN + 24, MARGEN + 18, MARGEN + 24, MARGEN + 22)
        raiz.setSpacing(14)

        cab = QHBoxLayout()
        nombre = QLabel(tx("hi_titulo"))
        nombre.setFont(titulo(15, 0.5))
        cab.addWidget(nombre, 1)
        cerrar = QPushButton("✕")
        cerrar.setObjectName("cerrar")
        cerrar.setCursor(Qt.CursorShape.PointingHandCursor)
        cerrar.clicked.connect(al_cerrar)
        cab.addWidget(cerrar)
        raiz.addLayout(cab)

        self.cuerpo = ContenidoHistorial(historial, perfil)
        raiz.addWidget(self.cuerpo, 1)

    # La lista, las vistas, elegir(), pulsar_borrar()... son del contenido.
    seleccion = property(lambda self: self.cuerpo.seleccion)
    vacio = property(lambda self: self.cuerpo.vacio)
    aviso = property(lambda self: self.cuerpo.aviso)
    lista = property(lambda self: self.cuerpo.lista)
    resumen = property(lambda self: self.cuerpo.resumen)
    vista_general = property(lambda self: self.cuerpo.vista_general)
    vista_partida = property(lambda self: self.cuerpo.vista_partida)

    def elegir(self, id_: str | None):
        self.cuerpo.elegir(id_)

    def pulsar_borrar(self):
        self.cuerpo.pulsar_borrar()

    def abrir(self, seleccion: str | None = None, fin_de_partida: bool = False):
        self.cuerpo.abrir(seleccion, fin_de_partida)
        self.recolocar()

    # Ventana.
    def recolocar(self):
        pantalla = (self.screen() or QGuiApplication.primaryScreen()).geometry()
        ancho = min(self.ANCHO, int(pantalla.width() * 0.92)) + 2 * MARGEN
        alto = min(self.ALTO, int(pantalla.height() * 0.9)) + 2 * MARGEN
        self.setGeometry(pantalla.x() + (pantalla.width() - ancho) // 2,
                         pantalla.y() + (pantalla.height() - alto) // 2, ancho, alto)

    def paintEvent(self, _):
        p = pintor(self)
        tarjeta = QRectF(MARGEN, MARGEN, self.width() - 2 * MARGEN, self.height() - 2 * MARGEN)
        for i in range(10, 0, -1):
            path = QPainterPath()
            path.addRoundedRect(tarjeta.adjusted(-i, -i + 3, i, i + 3), 18 + i, 18 + i)
            p.fillPath(path, QColor(0, 0, 0, int(5 * (11 - i) / 3)))
        caja(p, tarjeta, 8, FONDO, BORDE)
        p.end()
