"""Pruebas de la calculadora de aldeanos en las clasificatorias (aldeanos_partida.py,
arbol_civ.py y la ventana, aldeanos_overlay.py), sin juego, red ni ventanas a la vista.

    py pruebas/test_aldeanos_partida.py

- La edad (clic más investigación) y las mejoras que algunas civilizaciones reciben solas.
- La adaptación: bonus económico (también por edad), bonus de unidad, bonus de equipo,
  mejoras investigadas (por tecnología y por el árbol de la civilización) y formas de
  recoger según lo investigado.
- El árbol de la civilización: se lee del formato del juego; sin él no se filtra.
- Las unidades se guardan en config["aldeanos"] como en la página del panel.
- El reloj en vivo apunta las investigaciones propias (las del rival ni se miran).
- La ventana: plegada, desplegada y sus botones.
"""

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
OVERLAY = Path(__file__).resolve().parent.parent  # apps/desktop
sys.path.insert(0, str(OVERLAY))

import apoyo  # noqa: E402,F401 - primero: datos en una carpeta temporal
import aldeanos as A  # noqa: E402
import aldeanos_datos as D  # noqa: E402
import aldeanos_partida as P  # noqa: E402
import analisis as AN  # noqa: E402
import arbol_civ  # noqa: E402
import cabecera as CB  # noqa: E402
import reloj_vivo as RV  # noqa: E402
import textos  # noqa: E402

textos.idioma_de_windows = lambda: "es"
MAYAS, BRITANOS, JAPONESES, VIKINGOS, ESPANOLES = 16, 1, 5, 11, 14


def comprobar(cond, msg):
    if not cond:
        raise AssertionError(msg)
    print("  ok ·", msg)


def arbol_de_prueba() -> arbol_civ.Arbol:
    """Un árbol pequeño con el formato del juego: arquero y ballestero (tecnología 100),
    hostigador, arquero de tiro largo (único, disponible) y caballero (no disponible)."""
    nodos = [
        {"Name": "Archer", "Node ID": 4, "Node Type": "Unit", "Node Status": "ResearchedCompleted", "Age ID": 2},
        {"Name": "Crossbowman", "Node ID": 24, "Node Type": "UnitUpgrade", "Node Status": "ResearchedCompleted",
         "Age ID": 3, "Trigger Tech ID": 100},
        {"Name": "Skirmisher", "Node ID": 7, "Node Type": "Unit", "Node Status": "ResearchedCompleted", "Age ID": 2},
        {"Name": "Longbowman", "Node ID": 8, "Node Type": "UniqueUnit", "Node Status": "ResearchedCompleted", "Age ID": 3},
        {"Name": "Knight", "Node ID": 38, "Node Type": "Unit", "Node Status": "NotAvailable", "Age ID": 3},
        {"Name": "Town Watch", "Node ID": 8, "Node Type": "Research", "Node Status": "ResearchedCompleted"},
        {"Name": "Conscription", "Node ID": 315, "Node Type": "Research", "Node Status": "ResearchedCompleted"},
        {"Name": "Sin tipo"},
    ]
    return arbol_civ.leer({"civ_id": "PRUEBA", "civ_techs_units": nodos})


def test_situacion():
    print("Edad y mejoras automáticas")
    s = P.situacion(MAYAS, (MAYAS,), {2: 400}, {213}, 529)
    comprobar(s.edad == 1, "con el clic en Feudal aún investigándose, sigue en Oscura")
    s = P.situacion(MAYAS, (MAYAS,), {2: 400, 3: 700}, {213}, 860)
    comprobar(s.edad == 3, "Feudal y Castillos terminadas: Castillos")
    v = P.situacion(VIKINGOS, (VIKINGOS,), {2: 400}, set(), 600)
    comprobar(213 in v.investigadas and 249 not in v.investigadas, "vikingos: carretilla gratis en Feudal")
    comprobar(P.nombre_pagina(MAYAS) == "Mayans" and P.nombre_pagina(BRITANOS) == "Britons",
              "nombres de la página de Survivalist")


