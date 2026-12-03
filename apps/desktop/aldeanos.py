"""Calculadora de aldeanos: cuántos hacen falta en cada recurso para producir unidades
sin parar (página Aldeanos del panel, aldeanos_ui.py).

Los datos (ritmos, bonus, unidades) son los de la calculadora de Survivalist, en
aldeanos_datos.py. Por cada edificio produciendo una unidad sin parar, los aldeanos de
un recurso son coste / (ritmo × tiempo de producción): lo que cuesta la unidad partido
por lo que recoge un aldeano mientras sale. El coste y el tiempo cambian con el bonus de
civilización y las mejoras marcadas; el ritmo, con el bonus económico. Las cuentas son
las mismas que las de la página original, para que den los mismos números.
"""

from dataclasses import dataclass, field

import aldeanos_datos as D
import civilizaciones
import nombres_juego
import textos

RECURSOS = ("food", "wood", "gold", "stone")
# Forma de recoger que se elige al principio en cada recurso.
RITMO_DEFECTO = {"food": "wheelbarrow", "wood": "bow saw", "gold": "gold mining", "stone": "stone mining"}

_BASE = {clave: (recurso, ritmo) for clave, recurso, ritmo in D.RITMOS}
_ECO = dict(D.ECO)
_ECO_EXTRA = dict(D.ECO_EXTRA)


@dataclass
class Linea:
    """Una unidad elegida: cuántos edificios la producen, el bonus de civilización (su
    nombre en aldeanos_datos, o None) y las mejoras marcadas (posición en su lista)."""
    unidad: str
    cantidad: int = 1
    civ: str | None = None
    mejoras: set[int] = field(default_factory=set)

    def a_config(self) -> dict:
        return {"u": self.unidad, "n": self.cantidad, "civ": self.civ, "m": sorted(self.mejoras)}

    @staticmethod
    def de_config(d) -> "Linea | None":
        try:
            u = d["u"]
            if u not in D.UNIDADES:
                return None
            datos = D.UNIDADES[u]
            civ = d.get("civ") if any(o["nombre"] == d.get("civ") for o in datos["civ"]) else None
            mejoras = {int(i) for i in d.get("m", []) if 0 <= int(i) < len(datos["mejoras"])}
            return Linea(u, max(1, min(99, int(d.get("n", 1)))), civ, mejoras)
        except (KeyError, TypeError, ValueError, AttributeError):
            return None


# --- Ritmos -------------------------------------------------------------------

def ritmos(eco: str | None = None, extras=()) -> dict[str, float]:
    """Recursos por segundo de cada forma de recoger, con el bonus económico elegido y
    las casillas marcadas. Un bonus es un aumento (0.15 = +15 %) o, en texto, el ritmo
    por minuto que sustituye al normal (las granjas de los aztecas)."""
    r = {clave: ritmo for clave, (_rec, ritmo) in _BASE.items()}
    for bonus in [_ECO.get(eco or "", {})] + [_ECO_EXTRA[e] for e in extras if e in _ECO_EXTRA]:
        for clave, valor in bonus.items():
            if clave not in r:
                continue
            if isinstance(valor, str):
                r[clave] = float(valor) / 60
            else:
                r[clave] *= 1 + valor
    return r


def formas(recurso: str) -> list[str]:
    """Las formas de recoger un recurso, en el orden de la página."""
    return [clave for clave, rec, _ in D.RITMOS if rec == recurso]


# --- Coste y tiempo -----------------------------------------------------------

def _numero(texto: str) -> int:
    """parseInt de JavaScript: la parte entera de un número escrito."""
    return int(float(texto))


