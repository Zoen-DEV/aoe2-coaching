"""Calculadora de aldeanos durante las partidas clasificatorias (la ventana, en
aldeanos_overlay.py; las cuentas, en aldeanos.py).

Las unidades y cuántos edificios las producen son las de la página Aldeanos del panel
(config["aldeanos"]["lineas"]): se preparan allí y se ajustan en la partida. Todo lo
demás se adapta solo a la partida:

- Bonus económico y bonus de civilización de cada unidad: los de la civilización propia
  (los que van por edad, con la edad en la que está).
- Bonus de equipo: los de cualquier civilización del equipo, la propia incluida.
- Mejoras de cada unidad (ballestero, reclutamiento…) y forma de recoger cada recurso
  (carretilla, sierra de arco, minería aurífera…): según lo que el jugador ha
  investigado. Las mejoras que no son tecnologías (ni se reconocen en el árbol de la
  civilización) se quedan como estén marcadas en el panel.
- Edad: la del clic en cada edad más lo que tarda en investigarse.

De la partida en curso solo se lee el reloj y los clics propios en investigar
(reloj_vivo.py). Un clic cuenta como investigado al momento: la repetición no dice
cuándo termina, ni si se cancela.
"""

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import aldeanos as A
import aldeanos_datos as D
import arbol_civ
import cabecera as CB
import civilizaciones
from reloj_vivo import RelojVivo

log = logging.getLogger("aoe2c")

EDADES_EN = {1: "Dark Age", 2: "Feudal Age", 3: "Castle Age", 4: "Imperial Age"}
DURACION_EDAD = {2: 130, 3: 160, 4: 190}  # segundos de investigación de cada edad
TECNOLOGIA_EDAD = {101: 2, 102: 3, 103: 4}
# Nombre en inglés del juego -> el de los datos de la calculadora (la página de Survivalist).
NOMBRES_PAGINA = {"Maya": "Mayans", "Inca": "Incas"}
# Mejoras económicas que algunas civilizaciones reciben solas al llegar a una edad.
AUTOMATICAS = {"Vikings": {2: (213,), 3: (249,)}, "Burmese": {2: (202,), 3: (203,), 4: (221,)}}
GRAN_TRONCO = 506  # Camino del Gran Tronco (hindustanos)

# Forma de recoger según lo investigado: la primera cuyas tecnologías están todas.
_FORMAS = {
    "granja": [("hand cart", (249,)), ("wheelbarrow heavy plow", (213, 13)), ("wheelbarrow", (213,)),
               ("farm heavy plow", (13,)), ("farmer", ())],
    "pastura": [("pasture hand cart", (249,)), ("pasture wheelbarrow", (213,)), ("herder", ())],
    "wood": [("two-man saw", (221,)), ("bow saw", (203,)), ("double-bit axe", (202,)), ("lumberjack", ())],
    "gold": [("gold shaft mining", (182,)), ("gold mining", (55,)), ("gold miner", ())],
    "stone": [("stone shaft mining", (279,)), ("stone mining", (278,)), ("stone miner", ())],
}
_PASTURA = {f for f, _ in _FORMAS["pastura"]}
# Categorías de la página que no se producen en un edificio (casas, murallas…).
CATEGORIA_EDIFICIOS = len(D.CATEGORIAS) - 1
CATEGORIA_UNICAS = 6


def nombre_pagina(civ: int) -> str:
    en = civilizaciones.nombre(civ, ingles=True)
    return NOMBRES_PAGINA.get(en, en)


@dataclass(frozen=True)
class Situacion:
    """Lo que se sabe de la partida para adaptar la calculadora."""
    civ: int = 0                          # ID de la civilización propia (0 = no se sabe)
    equipo: tuple[int, ...] = ()          # civilizaciones del equipo, la propia incluida
    edad: int = 1
    investigadas: frozenset[int] = frozenset()


def situacion(civ: int, equipo, clics_edad: dict[int, float], investigadas, tiempo: float) -> Situacion:
    """Edad: la del último clic de edad que ya habrá terminado a esta hora."""
    edad = 1
    for e in (2, 3, 4):
        if e in clics_edad and tiempo >= clics_edad[e] + DURACION_EDAD[e]:
            edad = e
    hechas = set(investigadas)
    for e, techs in AUTOMATICAS.get(nombre_pagina(civ), {}).items():
        if edad >= e:
            hechas.update(techs)
    return Situacion(civ, tuple(equipo), edad, frozenset(hechas))


# --- Adaptación ---------------------------------------------------------------------

def eco(s: Situacion) -> str:
    p = nombre_pagina(s.civ)
    opciones = A.eco_opciones()
    por_edad = f"{p} - {EDADES_EN[s.edad]}"
    if por_edad in opciones:
        return por_edad
    return next((o for o in opciones if o.startswith(f"{p} (")), opciones[0]) if p else opciones[0]


def extras(s: Situacion) -> list[str]:
    p = nombre_pagina(s.civ)
    salida = []
    if p == "Spanish":
        salida.append("Spanish Trade")
    if p == "Hindustanis" and GRAN_TRONCO in s.investigadas:
        salida.append("Grand Trunk Road")
    return [e for e in salida if e in A.eco_extras()]


