"""Saca los datos de la calculadora de aldeanos de Survivalist y escribe
apps/desktop/aldeanos_datos.py (la página Aldeanos del panel, ver aldeanos.py).

    py content/aldeanos/extraer.py              (descarga la página)
    py content/aldeanos/extraer.py pagina.html  (usa una copia guardada)

De https://aoe2-de-tools.herokuapp.com/villagers-required saca:
- los ritmos de recolección (por segundo) de cada forma de recoger cada recurso;
- los bonus económicos de civilización (lista y casillas);
- las unidades y edificios por categoría, con su coste y tiempo, los bonus de
  civilización que cambian ese coste o tiempo y sus mejoras (casillas).

Cada unidad, edificio o mejora se busca por su nombre inglés en nombres_juego.py, para
su nombre en español y su icono. El resultado se sube a git; hay que volver a
ejecutarlo cuando la página se actualice (civilización nueva, cambios de balance).
"""

import json
import pprint
import sys
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

HERE = Path(__file__).resolve().parent
RAIZ = HERE.parent.parent
sys.path.insert(0, str(RAIZ / "apps" / "desktop"))
import nombres_juego  # noqa: E402

URL = "https://aoe2-de-tools.herokuapp.com/villagers-required/"
SALIDA = RAIZ / "apps" / "desktop" / "aldeanos_datos.py"
RECURSOS = ("food", "wood", "gold", "stone")
VACIOS = {"input", "img", "br", "meta", "link", "source", "hr", "wbr", "area", "base", "col", "embed", "param", "track"}


