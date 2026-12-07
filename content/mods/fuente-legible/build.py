"""Construye el mod "Fuente legible".

El juego no dibuja los textos de la partida (descripciones, ayudas, recursos...) con los
.ttf, sino con un atlas de campos de distancia ya generado en resources/_common/fonts:

- combined.box + combined_0000..0005.dds: la fuente normal (Times New Roman Negrita).
- combined_sansserif.*: la de la opción "fuente sans serif" del juego (Arial).

Este script dibuja con Inter (la trae el propio juego, licencia OFL) las letras latinas,
griegas y cirílicas y la puntuación, las guarda en una página nueva del atlas y apunta a
ellas en el .box. El resto de glyphs (chino, japonés, coreano, devanagari...) siguen en
las páginas originales del juego, que el mod no toca.

Uso: py content/mods/fuente-legible/build.py [--install] [--peso 500]

--peso     grosor de Inter (400 normal, 500 media, 600 seminegrita), para probar.
--install  copia el mod a la carpeta de mods locales del juego (hay que reiniciar el juego).
"""

import json
import shutil
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
RAIZ = HERE.parents[2]  # raíz del monorepo
sys.path.insert(0, str(RAIZ / "apps" / "desktop"))  # rutas.py: busca el juego y el perfil
import rutas  # noqa: E402

_JUEGO, _PERFIL = rutas.para_scripts()
FONTS = _JUEGO / "resources" / "_common" / "fonts"
INTER = _JUEGO / "resources" / "_common" / "wpfg" / "WPFUI" / "Common" / "Resources" / "Fonts" / "Inter.ttf"
INTER_LICENCIA = INTER.parent / "Inter" / "OFL.txt"
INSTALL_NAME = "fuente-legible"
MOD_DIR = RAIZ / "build" / "mods" / INSTALL_NAME
OUT_DIR = MOD_DIR / "resources" / "_common" / "fonts"
PREVIEW_DIR = HERE / "preview"
LOCAL_MODS = _PERFIL / "mods" / "local"
ATLASES = ("combined", "combined_sansserif")

# --- Ajustes de la fuente ----------------------------------------------------
PESO = 600        # Inter es variable: 400 normal, 500 media, 600 seminegrita
EM = 53.0         # tamaño de la fuente en px del atlas (lo que usan Times y Arial en el original)
BASE = 39.0       # línea base, en px desde el origen vertical del glyph (medido en el original)
RELLENO = 4       # px de margen alrededor de la tinta, como el original
PENDIENTE = 77.0  # cuánto sube el valor del campo por px de distancia (128 = borde), como el original
SUPER = 12        # supermuestreo para calcular las distancias
PAGINA = 2048
HUECO = 2         # px libres entre glyphs (evita que se mezclen en los mipmaps)

# Bloques que se redibujan con Inter (si Inter tiene el carácter).
BLOQUES = [
    (0x0020, 0x024F),  # latín básico, latín-1, latín extendido A y B
    (0x0250, 0x02FF),  # IPA y modificadores
    (0x0370, 0x03FF),  # griego
    (0x0400, 0x04FF),  # cirílico
    (0x1E00, 0x1EFF),  # latín extendido adicional (vietnamita)
    (0x2010, 0x205E),  # puntuación general (sin espacios de ancho cero)
    (0x20A0, 0x20CF),  # monedas
    (0x2100, 0x214F),  # símbolos de letras (™, №...)
    (0x2190, 0x21FF),  # flechas
    (0x2200, 0x22FF),  # operadores matemáticos
]
ESPACIOS = {0x20, 0xA0, 0x2002, 0x2005, 0x202F}


# --- Formato .box --------------------------------------------------------------
# Cabecera: versión, nº de glyphs, nº de páginas (int32) y tamaño de origen (float).
# Después un registro de 40 bytes por glyph: ancho, alto, u0, u1, v0, v1 (float),
# página (int32), desplazamiento x, desplazamiento y, avance (float). Al final, por
# glyph, (código, índice del registro) como dos uint16.

