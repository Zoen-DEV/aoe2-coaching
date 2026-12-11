"""Pruebas de la calculadora de aldeanos (aldeanos.py y la página, aldeanos_ui.py), sin
juego, red ni ventanas.

    py pruebas/test_aldeanos.py

Los números esperados son los de la calculadora original de Survivalist con los mismos
bonus y mejoras marcados (aoe2-de-tools.herokuapp.com/villagers-required).
"""

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
OVERLAY = Path(__file__).resolve().parent.parent  # apps/desktop
sys.path.insert(0, str(OVERLAY))

import apoyo  # noqa: E402,F401 - primero: datos en una carpeta temporal
import aldeanos as A  # noqa: E402
import aldeanos_datos as D  # noqa: E402
import textos  # noqa: E402


def comprobar(cond, msg):
    if not cond:
        raise AssertionError(msg)
    print("  ok ·", msg)


def cerca(a, b) -> bool:
    return a is not None and abs(a - b) < 1e-9


def con(linea: A.Linea, forma: str, eco=None, extras=()) -> float | None:
    """Aldeanos que pide la línea en el recurso de `forma`, recogiéndolo así."""
    recurso = next(r for c, r, _ in D.RITMOS if c == forma)
    return A.de_linea(linea, {recurso: forma}, A.ritmos(eco, extras)).get(recurso)


def test_datos():
    print("Datos de la calculadora")
    comprobar(len(D.UNIDADES) > 100 and len(D.RITMOS) > 40, f"{len(D.UNIDADES)} unidades y {len(D.RITMOS)} ritmos")
    comprobar(all(u in D.UNIDADES for cat in D.CATEGORIAS for u in cat), "cada unidad de una categoría tiene datos")
    comprobar(all(any(c == f for c, _, _ in D.RITMOS) for f in A.RITMO_DEFECTO.values()),
              "las formas de recoger por defecto existen")
    comprobar([c[0] for c in D.CATEGORIAS] == A.PRIMERA_DE_CATEGORIA,
              "las categorías son las de siempre (sus nombres en aldeanos.py)")
    textos.poner_idioma("es")
    sin_traducir = [u for u in D.UNIDADES if not D.UNIDADES[u]["ref"] and A.nombre_unidad(u) == u.title()]
    comprobar(not sin_traducir, f"todas las unidades tienen nombre en español (faltan: {sin_traducir})")
    comprobar(A.nombre_civ_unidad("Mayans - Castle Age") == "Maya · Castillos", "bonus por edad")
    comprobar(A.nombre_mejora({"nombre": "Goths Team Bonus"}) == "Godos (equipo)", "bonus de equipo")
    textos.poner_idioma("en")
    comprobar(A.nombre_eco("Aztecs (Farms)") == "Aztecs · farms" and A.nombre_unidad("archer") == "Archer", "en inglés")
    textos.poner_idioma("es")


def test_cuentas():
    print("Cuentas (las de la página original)")
    arquero = A.Linea("archer")
    comprobar(A.coste_y_tiempo(arquero) == ({"wood": 25, "gold": 45}, 35.0), "arquero: 25 madera, 45 oro, 35 s")
    comprobar(cerca(con(arquero, "bow saw"), 1.2755102040816326), "arquero: 1,28 leñadores con sierra de arco")
    comprobar(cerca(con(arquero, "gold mining"), 2.9220779220779223), "y 2,92 mineros con minería aurífera")
    comprobar(cerca(con(arquero, "gold from fish trap"), 73.46938775510205), "y con el oro de las trampas")
    mayas = A.Linea("archer", 1, "Mayans - Castle Age", {0, 1})  # ballestero y kamandaran
    comprobar(A.coste_y_tiempo(mayas) == ({"wood": 45, "gold": -9}, 27.0),
              "bonus de civilización primero y mejoras después, como la página")
    comprobar(cerca(con(mayas, "bow saw"), 2.976190476190476) and con(mayas, "gold mining") is None,
              "un coste negativo no pide aldeanos")
    milicia = A.Linea("militia", 1, "Goths - Castle Age", set(range(6)))
    comprobar(A.coste_y_tiempo(milicia)[1] == 4.39, "los tiempos en porcentaje se multiplican")
    comprobar(cerca(con(milicia, "farmer"), 31.64691203572465), "milicia goda con todo marcado")
    aldeano = A.Linea("villager", 1, "Hindustanis - Imperial Age")
    eco = ("Aztecs (Farms)", ["Grand Trunk Road"])
    comprobar(cerca(con(aldeano, "farmer", *eco), 4.060552092609083), "granjas aztecas (ritmo por minuto fijo)")
    comprobar(cerca(con(aldeano, "shepherd", *eco), 4.6060606060606055), "aldeano indostano en Imperial")
    doble = A.Linea("archer", 3)
    comprobar(cerca(con(doble, "bow saw"), 3 * 1.2755102040816326), "tres galerías piden el triple")
    total = A.necesarios([arquero, A.Linea("villager")], A.RITMO_DEFECTO, A.ritmos())
    comprobar(set(total) == set(A.RECURSOS) and total["food"] > 0 and total["stone"] == 0, "totales por recurso")