def coste_y_tiempo(linea: Linea) -> tuple[dict[str, float], float]:
    """Coste (por recurso) y tiempo de producción de la unidad con su bonus de
    civilización y sus mejoras, aplicados como en la página original: primero el bonus
    sobre el coste base, luego las mejoras en orden sobre el coste ya cambiado."""
    datos = D.UNIDADES[linea.unidad]
    coste: dict[str, float] = dict(datos["coste"])
    tiempo, divisor = datos["tiempo"], 1.0

    def poner_tiempo(m: dict):
        nonlocal tiempo, divisor
        if "tiempo" in m:
            if m["divisor"]:
                divisor *= m["tiempo"]
            else:
                tiempo = m["tiempo"]

    civ = next((o for o in datos["civ"] if o["nombre"] == linea.civ), None)
    if civ:
        poner_tiempo(civ)
        for rec, cambio in civ.get("coste", {}).items():
            base = datos["coste"].get(rec)
            if not base:
                continue
            if cambio.startswith("0"):  # "0.2": un 20 % más barato
                coste[rec] = int(base * (1 - float(cambio)))
            else:  # "-45", "+45" o "45": se suma
                coste[rec] = int(base + _numero(cambio))
    for i, m in enumerate(datos["mejoras"]):
        if i not in linea.mejoras:
            continue
        poner_tiempo(m)
        for rec, cambio in m.get("coste", {}).items():
            fuente = m.get("base", rec)
            if fuente not in coste:
                continue
            base = _numero(str(coste[fuente]))
            actual = _numero(str(coste.get(rec, 0)))
            if cambio.startswith("0"):  # "0.25": un 25 % (del coste de `fuente`) menos
                actual -= base * float(cambio)
            elif cambio.startswith(("-", "+")):
                entero = float(cambio[1:]).is_integer()
                actual += _numero(cambio) if entero else base * float(cambio)
            else:
                actual += _numero(cambio)
            coste[rec] = actual
    return coste, round(tiempo / divisor, 2)


def necesarios(lineas: list[Linea], elegidos: dict[str, str], tabla: dict[str, float]) -> dict[str, float]:
    """Aldeanos de cada recurso para producir todas las líneas sin parar, con la forma
    de recoger elegida en cada recurso (`elegidos`) y los ritmos de `tabla`."""
    total = dict.fromkeys(RECURSOS, 0.0)
    for linea in lineas:
        for rec, valor in de_linea(linea, elegidos, tabla).items():
            total[rec] += valor
    return total


def de_linea(linea: Linea, elegidos: dict[str, str], tabla: dict[str, float]) -> dict[str, float]:
    coste, tiempo = coste_y_tiempo(linea)
    salida = {}
    for rec in RECURSOS:
        valor = _numero(str(coste.get(rec, 0)))
        ritmo = tabla.get(elegidos.get(rec, RITMO_DEFECTO[rec]), 0)
        if valor > 0 and ritmo > 0 and tiempo > 0:
            salida[rec] = linea.cantidad * valor / (ritmo * tiempo)
    return salida


# --- Nombres ------------------------------------------------------------------

