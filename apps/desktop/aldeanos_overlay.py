"""Calculadora de aldeanos en la partida clasificatoria: una pestaña pegada al borde,
debajo de Match Info, que se despliega en un panel (lo que calcula, en
aldeanos_partida.py).

- Plegada: el icono del aldeano y cuántos hacen falta en total.
- Desplegada: los aldeanos de cada recurso (con su icono del juego), las unidades
  elegidas con cuántos edificios las producen (− y +) y, debajo, la grilla con las
  unidades de la civilización para añadir o quitar.
- Al pasar el ratón: el detalle (forma de recoger, bonus y mejoras aplicadas).

Las dos ventanas reciben clics sin quitarle el foco al juego. Qué se ve y dónde lo
decide el overlay (overlay.py); empieza plegada en cada partida.

    py aldeanos_overlay.py --demo   el panel con una partida inventada
"""

import math
import sys
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QGuiApplication, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QToolTip, QWidget

sys.path.insert(0, str(Path(__file__).resolve().parent))
import aldeanos as A  # noqa: E402
import aldeanos_datos as D  # noqa: E402
import aldeanos_partida as P  # noqa: E402
import civilizaciones  # noqa: E402
import iconos_juego  # noqa: E402
import textos  # noqa: E402
from estilo import (ACENTO, APAGADO, BANDERAS_CLIC, BORDE, FONDO, SECUNDARIO, TEXTO, color, fuente)  # noqa: E402
from textos import t  # noqa: E402

MARGEN = 10          # sombra alrededor (como Match Info)
ANCHO = 236          # el de Match Info, para que queden alineados
LADO = 12
PAD = 7
CABECERA = 22
RECURSOS = 30
FILA = 26
ANADIR = 24
CELDA = 26           # cada icono de la grilla (con su hueco)
RADIO = 8
PESTANA_ANCHO, PESTANA_ALTO = 72, 30
ICONOS_RECURSO = {r: f"icons/resource_{r}_transparent.png" for r in A.RECURSOS}
ICONO_ALDEANO = A.ruta_icono("villager")
IZQ = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
DER = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
CEN = Qt.AlignmentFlag.AlignCenter


def todos_los_iconos() -> set[str]:
    rutas = set(ICONOS_RECURSO.values()) | {ICONO_ALDEANO}
    rutas |= {A.ruta_icono(u) for u in D.UNIDADES}
    return rutas - {None}


def entero(v: float) -> int:
    """Aldeanos enteros: hacia arriba (con 0,3 de un recurso ya hace falta uno)."""
    return math.ceil(round(v, 3))


def total(r: P.Resultado) -> int | None:
    """La suma de lo que se ve en cada recurso (None sin unidades elegidas)."""
    return sum(entero(v) for v in r.total.values()) if r.lineas else None


def decimal(v: float) -> str:
    texto = f"{v:.1f}"
    return texto if textos.idioma() == "en" else texto.replace(".", ",")


def texto(p: QPainter, r: QRectF, cadena: str, f: QFont, c: QColor, alinear=IZQ) -> float:
    fm = QFontMetricsF(f)
    if fm.horizontalAdvance(cadena) > r.width():
        cadena = fm.elidedText(cadena, Qt.TextElideMode.ElideRight, r.width())
    p.setFont(f)
    p.setPen(c)
    p.drawText(r, int(alinear.value), cadena)
    return fm.horizontalAdvance(cadena)


def icono(p: QPainter, r: QRectF, ruta: str | None):
    img = iconos_juego.en_memoria(ruta)
    if img is None:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color(TEXTO, 16))
        p.drawRoundedRect(r, 3, 3)
        return
    p.drawImage(r, img)


def caja(w: float, h: float, derecha: bool) -> QPainterPath:
    """Esquinas redondeadas hacia el centro de la pantalla; el lado del borde, recto."""
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, w, h), RADIO, RADIO)
    recto = QPainterPath()
    recto.addRect(QRectF(w - RADIO if derecha else 0, 0, RADIO, h))
    return path.united(recto)


def sombra(p: QPainter, r: QRectF):
    for i in range(8, 0, -1):
        path = QPainterPath()
        path.addRoundedRect(r.adjusted(-i, -i + 2, i, i + 2), RADIO + i, RADIO + i)
        p.fillPath(path, QColor(0, 0, 0, int(5 * (9 - i) / 3)))