def test_adaptacion():
    print("Adaptación a la partida")
    s = P.situacion(MAYAS, (MAYAS, BRITANOS), {2: 100, 3: 400}, {213, 100}, 600)
    comprobar(P.eco(s) == "Mayans (Farms)", "bonus económico de la civilización")
    j = P.situacion(JAPONESES, (JAPONESES,), {2: 100}, set(), 300)
    comprobar(P.eco(j) == "Japanese - Feudal Age", "el japonés, por edad")
    comprobar(P.eco(P.Situacion()) == "Generic", "sin civilización: genérico")
    comprobar(P.extras(P.Situacion(ESPANOLES)) == ["Spanish Trade"], "españoles: comercio")
    comprobar(P.bonus_civ("archer", s) == "Mayans - Castle Age", "bonus de unidad de la edad en la que está")
    comprobar(P.bonus_civ("archer", P.Situacion(BRITANOS)) is None, "sin bonus para esa unidad")
    f = P.formas(s)
    comprobar(f == {"food": "wheelbarrow", "wood": "lumberjack", "gold": "gold miner", "stone": "stone miner"},
              "formas de recoger según lo investigado (carretilla)")
    comprobar(P.formas(P.Situacion(investigadas=frozenset({213, 249, 13, 203})))["food"] == "hand cart"
              and P.formas(P.Situacion(investigadas=frozenset({203})))["wood"] == "bow saw", "carro de mano y sierra de arco")
    comprobar(P.formas(s, {"food": "pasture wheelbarrow"})["food"] == "pasture wheelbarrow",
              "pasturas si en el panel se eligieron pasturas")
    arbol = arbol_de_prueba()
    mejoras = D.UNIDADES["archer"]["mejoras"]
    nombres = [m["nombre"] for m in mejoras]
    adaptada = P.adaptar(A.Linea("archer", 2), s, arbol)
    activas = {nombres[i] for i in adaptada.mejoras}
    comprobar(adaptada.civ == "Mayans - Castle Age" and adaptada.cantidad == 2, "la línea adaptada lleva el bonus")
    comprobar("Crossbowman" in activas, "el ballestero, por su tecnología en el árbol")
    comprobar("Britons Team Bonus" in activas, "bonus de equipo de un aliado")
    comprobar("Conscription" not in activas and "Kamandaran" not in activas, "lo no investigado, no")
    sin_arbol = P.adaptar(A.Linea("archer", 1, None, {nombres.index("Kamandaran")}), P.Situacion(BRITANOS, (BRITANOS,)),
                          None)
    comprobar({nombres[i] for i in sin_arbol.mejoras} == {"Britons Team Bonus"},
              "una tecnología no investigada se quita aunque estuviera marcada en el panel")
    r = P.calcular([A.Linea("archer", 2)], s, arbol)
    comprobar(r.total["wood"] > 0 and r.total["gold"] > 0 and r.total["food"] == 0, "calcula con lo adaptado")
    mayas = P.calcular([A.Linea("archer", 2)], P.Situacion(MAYAS, (MAYAS,), 3), None)
    sin = P.calcular([A.Linea("archer", 2)], P.Situacion(edad=3), None)
    comprobar(mayas.total["gold"] < sin.total["gold"], "el bonus maya abarata el oro del arquero")
    comprobar(r.total["gold"] > mayas.total["gold"], "el ballestero sale antes: pide más oro")