class Lector(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.pila: list[tuple[str, dict]] = []
        self.ritmos: list[tuple[str, str, float]] = []
        self.eco: list[tuple[str, dict]] = []
        self.eco_extra: list[tuple[str, dict]] = []
        self.categorias: list[list[str]] = []
        self.unidades: dict[str, dict] = {}
        self.civ: dict[str, list[dict]] = {}
        self.mejoras: dict[str, list[dict]] = {}
        self._opcion: tuple[str, dict] | None = None
        self._etiqueta: list[str] | None = None
        self._texto: list[str] = []

    def dentro(self, clave: str, valor: str | None = None) -> bool:
        return any(clave in a and (valor is None or a[clave] == valor) for _, a in self.pila)

    def contenedor(self) -> str | None:
        for _, a in reversed(self.pila):
            if "unit-container" in a.get("class", "").split() and "x-unit" in a:
                return a["x-unit"]
        return None

    def handle_starttag(self, tag, attrs):
        a = {k: (v if v is not None else "") for k, v in attrs}
        if tag not in VACIOS:
            self.pila.append((tag, a))
        cls = a.get("class", "").split()
        if "res-show-img" in cls and "resource" in a and self.dentro("id", "choose-res"):
            self.ritmos.append((a["resource"], a["res-type"], float(a["res-per-sec-base"])))
        elif "unit-show-category" in cls and self.dentro("id", "choose-units"):
            self.categorias.append([])
        elif "unit-show-img" in cls and self.dentro("id", "choose-units"):
            u = a["unit"]
            coste = {r: int(float(a[f"x-base-{r}"])) for r in RECURSOS if f"x-base-{r}" in a}
            self.unidades[u] = {"tiempo": float(a["x-base-train-time"]), "coste": coste}
            self.categorias[-1].append(u)
        elif tag == "option" and "data-json" in a and self.dentro("id", "econ-civ-select"):
            self._opcion, self._texto = ("eco", a), []
        elif tag == "option" and self.dentro("unit-option", "civilization"):
            self._opcion, self._texto = ("civ", a), []
        elif tag == "input" and a.get("x-upgrade-resources") == "civilization":
            self.eco_extra.append((a["name"], json.loads(a["data-json"])))
        elif tag == "label" and self.dentro("id", "gather-rates"):
            self._etiqueta = []
        elif tag == "input" and "x-upgrade-unit" in a and self._etiqueta is not None:
            u = self.contenedor() or a["x-upgrade-unit"]
            nombre = " ".join("".join(self._etiqueta).split())
            self.mejoras.setdefault(u, []).append(modificador(nombre, a, "x-"))

    def handle_endtag(self, tag):
        if tag == "option" and self._opcion:
            tipo, a = self._opcion
            nombre = " ".join("".join(self._texto).split())
            if tipo == "eco":
                self.eco.append((nombre, json.loads(a["data-json"])))
            elif nombre != "Generic" and (u := self.contenedor()):
                self.civ.setdefault(u, []).append(modificador(nombre, a, "x-opt-"))
            self._opcion = None
        elif tag == "label":
            self._etiqueta = None
        if any(t == tag for t, _ in self.pila):
            while self.pila and self.pila.pop()[0] != tag:
                pass

    def handle_data(self, d):
        if self._opcion is not None:
            self._texto.append(d)
        if self._etiqueta is not None:
            self._etiqueta.append(d)


def modificador(nombre: str, a: dict, prefijo: str) -> dict:
    """Un bonus o mejora: nombre, tiempo (absoluto o divisor) y cambios de coste (texto:
    "0.2" = un 20 % menos, "-45" o "+45" = suma, "25" = suma; ver aldeanos.py)."""
    m: dict = {"nombre": nombre}
    if (tiempo := a.get(prefijo + "train-time")):
        m["tiempo"] = float(tiempo)
        m["divisor"] = a.get(prefijo + "train-time-percent") == "true"
    coste = {r: a[f"{prefijo}cost-{r}"] for r in RECURSOS if a.get(f"{prefijo}cost-{r}")}
    if coste:
        m["coste"] = coste
    if a.get(prefijo + "cost-base-resource"):
        m["base"] = a[prefijo + "cost-base-resource"]
    return m


def ids_por_nombre() -> dict[str, tuple[str, int]]:
    """Nombre inglés en minúsculas -> (tipo, ID); las unidades ganan a los edificios y
    a las tecnologías con el mismo nombre."""
    ids: dict[str, tuple[str, int]] = {}
    for tipo, tabla in (("tecnologia", nombres_juego.TECNOLOGIAS), ("edificio", nombres_juego.EDIFICIOS),
                        ("unidad", nombres_juego.UNIDADES)):
        for id_, (_es, en) in sorted(tabla.items(), reverse=True):  # el ID más bajo, si se repite
            ids[en.lower()] = (tipo, id_)
    return ids


def main():
    if len(sys.argv) > 1:
        html = Path(sys.argv[1]).read_text(encoding="utf-8")
    else:
        pedido = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(pedido, timeout=60) as r:
            html = r.read().decode("utf-8")
    lector = Lector()
    lector.feed(html)
    if not lector.unidades or not lector.ritmos:
        sys.exit("La página no trae unidades o ritmos: ¿ha cambiado su formato?")
    ids = ids_por_nombre()
    unidades = {}
    for u, d in lector.unidades.items():
        ref = ids.get(u)
        mejoras = []
        for m in lector.mejoras.get(u, []):
            ref_m = ids.get(m["nombre"].lower())
            mejoras.append({**m, "ref": ref_m} if ref_m else m)
        unidades[u] = {"ref": ref if ref and ref[0] != "tecnologia" else None, **d,
                       "civ": lector.civ.get(u, []), "mejoras": mejoras}
    sin_ref = [u for u, d in unidades.items() if not d["ref"]]

    cabecera = (f'"""Datos de la calculadora de aldeanos (página Aldeanos del panel, ver aldeanos.py).\n\n'
                f"De la calculadora de Survivalist ({URL}).\n"
                f'Generado por content/aldeanos/extraer.py (no editar a mano)."""\n\n')
    partes = [cabecera]
    for nombre, valor in (("RITMOS", lector.ritmos), ("ECO", lector.eco), ("ECO_EXTRA", lector.eco_extra),
                          ("CATEGORIAS", lector.categorias), ("UNIDADES", unidades)):
        partes.append(f"{nombre} = {pprint.pformat(valor, width=118, sort_dicts=False)}\n\n")
    SALIDA.write_text("".join(partes).rstrip() + "\n", encoding="utf-8")
    print(f"{SALIDA}: {len(lector.ritmos)} ritmos, {len(lector.eco)} bonus económicos, {len(unidades)} unidades"
          + (f" (sin nombre del juego: {', '.join(sin_ref)})" if sin_ref else ""))


if __name__ == "__main__":
    main()
