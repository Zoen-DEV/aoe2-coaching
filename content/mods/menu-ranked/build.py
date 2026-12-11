"""Construye el mod "Menú ranked": menú principal minimalista para clasificatorias y escaramuzas.

Copia los XAML de content/mods/menu-ranked/xaml/ a build/mods/menu-ranked/resources/_common/wpfg/
(raíz del monorepo), añade la letra Cinzel (la de los títulos del panel, en wpfg/fonts, con su
licencia OFL) y escribe info.json. Antes comprueba, contra los archivos del juego:

- que los XAML están bien formados;
- que conservan todos los x:Name del original (el código del juego busca los botones por nombre);
- que cada {StaticResource ...} que usan existe en el juego o en el propio archivo.

Uso: py content/mods/menu-ranked/build.py [--install]

--install  copia el mod a la carpeta de mods locales del juego (hay que reiniciar el juego).
"""

import json
import re
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
RAIZ = HERE.parents[2]  # raíz del monorepo
sys.path.insert(0, str(RAIZ / "apps" / "desktop"))  # rutas.py: busca el juego y el perfil
import rutas  # noqa: E402
import fuente_titulos  # noqa: E402  Cinzel Bold, la letra de títulos del panel y de la web

_JUEGO, _PERFIL = rutas.para_scripts()
WPFG_JUEGO = _JUEGO / "resources" / "_common" / "wpfg"
FUENTE = HERE / "xaml"  # misma estructura que wpfg
MOD_DIR = RAIZ / "build" / "mods" / "menu-ranked"
OUT_DIR = MOD_DIR / "resources" / "_common" / "wpfg"
LOCAL_MODS = _PERFIL / "mods" / "local"
INSTALL_NAME = "menu-ranked"

INFO = {
    "Title": "Menú ranked",
    "Description": "Menú principal minimalista: Multijugador (clasificatorias) y Un jugador (escaramuzas) "
                   "como dos tarjetas grandes en el centro; el resto de opciones pasan a iconos con ayuda "
                   "en una barra fina a la izquierda. La ventana de perfil y sus estadísticas, más "
                   "limpias y con los colores de AoE2 Coaching. Solo cambia el aspecto de los menús.",
    "Author": "enzoholgadodev",
}

X = "{http://schemas.microsoft.com/winfx/2006/xaml}"
RE_RECURSO = re.compile(r"\{StaticResource\s+([^}\s]+)\s*\}")
RE_CLAVE = re.compile(r'x:Key="([^"]+)"')


def nombres(arbol: ET.ElementTree) -> set[str]:
    return {e.get(f"{X}Name") for e in arbol.iter() if e.get(f"{X}Name")}


def claves_del_juego() -> set[str]:
    claves = set()
    for p in WPFG_JUEGO.rglob("*.xaml"):
        claves |= set(RE_CLAVE.findall(p.read_text(encoding="utf-8-sig", errors="replace")))
    return claves


def verificar(propio: Path, original: Path, claves: set[str]) -> None:
    texto = propio.read_text(encoding="utf-8")
    arbol = ET.parse(propio)  # falla si el XML está mal formado
    faltan = nombres(ET.parse(original)) - nombres(arbol)
    if faltan:
        raise SystemExit(f"{propio.name}: faltan x:Name del original: {', '.join(sorted(faltan))}")
    desconocidos = set(RE_RECURSO.findall(texto)) - claves - set(RE_CLAVE.findall(texto))
    if desconocidos:
        raise SystemExit(f"{propio.name}: recursos que no existen en el juego: {', '.join(sorted(desconocidos))}")
    print(f"  {propio.relative_to(FUENTE).as_posix()}: {len(nombres(arbol))} x:Name, verificado")


def construir() -> None:
    if not WPFG_JUEGO.is_dir():
        raise SystemExit(f"no encuentro {WPFG_JUEGO}")
    claves = claves_del_juego()
    if MOD_DIR.exists():
        shutil.rmtree(MOD_DIR)
    for propio in sorted(FUENTE.rglob("*.xaml")):
        rel = propio.relative_to(FUENTE)
        original = WPFG_JUEGO / rel
        if not original.is_file():
            raise SystemExit(f"{rel}: el juego no tiene ese archivo (¿cambió de nombre?)")
        verificar(propio, original, claves)
        destino = OUT_DIR / rel
        destino.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(propio, destino)
    # Cinzel para los títulos de la ventana de perfil (FontFamily .../Fonts/#Cinzel)
    fuentes = OUT_DIR / "fonts"
    fuentes.mkdir(parents=True, exist_ok=True)
    (fuentes / "Cinzel-Bold.ttf").write_bytes(fuente_titulos.TTF)
    (fuentes / "Cinzel-OFL.txt").write_text(fuente_titulos.LICENCIA, encoding="utf-8")
    MOD_DIR.mkdir(parents=True, exist_ok=True)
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
        print(f"Instalado en {destino}. Actívalo en el menú Mods del juego y reinícialo.")


if __name__ == "__main__":
    main()