def test_arbol():
    print("Árbol de la civilización")
    a = arbol_de_prueba()
    comprobar(a.disponible(4) and a.disponible(38) is False and a.disponible(999) is None, "unidades disponibles")
    comprobar(a.activadora[24] == 100 and a.tecnologia("crossbowman") == 100, "la mejora de unidad y su tecnología")
    comprobar(a.tecnologia("Town Watch") == 8 and a.disponible(8), "unidades y tecnologías con el mismo número")
    g = P.grilla(a)
    comprobar("archer" in g and "longbowman" in g and "knight" not in g and "house" not in g
              and "slinger" not in g, "las de la civilización (no las que el árbol no trae), sin edificios")
    sin = P.grilla(None)
    comprobar("knight" in sin and "longbowman" not in sin and "trebuchet" in sin,
              "sin árbol: todas menos las únicas (el trebuchet no lo es)")
    comprobar(arbol_civ.cargar(MAYAS, None) is None and arbol_civ.cargar(0, Path(".")) is None, "sin juego: None")
    comprobar(arbol_civ.archivo(16, Path("J")).name == "MAYANS.json"
              and arbol_civ.archivo(22, Path("J")).name == "MAGYAR.json", "nombres de los archivos del juego")
    with tempfile.TemporaryDirectory() as tmp:
        carpeta = Path(tmp) / arbol_civ.CARPETA
        carpeta.mkdir(parents=True)
        (carpeta / "BRITONS.json").write_text('{"civ_techs_units": [{"Name": "Knight", "Node ID": 38, '
                                              '"Node Type": "Unit", "Node Status": "NotAvailable"}]}', encoding="utf-8")
        (carpeta / "FRANKS.json").write_text("no es json", encoding="utf-8")
        comprobar(arbol_civ.cargar(BRITANOS, Path(tmp)).disponible(38) is False, "se lee del juego")
        comprobar(arbol_civ.cargar(2, Path(tmp)) is None, "un archivo roto: None")


def test_config():
    print("Unidades guardadas en config[\"aldeanos\"]")
    config = {"aldeanos": {"eco": "Celts (Lumberjacks)", "ritmos": {"food": "herder"},
                           "lineas": [{"u": "archer", "n": 2, "civ": "Mayans - Castle Age", "m": [1]}]}}
    P.cambiar_cantidad(config, "archer", 1)
    P.cambiar_cantidad(config, "knight", 1)
    lineas = P.lineas_de(config)
    comprobar([(l.unidad, l.cantidad) for l in lineas] == [("archer", 3), ("knight", 1)], "+1 y una unidad nueva")
    comprobar(lineas[0].civ == "Mayans - Castle Age" and lineas[0].mejoras == {1}, "lo del panel no se toca")
    comprobar(config["aldeanos"]["eco"] == "Celts (Lumberjacks)" and P.elegidos_de(config) == {"food": "herder"},
              "ni el resto de la página")
    P.cambiar_cantidad(config, "knight", -1)
    P.alternar(config, "archer")
    comprobar(P.lineas_de(config) == [], "a 0 se quita, y otro clic en la grilla también")
    P.alternar(config, "skirmisher")
    comprobar([l.unidad for l in P.lineas_de({"aldeanos": config["aldeanos"]})] == ["skirmisher"], "clic: se añade")
    comprobar(P.lineas_de({}) == [] and P.lineas_de({"aldeanos": "roto"}) == [], "sin datos")


def test_reloj(tmp: Path):
    print("Reloj en vivo: investigaciones propias")
    jugadores = [CB.JugadorCabecera(1, "yo", 5000, 2, 0, MAYAS), CB.JugadorCabecera(2, "rival", 6000, 3, 1, 1)]
    ruta = AN.escribir_prueba(tmp / "vivo.aoe2record", jugadores,
                              AN.sync_prueba(1000) + AN.investigar_prueba(2, 213) + AN.sync_prueba(1000)
                              + AN.investigar_prueba(1, 213) + AN.investigar_prueba(1, 101) + AN.sync_prueba(1000)
                              + AN.investigar_prueba(1, 213) + AN.sync_prueba(500))
    r = RV.RelojVivo(ruta, jugador=1)
    r.actualizar()
    comprobar(r.investigadas == {213: 2.0, 101: 2.0} and r.edades == {2: 2.0},
              "solo las propias, con el primer clic (las del rival ni se miran)")


