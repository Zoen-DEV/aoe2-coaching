"""Página Aldeanos del panel: cuántos aldeanos hacen falta en cada recurso para producir
unidades sin parar (las cuentas, en aldeanos.py).

- Arriba, el bonus económico de la civilización y sus casillas (reliquias aztecas…).
- Debajo, la forma de recoger cada recurso (granja con carretilla, leñador con sierra
  de arco…), con su ritmo por minuto.
- A la izquierda, todas las unidades y edificios en una grilla con su icono (y un
  buscador que la filtra): un clic elige la unidad y otro la quita.
- A la derecha, el total por recurso y las unidades elegidas: cuántos edificios las
  producen, el bonus de civilización y las mejoras que cambian su coste o tiempo, y los
  aldeanos de cada una.

Lo elegido se guarda en config["aldeanos"]. Los textos que explican algo van en puntos
de información (InfoPunto), no a la vista.
"""

import math
import threading

from PySide6.QtCore import QPoint, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractButton, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QLayout,
                               QLineEdit, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

import aldeanos as A
import iconos_juego
import textos
from estilo import ORO as ACENTO
from estilo import ORO_CLARO
from estilo import P_APAGADO as APAGADO
from estilo import P_BORDE as BORDE
from estilo import P_SECUNDARIO as SECUNDARIO
from estilo import P_TARJETA as TARJETA
from estilo import P_TEXTO as TEXTO
from estilo import color, fuente, titulo
from historial_ui import InfoPunto
from textos import t

COLORES = {"food": QColor("#e07a5f"), "wood": QColor("#a3b86c"), "gold": ACENTO, "stone": QColor("#a7b0ba")}


def numero(v: float, decimales: int = 1) -> str:
    texto = f"{v:.{decimales}f}"
    return texto if textos.idioma() == "en" else texto.replace(".", ",")


def desplazable(contenido: QWidget) -> QScrollArea:
    s = QScrollArea()
    s.setWidget(contenido)
    s.setWidgetResizable(True)
    s.setFrameShape(QFrame.Shape.NoFrame)
    s.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    return s


def etiqueta(texto: str, tam: float = 10, peso=QFont.Weight.Normal, c: QColor = TEXTO, espacio: float = 0.0) -> QLabel:
    lab = QLabel(texto)
    lab.setFont(fuente(tam, peso, espacio))
    lab.setStyleSheet(f"color: {c.name()};")
    return lab


def rotulo(texto: str, c: QColor = APAGADO) -> QLabel:
    return etiqueta(texto.upper(), 7.5, QFont.Weight.Bold, c, 1.6)


def icono_qt(ruta: str | None) -> QIcon | None:
    img = iconos_juego.en_memoria(ruta)
    return QIcon(QPixmap.fromImage(img)) if img is not None else None


def chip(texto: str, activo: bool, al_cambiar) -> QPushButton:
    b = QPushButton(texto)
    b.setObjectName("chip")
    b.setCheckable(True)
    b.setChecked(activo)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.toggled.connect(al_cambiar)
    return b


def marco(w: QFrame, relleno: QColor = TARJETA, borde: QColor = BORDE):
    w.setObjectName("marco")
    w.setStyleSheet(f"#marco {{ background: {relleno.name()}; border: 1px solid "
                    f"rgba({borde.red()},{borde.green()},{borde.blue()},{borde.alpha()}); border-radius: 5px; }}")