def chevron(p: QPainter, cx: float, cy: float, direccion: str, c: QColor, tam: float = 3.5):
    """direccion: izquierda, derecha, arriba o abajo."""
    p.setPen(QPen(c, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.setBrush(Qt.BrushStyle.NoBrush)
    d = {"derecha": (1, 0), "izquierda": (-1, 0), "abajo": (0, 1), "arriba": (0, -1)}[direccion]
    if d[1] == 0:
        dx = tam / 2 * d[0]
        p.drawPolyline([QPointF(cx - dx, cy - tam), QPointF(cx + dx, cy), QPointF(cx - dx, cy + tam)])
    else:
        dy = tam / 2 * d[1]
        p.drawPolyline([QPointF(cx - tam, cy - dy), QPointF(cx, cy + dy), QPointF(cx + tam, cy - dy)])


@dataclass
class Datos:
    """Lo que dibuja el panel (lo arma Calculadora.datos())."""
    civ: int
    edad: int
    resultado: P.Resultado
    grilla: list[str]
    grilla_abierta: bool
    derecha: bool = True
    elegidas: set[str] = field(default_factory=set)


# --- Detalle (consejos al pasar el ratón) ------------------------------------------------

def consejo_recurso(r: str, d: Datos) -> str:
    res = d.resultado
    forma = res.formas[r]
    return (f"{t('ald_' + r)}: {decimal(res.total[r])}\n"
            f"{A.nombre_ritmo(forma)} · {decimal(res.tabla.get(forma, 0) * 60)}/min")


def consejo_linea(linea: A.Linea, valores: dict[str, float]) -> str:
    coste, tiempo = A.coste_y_tiempo(linea)
    partes = [f"{A.nombre_unidad(linea.unidad)} ×{linea.cantidad}"]
    precio = " · ".join(f"{int(v)} {t('ald_' + r).lower()}" for r, v in coste.items() if v)
    partes.append(f"{precio} · {decimal(tiempo)} s")
    if linea.civ:
        partes.append(A.nombre_civ_unidad(linea.civ))
    mejoras = [A.nombre_mejora(m) for i, m in enumerate(D.UNIDADES[linea.unidad]["mejoras"]) if i in linea.mejoras]
    if mejoras:
        partes.append(", ".join(mejoras))
    partes.append("  ".join(f"{t('ald_' + r)} {decimal(v)}" for r, v in valores.items()))
    return "\n".join(partes)


def consejo_civ(d: Datos) -> str:
    civ = civilizaciones.nombre(d.civ, textos.idioma() == "en") or "?"
    eco = A.nombre_eco(d.resultado.eco)
    return t("ald_ov_adaptado", civ=civ, edad=t(f"ald_ov_edad{d.edad}"), eco=eco)


# --- Dibujo ----------------------------------------------------------------------------

def alto(d: Datos) -> int:
    h = PAD + CABECERA + RECURSOS + 6 + len(d.resultado.lineas) * FILA + ANADIR + PAD
    if d.grilla_abierta:
        h += math.ceil(len(d.grilla) / columnas()) * CELDA + 4
    return h


def columnas() -> int:
    return int((ANCHO - 2 * LADO + 2) // CELDA)


class PintorAldeanos:
    """Dibuja el panel desplegado y anota las zonas: las que se pulsan (acciones) y las
    que tienen consejo."""

    def __init__(self, p: QPainter, d: Datos, encima: QPointF | None = None):
        self.p = p
        self.d = d
        self.encima = encima
        self.acciones: list[tuple[QRectF, tuple]] = []
        self.consejos: list[tuple[QRectF, str]] = []

    def _sobre(self, r: QRectF) -> bool:
        return self.encima is not None and r.contains(self.encima)

    def _boton(self, r: QRectF, accion: tuple, signo: str):
        p = self.p
        sobre = self._sobre(r)
        p.setPen(QPen(color(TEXTO, 70 if sobre else 30), 1))
        p.setBrush(color(TEXTO, 30 if sobre else 10))
        p.drawRoundedRect(r, 4, 4)
        c = TEXTO if sobre else SECUNDARIO
        p.setPen(QPen(c, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        cx, cy = r.center().x(), r.center().y()
        p.drawLine(QPointF(cx - 3.5, cy), QPointF(cx + 3.5, cy))
        if signo == "+":
            p.drawLine(QPointF(cx, cy - 3.5), QPointF(cx, cy + 3.5))
        self.acciones.append((r, accion))

    def dibujar(self, w: float, h: float):
        p, d = self.p, self.d
        p.fillPath(caja(w, h, d.derecha), color(FONDO, 236))
        p.setPen(QPen(color(BORDE, 150), 1))
        p.drawPath(caja(w, h, d.derecha))
        y = self._cabecera(w, PAD)
        y = self._recursos(w, y)
        p.fillRect(QRectF(LADO, y + 2.5, w - 2 * LADO, 1), color(BORDE, 110))
        y += 6
        for linea, valores in zip(d.resultado.lineas, d.resultado.por_linea):
            self._fila(w, y, linea, valores)
            y += FILA
        y = self._anadir(w, y)
        if d.grilla_abierta:
            self._grilla(w, y + 2)

    def _cabecera(self, w: float, y: float) -> float:
        p, d = self.p, self.d
        f = fuente(7.5, QFont.Weight.Bold, 1.2)
        ancho_titulo = texto(p, QRectF(LADO, y, 90, CABECERA), t("ald_total").upper(), f, APAGADO)
        civ = civilizaciones.nombre(d.civ, textos.idioma() == "en")
        if civ:
            zona = QRectF(LADO + ancho_titulo + 6, y, w - 2 * LADO - ancho_titulo - 80, CABECERA)
            ancho_civ = texto(p, zona, f"· {civ}", fuente(7.5, QFont.Weight.DemiBold), SECUNDARIO)
            self.consejos.append((QRectF(zona.x(), y, ancho_civ, CABECERA), consejo_civ(d)))
        # Plegar: un chevron hacia el borde de la pantalla.
        boton = QRectF(w - LADO - 18, y + (CABECERA - 18) / 2, 18, 18)
        sobre = self._sobre(boton)
        if sobre:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(color(TEXTO, 26))
            p.drawEllipse(boton)
        chevron(p, boton.center().x(), boton.center().y(), "derecha" if d.derecha else "izquierda",
                TEXTO if sobre else SECUNDARIO)
        self.acciones.append((boton.adjusted(-3, -3, 3, 3), ("plegar",)))
        self.consejos.append((boton, t("ald_ov_plegar")))
        # Total: icono del aldeano y número.
        cadena = str(total(d.resultado) or 0)
        fb = fuente(10, QFont.Weight.Bold)
        wn = QFontMetricsF(fb).horizontalAdvance(cadena)
        fin = boton.left() - 8
        texto(p, QRectF(fin - wn - 2, y, wn + 2, CABECERA), cadena, fb, TEXTO, DER)
        icono(p, QRectF(fin - wn - 20, y + (CABECERA - 16) / 2, 16, 16), ICONO_ALDEANO)
        return y + CABECERA

    def _recursos(self, w: float, y: float) -> float:
        p, d = self.p, self.d
        col = (w - 2 * LADO) / 4
        fb = fuente(11, QFont.Weight.Bold)
        for k, r in enumerate(A.RECURSOS):
            zona = QRectF(LADO + k * col, y, col, RECURSOS)
            valor = d.resultado.total[r]
            n = entero(valor)
            icono(p, QRectF(zona.x(), y + (RECURSOS - 20) / 2, 20, 20), ICONOS_RECURSO[r])
            texto(p, QRectF(zona.x() + 24, y, col - 24, RECURSOS), str(n), fb, TEXTO if n else APAGADO)
            self.consejos.append((zona, consejo_recurso(r, d)))
        return y + RECURSOS

    def _fila(self, w: float, y: float, linea: A.Linea, valores: dict[str, float]):
        p = self.p
        icono(p, QRectF(LADO, y + (FILA - 20) / 2, 20, 20), A.ruta_icono(linea.unidad))
        mas = QRectF(w - LADO - 18, y + (FILA - 18) / 2, 18, 18)
        n_ancho = 20
        menos = QRectF(mas.left() - n_ancho - 18, mas.top(), 18, 18)
        self._boton(menos, ("menos", linea.unidad), "-")
        texto(p, QRectF(menos.right(), y, n_ancho, FILA), str(linea.cantidad), fuente(9, QFont.Weight.Bold), TEXTO, CEN)
        self._boton(mas, ("mas", linea.unidad), "+")
        x = LADO + 26
        cadena_ald = decimal(sum(valores.values()))
        f_ald = fuente(7.5, QFont.Weight.DemiBold)
        w_ald = QFontMetricsF(f_ald).horizontalAdvance(cadena_ald)
        libre = menos.left() - 8 - x
        w_nombre = texto(p, QRectF(x, y, libre - w_ald - 6, FILA), A.nombre_unidad(linea.unidad),
                         fuente(8.5, QFont.Weight.DemiBold), TEXTO)
        texto(p, QRectF(x + w_nombre + 6, y + 0.5, w_ald + 2, FILA), cadena_ald, f_ald, APAGADO)
        self.consejos.append((QRectF(LADO, y, menos.left() - LADO - 4, FILA), consejo_linea(linea, valores)))

    def _anadir(self, w: float, y: float) -> float:
        p, d = self.p, self.d
        zona = QRectF(LADO - 4, y + 2, w - 2 * LADO + 8, ANADIR - 4)
        sobre = self._sobre(zona)
        if sobre:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(color(TEXTO, 14))
            p.drawRoundedRect(zona, 4, 4)
        c = ACENTO if not sobre else color(ACENTO, 255).lighter(120)
        p.setPen(QPen(c, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        cx, cy = LADO + 6, y + ANADIR / 2
        p.drawLine(QPointF(cx - 4, cy), QPointF(cx + 4, cy))
        if not d.grilla_abierta:
            p.drawLine(QPointF(cx, cy - 4), QPointF(cx, cy + 4))
        texto(p, QRectF(LADO + 18, y, 140, ANADIR), t("ald_ov_unidades"), fuente(8.5, QFont.Weight.DemiBold), c)
        self.acciones.append((zona, ("grilla",)))
        return y + ANADIR

    def _grilla(self, w: float, y: float):
        p, d = self.p, self.d
        cols = columnas()
        x0 = LADO + ((w - 2 * LADO) - cols * CELDA + 2) / 2
        for i, u in enumerate(d.grilla):
            fila, col = divmod(i, cols)
            r = QRectF(x0 + col * CELDA, y + fila * CELDA, CELDA - 2, CELDA - 2)
            elegida = u in d.elegidas
            sobre = self._sobre(r)
            if elegida or sobre:
                p.setPen(QPen(ACENTO if elegida else color(TEXTO, 90), 1.4))
                p.setBrush(color(ACENTO, 50) if elegida else Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(r.adjusted(-0.5, -0.5, 0.5, 0.5), 4, 4)
            p.save()
            if not elegida and not sobre:
                p.setOpacity(0.82)
            icono(p, r.adjusted(2, 2, -2, -2), A.ruta_icono(u))
            p.restore()
            self.acciones.append((r, ("alternar", u)))
            self.consejos.append((r, A.nombre_unidad(u)))


def pintar_pestana(p: QPainter, total: int | None, derecha: bool, encima: bool):
    w, h = PESTANA_ANCHO, PESTANA_ALTO
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    path = caja(w, h, derecha)
    p.fillPath(path, QColor(22, 28, 38, 252) if encima else color(FONDO, 236))
    p.setPen(QPen(color(ACENTO, 140) if encima else color(BORDE, 150), 1))
    p.drawPath(path)
    tinta = TEXTO if encima else SECUNDARIO
    # El chevron, hacia dentro de la pantalla (lo que se despliega).
    cx = 11 if derecha else w - 11
    chevron(p, cx, h / 2, "izquierda" if derecha else "derecha", tinta)
    x = 22 if derecha else 8
    icono(p, QRectF(x, (h - 18) / 2, 18, 18), ICONO_ALDEANO)
    texto(p, QRectF(x + 22, 0, w - x - 26, h), "—" if total is None else str(total), fuente(10, QFont.Weight.Bold),
          TEXTO, IZQ)


# --- Ventanas ---------------------------------------------------------------------------

class _Ventana(QWidget):
    def __init__(self, al_pulsar):
        super().__init__()
        self.al_pulsar = al_pulsar
        self.setWindowFlags(BANDERAS_CLIC)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setMouseTracking(True)


class PestanaAldeanos(_Ventana):
    """La pestaña plegada: un clic la despliega."""

    def __init__(self, al_pulsar):
        super().__init__(al_pulsar)
        self.total: int | None = None
        self.derecha = True
        self.encima = False
        self.setFixedSize(PESTANA_ANCHO, PESTANA_ALTO)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(t("ald_ov_desplegar"))

    def poner(self, total: int | None, derecha: bool):
        if (total, derecha) != (self.total, self.derecha):
            self.total, self.derecha = total, derecha
            self.update()

    def enterEvent(self, _):
        self.encima = True
        self.update()

    def leaveEvent(self, _):
        self.encima = False
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.al_pulsar(("desplegar",))

    def paintEvent(self, _):
        p = QPainter(self)
        pintar_pestana(p, self.total, self.derecha, self.encima)
        p.end()


class PanelAldeanos(_Ventana):
    """El panel desplegado. al_pulsar recibe la acción de la zona pulsada."""

    def __init__(self, al_pulsar):
        super().__init__(al_pulsar)
        self.datos: Datos | None = None
        self.acciones: list[tuple[QRectF, tuple]] = []
        self.consejos: list[tuple[QRectF, str]] = []
        self.raton: QPointF | None = None
        self.setWindowTitle("AoE2C Aldeanos")

    def poner(self, datos: Datos):
        if datos == self.datos:
            return
        self.datos = datos
        tam = (ANCHO + 2 * MARGEN, alto(datos) + 2 * MARGEN)
        if (self.width(), self.height()) != tam:
            self.resize(*tam)
        self.update()

    def _zona(self, pos: QPointF, zonas):
        local = pos - QPointF(MARGEN, MARGEN)
        return next((v for r, v in zonas if r.contains(local)), None)

    def mouseMoveEvent(self, e):
        self.raton = QPointF(e.position()) - QPointF(MARGEN, MARGEN)
        accion = self._zona(QPointF(e.position()), self.acciones)
        self.setCursor(Qt.CursorShape.PointingHandCursor if accion else Qt.CursorShape.ArrowCursor)
        consejo = self._zona(QPointF(e.position()), self.consejos)
        if consejo:
            QToolTip.showText(e.globalPosition().toPoint() + QPoint(10, 14), consejo, self)
        else:
            QToolTip.hideText()
        self.update()

    def leaveEvent(self, _):
        self.raton = None
        QToolTip.hideText()
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            accion = self._zona(QPointF(e.position()), self.acciones)
            if accion:
                self.al_pulsar(accion)

    def pintar(self, p: QPainter):
        if self.datos is None:
            return
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        h = alto(self.datos)
        sombra(p, QRectF(MARGEN, MARGEN, ANCHO, h))
        p.translate(MARGEN, MARGEN)
        pintor = PintorAldeanos(p, self.datos, self.raton)
        pintor.dibujar(ANCHO, h)
        self.acciones, self.consejos = pintor.acciones, pintor.consejos

    def paintEvent(self, _):
        p = QPainter(self)
        self.pintar(p)
        p.end()

    def imagen(self) -> QImage:
        """El panel en una imagen (capturas y pruebas), sin abrir ninguna ventana."""
        h = alto(self.datos) if self.datos else 10
        img = QImage(ANCHO + 2 * MARGEN, h + 2 * MARGEN, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(Qt.GlobalColor.transparent)
        p = QPainter(img)
        self.pintar(p)
        p.end()
        return img


def imagen_pestana(total: int | None, derecha: bool = True) -> QImage:
    img = QImage(PESTANA_ANCHO, PESTANA_ALTO, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    pintar_pestana(p, total, derecha, False)
    p.end()
    return img


# --- Lo que une el overlay con las dos ventanas ----------------------------------------------

class Calculadora:
    """Pestaña, panel y seguimiento de la partida. El overlay llama a seguir() cada
    segundo, a mostrar() cada fotograma y a colocar() con el sitio que le toca."""

    def __init__(self, config: dict, guardar=lambda: None, juego=iconos_juego.juego):
        self.config = config
        self.guardar = guardar
        self.seguimiento = P.Seguimiento(juego=juego)
        self.abierta = False
        self.grilla_abierta = False
        self.pestana = PestanaAldeanos(self.pulsar)
        self.panel = PanelAldeanos(self.pulsar)
        self._iconos_pedidos = False
        self._iconos_listos = False
        self._iconos_puestos = False

    def seguir(self, ruta, cabecera, partida, perfil):
        self.seguimiento.seguir(ruta, cabecera, partida, perfil)
        if self.seguimiento.nueva:
            self.seguimiento.nueva = False
            self.abierta = self.grilla_abierta = False  # cada partida empieza plegada
        self.pedir_iconos()
        self.refrescar()

    def pedir_iconos(self):
        if self._iconos_pedidos:
            return
        self._iconos_pedidos = True
        pendientes = [r for r in todos_los_iconos() if not iconos_juego.leido(r)]

        def trabajo():
            for r in pendientes:
                iconos_juego.icono(r)
            self._iconos_listos = True
        P.en_hilo(trabajo)

    def datos(self) -> Datos:
        s = self.seguimiento.situacion()
        arbol = self.seguimiento.arbol
        lineas = P.lineas_de(self.config)
        resultado = P.calcular(lineas, s, arbol, P.elegidos_de(self.config))
        grilla = P.grilla(arbol)
        # Las elegidas siempre en la grilla (para poder quitarlas), aunque la civilización no las tenga.
        grilla += [l.unidad for l in lineas if l.unidad not in grilla]
        return Datos(s.civ, s.edad, resultado, grilla, self.grilla_abierta or not lineas, self.derecha,
                     {l.unidad for l in lineas})

    @property
    def derecha(self) -> bool:
        return self.config.get("match_lado", "derecha") != "izquierda"

    def refrescar(self):
        d = self.datos()
        self.pestana.poner(total(d.resultado), self.derecha)
        self.panel.poner(d)
        if self._iconos_listos and not self._iconos_puestos:
            self._iconos_puestos = True
            self.pestana.update()
            self.panel.update()

    def pulsar(self, accion: tuple):
        tipo = accion[0]
        if tipo == "desplegar":
            self.abierta = True
        elif tipo == "plegar":
            self.abierta = False
        elif tipo == "grilla":
            self.grilla_abierta = not self.grilla_abierta
        elif tipo in ("mas", "menos"):
            P.cambiar_cantidad(self.config, accion[1], 1 if tipo == "mas" else -1)
            self.guardar()
        elif tipo == "alternar":
            P.alternar(self.config, accion[1])
            self.guardar()
        self.refrescar()
        if self.al_cambiar:
            self.al_cambiar()

    al_cambiar = None  # lo pone el overlay: recolocar y mostrar la ventana que toque ya

    def colocar(self, y: int, pantalla):
        """y: el borde de arriba (debajo de Match Info). Las dos ventanas tocan el borde."""
        derecha = self.derecha
        for w, sombra_lado in ((self.pestana, 0), (self.panel, MARGEN)):
            x = pantalla.x() + pantalla.width() - w.width() + sombra_lado if derecha else pantalla.x() - sombra_lado
            yy = y - sombra_lado
            yy = max(pantalla.y() - sombra_lado, min(yy, pantalla.y() + pantalla.height() - w.height() + sombra_lado))
            if w.pos() != QPoint(x, yy):
                w.move(x, yy)


def main():
    """--demo: el panel con unidades inventadas, mayas en Feudal con carretilla."""
    from PySide6.QtWidgets import QApplication
    app = QApplication(sys.argv)
    config = {"aldeanos": {"lineas": [{"u": "archer", "n": 2}, {"u": "skirmisher", "n": 1}]}, "match_lado": "derecha"}
    calc = Calculadora(config)
    calc.seguimiento.civ, calc.seguimiento.equipo = 16, (16,)
    calc.seguimiento.arbol = __import__("arbol_civ").cargar(16, iconos_juego.juego())
    calc.abierta = True
    pantalla = QGuiApplication.primaryScreen().geometry()

    def mostrar():
        calc.refrescar()
        calc.pestana.setVisible(not calc.abierta)
        calc.panel.setVisible(calc.abierta)
        calc.colocar(int(pantalla.height() * 0.3), pantalla)

    calc.al_cambiar = mostrar
    calc.pedir_iconos()
    mostrar()
    from PySide6.QtCore import QTimer
    QTimer(calc.panel, interval=500, timeout=mostrar).start()
    calc.panel.contextMenuEvent = lambda e: app.quit()
    calc.pestana.contextMenuEvent = lambda e: app.quit()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