def formas(s: Situacion, elegidos_panel: dict[str, str] | None = None) -> dict[str, str]:
    """La forma de recoger de cada recurso según lo investigado. La comida, en granjas o
    en pasturas según lo elegido en el panel."""
    comida = "pastura" if (elegidos_panel or {}).get("food") in _PASTURA else "granja"
    salida = {}
    for recurso, familia in (("food", comida), ("wood", "wood"), ("gold", "gold"), ("stone", "stone")):
        salida[recurso] = next(f for f, techs in _FORMAS[familia] if all(t in s.investigadas for t in techs))
    return salida


def bonus_civ(unidad: str, s: Situacion) -> str | None:
    p = nombre_pagina(s.civ)
    nombres = {o["nombre"] for o in D.UNIDADES[unidad]["civ"]}
    for candidato in (f"{p} Civ Bonus", f"{p} - {EDADES_EN[s.edad]}"):
        if candidato in nombres:
            return candidato
    return None


def mejora_activa(m: dict, s: Situacion, arbol: arbol_civ.Arbol | None) -> bool | None:
    """Si la mejora está activa en la partida; None si no se puede saber (se deja como
    esté en el panel)."""
    nombre = m["nombre"]
    if nombre.endswith(" Team Bonus"):
        civ = nombre[:-len(" Team Bonus")]
        return any(nombre_pagina(c) == civ for c in s.equipo)
    tipo, id_ = m.get("ref") or (None, None)
    if tipo == "tecnologia":
        return s.edad >= TECNOLOGIA_EDAD[id_] if id_ in TECNOLOGIA_EDAD else id_ in s.investigadas
    if tipo == "edificio" or arbol is None:
        return None
    if tipo == "unidad":
        tech = arbol.activadora.get(id_)
        if tech:
            return tech in s.investigadas
        edad = arbol.edad(id_)
        return None if edad is None else s.edad >= edad  # el camello: mejora sola al llegar a la edad
    tech = arbol.tecnologia(nombre) or arbol.tecnologia(nombre.replace(" (Ranged)", ""))
    return None if tech is None else tech in s.investigadas


def adaptar(linea: A.Linea, s: Situacion, arbol: arbol_civ.Arbol | None) -> A.Linea:
    mejoras = set()
    for i, m in enumerate(D.UNIDADES[linea.unidad]["mejoras"]):
        activa = mejora_activa(m, s, arbol)
        if activa or (activa is None and i in linea.mejoras):
            mejoras.add(i)
    return A.Linea(linea.unidad, linea.cantidad, bonus_civ(linea.unidad, s), mejoras)


def disponible(unidad: str, arbol: arbol_civ.Arbol | None) -> bool:
    """Si la civilización puede producirla. Sin árbol, todas menos las únicas; con árbol,
    lo que diga (una unidad que no trae, como las regionales de otras, no)."""
    ref = D.UNIDADES[unidad]["ref"]
    unica = unidad in D.CATEGORIAS[CATEGORIA_UNICAS] and unidad not in ("trebuchet", "petard")
    if arbol is None:
        return not unica
    if not ref or ref[0] != "unidad":
        return False  # sin ID no se puede mirar en el árbol (el guerrero xólotl)
    return bool(arbol.disponible(ref[1]))  # el árbol trae todas las de la civilización


def grilla(arbol: arbol_civ.Arbol | None) -> list[str]:
    """Las unidades que se pueden elegir en la partida, en el orden de la página (sin
    los edificios)."""
    return [u for k, cat in enumerate(D.CATEGORIAS) if k != CATEGORIA_EDIFICIOS for u in cat if disponible(u, arbol)]


@dataclass
class Resultado:
    eco: str
    extras: list[str]
    formas: dict[str, str]
    tabla: dict[str, float]               # ritmo de cada forma de recoger (por segundo)
    lineas: list[A.Linea]                 # las del panel, ya adaptadas
    por_linea: list[dict[str, float]]
    total: dict[str, float]

    @property
    def aldeanos(self) -> float:
        return sum(self.total.values())


def calcular(lineas: list[A.Linea], s: Situacion, arbol: arbol_civ.Arbol | None,
             elegidos_panel: dict[str, str] | None = None) -> Resultado:
    e, x = eco(s), extras(s)
    tabla = A.ritmos(e, x)
    f = formas(s, elegidos_panel)
    adaptadas = [adaptar(l, s, arbol) for l in lineas]
    por_linea = [A.de_linea(l, f, tabla) for l in adaptadas]
    return Resultado(e, x, f, tabla, adaptadas, por_linea, A.necesarios(adaptadas, f, tabla))


# --- Las unidades del panel (config["aldeanos"]) -------------------------------------

def lineas_de(config: dict) -> list[A.Linea]:
    estado = config.get("aldeanos") if isinstance(config.get("aldeanos"), dict) else {}
    salida: list[A.Linea] = []
    for d in estado.get("lineas", []) or []:
        if (l := A.Linea.de_config(d)) and all(o.unidad != l.unidad for o in salida):
            salida.append(l)
    return salida