class _Partida:
    """Lo mínimo de partida_en_curso.Partida que usa el seguimiento."""

    def __init__(self, civ, aliado):
        from partida_en_curso import Equipo, Jugador
        yo = Jugador(5000, "yo", civ, 0, True)
        self.equipos = (Equipo(2, (yo, Jugador(7000, "aliado", aliado, 2, False))),
                        Equipo(3, (Jugador(6000, "rival", 9, 1, False),)))
        self.yo = yo


def test_seguimiento(tmp: Path):
    print("Seguimiento de la partida")
    jugadores = [CB.JugadorCabecera(1, "yo", 5000, 2, 0, MAYAS), CB.JugadorCabecera(2, "aliado", 7000, 2, 2, 1),
                 CB.JugadorCabecera(3, "rival", 6000, 3, 1, 9)]
    ruta = AN.escribir_prueba(tmp / "seguir.aoe2record", jugadores, AN.sync_prueba(1000) + AN.investigar_prueba(1, 213)
                              + AN.sync_prueba(500))
    cab = CB.leer(ruta.read_bytes())
    seg = P.Seguimiento(juego=lambda: None, en_segundo_plano=lambda f: f())
    seg.seguir(ruta, cab, _Partida(MAYAS, 1), 5000)
    s = seg.situacion()
    comprobar(seg.nueva and s.civ == MAYAS and set(s.equipo) == {MAYAS, 1} and 213 in s.investigadas,
              "civilización, equipo e investigaciones propias")
    seg.seguir(None, None, None, None)
    comprobar(seg.reloj is None and seg.situacion().investigadas == frozenset(), "al acabar, nada")
    # Contra la IA: sin partida (Match Info); el propio jugador sale de la cabecera aunque
    # no se sepa el perfil (la única persona; las IA llevan PERFIL_IA).
    jugadores = [CB.JugadorCabecera(1, "yo", 0, 2, 0, MAYAS), CB.JugadorCabecera(2, "IA aliada", P.PERFIL_IA, 2, 2, 1),
                 CB.JugadorCabecera(3, "IA", P.PERFIL_IA, 3, 1, 9)]
    ruta = AN.escribir_prueba(tmp / "ia.aoe2record", jugadores, AN.sync_prueba(1000) + AN.investigar_prueba(1, 213)
                              + AN.sync_prueba(500), multijugador=False, clasificatoria=False)
    cab = CB.leer(ruta.read_bytes())
    seg.seguir(ruta, cab, None, None)
    s = seg.situacion()
    comprobar(seg.nueva and s.civ == MAYAS and set(s.equipo) == {MAYAS, 1} and 213 in s.investigadas,
              "contra la IA: civilización, equipo (con la IA aliada) e investigaciones propias")
    comprobar(P.jugador_propio(cab, None).numero == 1, "el propio jugador, sin perfil")


