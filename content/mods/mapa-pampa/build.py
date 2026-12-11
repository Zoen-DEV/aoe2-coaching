"""Construye el mod "Mapa Pampa": el mapa aleatorio Pampa.rms como mod local.

Antes de empaquetar, comprueba el script contra los mapas oficiales del juego
(resources/_common/drs/gamedata_x2), porque el juego no avisa de los errores: un comando
mal escrito simplemente se ignora y el mapa sale distinto.

- llaves { }, if/elseif/else/endif y start_random/end_random bien cerrados;
- solo las secciones <...> que existen, en el orden del juego;
- cada comando (palabra en minúsculas) aparece en algún mapa oficial;
- cada nombre en mayúsculas está definido en el propio script (#const, #define,
  create_object_group) o el juego lo trae de serie (random_map.def, o se usa en los mapas
  oficiales sin que ninguno lo defina, como MAPSIZE_TINY); y el script no redefine ninguno
  de esos;
- el archivo es ASCII (ningún mapa oficial usa otros caracteres).

Uso: py content/mods/mapa-pampa/build.py [--install]

--install  copia el mod a la carpeta de mods locales del juego (hay que reiniciar el juego).
"""

import json
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
RAIZ = HERE.parents[2]  # raíz del monorepo
sys.path.insert(0, str(RAIZ / "apps" / "desktop"))  # rutas.py: busca el juego y el perfil
import rutas  # noqa: E402

_JUEGO, _PERFIL = rutas.para_scripts()
OFICIALES = _JUEGO / "resources" / "_common" / "drs" / "gamedata_x2"
MAPA = HERE / "Pampa.rms"
INSTALL_NAME = "mapa-pampa"
MOD_DIR = RAIZ / "build" / "mods" / INSTALL_NAME
OUT_DIR = MOD_DIR / "resources" / "_common" / "random-map-scripts"
LOCAL_MODS = _PERFIL / "mods" / "local"

# Sin comillas en los textos: el juego corta ahí la descripción y pierde el título.
INFO = {
    "Title": "Mapa Pampa",
    "Description": "Mapa aleatorio competitivo al estilo Arabia, ambientado en la pampa húmeda argentina: "
                   "llanura verde casi plana, lagunas con peces, montes aislados, vacas, ñandúes y venados. "
                   "Mismos recursos para todos los jugadores. Aparece como Pampa en los mapas personalizados.",
    "Author": "enzoholgadodev",
}

SECCIONES = ["<PLAYER_SETUP>", "<LAND_GENERATION>", "<ELEVATION_GENERATION>", "<CLIFF_GENERATION>",
             "<TERRAIN_GENERATION>", "<CONNECTION_GENERATION>", "<OBJECTS_GENERATION>"]
RE_MAYUS = re.compile(r"^[A-Z0-9_]*[A-Z][A-Z0-9_]*$")
RE_MINUS = re.compile(r"^[a-z_][a-z0-9_]*$")


def palabras(texto: str) -> list[tuple[int, str]]:
    """(línea, palabra) sin comentarios. Los comentarios van entre /* y */ separados por espacios."""
    out, en_comentario = [], 0
    for n, linea in enumerate(texto.splitlines(), 1):
        for p in linea.split():
            if p.startswith("/*"):
                en_comentario += 1
            if not en_comentario:
                out.append((n, p))
            if p.endswith("*/") and en_comentario:
                en_comentario -= 1
    return out


def vocabulario_oficial() -> tuple[set[str], set[str], set[str]]:
    """(comandos, nombres usados, nombres definidos) de todos los mapas e includes oficiales."""
    archivos = [p for p in OFICIALES.rglob("*") if p.suffix in (".rms", ".rms2", ".inc")]
    if not archivos:
        raise SystemExit(f"no encuentro los mapas oficiales en {OFICIALES}")
    comandos, usados, definidos = set(), set(), set()
    for p in archivos:
        ps = [w for _, w in palabras(p.read_text(encoding="latin-1"))]
        for i, w in enumerate(ps):
            if RE_MINUS.match(w):
                comandos.add(w)
            elif RE_MAYUS.match(w):
                usados.add(w)
            if w in ("#const", "#define") and i + 1 < len(ps):
                definidos.add(ps[i + 1])
    return comandos, usados, definidos