class Flujo(QLayout):
    """Coloca los widgets en filas y pasa a la siguiente cuando no caben (las mejoras)."""

    def __init__(self, espacio: int = 6):
        super().__init__()
        self.elementos = []
        self.espacio = espacio
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        self.elementos.append(item)

    def count(self):
        return len(self.elementos)

    def itemAt(self, i):
        return self.elementos[i] if 0 <= i < len(self.elementos) else None

    def takeAt(self, i):
        return self.elementos.pop(i) if 0 <= i < len(self.elementos) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, ancho):
        return self._colocar(QRect(0, 0, ancho, 0), probar=True)

    def setGeometry(self, r):
        super().setGeometry(r)
        self._colocar(r, probar=False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        s = QSize()
        for e in self.elementos:
            s = s.expandedTo(e.minimumSize())
        return s

    def _colocar(self, r: QRect, probar: bool) -> int:
        x, y, alto_fila = r.x(), r.y(), 0
        for e in self.elementos:
            tam = e.sizeHint()
            if x + tam.width() > r.right() + 1 and alto_fila:
                x, y, alto_fila = r.x(), y + alto_fila + self.espacio, 0
            if not probar:
                e.setGeometry(QRect(QPoint(x, y), tam))
            x += tam.width() + self.espacio
            alto_fila = max(alto_fila, tam.height())
        return y + alto_fila - r.y()


class Icono(QLabel):
    """Icono de una unidad (del juego); un hueco mientras no esté leído."""

    def __init__(self, ruta: str | None, tam: int = 40):
        super().__init__()
        self.ruta, self.tam = ruta, tam
        self.setFixedSize(tam, tam)
        self.poner()

    def poner(self):
        img = iconos_juego.en_memoria(self.ruta)
        if img is None:
            self.setPixmap(QPixmap())
            self.setStyleSheet(f"background: {color(TEXTO, 12).name(QColor.NameFormat.HexArgb)}; border-radius: 3px;")
        else:
            self.setStyleSheet(f"border: 1px solid {color(BORDE, 120).name(QColor.NameFormat.HexArgb)};")
            self.setPixmap(QPixmap.fromImage(img).scaled(self.tam, self.tam, Qt.AspectRatioMode.IgnoreAspectRatio,
                                                         Qt.TransformationMode.SmoothTransformation))


class FilaUnidad(QFrame):
    """Una unidad elegida (columna derecha): icono, nombre, coste y tiempo, quitar;
    aldeanos que pide, bonus de civilización y edificios (− n +); y sus mejoras."""

    def __init__(self, linea: A.Linea, al_cambiar, al_quitar):
        super().__init__()
        marco(self)
        self.linea = linea
        self.al_cambiar = al_cambiar
        datos = A.D.UNIDADES[linea.unidad]
        capa = QVBoxLayout(self)
        capa.setContentsMargins(12, 10, 10, 12)
        capa.setSpacing(8)
        arriba = QHBoxLayout()
        arriba.setSpacing(10)
        self.icono = Icono(A.ruta_icono(linea.unidad), 36)
        arriba.addWidget(self.icono)
        tx = QVBoxLayout()
        tx.setSpacing(1)
        self.nombre = etiqueta(A.nombre_unidad(linea.unidad), 10.5, QFont.Weight.DemiBold)
        tx.addWidget(self.nombre)
        self.meta = etiqueta("", 8.5, QFont.Weight.Medium, SECUNDARIO)
        tx.addWidget(self.meta)
        arriba.addLayout(tx, 1)
        quitar = QPushButton("✕")
        quitar.setObjectName("chip")
        quitar.setFixedSize(26, 26)
        quitar.setStyleSheet("padding: 0;")
        quitar.setCursor(Qt.CursorShape.PointingHandCursor)
        quitar.setToolTip(t("ald_quitar"))
        quitar.clicked.connect(lambda: al_quitar(self.linea.unidad))
        arriba.addWidget(quitar, 0, Qt.AlignmentFlag.AlignTop)
        capa.addLayout(arriba)
        medio = QHBoxLayout()
        medio.setSpacing(8)
        self.resultado = etiqueta("", 10.5, QFont.Weight.Bold)
        self.resultado.setTextFormat(Qt.TextFormat.RichText)
        medio.addWidget(self.resultado, 1)
        self.civ = None
        if datos["civ"]:
            self.civ = QComboBox()
            self.civ.setFixedWidth(150)
            self.civ.addItem(t("ald_sin_bonus"), None)
            for o in datos["civ"]:
                self.civ.addItem(A.nombre_civ_unidad(o["nombre"]), o["nombre"])
            self.civ.setCurrentIndex(max(0, self.civ.findData(linea.civ)) if linea.civ else 0)
            self.civ.setToolTip(t("ald_civ_consejo"))
            self.civ.currentIndexChanged.connect(self._civ)
            medio.addWidget(self.civ)
        medio.addLayout(self._contador())
        capa.addLayout(medio)
        self.chips: list[tuple[QPushButton, str | None]] = []
        if datos["mejoras"]:
            flujo = Flujo()
            for i, m in enumerate(datos["mejoras"]):
                b = chip(A.nombre_mejora(m), i in linea.mejoras, lambda on, i=i: self._mejora(i, on))
                b.setIconSize(QSize(18, 18))
                self.chips.append((b, A.icono_mejora(m)))
                flujo.addWidget(b)
            capa.addLayout(flujo)
        self.poner_iconos()

    def poner_iconos(self):
        self.icono.poner()
        for b, ruta in self.chips:
            if b.icon().isNull() and (ic := icono_qt(ruta)):
                b.setIcon(ic)
                b.setText(" " + b.text())

    def _contador(self) -> QHBoxLayout:
        f = QHBoxLayout()
        f.setSpacing(0)
        menos, mas = QPushButton("−"), QPushButton("+")
        self.cantidad = etiqueta(str(self.linea.cantidad), 10.5, QFont.Weight.Bold)
        self.cantidad.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.cantidad.setFixedWidth(28)
        self.cantidad.setToolTip(t("ald_edificios_consejo"))
        for b, paso in ((menos, -1), (mas, 1)):
            b.setObjectName("chip")
            b.setFixedSize(28, 28)
            b.setStyleSheet("padding: 0; font-size: 11pt;")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setToolTip(t("ald_edificios_consejo"))
            b.clicked.connect(lambda _=False, paso=paso: self._sumar(paso))
        f.addWidget(menos)
        f.addWidget(self.cantidad)
        f.addWidget(mas)
        return f

    def _sumar(self, paso: int):
        n = max(1, min(99, self.linea.cantidad + paso))
        if n != self.linea.cantidad:
            self.linea.cantidad = n
            self.cantidad.setText(str(n))
            self.al_cambiar()

    def _civ(self, _i):
        self.linea.civ = self.civ.currentData()
        self.al_cambiar()

    def _mejora(self, i: int, activa: bool):
        (self.linea.mejoras.add if activa else self.linea.mejoras.discard)(i)
        self.al_cambiar()

    def poner(self, valores: dict[str, float]):
        coste, tiempo = A.coste_y_tiempo(self.linea)
        partes = [f"{max(0, math.ceil(v))} {t(f'ald_{r}').lower()}" for r, v in coste.items() if v]
        partes.append(f"{numero(tiempo, 2).rstrip('0').rstrip(',.')} s")
        self.meta.setText("  ·  ".join(partes))
        self.resultado.setText("&nbsp;&nbsp;&nbsp;".join(
            f"<span style='color:{COLORES[r].name()}'>{numero(v)}</span>" for r, v in valores.items()) or "—")
        self.resultado.setToolTip("<br>".join(f"{numero(v, 2)} · {t(f'ald_{r}')}" for r, v in valores.items()))


class Totales(QFrame):
    """El total de aldeanos y cuántos van a cada recurso, en una fila."""

    def __init__(self):
        super().__init__()
        marco(self, TARJETA, color(ACENTO, 70))
        capa = QHBoxLayout(self)
        capa.setContentsMargins(18, 14, 18, 14)
        capa.setSpacing(14)
        izq = QVBoxLayout()
        izq.setSpacing(0)
        izq.addWidget(rotulo(t("ald_total"), ACENTO))
        self.total = QLabel("0")
        self.total.setFont(titulo(30, 0.4))
        self.total.setStyleSheet(f"color: {ORO_CLARO.name()};")
        izq.addWidget(self.total)
        capa.addLayout(izq)
        capa.addStretch(1)
        self.filas = {}
        for r in A.RECURSOS:
            col = QVBoxLayout()
            col.setSpacing(2)
            cab = QHBoxLayout()
            cab.setSpacing(5)
            punto = QLabel()
            punto.setFixedSize(8, 8)
            punto.setStyleSheet(f"background: {COLORES[r].name()}; border-radius: 4px;")
            cab.addWidget(punto, 0, Qt.AlignmentFlag.AlignVCenter)
            cab.addWidget(etiqueta(t(f"ald_{r}"), 8.5, QFont.Weight.Medium, SECUNDARIO))
            col.addLayout(cab)
            redondo = etiqueta("", 16, QFont.Weight.Bold, TEXTO)
            col.addWidget(redondo)
            exacto = etiqueta("", 8, QFont.Weight.Medium, APAGADO)
            col.addWidget(exacto)
            capa.addLayout(col)
            self.filas[r] = (exacto, redondo)

    def poner(self, valores: dict[str, float]):
        redondos = {r: math.ceil(v - 1e-9) for r, v in valores.items()}
        self.total.setText(str(sum(redondos.values())))
        for r, (exacto, redondo) in self.filas.items():
            v = valores.get(r, 0)
            exacto.setText(numero(v) if v else " ")
            redondo.setText(str(redondos.get(r, 0)) if v else "—")
            redondo.setStyleSheet(f"color: {(TEXTO if v else APAGADO).name()};")


class Casilla(QAbstractButton):
    """Una unidad de la grilla: su icono grande; marcada (borde dorado) si está elegida."""

    TAM = 56

    def __init__(self, clave: str, al_pulsar):
        super().__init__()
        self.clave = clave
        self.ruta = A.ruta_icono(clave)
        self.encima = False
        self.setCheckable(True)
        self.setFixedSize(self.TAM, self.TAM)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        coste = " · ".join(f"{v} {t(f'ald_{r}').lower()}" for r, v in A.D.UNIDADES[clave]["coste"].items())
        self.setToolTip(f"<b>{A.nombre_unidad(clave)}</b><br>{coste}")
        self.clicked.connect(lambda: al_pulsar(clave))

    def enterEvent(self, _):
        self.encima = True
        self.update()

    def leaveEvent(self, _):
        self.encima = False
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        img = iconos_juego.en_memoria(self.ruta)
        if img is not None:
            p.drawImage(r.adjusted(2, 2, -2, -2), img)
            if not self.isChecked():
                p.fillRect(r.adjusted(2, 2, -2, -2), color(TARJETA, 0 if self.encima else 70))
        else:
            p.fillRect(r.adjusted(2, 2, -2, -2), color(TEXTO, 14))
            p.setPen(SECUNDARIO)
            p.setFont(fuente(8, QFont.Weight.Bold))
            p.drawText(r, int(Qt.AlignmentFlag.AlignCenter), A.nombre_unidad(self.clave)[:3])
        if self.isChecked():
            p.setPen(QPen(ACENTO, 2.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), 3, 3)
        elif self.encima:
            p.setPen(QPen(color(ORO_CLARO, 180), 1.2))
            p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 3, 3)
        p.end()