_RITMOS_NOMBRE = {
    "farmer": ("Granja", "Farm"),
    "farm heavy plow": ("Granja · arado pesado", "Farm · Heavy Plow"),
    "wheelbarrow": ("Granja · carretilla", "Farm · Wheelbarrow"),
    "wheelbarrow heavy plow": ("Granja · carretilla, arado", "Farm · Wheelbarrow, Plow"),
    "hand cart": ("Granja · carro de mano", "Farm · Hand Cart"),
    "herder": ("Pastura", "Pasture"),
    "pasture wheelbarrow": ("Pastura · carretilla", "Pasture · Wheelbarrow"),
    "pasture hand cart": ("Pastura · carro de mano", "Pasture · Hand Cart"),
    "hunter": ("Caza", "Hunting"),
    "shepherd": ("Ovejas", "Sheep"),
    "forager": ("Bayas", "Berries"),
    "fisherman": ("Pesca a pie", "Fisherman"),
    "fishing ship shore": ("Pesquero en la orilla", "Fishing Ship · shore"),
    "fishing ship deep": ("Pesquero en alta mar", "Fishing Ship · deep"),
    "fishing ship shore fishing lines": ("Pesquero en la orilla · hilo de pesca", "Fishing Ship · shore, Fishing Lines"),
    "fishing ship deep fishing lines": ("Pesquero en alta mar · hilo de pesca", "Fishing Ship · deep, Fishing Lines"),
    "fishing ship shore gillnets": ("Pesquero en la orilla · red agallera", "Fishing Ship · shore, Gillnets"),
    "fishing ship deep gillnets": ("Pesquero en alta mar · red agallera", "Fishing Ship · deep, Gillnets"),
    "fish trap": ("Trampa para peces", "Fish Trap"),
    "fish trap gillnets": ("Trampa para peces · red agallera", "Fish Trap · Gillnets"),
    "feitoria food": ("Factoría", "Feitoria"),
    "relic food": ("Reliquia (comida)", "Relic (food)"),
    "lumberjack": ("Leñador", "Lumberjack"),
    "double-bit axe": ("Hacha de doble filo", "Double-Bit Axe"),
    "bow saw": ("Sierra de arco", "Bow Saw"),
    "two-man saw": ("Sierra a dos", "Two-Man Saw"),
    "feitoria wood": ("Factoría", "Feitoria"),
    "wood from berries": ("Madera de las bayas", "Wood from berries"),
    "gold miner": ("Minero de oro", "Gold Miner"),
    "gold mining": ("Minería aurífera", "Gold Mining"),
    "gold shaft mining": ("Pozo minero aurífero", "Gold Shaft Mining"),
    "oyster gatherer": ("Ostras", "Oysters"),
    "fishing ship oysters": ("Pesquero en ostras", "Fishing Ship · oysters"),
    "fishing ship oysters fishing lines": ("Pesquero en ostras · hilo de pesca", "Fishing Ship · oysters, Fishing Lines"),
    "fishing ship oysters gillnets": ("Pesquero en ostras · red agallera", "Fishing Ship · oysters, Gillnets"),
    "relic": ("Reliquia", "Relic"),
    "trade cart": ("Carreta de mercancías", "Trade Cart"),
    "feitoria gold": ("Factoría", "Feitoria"),
    "gold from stone": ("Oro de la piedra", "Gold from stone"),
    "gold from stone mining": ("Oro de la piedra · canteras", "Gold from stone · Stone Mining"),
    "gold from stone shaft": ("Oro de la piedra · pozo de cantera", "Gold from stone · Stone Shaft Mining"),
    "gold from shepherd": ("Oro de las ovejas", "Gold from sheep"),
    "gold from hunter": ("Oro de la caza", "Gold from hunting"),
    "gold from fishing ship shore": ("Oro del pesquero en la orilla", "Gold from Fishing Ship · shore"),
    "gold from fishing ship deep": ("Oro del pesquero en alta mar", "Gold from Fishing Ship · deep"),
    "gold from fish trap": ("Oro de la trampa para peces", "Gold from Fish Trap"),
    "stone miner": ("Minero de piedra", "Stone Miner"),
    "stone mining": ("Canteras", "Stone Mining"),
    "stone shaft mining": ("Pozo de cantera", "Stone Shaft Mining"),
    "feitoria stone": ("Factoría", "Feitoria"),
}
_EDADES = {"Dark Age": ("Edad Oscura", "Dark Age"), "Feudal Age": ("Edad Feudal", "Feudal Age"),
           "Castle Age": ("Edad de los Castillos", "Castle Age"), "Imperial Age": ("Edad Imperial", "Imperial Age")}
_EDADES_CORTAS = {"Dark Age": ("Oscura", "Dark"), "Feudal Age": ("Feudal", "Feudal"),
                  "Castle Age": ("Castillos", "Castle"), "Imperial Age": ("Imperial", "Imperial")}
_CIVS_EXTRA = {"Mayans": "Maya", "Incas": "Inca"}  # nombre de la página -> el del juego
_ECO_NOMBRE = {
    "Stronger Eco Techs": ("mejoras económicas", "stronger eco techs"),
    "Farms": ("granjas", "farms"), "Hunters": ("caza", "hunters"), "Shepherds": ("ovejas", "shepherds"),
    "Lumberjacks": ("leñadores", "lumberjacks"), "Foragers": ("bayas", "foragers"),
    "Stone Miners": ("piedra", "stone miners"), "Gold Miners": ("oro", "gold miners"),
    "5% Everything": ("+5 % en todo", "+5% everything"),
    "10% Everything Near Church": ("+10 % cerca de una iglesia", "+10% near a church"),
    "Food drop-off +5%": ("+5 % de comida al dejarla", "food drop-off +5%"),
}
_ECO_EXTRA_NOMBRE = {"Aztec Relics": ("Reliquias aztecas", "Aztec relics"),
                     "Grand Trunk Road": ("Camino del Gran Tronco", "Grand Trunk Road"),
                     "Spanish Trade": ("Comercio español", "Spanish trade")}