def test_ventana():
    print("Ventana (plegada y desplegada)")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    import aldeanos_overlay as AO
    guardados = []
    config = {"aldeanos": {"lineas": [{"u": "archer", "n": 2}]}, "match_lado": "derecha"}
    calc = AO.Calculadora(config, lambda: guardados.append(1), juego=lambda: None)
    calc._iconos_pedidos = True  # sin juego: sin iconos
    calc.refrescar()
    comprobar(calc.pestana.recursos == AO.recursos_de(calc.datos().resultado)
              and sum(calc.pestana.recursos) == calc.pestana.total, "plegada: los aldeanos de cada recurso, siempre a la vista")
    comprobar(calc.pestana.width() == AO.ANCHO, "plegada: del ancho de Match Info")
    comprobar(calc.pestana.total == AO.total(calc.datos().resultado) and calc.pestana.total > 0,
              "la pestaña lleva el total")
    img = calc.panel.imagen()
    comprobar(img.width() == AO.ANCHO + 2 * AO.MARGEN and img.height() > 100, "el panel se dibuja")
    acciones = {a for _r, a in calc.panel.acciones}
    comprobar({("plegar",), ("mas", "archer"), ("menos", "archer"), ("selector",)} <= acciones, "sus botones")
    comprobar(not calc.datos().selector, "el selector empieza cerrado si hay unidades")
    calc.pulsar(("mas", "archer"))
    comprobar(P.lineas_de(config)[0].cantidad == 3 and guardados, "+ suma un edificio y se guarda")
    calc.pulsar(("selector",))
    d = calc.datos()
    comprobar(d.selector and d.vista == "todas" and d.categoria is None, "sin favoritas, se abre en Todas, plegadas")
    comprobar(calc.panel.imagen().width() == AO.ANCHO + 2 * AO.MARGEN, "el mismo ancho con el selector")
    comprobar("house" not in [u for _k, us in d.categorias for u in us], "sin edificios")
    calc.pulsar(("categoria", 3))
    calc.panel.imagen()
    acciones = {a for _r, a in calc.panel.acciones}
    comprobar(("alternar", "knight") in acciones and ("alternar", "archer") not in acciones,
              "una categoría abierta: solo sus unidades")
    comprobar(calc.datos().costes["knight"] == {"food": 60, "gold": 75}, "con su coste")
    comprobar(any("Caballero" in c and "60" in c for _r, c in calc.panel.consejos), "nombre y coste al pasar el ratón")
    calc.pulsar(("categoria", 2))
    comprobar(calc.categoria == 2, "abrir otra cierra la anterior")
    calc.pulsar(("categoria", 2))
    comprobar(calc.categoria is None, "y otro clic la cierra")
    calc.pulsar(("categoria", 3))
    calc.pulsar(("alternar", "knight"))
    comprobar([l.unidad for l in P.lineas_de(config)] == ["archer", "knight"], "un clic la añade")
    calc.panel.imagen()
    comprobar(("favorita", "knight") in {a for _r, a in calc.panel.secundarias}, "clic derecho en cada fila")
    calc.pulsar(("favorita", "knight"))
    calc.pulsar(("favorita", "archer"))
    comprobar(config["aldeanos_favoritos"] == ["knight", "archer"], "favoritas guardadas, en orden")
    calc.pulsar(("favorita", "archer"))
    comprobar(config["aldeanos_favoritos"] == ["knight"], "otro clic derecho la quita")
    calc.pulsar(("vista", "favoritas"))
    calc.panel.imagen()
    comprobar(calc.datos().favoritas == ["knight"] and ("alternar", "knight") in {a for _r, a in calc.panel.acciones},
              "la pestaña de favoritas")
    calc.pulsar(("selector",))
    calc.pulsar(("selector",))
    comprobar(calc.vista == "favoritas", "con favoritas, se abre en ellas")
    calc.pulsar(("desplegar",))
    comprobar(calc.abierta, "desplegar")
    calc.seguimiento.nueva = True
    calc.seguir(None, None, None, None)
    comprobar(not calc.abierta and not calc.selector, "cada partida empieza plegada")
    vacio = AO.Calculadora({"aldeanos_favoritos": "roto"}, juego=lambda: None)
    vacio._iconos_pedidos = True
    vacio.refrescar()
    comprobar(vacio.pestana.total is None and vacio.pestana.recursos is None and vacio.datos().selector and vacio.favoritas() == [],
              "sin unidades: «—» y el selector abierto")
    vacio.vista = "favoritas"
    comprobar(vacio.panel.imagen().height() > 100, "favoritas vacías")
    AO.imagen_pestana(None)
    textos.poner_idioma("en")
    calc.panel.datos = None
    calc.refrescar()
    comprobar(calc.panel.imagen().height() > 100, "en inglés")
    textos.poner_idioma("es")
    app.processEvents()


def main():
    test_situacion()
    test_adaptacion()
    test_arbol()
    test_config()
    with tempfile.TemporaryDirectory() as tmp:
        test_reloj(Path(tmp))
        test_seguimiento(Path(tmp))
    test_ventana()
    print("\nTodo bien.")


if __name__ == "__main__":
    main()
