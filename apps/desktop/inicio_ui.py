"""Piezas del Inicio del panel: la evolución del elo, el balance por mapa o civilización
y los puntos de las últimas partidas. Los datos los saca clasificatorias.py."""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QFont, QFontMetricsF, QPainter, QPen
from PySide6.QtWidgets import QWidget

import clasificatorias as R
from estilo import BIEN, MAL, PISTA, color, fuente
from estilo import ORO as ACENTO
from estilo import P_APAGADO as APAGADO
from estilo import P_BORDE as BORDE
from estilo import P_FONDO as FONDO
from estilo import P_SECUNDARIO as SECUNDARIO
from estilo import P_TARJETA as TARJETA
from estilo import P_TEXTO as TEXTO
from historial_ui import (DER, RADIO, InfoPunto, caja, cambio_elo, fecha_corta, junto_a, mapa_corto, nombre_civ,
                          pintor, resumen_rivales, texto)
from textos import t

PARTIDAS_ELO = 30  # las que entran en el gráfico


def pintar_forma(p: QPainter, x: float, cy: float, ultimas: list[int], radio: float = 4.0):
    """Un punto por partida, de la más antigua a la última: verde victoria, rojo derrota."""
    p.setPen(Qt.PenStyle.NoPen)
    for k, res in enumerate(ultimas):
        p.setBrush(BIEN if res == 1 else MAL)
        p.drawEllipse(QPointF(x + radio + k * (2 * radio + 5), cy), radio, radio)


def escala_elo(valores: list[int]) -> tuple[int, int, int]:
    """(mínimo, máximo, paso) del eje: números redondos y como mucho 4 tramos."""
    lo, hi = min(valores), max(valores)
    for paso in (10, 20, 50, 100, 200, 500, 1000):
        abajo, arriba = lo // paso * paso, -(-hi // paso) * paso
        if arriba == abajo:
            arriba += paso
        if (arriba - abajo) / paso <= 4:
            break
    return abajo, arriba, paso