class Box:
    def __init__(self, ruta: Path):
        d = ruta.read_bytes()
        self.version, n, self.paginas, self.tam_origen = struct.unpack_from("<iiif", d, 0)
        self.glyphs = [list(struct.unpack_from("<6fi3f", d, 16 + i * 40)) for i in range(n)]
        cola = d[16 + n * 40:]
        if len(cola) != n * 4:
            raise SystemExit(f"{ruta.name}: formato inesperado")
        pares = struct.unpack_from(f"<{n * 2}H", cola)
        self.mapa = [(pares[2 * i], pares[2 * i + 1]) for i in range(n)]  # (código, índice)

    def indice(self) -> dict[int, int]:
        return {cp: i for cp, i in self.mapa}

    def guardar(self, ruta: Path) -> None:
        out = bytearray(struct.pack("<iiif", self.version, len(self.glyphs), self.paginas, self.tam_origen))
        for g in self.glyphs:
            out += struct.pack("<6fi3f", *g)
        for cp, i in self.mapa:
            out += struct.pack("<2H", cp, i)
        ruta.write_bytes(bytes(out))


# --- Caracteres que tiene la fuente (tabla cmap) -------------------------------

def caracteres_ttf(ruta: Path) -> set[int]:
    d = ruta.read_bytes()
    n = struct.unpack_from(">H", d, 4)[0]
    tablas = {d[12 + 16 * i: 16 + 16 * i]: struct.unpack_from(">I", d, 20 + 16 * i)[0] for i in range(n)}
    cmap = tablas[b"cmap"]
    out: set[int] = set()
    for k in range(struct.unpack_from(">H", d, cmap + 2)[0]):
        plat, enc, off = struct.unpack_from(">HHI", d, cmap + 4 + 8 * k)
        t = cmap + off
        fmt = struct.unpack_from(">H", d, t)[0]
        if fmt == 4 and plat in (0, 3):
            seg = struct.unpack_from(">H", d, t + 6)[0] // 2
            fin = struct.unpack_from(f">{seg}H", d, t + 14)
            ini = struct.unpack_from(f">{seg}H", d, t + 16 + 2 * seg)
            delta = struct.unpack_from(f">{seg}h", d, t + 16 + 4 * seg)
            ro_pos = t + 16 + 6 * seg
            ro = struct.unpack_from(f">{seg}H", d, ro_pos)
            for s in range(seg):
                for c in range(ini[s], fin[s] + 1):
                    if c == 0xFFFF:
                        continue
                    if ro[s] == 0:
                        gid = (c + delta[s]) & 0xFFFF
                    else:
                        p = ro_pos + 2 * s + ro[s] + 2 * (c - ini[s])
                        gid = struct.unpack_from(">H", d, p)[0]
                        gid = (gid + delta[s]) & 0xFFFF if gid else 0
                    if gid:
                        out.add(c)
        elif fmt == 12:
            ngr = struct.unpack_from(">I", d, t + 12)[0]
            for g in range(ngr):
                a, b, gid = struct.unpack_from(">III", d, t + 16 + 12 * g)
                out.update(range(a, b + 1))
    return out


# --- Glyphs nuevos -------------------------------------------------------------

def fuente(tam: float) -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(str(INTER), tam)
    f.set_variation_by_axes([PESO, 0])
    return f


def campo_distancia(tinta: np.ndarray, ancho: int, alto: int) -> np.ndarray:
    """Campo de distancia con signo (en px del atlas) muestreado en el centro de cada píxel.
    `tinta` es la máscara supermuestreada (alto*SUPER, ancho*SUPER)."""
    k = SUPER
    dentro = tinta
    # Bordes: píxeles de tinta con algún vecino vacío, y vacíos con vecino de tinta.
    p = np.pad(dentro, 1)
    vecino_fuera = ~p[:-2, 1:-1] | ~p[2:, 1:-1] | ~p[1:-1, :-2] | ~p[1:-1, 2:]
    vecino_dentro = p[:-2, 1:-1] | p[2:, 1:-1] | p[1:-1, :-2] | p[1:-1, 2:]
    borde = (dentro & vecino_fuera) | (~dentro & vecino_dentro)
    by, bx = np.nonzero(borde)
    cy = (np.arange(alto) + 0.5) * k
    cx = (np.arange(ancho) + 0.5) * k
    gy, gx = np.meshgrid(cy, cx, indexing="ij")
    gy, gx = gy.ravel(), gx.ravel()
    lejos = (RELLENO + 2) * k
    dist = np.full(gy.shape, float(lejos))
    if len(by):
        # El borde está entre el píxel de tinta y el vacío: su centro, medio píxel hacia fuera.
        py_, px_ = by + 0.5, bx + 0.5
        for a in range(0, len(gy), 512):
            dy = gy[a:a + 512, None] - py_[None, :]
            dx = gx[a:a + 512, None] - px_[None, :]
            dist[a:a + 512] = np.sqrt((dy * dy + dx * dx).min(axis=1))
    dist = np.maximum(dist - 0.5, 0) / k
    centro = dentro[(gy - 0.5).astype(int), (gx - 0.5).astype(int)]
    return np.where(centro, dist, -dist).reshape(alto, ancho)