def validar(texto: str) -> list[str]:
    errores = []
    try:
        texto.encode("ascii")
    except UnicodeEncodeError as e:
        linea = texto[:e.start].count("\n") + 1
        errores.append(f"línea {linea}: carácter no ASCII {texto[e.start]!r}")

    comandos, usados, definidos_oficiales = vocabulario_oficial()
    # random_map.def: los nombres que el juego carga siempre, antes de cada mapa.
    ps_def = [w for _, w in palabras((OFICIALES / "random_map.def").read_text(encoding="latin-1"))]
    de_fabrica = {ps_def[i + 1] for i, w in enumerate(ps_def) if w in ("#const", "#define") and i + 1 < len(ps_def)}
    de_serie = (usados - definidos_oficiales) | de_fabrica
    ps = palabras(texto)
    propios = {ps[i + 1][1] for i, (_, w) in enumerate(ps)
               if w in ("#const", "#define", "create_object_group") and i + 1 < len(ps)}

    llaves, pila, secciones = 0, [], []
    for i, (n, w) in enumerate(ps):
        anterior = ps[i - 1][1] if i else ""
        if w == "{":
            llaves += 1
        elif w == "}":
            llaves -= 1
            if llaves < 0:
                errores.append(f"línea {n}: '}}' sin abrir")
                llaves = 0
        elif w in ("if", "start_random"):
            pila.append((w, n))
        elif w in ("elseif", "else") and (not pila or pila[-1][0] != "if"):
            errores.append(f"línea {n}: '{w}' fuera de un if")
        elif w in ("endif", "end_random"):
            esperado = "if" if w == "endif" else "start_random"
            if not pila or pila[-1][0] != esperado:
                errores.append(f"línea {n}: '{w}' sin su {esperado}")
            else:
                pila.pop()
        elif w.startswith("<"):
            if w not in SECCIONES:
                errores.append(f"línea {n}: sección desconocida {w}")
            secciones.append(w)
        elif w.startswith("#"):
            if w not in ("#const", "#define", "#include_drs", "#includeXS"):
                errores.append(f"línea {n}: directiva desconocida {w}")
        elif RE_MINUS.match(w):
            if w not in comandos:
                errores.append(f"línea {n}: comando desconocido '{w}'")
        elif RE_MAYUS.match(w):
            define = anterior in ("#const", "#define", "create_object_group")
            if not define and w not in propios and w not in de_serie:
                errores.append(f"línea {n}: '{w}' no está definido (ni lo trae el juego)")
            if define and w in de_serie:
                errores.append(f"línea {n}: '{w}' ya lo define el juego; usa otro nombre")
    if llaves:
        errores.append(f"llaves sin cerrar: {llaves}")
    for w, n in pila:
        errores.append(f"línea {n}: '{w}' sin cerrar")
    orden = [s for s in SECCIONES if s in secciones]
    if secciones != orden:
        errores.append(f"secciones fuera de orden: {' '.join(secciones)}")
    return errores


def construir() -> None:
    texto = MAPA.read_text(encoding="utf-8")
    errores = validar(texto)
    if errores:
        raise SystemExit("Pampa.rms tiene errores:\n  " + "\n  ".join(errores))
    print("Pampa.rms: validado contra los mapas oficiales")
    if MOD_DIR.exists():
        shutil.rmtree(MOD_DIR)
    OUT_DIR.mkdir(parents=True)
    shutil.copyfile(MAPA, OUT_DIR / MAPA.name)
    (MOD_DIR / "info.json").write_text(json.dumps(INFO, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"-> {MOD_DIR}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    construir()
    if "--install" in sys.argv[1:]:
        destino = LOCAL_MODS / INSTALL_NAME
        if destino.exists():
            shutil.rmtree(destino)
        shutil.copytree(MOD_DIR, destino)
        print(f"Instalado en {destino}. Reinicia el juego para cargarlo.")


if __name__ == "__main__":
    main()