class GraficoElo(QWidget):
    """El elo tras cada partida (las últimas PARTIDAS_ELO). Al pulsar un punto se abre la partida."""

    def __init__(self, al_elegir):
        super().__init__()
        self.al_elegir = al_elegir
        self.puntos: list[tuple[dict, int]] = []  # (partida, elo al acabar)
        self.yo: int | None = None
        self.encima: int | None = None
        self.setMouseTracking(True)
        self.setFixedHeight(214)

    def poner(self, registros: list[dict], yo: int | None):
        puntos = [(r, par[1]) for r in registros if (par := R.elo_de(r, yo))][-PARTIDAS_ELO:]
        if puntos != self.puntos:
            self.encima = None
        self.puntos, self.yo = puntos, yo
        self.update()

    def _zona(self) -> QRectF:
        return QRectF(52, 46, self.width() - 52 - 54, self.height() - 46 - 32)

    def _x(self, i: int, z: QRectF) -> float:
        n = len(self.puntos)
        return z.center().x() if n == 1 else z.left() + z.width() * i / (n - 1)

    def paintEvent(self, _):
        p = pintor(self)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        caja(p, r, RADIO, TARJETA, BORDE)
        texto(p, QRectF(16, 10, 300, 20), t("evolucion_elo"), fuente(10.5, QFont.Weight.Bold), TEXTO)
        if not self.puntos:
            texto(p, QRectF(16, 42, 100, 20), "—", fuente(9.5, QFont.Weight.Medium), APAGADO)
            p.end()
            return
        z = self._zona()
        lo, hi, paso = escala_elo([v for _, v in self.puntos])

        def y(v: int) -> float:
            return z.bottom() - (v - lo) / (hi - lo) * z.height()

        f_eje = fuente(7.5, QFont.Weight.Medium)
        for v in range(lo, hi + 1, paso):
            p.setPen(QPen(color(TEXTO, 16), 1))
            p.drawLine(QPointF(z.left(), y(v)), QPointF(z.right(), y(v)))
            texto(p, QRectF(0, y(v) - 8, z.left() - 10, 16), str(v), f_eje, APAGADO, DER)
        centros = [QPointF(self._x(i, z), y(v)) for i, (_, v) in enumerate(self.puntos)]
        if self.encima is not None:
            x = centros[self.encima].x()
            p.setPen(QPen(color(TEXTO, 60), 1))
            p.drawLine(QPointF(x, z.top()), QPointF(x, z.bottom()))
        p.setPen(QPen(ACENTO, 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPolyline(centros)
        for i, c in enumerate(centros):
            p.setPen(QPen(TARJETA, 2))
            p.setBrush(ACENTO)
            radio = 5.5 if i == self.encima else 4
            p.drawEllipse(c, radio, radio)
        texto(p, QRectF(centros[-1].x() + 9, centros[-1].y() - 8, 44, 16), str(self.puntos[-1][1]),
              fuente(8.5, QFont.Weight.Bold), TEXTO)
        # Eje x: primera y última fecha.
        texto(p, QRectF(z.left(), z.bottom() + 8, 80, 16), fecha_corta(self.puntos[0][0]["fecha"])[:6], f_eje, APAGADO)
        if len(self.puntos) > 1:
            texto(p, QRectF(z.right() - 80, z.bottom() + 8, 80, 16), fecha_corta(self.puntos[-1][0]["fecha"])[:6],
                  f_eje, APAGADO, DER)
        if self.encima is not None:
            self._pintar_consejo(p, r, z, centros[self.encima].x())
        p.end()

    def _pintar_consejo(self, p: QPainter, r: QRectF, z: QRectF, x: float):
        """La partida bajo el ratón: fecha y mapa, civilización y rivales, elo y cambio."""
        reg, elo = self.puntos[self.encima]
        j = R.yo_en(reg, self.yo)
        f_cab, f_lin = fuente(8.5, QFont.Weight.DemiBold), fuente(8.5, QFont.Weight.Medium)
        cabecera = f"{fecha_corta(reg['fecha'])} · {mapa_corto(reg['mapa'])}"
        detalle = " ".join(s for s in (nombre_civ(j["civ"]) if j else "", resumen_rivales(reg, self.yo)) if s)
        ancho = min(260, max(QFontMetricsF(f_cab).horizontalAdvance(cabecera),
                             QFontMetricsF(f_lin).horizontalAdvance(detalle)) + 24)
        bx = x + 12 if x + 12 + ancho < r.right() else x - 12 - ancho
        caja(p, QRectF(bx, z.top(), ancho, 67), 4, color(FONDO, 250), color(ACENTO, 90))
        texto(p, QRectF(bx + 10, z.top() + 8, ancho - 20, 17), cabecera, f_cab, TEXTO)
        texto(p, QRectF(bx + 10, z.top() + 25, ancho - 20, 17), detalle, f_lin, SECUNDARIO)
        texto(p, QRectF(bx + 10, z.top() + 42, 40, 17), str(elo), f_cab, TEXTO)
        dif, c = cambio_elo(reg, self.yo)
        texto(p, QRectF(bx + 46, z.top() + 42, 50, 17), dif, f_cab, c)

    def _indice(self, x: float) -> int | None:
        if not self.puntos:
            return None
        z = self._zona()
        i = min(range(len(self.puntos)), key=lambda k: abs(self._x(k, z) - x))
        return i if abs(self._x(i, z) - x) < 24 else None

    def mouseMoveEvent(self, e):
        i = self._indice(e.position().x())
        if i != self.encima:
            self.encima = i
            self.setCursor(Qt.CursorShape.ArrowCursor if i is None else Qt.CursorShape.PointingHandCursor)
            self.update()

    def leaveEvent(self, _):
        self.encima = None
        self.update()

    def mousePressEvent(self, e):
        i = self._indice(e.position().x())
        if i is not None and e.button() == Qt.MouseButton.LeftButton:
            self.al_elegir(self.puntos[i][0])


class Balance(QWidget):
    """Victorias y derrotas por mapa o civilización (lo más jugado primero): la barra y el
    porcentaje son las victorias."""

    FILAS = 5

    def __init__(self, clave_titulo: str):
        super().__init__()
        self.clave_titulo = clave_titulo
        self.filas: list[tuple[str, int, int]] = []
        self.setFixedHeight(50 + 31 * self.FILAS)
        self.info = InfoPunto(t("balance_nota"), self)
        junto_a(self.info, 16, t(clave_titulo), fuente(10.5, QFont.Weight.Bold))

    def poner(self, filas: list[tuple[str, int, int]]):
        self.filas = filas[:self.FILAS]
        self.update()

    def paintEvent(self, _):
        p = pintor(self)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        caja(p, r, RADIO, TARJETA, BORDE)
        w = r.width() - 32
        texto(p, QRectF(16, 10, w, 20), t(self.clave_titulo), fuente(10.5, QFont.Weight.Bold), TEXTO)
        if not self.filas:
            texto(p, QRectF(16, 42, w, 20), "—", fuente(9.5, QFont.Weight.Medium), APAGADO)
        y = 42
        for nombre, v, d in self.filas:
            parte = v / (v + d)
            texto(p, QRectF(16, y, w - 150, 18), nombre, fuente(9, QFont.Weight.Medium), SECUNDARIO)
            texto(p, QRectF(16, y, w - 48, 18), t("hi_balance", v=v, d=d), fuente(8.5, QFont.Weight.Medium), APAGADO,
                  DER)
            texto(p, QRectF(16, y, w, 18), f"{round(100 * parte)}%", fuente(9, QFont.Weight.Bold), TEXTO, DER)
            caja(p, QRectF(16, y + 21, w, 4), 2, PISTA)
            if v:
                caja(p, QRectF(16, y + 21, max(4, w * parte), 4), 2, ACENTO)
            y += 31
        p.end()
