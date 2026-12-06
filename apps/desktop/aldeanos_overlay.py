"""Calculadora de aldeanos en la partida clasificatoria: una pestaña pegada al borde,
debajo de Match Info, que se despliega en un panel (lo que calcula, en
aldeanos_partida.py).

- Plegada: el icono del aldeano, cuántos hacen falta en total y los de cada recurso
  (siempre a la vista, del ancho de Match Info).
- Desplegada: los aldeanos de cada recurso (con su icono del juego), las unidades
  elegidas con cuántos edificios las producen (− y +) y, debajo, el selector de
  unidades: una pestaña de favoritas y otra con todas las de la civilización por
  categorías plegables (una abierta a la vez), cada una con la grilla de sus iconos.
  Clic: la elige o la quita; clic derecho: favorita o no (config["aldeanos_favoritos"]).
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
from PySide6.QtGui import (QColor, QFont, QFontMetricsF, QGuiApplication, QImage, QPainter, QPainterPath, QPen,
                           QPolygonF)
from PySide6.QtWidgets import QToolTip, QWidget

sys.path.insert(0, str(Path(__file__).resolve().parent))
import aldeanos as A  # noqa: E402
import aldeanos_datos as D  # noqa: E402
import aldeanos_partida as P  # noqa: E402
import civilizaciones  # noqa: E402
import iconos_juego  # noqa: E402
import textos  # noqa: E402
from estilo import (ACENTO, APAGADO, ATENCION, BANDERAS_CLIC, BORDE, FONDO, SECUNDARIO, TEXTO, color,  # noqa: E402
                    fuente)
from textos import t  # noqa: E402

MARGEN = 10          # sombra alrededor (como Match Info)
ANCHO = 236          # el de Match Info, para que queden alineados
LADO = 12
PAD = 7
CABECERA = 22
RECURSOS = 30
FILA = 26
ANADIR = 24
PESTANAS = 26        # Favoritas | Todas
CATEGORIA = 24       # cabecera de cada categoría
CELDA = 26           # cada icono de la grilla (con su hueco)
SIN_FAVORITAS = 34
RADIO = 8
PESTANA_ANCHO, PESTANA_ALTO = ANCHO, 30  # plegada: del ancho de Match Info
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
    selector: bool                                  # abierto
    vista: str = "todas"                            # favoritas o todas
    categorias: list[tuple[int, list[str]]] = field(default_factory=list)  # (categoría, sus unidades)
    categoria: int | None = None                    # la desplegada
    favoritas: list[str] = field(default_factory=list)
    costes: dict[str, dict[str, int]] = field(default_factory=dict)  # coste de cada unidad visible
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


def consejo_unidad(u: str, d: Datos) -> str:
    coste = " · ".join(f"{v} {t('ald_' + r).lower()}" for r, v in d.costes.get(u, {}).items())
    return "\n".join(x for x in (A.nombre_unidad(u), coste, t("ald_ov_fila")) if x)


def consejo_civ(d: Datos) -> str:
    civ = civilizaciones.nombre(d.civ, textos.idioma() == "en") or "?"
    eco = A.nombre_eco(d.resultado.eco)
    return t("ald_ov_adaptado", civ=civ, edad=t(f"ald_ov_edad{d.edad}"), eco=eco)


# --- Dibujo ----------------------------------------------------------------------------

def ancho(_d: Datos | None = None) -> int:
    return ANCHO


def columnas() -> int:
    return int((ANCHO - 2 * LADO + 2) // CELDA)


def alto_grilla(n: int) -> int:
    return math.ceil(n / columnas()) * CELDA + 4 if n else 0


def visibles(d: Datos) -> list[str]:
    """Las unidades a la vista en el selector (las favoritas o las de la categoría abierta)."""
    if not d.selector:
        return []
    if d.vista == "favoritas":
        return list(d.favoritas)
    return next((us for k, us in d.categorias if k == d.categoria), [])


def alto(d: Datos) -> int:
    h = PAD + CABECERA + RECURSOS + 6 + len(d.resultado.lineas) * FILA + ANADIR + PAD
    if d.selector:
        h += 2 + PESTANAS + 4
        if d.vista == "favoritas":
            h += alto_grilla(len(d.favoritas)) if d.favoritas else SIN_FAVORITAS
        else:
            h += len(d.categorias) * CATEGORIA + alto_grilla(len(visibles(d)))
    return h


def estrella(p: QPainter, cx: float, cy: float, r: float, relleno: QColor | None, borde: QColor):
    puntos = []
    for i in range(10):
        radio = r if i % 2 == 0 else r * 0.45
        ang = math.radians(-90 + i * 36)
        puntos.append(QPointF(cx + radio * math.cos(ang), cy + radio * math.sin(ang)))
    p.setPen(QPen(borde, 1.1, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.setBrush(relleno if relleno is not None else Qt.BrushStyle.NoBrush)
    p.drawPolygon(QPolygonF(puntos))


class PintorAldeanos:
    """Dibuja el panel desplegado y anota las zonas: las que se pulsan (acciones) y las
    que tienen consejo."""

    def __init__(self, p: QPainter, d: Datos, encima: QPointF | None = None):
        self.p = p
        self.d = d
        self.encima = encima
        self.acciones: list[tuple[QRectF, tuple]] = []
        self.secundarias: list[tuple[QRectF, tuple]] = []  # clic derecho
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
        if d.selector:
            self._selector(w, y + 2)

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
        if not d.selector:
            p.drawLine(QPointF(cx, cy - 4), QPointF(cx, cy + 4))
        texto(p, QRectF(LADO + 18, y, 140, ANADIR), t("ald_ov_unidades"), fuente(8.5, QFont.Weight.DemiBold), c)
        self.acciones.append((zona, ("selector",)))
        return y + ANADIR

    def _selector(self, w: float, y: float):
        p, d = self.p, self.d
        # Pestañas: Favoritas | Todas.
        mitad = (w - 2 * LADO) / 2
        for k, (vista, nombre) in enumerate((("favoritas", t("ald_ov_favoritas")), ("todas", t("ald_ov_todas")))):
            zona = QRectF(LADO + k * mitad, y, mitad, PESTANAS)
            activa = d.vista == vista
            sobre = self._sobre(zona)
            c = TEXTO if activa or sobre else APAGADO
            f = fuente(8.5, QFont.Weight.Bold if activa else QFont.Weight.DemiBold)
            fm = QFontMetricsF(f)
            w_txt = fm.horizontalAdvance(nombre)
            x = zona.center().x() - w_txt / 2
            if vista == "favoritas":
                x += 7
                estrella(p, x - 9, zona.center().y(), 5, ATENCION if activa else None, ATENCION if activa else c)
            texto(p, QRectF(x, y, w_txt + 2, PESTANAS), nombre, f, c)
            p.fillRect(QRectF(zona.x(), y + PESTANAS - 2, zona.width(), 2 if activa else 1),
                       ACENTO if activa else color(BORDE, 110))
            self.acciones.append((zona, ("vista", vista)))
        y += PESTANAS + 4
        if d.vista == "favoritas":
            if not d.favoritas:
                texto(p, QRectF(LADO, y, w - 2 * LADO, SIN_FAVORITAS), t("ald_ov_sin_favoritas"),
                      fuente(8, QFont.Weight.Medium), APAGADO, CEN)
            self._grilla(w, y, d.favoritas)
            return
        for k, unidades in d.categorias:
            zona = QRectF(LADO - 4, y, w - 2 * LADO + 8, CATEGORIA)
            abierta = k == d.categoria
            sobre = self._sobre(zona)
            if sobre:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(color(TEXTO, 12))
                p.drawRoundedRect(zona, 4, 4)
            f = fuente(7.5, QFont.Weight.Bold, 1.2)
            w_nombre = texto(p, QRectF(LADO, y, w - 2 * LADO - 40, CATEGORIA), A.nombre_categoria(k).upper(), f,
                             TEXTO if abierta or sobre else SECUNDARIO)
            elegidas = sum(1 for u in unidades if u in d.elegidas)
            if elegidas:
                texto(p, QRectF(LADO + w_nombre + 6, y, 30, CATEGORIA), str(elegidas), fuente(7.5, QFont.Weight.Bold),
                      ACENTO)
            chevron(p, w - LADO - 5, y + CATEGORIA / 2, "abajo" if abierta else "derecha",
                    TEXTO if sobre else APAGADO, 3)
            self.acciones.append((zona, ("categoria", k)))
            y += CATEGORIA
            if abierta:
                y = self._grilla(w, y, unidades)

    def _grilla(self, w: float, y: float, unidades: list[str]) -> float:
        """Los iconos de esas unidades en grilla; la favorita lleva una estrella en la esquina."""
        p, d = self.p, self.d
        cols = columnas()
        x0 = LADO + ((w - 2 * LADO) - cols * CELDA + 2) / 2
        y += 2
        for i, u in enumerate(unidades):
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
            if u in d.favoritas and d.vista != "favoritas":
                estrella(p, r.left() + 4, r.top() + 4, 4, ATENCION, color(FONDO, 255))
            self.acciones.append((r, ("alternar", u)))
            self.secundarias.append((r, ("favorita", u)))
            self.consejos.append((r, consejo_unidad(u, d)))
        return y + alto_grilla(len(unidades)) - 2


def pintar_pestana(p: QPainter, total: int | None, derecha: bool, encima: bool,
                   recursos: tuple[int, ...] | None = None):
    """recursos: los aldeanos de cada recurso (en el orden de A.RECURSOS); None sin unidades."""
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
    fin = w - 8 if derecha else w - 22
    icono(p, QRectF(x, (h - 18) / 2, 18, 18), ICONO_ALDEANO)
    texto(p, QRectF(x + 22, 0, 30, h), "—" if total is None else str(total), fuente(10, QFont.Weight.Bold),
          TEXTO, IZQ)
    # Separador y, a su derecha, los aldeanos de cada recurso.
    x += 54
    p.fillRect(QRectF(x, 8, 1, h - 16), color(BORDE, 130))
    x += 6
    col = (fin - x) / len(A.RECURSOS)
    fb = fuente(9.5, QFont.Weight.Bold)
    for k, r in enumerate(A.RECURSOS):
        n = recursos[k] if recursos else 0
        cx = x + k * col
        icono(p, QRectF(cx, (h - 16) / 2, 16, 16), ICONOS_RECURSO[r])
        texto(p, QRectF(cx + 19, 0, col - 19, h), str(n), fb, TEXTO if n else APAGADO, IZQ)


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
        self.recursos: tuple[int, ...] | None = None
        self.derecha = True
        self.encima = False
        self.setFixedSize(PESTANA_ANCHO, PESTANA_ALTO)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(t("ald_ov_desplegar"))

    def poner(self, total: int | None, derecha: bool, recursos: tuple[int, ...] | None = None):
        if (total, derecha, recursos) != (self.total, self.derecha, self.recursos):
            self.total, self.derecha, self.recursos = total, derecha, recursos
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
        pintar_pestana(p, self.total, self.derecha, self.encima, self.recursos)
        p.end()


class PanelAldeanos(_Ventana):
    """El panel desplegado. al_pulsar recibe la acción de la zona pulsada."""

    def __init__(self, al_pulsar):
        super().__init__(al_pulsar)
        self.datos: Datos | None = None
        self.acciones: list[tuple[QRectF, tuple]] = []
        self.secundarias: list[tuple[QRectF, tuple]] = []
        self.consejos: list[tuple[QRectF, str]] = []
        self.raton: QPointF | None = None
        self.setWindowTitle("AoE2C Aldeanos")

    def poner(self, datos: Datos):
        if datos == self.datos:
            return
        self.datos = datos
        tam = (ancho(datos) + 2 * MARGEN, alto(datos) + 2 * MARGEN)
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
        zonas = {Qt.MouseButton.LeftButton: self.acciones, Qt.MouseButton.RightButton: self.secundarias}.get(e.button())
        accion = self._zona(QPointF(e.position()), zonas) if zonas is not None else None
        if accion:
            self.al_pulsar(accion)

    def pintar(self, p: QPainter):
        if self.datos is None:
            return
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        h, w = alto(self.datos), ancho(self.datos)
        sombra(p, QRectF(MARGEN, MARGEN, w, h))
        p.translate(MARGEN, MARGEN)
        pintor = PintorAldeanos(p, self.datos, self.raton)
        pintor.dibujar(w, h)
        self.acciones, self.secundarias, self.consejos = pintor.acciones, pintor.secundarias, pintor.consejos

    def paintEvent(self, _):
        p = QPainter(self)
        self.pintar(p)
        p.end()

    def imagen(self) -> QImage:
        """El panel en una imagen (capturas y pruebas), sin abrir ninguna ventana."""
        h = alto(self.datos) if self.datos else 10
        img = QImage(ancho(self.datos) + 2 * MARGEN, h + 2 * MARGEN, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(Qt.GlobalColor.transparent)
        p = QPainter(img)
        self.pintar(p)
        p.end()
        return img


def recursos_de(r: P.Resultado) -> tuple[int, ...] | None:
    """Los aldeanos de cada recurso, como en el panel (None sin unidades elegidas)."""
    return tuple(entero(r.total[x]) for x in A.RECURSOS) if r.lineas else None


def imagen_pestana(total: int | None, derecha: bool = True, recursos: tuple[int, ...] | None = None) -> QImage:
    img = QImage(PESTANA_ANCHO, PESTANA_ALTO, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    pintar_pestana(p, total, derecha, False, recursos)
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
        self.selector = False
        self.vista = "todas"
        self.categoria: int | None = None
        self.pestana = PestanaAldeanos(self.pulsar)
        self.panel = PanelAldeanos(self.pulsar)
        self._iconos_pedidos = False
        self._iconos_listos = False
        self._iconos_puestos = False

    def seguir(self, ruta, cabecera, partida, perfil):
        self.seguimiento.seguir(ruta, cabecera, partida, perfil)
        if self.seguimiento.nueva:
            self.seguimiento.nueva = False
            self.abierta = self.selector = False  # cada partida empieza plegada
            self.categoria = None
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

    def favoritas(self) -> list[str]:
        guardadas = self.config.get("aldeanos_favoritos")
        return [u for u in guardadas if u in D.UNIDADES] if isinstance(guardadas, list) else []

    def datos(self) -> Datos:
        s = self.seguimiento.situacion()
        arbol = self.seguimiento.arbol
        lineas = P.lineas_de(self.config)
        resultado = P.calcular(lineas, s, arbol, P.elegidos_de(self.config))
        elegidas = {l.unidad for l in lineas}
        selector = self.selector or not lineas
        if not selector:
            return Datos(s.civ, s.edad, resultado, False, derecha=self.derecha, elegidas=elegidas)
        # Las de la civilización; las elegidas, siempre (para poder quitarlas), aunque no las tenga.
        categorias = []
        for k, cat in enumerate(D.CATEGORIAS):
            if k == P.CATEGORIA_EDIFICIOS:
                continue
            unidades = [u for u in cat if P.disponible(u, arbol) or u in elegidas]
            if unidades:
                categorias.append((k, unidades))
        favoritas = [u for u in self.favoritas() if P.disponible(u, arbol) or u in elegidas]
        d = Datos(s.civ, s.edad, resultado, True, self.vista, categorias, self.categoria, favoritas,
                  derecha=self.derecha, elegidas=elegidas)
        d.costes = {u: {r: int(v) for r, v in A.coste_y_tiempo(P.adaptar(A.Linea(u), s, arbol))[0].items() if v}
                    for u in visibles(d)}
        return d

    @property
    def derecha(self) -> bool:
        return self.config.get("match_lado", "derecha") != "izquierda"

    def refrescar(self):
        d = self.datos()
        self.pestana.poner(total(d.resultado), self.derecha, recursos_de(d.resultado))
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
        elif tipo == "selector":
            self.selector = not self.selector
            if self.selector:  # se abre en las favoritas, si hay
                self.vista = "favoritas" if self.favoritas() else "todas"
        elif tipo == "vista":
            self.vista = accion[1]
        elif tipo == "categoria":  # una abierta a la vez
            self.categoria = None if self.categoria == accion[1] else accion[1]
        elif tipo == "favorita":
            favoritas = self.favoritas()
            u = accion[1]
            self.config["aldeanos_favoritos"] = [f for f in favoritas if f != u] if u in favoritas else favoritas + [u]
            self.guardar()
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