def dibujar(cp: int, f_hr: ImageFont.FreeTypeFont):
    """Devuelve (imagen del campo uint8 alto x ancho, desplazamiento x, desplazamiento y, avance)."""
    k = SUPER
    ch = chr(cp)
    avance = f_hr.getlength(ch) / k
    if cp in ESPACIOS:
        return np.zeros((8, 8), np.uint8), -RELLENO, BASE - RELLENO, avance
    l, t, r, b = f_hr.getbbox(ch, anchor="ls")
    if r <= l or b <= t:
        return np.zeros((8, 8), np.uint8), -RELLENO, BASE - RELLENO, avance
    x0 = int(np.floor(l / k)) - RELLENO
    y0 = int(np.floor(t / k)) - RELLENO
    x1 = int(np.ceil(r / k)) + RELLENO
    y1 = int(np.ceil(b / k)) + RELLENO
    ancho, alto = x1 - x0, y1 - y0
    hr = Image.new("L", (ancho * k, alto * k), 0)
    ImageDraw.Draw(hr).text((-x0 * k, -y0 * k), ch, font=f_hr, fill=255, anchor="ls")
    tinta = np.asarray(hr) >= 128
    d = campo_distancia(tinta, ancho, alto)
    img = np.clip(np.round(128 + PENDIENTE * d), 0, 255).astype(np.uint8)
    return img, x0, BASE + y0, avance