class ContenidoAldeanos(QWidget):
    """Arriba, bonus y formas de recoger; a la izquierda, la grilla de unidades (un clic
    la elige o la quita); a la derecha, el total y las unidades elegidas."""

    iconos_listos = Signal()
    ANCHO_DERECHA = 400

    def __init__(self, config: dict, guardar=lambda: None):
        super().__init__()
        self.config = config
        self.guardar = guardar
        estado = config.get("aldeanos") if isinstance(config.get("aldeanos"), dict) else {}
        eco = estado.get("eco")
        self.eco = eco if eco in A.eco_opciones() else A.eco_opciones()[0]
        self.extras = [e for e in estado.get("extras", []) if e in A.eco_extras()]
        elegidos = estado.get("ritmos", {}) if isinstance(estado.get("ritmos"), dict) else {}
        self.elegidos = {r: elegidos.get(r) if elegidos.get(r) in A.formas(r) else A.RITMO_DEFECTO[r]
                         for r in A.RECURSOS}
        self.lineas: list[A.Linea] = []
        for d in estado.get("lineas", []):  # una línea por unidad
            if (l := A.Linea.de_config(d)) and all(o.unidad != l.unidad for o in self.lineas):
                self.lineas.append(l)
        self.filas: dict[str, FilaUnidad] = {}
        self.casillas: dict[str, Casilla] = {}
        self._iconos_pedidos = False
        self.iconos_listos.connect(self._poner_iconos)

        capa = QVBoxLayout(self)
        capa.setContentsMargins(0, 0, 0, 0)
        capa.setSpacing(16)
        capa.addLayout(self._barra_eco())
        capa.addLayout(self._ritmos())
        cuerpo = QHBoxLayout()
        cuerpo.setSpacing(18)
        izq = QVBoxLayout()
        izq.setSpacing(10)
        izq.addWidget(self._buscador())
        izq.addWidget(desplazable(self._grilla()), 1)
        cuerpo.addLayout(izq, 1)
        der = QVBoxLayout()
        der.setSpacing(10)
        self.totales = Totales()
        der.addWidget(self.totales)
        lista = QWidget()
        self.lista = QVBoxLayout(lista)
        self.lista.setContentsMargins(0, 0, 10, 0)
        self.lista.setSpacing(8)
        self.vacio = etiqueta(t("ald_vacio"), 9.5, QFont.Weight.Medium, APAGADO)
        self.vacio.setWordWrap(True)
        self.vacio.setContentsMargins(2, 6, 0, 0)
        self.lista.addWidget(self.vacio)
        self.lista.addStretch(1)
        der.addWidget(desplazable(lista), 1)
        caja_der = QWidget()
        caja_der.setLayout(der)
        der.setContentsMargins(0, 0, 0, 0)
        caja_der.setFixedWidth(self.ANCHO_DERECHA)
        cuerpo.addWidget(caja_der)
        capa.addLayout(cuerpo, 1)
        for linea in self.lineas:
            self._poner_fila(linea)
        self.recalcular(guardar=False)

    # --- Construcción ---
    def _barra_eco(self) -> QHBoxLayout:
        f = QHBoxLayout()
        f.setSpacing(8)
        self.combo_eco = QComboBox()
        self.combo_eco.setMinimumWidth(280)
        for e in A.eco_opciones():
            self.combo_eco.addItem(A.nombre_eco(e), e)
        self.combo_eco.setCurrentIndex(max(0, self.combo_eco.findData(self.eco)))
        self.combo_eco.setToolTip(t("ald_eco_consejo"))
        self.combo_eco.currentIndexChanged.connect(self._eco)
        f.addWidget(self.combo_eco)
        f.addSpacing(4)
        self.chips_extra = {}
        for e in A.eco_extras():
            b = chip(A.nombre_eco_extra(e), e in self.extras, lambda on, e=e: self._extra(e, on))
            self.chips_extra[e] = b
            f.addWidget(b)
        f.addStretch(1)
        f.addWidget(InfoPunto(t("ald_info")), 0, Qt.AlignmentFlag.AlignVCenter)
        return f

    def _ritmos(self) -> QGridLayout:
        g = QGridLayout()
        g.setHorizontalSpacing(12)
        g.setVerticalSpacing(6)
        self.combos_ritmo, self.ritmo_min = {}, {}
        for k, r in enumerate(A.RECURSOS):
            cab = QHBoxLayout()
            cab.addWidget(rotulo(t(f"ald_{r}"), COLORES[r]))
            cab.addStretch(1)
            self.ritmo_min[r] = etiqueta("", 8, QFont.Weight.DemiBold, APAGADO)
            self.ritmo_min[r].setToolTip(t("ald_ritmo_consejo"))
            cab.addWidget(self.ritmo_min[r])
            g.addLayout(cab, 0, k)
            c = QComboBox()
            c.setMinimumWidth(0)
            c.setIconSize(QSize(20, 20))
            c.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            c.setToolTip(t("ald_ritmo_consejo"))
            c.currentIndexChanged.connect(lambda _i, r=r: self._ritmo(r))
            self.combos_ritmo[r] = c
            g.addWidget(c, 1, k)
            g.setColumnStretch(k, 1)
        self._llenar_ritmos()
        return g

    def _llenar_ritmos(self):
        tabla = A.ritmos(self.eco, self.extras)
        for r, c in self.combos_ritmo.items():
            c.blockSignals(True)
            c.clear()
            for clave in A.formas(r):
                c.addItem(icono_qt(A.icono_ritmo(clave)) or QIcon(), A.nombre_ritmo(clave), clave)
                c.setItemData(c.count() - 1, f"{numero(tabla[clave] * 60)}/min", Qt.ItemDataRole.ToolTipRole)
            c.setCurrentIndex(max(0, c.findData(self.elegidos[r])))
            c.blockSignals(False)
        self._poner_ritmo_min()

    def _poner_ritmo_min(self):
        tabla = A.ritmos(self.eco, self.extras)
        for r, lab in self.ritmo_min.items():
            lab.setText(f"{numero(tabla[self.elegidos[r]] * 60)}/min")

    def _buscador(self) -> QLineEdit:
        self.buscar = QLineEdit()
        self.buscar.setPlaceholderText(t("ald_buscar"))
        self.buscar.setClearButtonEnabled(True)
        self.buscar.textChanged.connect(self._filtrar)
        return self.buscar

    def _grilla(self) -> QWidget:
        w = QWidget()
        capa = QVBoxLayout(w)
        capa.setContentsMargins(0, 0, 10, 8)
        capa.setSpacing(6)
        self.grupos: list[tuple[QLabel, list[Casilla]]] = []
        elegidas = {l.unidad for l in self.lineas}
        for k, categoria in enumerate(A.categorias()):
            titulo_cat = rotulo(A.nombre_categoria(k))
            if k:
                titulo_cat.setContentsMargins(0, 10, 0, 0)
            capa.addWidget(titulo_cat)
            flujo = Flujo(6)
            casillas = []
            for clave in categoria:
                c = Casilla(clave, self.alternar)
                c.setChecked(clave in elegidas)
                self.casillas[clave] = c
                casillas.append(c)
                flujo.addWidget(c)
            capa.addLayout(flujo)
            self.grupos.append((titulo_cat, casillas))
        capa.addStretch(1)
        return w

    # --- Cambios ---
    def _eco(self, _i):
        self.eco = self.combo_eco.currentData()
        self._llenar_ritmos()
        self.recalcular()

    def _extra(self, e: str, activo: bool):
        if activo and e not in self.extras:
            self.extras.append(e)
        elif not activo and e in self.extras:
            self.extras.remove(e)
        self._llenar_ritmos()
        self.recalcular()

    def _ritmo(self, r: str):
        self.elegidos[r] = self.combos_ritmo[r].currentData()
        self._poner_ritmo_min()
        self.recalcular()

    def _filtrar(self, texto: str):
        texto = texto.strip().lower()
        for titulo_cat, casillas in self.grupos:
            visibles = 0
            for c in casillas:
                ver = not texto or texto in A.nombre_unidad(c.clave).lower()
                c.setVisible(ver)
                visibles += ver
            titulo_cat.setVisible(visibles > 0)

    def alternar(self, clave: str):
        """Clic en la grilla: elige la unidad o, si ya estaba, la quita."""
        if clave in self.filas:
            self.quitar(clave)
        else:
            self.anadir(clave)

    def anadir(self, clave: str):
        if clave in self.filas:
            return
        linea = A.Linea(clave)
        self.lineas.append(linea)
        self._poner_fila(linea)
        self.recalcular()

    def _poner_fila(self, linea: A.Linea):
        fila = FilaUnidad(linea, self.recalcular, self.quitar)
        self.filas[linea.unidad] = fila
        self.lista.insertWidget(self.lista.count() - 1, fila)  # antes del estiramiento final
        self.casillas[linea.unidad].setChecked(True)
        self._pedir_iconos()

    def quitar(self, clave: str):
        fila = self.filas.pop(clave, None)
        if fila is None:
            return
        self.lineas.remove(fila.linea)
        fila.setParent(None)
        fila.deleteLater()
        self.casillas[clave].setChecked(False)
        self.recalcular()

    def recalcular(self, guardar: bool = True):
        tabla = A.ritmos(self.eco, self.extras)
        for fila in self.filas.values():
            fila.poner(A.de_linea(fila.linea, self.elegidos, tabla))
        self.totales.poner(A.necesarios(self.lineas, self.elegidos, tabla))
        self.vacio.setVisible(not self.lineas)
        if guardar:
            self.config["aldeanos"] = {"eco": self.eco, "extras": list(self.extras), "ritmos": dict(self.elegidos),
                                       "lineas": [l.a_config() for l in self.lineas]}
            self.guardar()

    # --- Iconos ---
    def _pedir_iconos(self):
        """Lee en otro hilo los iconos de la página: unidades, mejoras y formas de recoger."""
        if self._iconos_pedidos:
            self._poner_iconos()
            return
        self._iconos_pedidos = True
        pendientes = [r for r in A.todos_los_iconos() if not iconos_juego.leido(r)]
        if not pendientes:
            self._poner_iconos()
            return

        def trabajo():
            for r in pendientes:
                iconos_juego.icono(r)
            try:
                self.iconos_listos.emit()
            except RuntimeError:  # la página ya se cerró
                pass
        threading.Thread(target=trabajo, daemon=True).start()

    def showEvent(self, e):
        super().showEvent(e)
        self.sincronizar()
        self._pedir_iconos()

    def sincronizar(self):
        """Las unidades que se cambiaron en la partida (aldeanos_overlay.py) también
        están en config["aldeanos"]: al volver a la página, se ponen las de allí."""
        estado = self.config.get("aldeanos") if isinstance(self.config.get("aldeanos"), dict) else {}
        guardadas = []
        for d in estado.get("lineas", []) or []:
            if (l := A.Linea.de_config(d)) and all(o.unidad != l.unidad for o in guardadas):
                guardadas.append(l)
        if guardadas == self.lineas:
            return
        for clave in list(self.filas):
            fila = self.filas.pop(clave)
            fila.setParent(None)
            fila.deleteLater()
            self.casillas[clave].setChecked(False)
        self.lineas = guardadas
        for linea in self.lineas:
            self._poner_fila(linea)
        self.recalcular(guardar=False)

    def _poner_iconos(self):
        for fila in self.filas.values():
            fila.poner_iconos()
        for c in self.casillas.values():
            c.update()
        for c in self.combos_ritmo.values():
            for k in range(c.count()):
                if c.itemIcon(k).isNull() and (ic := icono_qt(A.icono_ritmo(c.itemData(k)))):
                    c.setItemIcon(k, ic)