_MEJORAS_NOMBRE = {
    "Circumnavigation": ("Circunnavegación", "Circumnavigation"),
    "Elite Composite Bowman": ("Arquero compuesto de élite", "Elite Composite Bowman"),
    "Elite Ratha (Ranged)": ("Ratha de élite (a distancia)", "Elite Ratha (Ranged)"),
    "Heavy Mounted Crossbowman": ("Ballestero a caballo pesado", "Heavy Mounted Crossbowman"),
    "Xolotl Warrior": ("Guerrero xólotl", "Xolotl Warrior"),
}
_TABLAS = {"unidad": nombres_juego.UNIDADES, "edificio": nombres_juego.EDIFICIOS, "tecnologia": nombres_juego.TECNOLOGIAS}


def _en() -> int:
    return 1 if textos.idioma() == "en" else 0


def nombre_civ(en: str) -> str:
    """Nombre de una civilización a partir del inglés de la página ("Mayans")."""
    juego = _CIVS_EXTRA.get(en, en)
    for es_, en_ in civilizaciones.NOMBRES.values():
        if en_ == juego:
            return en_ if _en() else es_
    return en


def nombre_ritmo(clave: str) -> str:
    return _RITMOS_NOMBRE.get(clave, (clave.capitalize(), clave.capitalize()))[_en()]


def nombre_unidad(clave: str) -> str:
    ref = D.UNIDADES[clave]["ref"]
    if ref:
        return _TABLAS[ref[0]][ref[1]][_en()]
    titulo = clave.title()
    return _MEJORAS_NOMBRE.get(titulo, (titulo, titulo))[_en()]


def _nombre_bonus(nombre: str, corto: bool = False) -> str:
    """"Mayans Civ Bonus" -> "Mayas"; "Mayans - Castle Age" -> "Mayas · Edad de los Castillos";
    "Goths Team Bonus" -> "Godos (equipo)"."""
    if nombre.endswith(" Civ Bonus"):
        return nombre_civ(nombre[:-len(" Civ Bonus")])
    if nombre.endswith(" Team Bonus"):
        return nombre_civ(nombre[:-len(" Team Bonus")]) + (" (team)" if _en() else " (equipo)")
    if " - " in nombre:
        civ, edad = nombre.split(" - ", 1)
        edades = _EDADES_CORTAS if corto else _EDADES
        return f"{nombre_civ(civ)} · {edades.get(edad, (edad, edad))[_en()]}"
    return nombre


def nombre_civ_unidad(nombre: str) -> str:
    """Bonus de civilización de una unidad, en corto: "Maya · Castillos"."""
    return _nombre_bonus(nombre, corto=True)


def nombre_mejora(m: dict) -> str:
    if m.get("ref"):
        tipo, id_ = m["ref"]
        return _TABLAS[tipo][id_][_en()]
    n = m["nombre"]
    if n in _MEJORAS_NOMBRE:
        return _MEJORAS_NOMBRE[n][_en()]
    partes = n.split()
    if len(partes) == 2 and partes[0].isdigit() and partes[1] == "Villagers":
        return f"{partes[0]} villagers" if _en() else f"{partes[0]} aldeanos"
    if n.endswith(" Second Build Time") and partes[0].isdigit():
        return f"{partes[0]} s build time" if _en() else f"{partes[0]} s de construcción"
    return _nombre_bonus(n)


def nombre_eco(nombre: str) -> str:
    if nombre == "Generic":
        return "Generic" if _en() else "Genérico"
    if "(" in nombre and nombre.endswith(")"):
        civ, que = nombre[:-1].split(" (", 1)
        return f"{nombre_civ(civ)} · {_ECO_NOMBRE.get(que, (que, que))[_en()]}"
    return _nombre_bonus(nombre)


def nombre_eco_extra(nombre: str) -> str:
    return _ECO_EXTRA_NOMBRE.get(nombre, (nombre, nombre))[_en()]


def eco_opciones() -> list[str]:
    return [n for n, _ in D.ECO]


def eco_extras() -> list[str]:
    return [n for n, _ in D.ECO_EXTRA]


def categorias() -> list[list[str]]:
    return D.CATEGORIAS


# Nombre de cada categoría de la página, en su orden (la prueba comprueba que siguen
# siendo las mismas: la primera unidad de cada una).
_CATEGORIAS_NOMBRE = [("Economía", "Economy"), ("Infantería", "Infantry"), ("Arqueros", "Archers"),
                      ("Caballería", "Cavalry"), ("Monasterio", "Monastery"), ("Asedio", "Siege"),
                      ("Unidades únicas", "Unique units"), ("Barcos", "Ships"), ("Edificios", "Buildings")]