def test_config():
    print("Lo elegido se guarda y se recupera")
    l = A.Linea("archer", 2, "Mayans - Castle Age", {1})
    comprobar(A.Linea.de_config(l.a_config()) == l, "ida y vuelta")
    comprobar(A.Linea.de_config({"u": "no existe"}) is None, "una unidad que ya no está se ignora")
    raro = A.Linea.de_config({"u": "archer", "n": 500, "civ": "Nadie", "m": [0, 99]})
    comprobar(raro == A.Linea("archer", 99, None, {0}), "valores fuera de rango se corrigen")


def test_pagina():
    print("Página Aldeanos")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)
    import aldeanos_ui as U
    config, guardados = {"aldeanos": None}, []
    p = U.ContenidoAldeanos(config, lambda: guardados.append(1))
    comprobar(len(p.casillas) == len(D.UNIDADES), f"la grilla tiene las {len(D.UNIDADES)} unidades y edificios")
    comprobar(not p.lineas and not p.vacio.isHidden(), "sin unidades, aviso de lista vacía")
    p.casillas["archer"].click()
    comprobar([l.unidad for l in p.lineas] == ["archer"] and p.casillas["archer"].isChecked(),
              "un clic en la grilla elige la unidad")
    comprobar("archer" in p.filas and p.vacio.isHidden(), "y sale en la columna de la derecha")
    comprobar(p.totales.total.text() == "5", f"arquero: 2 leñadores + 3 mineros ({p.totales.total.text()})")
    p.filas["archer"]._sumar(1)
    comprobar(p.totales.total.text() == "9" and config["aldeanos"]["lineas"][0]["n"] == 2,
              "dos galerías: 3 + 6 y se guarda")
    p.combos_ritmo["wood"].setCurrentIndex(p.combos_ritmo["wood"].findData("lumberjack"))
    comprobar(config["aldeanos"]["ritmos"]["wood"] == "lumberjack", "la forma de recoger se guarda")
    p.combo_eco.setCurrentIndex(p.combo_eco.findData("Celts (Lumberjacks)"))
    comprobar("Celtas" in p.combo_eco.currentText(), "bonus económico celta")
    otra = U.ContenidoAldeanos(config)
    comprobar(otra.lineas == p.lineas and otra.eco == "Celts (Lumberjacks)" and otra.elegidos == p.elegidos
              and otra.casillas["archer"].isChecked(), "al volver a abrir el panel sigue igual")
    p.buscar.setText("arquero")
    comprobar(not p.casillas["archer"].isHidden() and p.casillas["knight"].isHidden(), "el buscador filtra la grilla")
    p.buscar.clear()
    comprobar(not p.casillas["knight"].isHidden(), "y al borrarlo se ve todo")
    p.casillas["archer"].click()
    comprobar(not p.lineas and not p.casillas["archer"].isChecked() and p.totales.total.text() == "0",
              "otro clic la quita")
    p.casillas["knight"].click()
    p.filas["knight"].findChildren(U.QPushButton)[0].click()  # ✕
    comprobar(not p.lineas and not p.casillas["knight"].isChecked(), "la ✕ de la columna también")
    app.processEvents()


def main():
    test_datos()
    test_cuentas()
    test_config()
    test_pagina()
    print("\nTodo bien.")


if __name__ == "__main__":
    main()