def elegidos_de(config: dict) -> dict[str, str]:
    estado = config.get("aldeanos") if isinstance(config.get("aldeanos"), dict) else {}
    r = estado.get("ritmos")
    return dict(r) if isinstance(r, dict) else {}


def guardar_lineas(config: dict, lineas: list[A.Linea]) -> None:
    """Escribe las unidades en config["aldeanos"] sin tocar lo demás de la página."""
    estado = dict(config["aldeanos"]) if isinstance(config.get("aldeanos"), dict) else {}
    estado["lineas"] = [l.a_config() for l in lineas]
    config["aldeanos"] = estado


def cambiar_cantidad(config: dict, unidad: str, paso: int) -> None:
    """+1 o −1 edificios; a 0, la unidad se quita. Una unidad nueva entra con 1."""
    lineas = lineas_de(config)
    linea = next((l for l in lineas if l.unidad == unidad), None)
    if linea is None:
        if paso > 0 and unidad in D.UNIDADES:
            lineas.append(A.Linea(unidad))
    else:
        linea.cantidad = min(99, linea.cantidad + paso)
        if linea.cantidad <= 0:
            lineas.remove(linea)
    guardar_lineas(config, lineas)


def alternar(config: dict, unidad: str) -> None:
    """Clic en la grilla: la añade o, si ya estaba, la quita."""
    lineas = lineas_de(config)
    if any(l.unidad == unidad for l in lineas):
        guardar_lineas(config, [l for l in lineas if l.unidad != unidad])
    else:
        cambiar_cantidad(config, unidad, 1)


# --- La partida en curso ---------------------------------------------------------------

def en_hilo(funcion: Callable[[], None]) -> None:
    threading.Thread(target=funcion, daemon=True).start()


PERFIL_IA = 0xFFFFFFFF  # el ID de perfil de las IA en la cabecera


def jugador_propio(cabecera, perfil: int | None):
    """El jugador propio en la cabecera: el del perfil o, en una partida de un jugador,
    la única persona (las IA llevan PERFIL_IA)."""
    yo = next((j for j in cabecera.jugadores if perfil and j.perfil == perfil), None)
    if yo is None and not getattr(cabecera, "multijugador", True):
        personas = [j for j in cabecera.jugadores if j.perfil != PERFIL_IA]
        yo = personas[0] if len(personas) == 1 else None
    return yo


@dataclass
class Seguimiento:
    """Sigue la repetición de la partida en curso (clasificatoria o contra la IA): reloj,
    edad e investigaciones del propio jugador, y el árbol de su civilización. El overlay
    llama a seguir() cada segundo con lo que sabe el vigilante; contra la IA no hay
    partida (Match Info) y todo sale de la cabecera."""
    juego: Callable[[], Path | None] = lambda: None
    en_segundo_plano: Callable[[Callable[[], None]], None] = en_hilo
    reloj: RelojVivo | None = None
    arbol: arbol_civ.Arbol | None = None
    civ: int = 0
    equipo: tuple[int, ...] = ()
    nueva: bool = False                   # empezó otra partida (la ventana vuelve a estar plegada)
    _ruta: Path | None = field(default=None, repr=False)

    def seguir(self, ruta: Path | None, cabecera, partida, perfil: int | None) -> None:
        if ruta is None or cabecera is None:
            self.reloj, self._ruta, self.arbol = None, None, None
            return
        if ruta != self._ruta:
            self._ruta, self.nueva, self.arbol = ruta, True, None
            yo_cab = jugador_propio(cabecera, perfil)
            yo = partida.yo if partida else None
            self.civ = yo.civ if yo else (yo_cab.civ if yo_cab else 0)
            mi_equipo = next((e for e in partida.equipos if any(j.soy_yo for j in e.jugadores)), None)                 if partida else None
            if mi_equipo:
                self.equipo = tuple(j.civ for j in mi_equipo.jugadores)
            elif yo_cab and yo_cab.equipo != CB.SIN_EQUIPO:
                self.equipo = tuple(j.civ for j in cabecera.jugadores if j.equipo == yo_cab.equipo)
            else:
                self.equipo = (self.civ,) if self.civ else ()
            # Sin saber quién es uno, no se mira ningún comando: solo el reloj.
            self.reloj = RelojVivo(ruta, jugador=yo_cab.numero if yo_cab else None,
                                   velocidad=getattr(cabecera, "velocidad", 0.0))
            civ, juego = self.civ, self.juego()

            def trabajo(r=ruta):
                arbol = arbol_civ.cargar(civ, juego)
                if self._ruta == r:
                    self.arbol = arbol
            self.en_segundo_plano(trabajo)
            log.info("aldeanos: %s (civ %s, equipo %s)", ruta.name, self.civ, self.equipo)
        self.reloj.actualizar()

    def situacion(self) -> Situacion:
        if self.reloj is None:
            return Situacion(self.civ, self.equipo)
        return situacion(self.civ, self.equipo, self.reloj.edades, self.reloj.investigadas, self.reloj.tiempo())