PRIMERA_DE_CATEGORIA = ["villager", "militia", "archer", "scout cavalry", "monk", "battering ram", "trebuchet",
                        "fire galley", "house"]


def nombre_categoria(k: int) -> str:
    return _CATEGORIAS_NOMBRE[k][_en()] if k < len(_CATEGORIAS_NOMBRE) else ""


# --- Iconos (rutas de widgetui/textures/ingame, ver iconos_juego.py) ----------

# Edificios por ID (nombres_juego.py no trae sus iconos).
_ICONOS_EDIFICIOS = {
    12: "buildings/002_barracks_1.DDS", 50: "buildings/035_farm.DDS", 70: "buildings/034_house.DDS",
    72: "buildings/030_palisade.DDS", 79: "buildings/025_tower.DDS", 82: "buildings/007_castle.DDS",
    101: "buildings/023_stable_1.DDS", 117: "buildings/031_stone_wall.DDS", 236: "buildings/042_bombard_tower.DDS",
    487: "buildings/036_gate.DDS", 792: "buildings/044_palisade_gate.DDS", 1021: "buildings/053_feitoria.DDS",
    1251: "buildings/055_krepost.DDS", 1665: "buildings/084_donjon.DDS", 1754: "buildings/087_caravanserai.dds",
    1806: "buildings/088_fortified_church.dds", 1889: "buildings/096_pasture.dds",
}
_TEC, _UNI = nombres_juego.ICONOS_TECNOLOGIAS, nombres_juego.ICONOS_UNIDADES
# Forma de recoger: la primera regla cuyo texto aparece en su clave (la mejora más
# concreta primero; si no hay mejora, el edificio donde se recoge o se deja).
_ICONOS_RITMO = [
    ("gillnets", _TEC.get(65)), ("fishing lines", _TEC.get(906)), ("hand cart", _TEC.get(249)),
    ("wheelbarrow", _TEC.get(213)), ("heavy plow", _TEC.get(13)), ("two-man saw", _TEC.get(221)),
    ("bow saw", _TEC.get(203)), ("double-bit axe", _TEC.get(202)), ("gold shaft", _TEC.get(182)),
    ("gold mining", _TEC.get(55)), ("stone shaft", _TEC.get(279)), ("stone mining", _TEC.get(278)),
    ("feitoria", _ICONOS_EDIFICIOS[1021]), ("fish trap", "buildings/041_fish_trap.DDS"),
    ("fishing ship", _UNI.get(13)), ("trade cart", _UNI.get(128)), ("relic", _UNI.get(125)),
    ("herder", _ICONOS_EDIFICIOS[1889]), ("pasture", _ICONOS_EDIFICIOS[1889]), ("farmer", _ICONOS_EDIFICIOS[50]),
    ("lumberjack", "buildings/040_lumber_camp.DDS"), ("stone", "buildings/039_mining_camp.DDS"),
    ("miner", "buildings/039_mining_camp.DDS"), ("hunter", "buildings/019_mill_1.DDS"),
    ("shepherd", "buildings/019_mill_1.DDS"), ("forager", "buildings/019_mill_1.DDS"),
    ("berries", "buildings/019_mill_1.DDS"), ("", _UNI.get(83)),  # pesca a pie y ostras: el aldeano
]


def _ruta_ref(ref) -> str | None:
    if not ref:
        return None
    tipo, id_ = ref
    return {"unidad": _UNI, "tecnologia": _TEC, "edificio": _ICONOS_EDIFICIOS}[tipo].get(id_)


def ruta_icono(clave: str) -> str | None:
    """Icono de una unidad o edificio de la lista, si tiene."""
    return _ruta_ref(D.UNIDADES[clave]["ref"])


def icono_ritmo(clave: str) -> str | None:
    return next((ruta for texto, ruta in _ICONOS_RITMO if texto in clave), None)


def icono_mejora(m: dict) -> str | None:
    return _ruta_ref(m.get("ref"))


def todos_los_iconos() -> set[str]:
    """Los iconos que puede pintar la página (para leerlos de una vez)."""
    rutas = {icono_ritmo(c) for c, _r, _v in D.RITMOS}
    for clave, datos in D.UNIDADES.items():
        rutas.add(ruta_icono(clave))
        rutas |= {icono_mejora(m) for m in datos["mejoras"]}
    return rutas - {None}
