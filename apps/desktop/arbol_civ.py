"""Árbol tecnológico de cada civilización, leído del juego instalado (no va con la app).

El juego trae uno por civilización en resources/_common/dat/CivTechTrees/<NOMBRE>.json:
cada nodo es una unidad, una mejora de unidad o una tecnología, con su estado
("NotAvailable" si la civilización no lo tiene), la edad en la que aparece y, en las
mejoras de unidad, la tecnología que las activa ("Trigger Tech ID": el ballestero, la
100). La calculadora de aldeanos de la partida lo usa para enseñar solo las unidades de
la civilización y para saber qué mejora de su lista es cada tecnología investigada.

Unidades y tecnologías comparten números de nodo (la 8 es la vigilancia y el arquero
de tiro largo): por eso se separan por tipo. Sin juego, o con un archivo que no se
entiende, cargar() devuelve None y la calculadora sigue sin filtrar.
"""

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path

import civilizaciones

log = logging.getLogger("aoe2c")

CARPETA = Path("resources") / "_common" / "dat" / "CivTechTrees"
TIPOS_UNIDAD = {"Unit", "UniqueUnit", "RegionalUnit", "UnitUpgrade"}
TIPOS_TECNOLOGIA = {"Research", "UniqueTech", "RegionalTech"}
NO_DISPONIBLE = "NotAvailable"
# Nombre en inglés de civilizaciones.py -> nombre del archivo, cuando no es el mismo en mayúsculas.
ARCHIVOS = {"Maya": "MAYANS", "Inca": "INCAS", "Hindustanis": "INDIANS", "Magyars": "MAGYAR"}


@dataclass
class Arbol:
    unidades: dict[int, tuple[bool, int]] = field(default_factory=dict)  # unidad -> (disponible, edad)
    activadora: dict[int, int] = field(default_factory=dict)  # mejora de unidad -> tecnología que la activa
    tecnologias: dict[str, int] = field(default_factory=dict)  # nombre en inglés -> tecnología

    def disponible(self, unidad: int) -> bool | None:
        """True o False si el árbol tiene la unidad; None si no aparece en él."""
        nodo = self.unidades.get(unidad)
        return None if nodo is None else nodo[0]

    def edad(self, unidad: int) -> int | None:
        nodo = self.unidades.get(unidad)
        return None if nodo is None else nodo[1]

    def tecnologia(self, nombre: str) -> int | None:
        """La tecnología con ese nombre: la investigación o la que activa esa mejora de unidad."""
        return self.tecnologias.get(nombre.lower())


def archivo(civ: int, juego: Path | None) -> Path | None:
    en = civilizaciones.nombre(civ, ingles=True)
    if not en or juego is None:
        return None
    return Path(juego) / CARPETA / f"{ARCHIVOS.get(en, en.upper().replace(' ', '_'))}.json"


def leer(datos: dict) -> Arbol:
    a = Arbol()
    for n in datos.get("civ_techs_units", []):
        try:
            tipo, id_, nombre = n["Node Type"], int(n["Node ID"]), str(n.get("Name", ""))
        except (KeyError, TypeError, ValueError):
            continue
        disponible = n.get("Node Status") != NO_DISPONIBLE
        if tipo in TIPOS_UNIDAD:
            a.unidades[id_] = (disponible, int(n.get("Age ID") or 1))
            activa = n.get("Trigger Tech ID")
            if isinstance(activa, int) and activa > 0:
                a.activadora[id_] = activa
                a.tecnologias.setdefault(nombre.lower(), activa)
        elif tipo in TIPOS_TECNOLOGIA:
            a.tecnologias[nombre.lower()] = id_
    return a


_cache: dict[Path, Arbol | None] = {}


def cargar(civ: int, juego: Path | None) -> Arbol | None:
    ruta = archivo(civ, juego)
    if ruta is None:
        return None
    if ruta not in _cache:
        try:
            _cache[ruta] = leer(json.loads(ruta.read_text(encoding="utf-8")))
        except (OSError, ValueError, AttributeError) as e:
            log.info("árbol de %s: %s", ruta.name, e)
            _cache[ruta] = None
    return _cache[ruta]