def empaquetar(tamanos: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Estanterías: de más alto a más bajo. Devuelve la esquina de cada glyph."""
    orden = sorted(range(len(tamanos)), key=lambda i: (-tamanos[i][1], -tamanos[i][0]))
    pos: list = [None] * len(tamanos)
    x = y = HUECO
    alto_fila = 0
    for i in orden:
        w, h = tamanos[i]
        if x + w + HUECO > PAGINA:
            x, y = HUECO, y + alto_fila + HUECO
            alto_fila = 0
        if y + h + HUECO > PAGINA:
            raise SystemExit("los glyphs nuevos no caben en una página")
        pos[i] = (x, y)
        x += w + HUECO
        alto_fila = max(alto_fila, h)
    return pos


# --- DDS (BGRA sin comprimir, con mipmaps, como los del juego) -----------------

def guardar_dds(ruta: Path, gris: np.ndarray) -> None:
    n_mips = int(np.log2(gris.shape[0])) + 1
    cab = bytearray(128)
    struct.pack_into("<4sIIIIIII", cab, 0, b"DDS ", 124, 0x2100F, gris.shape[0], gris.shape[1],
                     gris.shape[1] * 4, 1, n_mips)
    struct.pack_into("<II4sIIIII", cab, 76, 32, 0x41, b"\0\0\0\0", 32,
                     0x00FF0000, 0x0000FF00, 0x000000FF, 0xFF000000)
    struct.pack_into("<I", cab, 108, 0x401008)
    partes = [bytes(cab)]
    nivel = gris.astype(np.float32)
    for _ in range(n_mips):
        g = np.clip(np.round(nivel), 0, 255).astype(np.uint8)
        bgra = np.stack([g, g, g, np.where(g > 0, 255, 0).astype(np.uint8)], axis=-1)
        partes.append(bgra.tobytes())
        if nivel.shape[0] > 1:
            nivel = nivel.reshape(nivel.shape[0] // 2, 2, nivel.shape[1] // 2, 2).mean(axis=(1, 3))
    ruta.write_bytes(b"".join(partes))


def leer_dds(ruta: Path) -> np.ndarray:
    d = np.fromfile(ruta, dtype=np.uint8, offset=128, count=PAGINA * PAGINA * 4)
    return d.reshape(PAGINA, PAGINA, 4)[..., [2, 1, 0, 3]]  # BGRA -> RGBA


# --- Vista previa --------------------------------------------------------------

TEXTO_PREVIA = [
    "Aldeano (50 comida)",
    "Recolecta madera, comida, oro y piedra; construye y repara edificios.",
    "Fuerte contra: nada. Débil contra: caballería, arqueros. ¿Mejoras? Telar.",
    "PV 25  Ataque 3  Armadura 0/1  Alcance 0  —  1234567890 «Ñandú» ÁÉÍÓÚ",
]


def pintar(box: Box, paginas: dict[int, np.ndarray], texto: str, escala: float, color) -> Image.Image:
    """Dibuja una línea de texto con el atlas como lo haría el juego (umbral del campo).
    Se dibuja a 4x y se reduce, para no redondear la posición de cada letra."""

    escala *= 4
    idx = box.indice()
    ancho = int(sum(box.glyphs[idx[ord(c)]][9] for c in texto if ord(c) in idx) * escala) + 20
    arriba = 16 * escala  # sitio para las tildes de las mayúsculas
    alto = int(70 * escala + arriba)
    acum = np.zeros((alto, ancho), np.float32)
    x = 6.0
    for c in texto:
        if ord(c) not in idx:
            continue
        w, h, u0, u1, v0, v1, pg, xo, yo, av = box.glyphs[idx[ord(c)]]
        A = paginas[pg]
        px, py_ = int(round(u0 * PAGINA)), int(round(v0 * PAGINA))
        sub = np.median(A[py_:py_ + int(h), px:px + int(w), :3].astype(np.float32), axis=2)
        tw, th = max(1, round(w * escala)), max(1, round(h * escala))
        if tw > 1 and th > 1:
            s = np.asarray(Image.fromarray(sub).resize((tw, th), Image.BILINEAR))
            # Distancia al borde en px de pantalla; ~1 px de suavizado.
            a = np.clip((s - 128) / PENDIENTE * escala + 0.5, 0, 1)
            ox, oy = int(round(x + xo * escala)), int(round(arriba + yo * escala))
            ya, xa = max(0, oy), max(0, ox)
            yb, xb = min(alto, oy + th), min(ancho, ox + tw)
            if yb > ya and xb > xa:
                acum[ya:yb, xa:xb] = np.maximum(acum[ya:yb, xa:xb], a[ya - oy:yb - oy, xa - ox:xb - ox])
        x += av * escala
    fondo = np.array([28, 24, 20], np.float32)
    col = np.array(color, np.float32)
    rgb = fondo + (col - fondo) * acum[..., None]
    img = Image.fromarray(rgb.astype(np.uint8))
    return img.resize((img.width // 4, img.height // 4), Image.LANCZOS)


def previa(cajas: dict[str, tuple[Box, dict]], ruta: Path) -> None:
    filas = []
    for etiqueta, (box, pags) in cajas.items():
        for escala in (0.30, 0.42):
            for linea in TEXTO_PREVIA:
                filas.append(pintar(box, pags, linea, escala, (235, 225, 200)))
        filas.append(Image.new("RGB", (10, 14), (28, 24, 20)))
    ancho = max(f.width for f in filas)
    img = Image.new("RGB", (ancho, sum(f.height for f in filas)), (28, 24, 20))
    y = 0
    for f in filas:
        img.paste(f, (0, y))
        y += f.height
    img.save(ruta)


# --- Principal -----------------------------------------------------------------

def construir() -> None:
    global PESO
    if "--peso" in sys.argv:
        PESO = int(sys.argv[sys.argv.index("--peso") + 1])
    if not INTER.is_file():
        raise SystemExit(f"no encuentro {INTER}")
    tiene = caracteres_ttf(INTER)
    f_hr = fuente(EM * SUPER)

    if MOD_DIR.exists():
        shutil.rmtree(MOD_DIR)
    OUT_DIR.mkdir(parents=True)

    # Los dos atlas tienen los mismos caracteres: se dibujan una vez.
    base = Box(FONTS / f"{ATLASES[0]}.box")
    codigos = sorted(cp for cp, _ in base.mapa
                     if cp in tiene and any(a <= cp <= b for a, b in BLOQUES))
    print(f"Dibujando {len(codigos)} glyphs con Inter (peso {PESO})...")
    nuevos = {cp: dibujar(cp, f_hr) for cp in codigos}
    tamanos = [(nuevos[cp][0].shape[1], nuevos[cp][0].shape[0]) for cp in codigos]
    pos = empaquetar(tamanos)
    pagina = np.zeros((PAGINA, PAGINA), np.uint8)
    for cp, (x, y) in zip(codigos, pos):
        img = nuevos[cp][0]
        pagina[y:y + img.shape[0], x:x + img.shape[1]] = img

    cajas_antes, cajas_despues = {}, {}
    for nombre in ATLASES:
        box = Box(FONTS / f"{nombre}.box")
        idx = box.indice()
        n_pag = box.paginas
        orig = {p: leer_dds(FONTS / f"{nombre}_{p:04d}.dds") for p in range(n_pag)}
        cajas_antes[nombre] = (Box(FONTS / f"{nombre}.box"), orig)
        for cp, (x, y) in zip(codigos, pos):
            img, xo, yo, av = nuevos[cp]
            h, w = img.shape
            box.glyphs[idx[cp]] = [float(w), float(h), x / PAGINA, (x + w) / PAGINA, y / PAGINA, (y + h) / PAGINA,
                                   n_pag, float(xo), float(yo), float(av)]
        box.paginas = n_pag + 1
        box.guardar(OUT_DIR / f"{nombre}.box")
        guardar_dds(OUT_DIR / f"{nombre}_{n_pag:04d}.dds", pagina)
        verificar(nombre, codigos, pagina, n_pag)
        nueva = dict(orig)
        nueva[n_pag] = leer_dds(OUT_DIR / f"{nombre}_{n_pag:04d}.dds")
        cajas_despues[nombre] = (Box(OUT_DIR / f"{nombre}.box"), nueva)

    info = {
        "Title": "Fuente legible",
        "Description": "Cambia la fuente de los textos de la partida (descripciones, ayudas, recursos) "
                       "por Inter, más clara y cómoda de leer. Funciona con la fuente normal y con la "
                       "opción sans serif del juego.",
        "Author": "enzoholgadodev",
    }
    (MOD_DIR / "info.json").write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    if INTER_LICENCIA.is_file():
        shutil.copyfile(INTER_LICENCIA, MOD_DIR / "Inter-OFL.txt")

    PREVIEW_DIR.mkdir(exist_ok=True)
    previa({"Original": cajas_antes["combined"], "Inter": cajas_despues["combined"]},
           PREVIEW_DIR / "comparacion.png")
    tam = sum(p.stat().st_size for p in MOD_DIR.rglob("*") if p.is_file())
    print(f"-> {MOD_DIR} ({tam / 1024 / 1024:.1f} MB)")


def verificar(nombre: str, codigos: list[int], pagina: np.ndarray, n_pag: int) -> None:
    """Relee lo escrito y comprueba que apunta bien a la página nueva."""
    orig = Box(FONTS / f"{nombre}.box")
    nuevo = Box(OUT_DIR / f"{nombre}.box")
    assert nuevo.paginas == orig.paginas + 1 and len(nuevo.glyphs) == len(orig.glyphs)
    assert nuevo.mapa == orig.mapa
    cambian = {i for cp, i in orig.mapa if cp in set(codigos)}
    for i, (a, b) in enumerate(zip(orig.glyphs, nuevo.glyphs)):
        if i in cambian:
            w, h, u0, u1, v0, v1, pg, *_ = b
            assert pg == n_pag
            x, y = round(u0 * PAGINA), round(v0 * PAGINA)
            assert round(u1 * PAGINA) - x == w and round(v1 * PAGINA) - y == h
            assert 0 <= x and x + w <= PAGINA and 0 <= y and y + h <= PAGINA
        else:
            assert a == b, f"{nombre}: el glyph {i} no debía cambiar"
    leida = leer_dds(OUT_DIR / f"{nombre}_{n_pag:04d}.dds")
    assert (leida[..., 0] == pagina).all()
    print(f"  {nombre}: {len(cambian)} glyphs en la página {n_pag}, verificado")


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
