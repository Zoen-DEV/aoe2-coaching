"""Pruebas del historial de partidas (sin abrir ninguna ventana).

    py pruebas/test_historial.py

Simula partidas segundo a segundo con el mismo formato .xsdat que escribe el juego
y comprueba lo que se guarda en el historial y lo que hace el overlay.
"""

import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")  # nada aparece en pantalla
OVERLAY = Path(__file__).resolve().parent.parent  # apps/desktop
sys.path.insert(0, str(OVERLAY))

import apoyo  # noqa: E402,F401 - primero: datos en una carpeta temporal
import historial as H  # noqa: E402
import lector as L  # noqa: E402

GUIA = L.cargar_guias()["fast_castle"]
N = len(GUIA["pasos"])
I_FEUDAL = GUIA["techs"].index("edad_feudal")
I_CAST = GUIA["techs"].index("edad_castillos")


def partida(retraso: int = 30, clic_f: int = 640, clic_c: int = 830, hasta: int = 1100, saltar: int | None = None):
    """Genera (tiempo, Estado) cada segundo, como el script XS."""
    feudal, castillos = clic_f + 130, clic_c + 160
    for t in range(0, hasta):
        horas = []
        for i, p in enumerate(GUIA["pasos"]):
            hora = p["referencia"] + retraso
            if i == H.paso_del_hito(GUIA, "feudal", 1):
                hora = clic_f
            if i == H.paso_del_hito(GUIA, "castillos", 1):
                hora = clic_c
            if i == N - 1:
                hora = castillos
            horas.append(hora if t >= hora and i != saltar else -1)
        paso = 0
        while paso < N and horas[paso] >= 0:
            paso += 1
        if horas[-1] >= 0:
            horas = [h if h >= 0 else -2 for h in horas]
            paso = N
        techs = [0] * GUIA["num_techs"]
        techs[I_FEUDAL] = 2 if t >= feudal else (1 if t >= clic_f else 0)
        techs[I_CAST] = 2 if t >= castillos else (1 if t >= clic_c else 0)
        edad = 2 if t >= castillos else (1 if t >= feudal else 0)
        yield L.Estado(t, 1, paso, horas, [0] * GUIA["num_datos"], techs, edad, 20, 5, 0)


def jugar(seg: H.Seguimiento, estados, mapa="[AoE2C] Arena", desde=0.0):
    escritura = desde
    for e in estados:
        escritura += 1
        seg.observar(GUIA, e, 0.5, mapa, escritura)
    return e, escritura


def comprobar(cond, msg):
    if not cond:
        raise AssertionError(msg)
    print("  ok ·", msg)


def test_partida_completa(tmp: Path):
    print("Partida completa y fin de partida")
    h = H.Historial(tmp / "h1.json")
    s = H.Seguimiento(h)
    ultimo, escritura = jugar(s, partida(retraso=30))
    comprobar(s.terminada is None, "durante la partida no se abre el historial")
    s.observar(GUIA, ultimo, 10.0, "[AoE2C] Arena", escritura)  # dejan de llegar datos
    comprobar(s.terminada is not None, "al parar la partida se avisa para abrir el historial")
    h2 = H.Historial(tmp / "h1.json")
    comprobar(len(h2.registros) == 1, "se guarda una partida en el archivo")
    r = h2.registros[0]
    comprobar(r["hitos"] == {"clic_feudal": 640, "feudal": 770, "clic_castillos": 830, "castillos": 990, "meta": 990},
              f"hitos correctos: {r['hitos']}")
    comprobar(r["completada"] and H.pasos_hechos(r) == N, "todos los pasos hechos")
    comprobar(r["referencias"]["feudal"] == r["referencias"]["clic_feudal"] + 130, "referencia de Feudal = clic + 130 s")
    t = H.tramos(r)
    comprobar(t[0]["tramo"] == 30 and t[1]["tramo"] == 0, "el tramo mide el tiempo perdido en cada paso")


def test_pausa_y_nueva(tmp: Path):
    print("Pausa, reanudar y partida nueva")
    h = H.Historial(tmp / "h2.json")
    s = H.Seguimiento(h)
    estados = list(partida(retraso=10))
    ultimo, esc = jugar(s, estados[:400])
    s.observar(GUIA, ultimo, 8.0, "[AoE2C] Arena", esc)  # pausa
    comprobar(s.terminada is not None, "en la pausa también se avisa")
    s.terminada = None
    ultimo, esc = jugar(s, estados[400:], desde=esc)  # se reanuda
    comprobar(len(h.registros) == 1, "al reanudar sigue la misma partida")
    jugar(s, partida(retraso=50, clic_f=660, clic_c=850, hasta=900), desde=esc)  # otra partida
    comprobar(len(h.registros) == 2, "el reloj vuelve a 0: partida nueva")
    comprobar(h.registros[1]["hitos"]["clic_feudal"] == 660, "la segunda partida tiene sus propios hitos")
    comprobar(h.registros[1]["hitos"]["castillos"] is None and not h.registros[1]["completada"],
              "partida sin llegar a Castillos: el hito queda vacío")


def test_overlay_reiniciado(tmp: Path):
    print("Overlay cerrado y abierto a mitad de partida")
    archivo = tmp / "h3.json"
    estados = list(partida(retraso=10))
    s = H.Seguimiento(H.Historial(archivo))
    _, esc = jugar(s, estados[:700])
    s2 = H.Seguimiento(H.Historial(archivo))  # overlay nuevo
    jugar(s2, estados[720:], desde=esc + 20)
    h = H.Historial(archivo)
    comprobar(len(h.registros) == 1, "continúa el registro en vez de duplicarlo")
    r = h.registros[0]
    comprobar(r["hitos"]["feudal"] == 770 and r["hitos"]["castillos"] == 990, f"hitos vistos tras reabrir: {r['hitos']}")


def test_overlay_tarde(tmp: Path):
    print("Overlay abierto cuando ya se había hecho el clic en Feudal")
    h = H.Historial(tmp / "h4.json")
    s = H.Seguimiento(h)
    estados = list(partida(retraso=10))
    jugar(s, estados[700:])  # empieza a mirar después de llegar a Feudal (770 no, 700 > clic 640)
    r = h.registros[0]
    comprobar(r["hitos"]["clic_feudal"] == 640, "el clic se toma de la hora del paso de la guía")
    comprobar(r["hitos"]["feudal"] == 770, "la llegada a Feudal sí se vio (a las 770)")
    h5 = H.Historial(tmp / "h5.json")
    s5 = H.Seguimiento(h5)
    jugar(s5, list(partida(retraso=10))[800:])
    comprobar(h5.registros[0]["hitos"]["feudal"] is None, "si no se vio la llegada a Feudal, queda vacía (no inventada)")


def test_importar(tmp: Path):
    print("Partida jugada con el overlay cerrado")
    archivo = tmp / "h6.json"
    ultimo = list(partida(retraso=10))[-1]
    s = H.Seguimiento(H.Historial(archivo))
    s.observar(GUIA, ultimo, 3600.0, "[AoE2C] Arabia", 1_700_000_000.0)
    h = H.Historial(archivo)
    comprobar(len(h.registros) == 1 and h.registros[0]["mapa"] == "[AoE2C] Arabia",
              "se importa el último archivo al arrancar")
    comprobar(h.registros[0]["hitos"]["castillos"] == 990, "con la llegada a Castillos del paso final")
    comprobar(s.terminada is None, "importar no abre el historial")
    s2 = H.Seguimiento(H.Historial(archivo))
    s2.observar(GUIA, ultimo, 3600.0, "[AoE2C] Arabia", 1_700_000_000.0)
    comprobar(len(H.Historial(archivo).registros) == 1, "y no se duplica al volver a abrir el overlay")
    vacia = next(partida(hasta=1))
    s3 = H.Seguimiento(H.Historial(tmp / "h7.json"))
    s3.observar(GUIA, vacia, 3600.0, "[AoE2C] Arena", 5.0)
    comprobar(not (tmp / "h7.json").exists(), "una partida sin pasos hechos no se guarda")


def test_estadisticas():
    print("Estadísticas")
    h = H.historial_de_ejemplo(GUIA, 14)
    regs = h.registros
    res = H.resumen_hito(regs, "castillos")
    vals = [r["hitos"]["castillos"] for r in regs]
    comprobar(res["mejor"] == min(vals) and res["cuenta"] == 14, "mejor marca y cuenta")
    comprobar(abs(res["media"] - sum(vals[-10:]) / 10) < 1e-9, "media de las últimas 10")
    debiles = H.puntos_debiles(regs)
    comprobar(debiles[0]["n"] in (5, 6, 11), f"el tramo más lento es uno de los inventados: {debiles[0]['n']}")
    linea = H.comparacion_final(h, regs[-1])
    comprobar("media" in linea, f"línea de comparación: {linea}")
    comprobar(H.comparacion_final(H.Historial(None), regs[-1]).startswith("Primera"), "primera partida")


def test_archivo_roto(tmp: Path):
    print("Archivo del historial dañado")
    a = tmp / "roto.json"
    a.write_text("{no es json", encoding="utf-8")
    comprobar(H.Historial(a).registros == [], "se ignora sin fallar")


def test_overlay(tmp: Path):
    print("Overlay: el historial se abre al acabar y se cierra al volver a la partida")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)
    import overlay as O
    O.CONFIG = tmp / "config.json"
    h = H.Historial(tmp / "h8.json")
    s = H.Seguimiento(h)
    estados = list(partida(retraso=10))
    estado = {"e": estados[0], "f": 0.0, "i": 0}

    def fuente():
        s.observar(GUIA, estado["e"], estado["f"], "[AoE2C] Arena", 1000.0 + estado["i"])
        return GUIA, estado["e"], estado["f"]

    w = O.Overlay(fuente, solo_con_juego=False, historial=h, seguimiento=s)
    w.temporizador.stop()
    w.juego_delante = True

    def ticks(n=40):
        for _ in range(n):
            w.tick()
            app.processEvents()

    for i in range(0, 1100, 7):
        estado["e"], estado["i"] = estados[i], i
        w.tick()
    comprobar(not w.historial_abierto and not w.pestana_historial.isVisible(), "en partida: ni ventana ni pestaña")
    comprobar("Primera" in (w.vista.comparacion or ""), f"tarjeta final: «{w.vista.comparacion}»")
    estado["f"] = 10.0
    ticks()
    comprobar(w.historial_abierto and w.ventana_historial.isVisible(), "al parar la partida se abre el historial")
    comprobar(w.ventana_historial.aviso.isVisible() and "Castillos a las 16:30" in w.ventana_historial.aviso.text(),
              f"aviso: «{w.ventana_historial.aviso.text()}»")
    estado["f"] = 0.0
    ticks()
    comprobar(not w.historial_abierto and not w.ventana_historial.isVisible(), "al reanudar se cierra")
    estado["f"] = 10.0
    ticks()
    w.cerrar_historial()
    ticks()
    comprobar(w.pestana_historial.isVisible() is False, "la pestaña solo sale con el juego real delante (no en pruebas)")
    w.solo_con_juego = True
    w.ultima_comprobacion = time.monotonic() + 1e6  # no mirar la ventana activa de verdad
    ticks()
    comprobar(w.pestana_historial.isVisible(), "fuera de partida, con el juego delante, sale la pestaña")
    w.pestana_historial.al_pulsar(w.pestana_historial)
    ticks()
    comprobar(w.ventana_historial.isVisible() and not w.pestana_historial.isVisible(), "la pestaña abre el historial")
    w.cambiar_pestana_historial(False)
    w.cerrar_historial()
    ticks()
    comprobar(not w.pestana_historial.isVisible(), "la pestaña se puede desactivar desde el menú")
    # Fuera del juego la ventana flotante no se ve: el historial está en el panel.
    w.abrir_historial()
    w.juego_delante = False
    ticks()
    comprobar(w.historial_abierto and not w.ventana_historial.isVisible(), "fuera del juego, la ventana flotante no se ve")
    pedidos = []
    w.al_abrir_historial = lambda: pedidos.append(1)
    w.cerrar_historial()
    w.ver_historial()
    comprobar(pedidos == [1] and not w.historial_abierto, "«Ver historial» fuera del juego abre el del panel")
    w.juego_delante = True
    w.ver_historial()
    ticks()
    comprobar(pedidos == [1] and w.ventana_historial.isVisible(), "y dentro del juego, la ventana flotante")
    # Con otra partida en curso (clasificatoria o cualquiera), ni ventana ni pestaña: solo en el menú.
    w.cambiar_pestana_historial(True)
    w.vigilante = type("V", (), {"partida": None, "en_curso": True})()
    ticks()
    comprobar(w.historial_abierto and not w.ventana_historial.isVisible() and not w.pestana_historial.isVisible(),
              "durante cualquier partida el historial no se ve")
    w.vigilante.en_curso = False
    ticks()
    comprobar(w.ventana_historial.isVisible(), "al volver al menú principal se ve")
    w.vigilante = None
    w.cambiar_pestana_historial(False)
    w.cerrar_historial()
    ticks()
    # Elegir y borrar desde la ventana.
    v = w.ventana_historial
    v.abrir()
    comprobar(v.seleccion is None and v.vista_general.isVisibleTo(v) and not v.vista_partida.isVisibleTo(v),
              "sin partida elegida se ve el resumen general")
    v.lista.al_elegir(h.registros[0]["id"])
    comprobar(v.seleccion == h.registros[0]["id"] and v.vista_partida.isVisibleTo(v)
              and not v.vista_general.isVisibleTo(v), "al elegir una partida en la barra lateral se ve su detalle")
    v.resumen.al_pulsar()
    comprobar(v.vista_general.isVisibleTo(v), "«Resumen general» vuelve a la vista general")
    v.pulsar_borrar()
    comprobar(len(h.registros) == 1, "en el resumen general Borrar no hace nada")
    v.elegir(h.registros[0]["id"])
    v.pulsar_borrar()
    comprobar(len(h.registros) == 1, "el primer clic en Borrar solo pide confirmación")
    v.pulsar_borrar()
    comprobar(len(H.Historial(tmp / "h8.json").registros) == 0 and v.vacio.isVisibleTo(v), "el segundo clic la borra")


def test_lector_y_seguimiento(tmp: Path):
    print("De extremo a extremo: archivo .xsdat -> lector -> historial")
    xsdat = tmp / "[AoE2C] Arena.xsdat"
    lec = L.Lector()
    lec._candidatos = lambda: iter([xsdat])
    s = H.Seguimiento(H.Historial(tmp / "h9.json"))
    for e in list(partida(retraso=5))[::3]:
        L.escribir_prueba(xsdat, GUIA, e)
        os.utime(xsdat, (e.tiempo + 1e6, e.tiempo + 1e6))
        lec.actualizar()
        s.observar(lec.guia, lec.estado, 0.5, lec.archivo.stem, lec.mtime)
    r = s.historial.registros[0]
    comprobar(r["mapa"] == "[AoE2C] Arena" and r["hitos"]["castillos"] == 990, "lee el archivo del juego")
    comprobar(abs(r["hitos"]["feudal"] - 770) <= 3, f"llegada a Feudal con lecturas cada 3 s: {r['hitos']['feudal']}")


def test_ranked(tmp: Path):
    print("Ranked: se leen de las repeticiones y se filtran en el historial")
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QGuiApplication, QMouseEvent
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QPushButton
    app = QApplication.instance() or QApplication(sys.argv)
    import cabecera as CB
    import clasificatorias as R
    import historial_ui as HU
    import iconos_juego
    import repeticiones
    iconos_juego.CACHE = tmp / "iconos"
    iconos_juego.poner_juego(tmp / "sin_juego")  # sin iconos: huecos vacíos
    sg = tmp / "perfil_ranked" / "savegame"
    yo, rival = 111, 222
    J = CB.JugadorCabecera
    uno = [J(1, "Yo", yo, 2, 0, 8), J(2, "Rook", rival, 3, 1, 1)]
    ranked = "MP Replay v101.103.57257.0 @2026.11.12 121309 (2).aoe2record"
    import analisis as A
    A.escribir_prueba(sg / ranked, uno, b"".join([
        A.sync_prueba(10_000), A.construir_prueba(1, 70), A.cola_prueba(1, A.ALDEANO),
        A.sync_prueba(5_000), A.investigar_prueba(1, 101), A.construir_prueba(1, 70), A.investigar_prueba(1, 22),
        A.sync_prueba(50_000), A.cola_prueba(2, A.ALDEANO, 2), A.construir_prueba(2, 12), A.cola_prueba(2, 4, 3),
        A.sync_prueba(10_000)]), mapa="Arabia")
    CB.escribir_prueba(sg / "MP Replay v101.103.57257.0 @2026.11.12 131309 (1).aoe2record",
                       [J(1, "Yo", yo, 2, 0, 8), J(2, "Otro", 333, 3, 1, 4)], mapa="Arena")
    CB.escribir_prueba(sg / "MP Replay v101.103.57257.0 @2026.11.11 101010 (1).aoe2record", uno,
                       clasificatoria=False)
    CB.escribir_prueba(sg / "SP Replay v101.103.57257.0 @2026.11.11 090000.aoe2record", uno)
    en_curso = sg / "MP Replay v101.103.57257.0 @2026.11.13 090000 (1).aoe2record"
    CB.escribir_prueba(en_curso, uno)
    for f in sg.iterdir():
        if f != en_curso:
            os.utime(f, (time.time() - 3600, time.time() - 3600))
    cache = tmp / "clasificatorias.json"
    regs = R.leer(sg, cache)
    comprobar([r["mapa"] for r in regs] == ["Arabia", "Arena"],
              "solo las ranked terminadas (ni la no clasificatoria, ni la de un jugador, ni la que sigue en curso)")
    comprobar(regs[0]["fecha"] == "2026-11-12T12:13:09" and R.titulo(regs[0]) == "RM 1v1", "fecha y modo")
    comprobar(R.perfil_comun(regs) == yo and R.rivales(regs[0], yo)[0]["nombre"] == "Rook",
              "el jugador es el que está en todas; el rival, el otro")
    llamadas = []
    original = CB.leer_archivo
    CB.leer_archivo = lambda ruta: llamadas.append(ruta) or original(ruta)
    try:
        comprobar(len(R.leer(sg, cache)) == 2 and not llamadas, "la segunda vez no se vuelve a abrir ninguna")
    finally:
        CB.leer_archivo = original
    comprobar(R.nombre_repeticion(regs[0]) == ranked.removesuffix(".aoe2record"), "nombre sin extensión")

    # Resultado y elo, de la API (con una respuesta inventada).
    import json
    from datetime import datetime
    inicio = int(datetime(2026, 11, 12, 12, 13, 5).timestamp())  # la API: unos segundos antes que la repetición
    respuesta = {"result": {"code": 0, "message": "SUCCESS"}, "matchHistoryStats": [
        {"startgametime": inicio, "matchtype_id": 6, "matchhistorymember": [
            {"profile_id": yo, "outcome": 1, "oldrating": 949, "newrating": 993, "wins": 5, "losses": 3, "streak": 2},
            {"profile_id": rival, "outcome": 0, "oldrating": 1010, "newrating": 966, "wins": 40, "losses": 38,
             "streak": -1}]},
        {"startgametime": inicio + 7200, "matchtype_id": 6, "matchhistorymember": [  # otra partida, con otro rival
            {"profile_id": yo, "outcome": 0, "oldrating": 993, "newrating": 950},
            {"profile_id": 999, "outcome": 1, "oldrating": 980, "newrating": 1020}]},
        {"startgametime": inicio - 3600, "matchtype_id": 6, "matchhistorymember": [  # una anterior del rival
            {"profile_id": rival, "outcome": 1, "oldrating": 990, "newrating": 1010},
            {"profile_id": 444, "outcome": 0, "oldrating": 1000, "newrating": 980}]},
        {"startgametime": inicio - 1800, "matchtype_id": 7, "matchhistorymember": [  # del rival, en equipo
            {"profile_id": rival, "outcome": 0, "oldrating": 900, "newrating": 890}]},
        {"startgametime": "roto"}]}
    pedidas = []
    pedir = lambda url: pedidas.append(url) or json.dumps(respuesta).encode()  # noqa: E731
    ahora = lambda: datetime(2026, 11, 13).timestamp()  # noqa: E731
    comprobar(R.completar(regs, yo, cache, pedir, ahora, forzar=True), "la API trae el resultado")
    comprobar(pedidas == [R.URL_HISTORIAL + "?title=age2&profile_ids=%5B111%2C333%2C222%5D"],
              "una sola petición, con el perfil propio y los de los rivales")
    comprobar(regs[0]["resultado"] == "victoria" and R.elo_de(regs[0], yo) == (949, 993)
              and R.elo_de(regs[0], rival) == (1010, 966), "victoria y elo antes y después de cada jugador")
    comprobar(R.datos_api(regs[0], rival) == {"victorias": 40, "derrotas": 38, "racha": -1, "ultimas": [1, 0]},
              "victorias, derrotas, racha y últimas partidas del rival (solo las del mismo tipo, hasta esta)")
    comprobar(R.datos_api(regs[0], yo)["ultimas"] == [1], "las partidas posteriores no cuentan")
    muchas = [{"inicio": k, "tipo": 6, "jugadores": {yo: (k % 2, 0, 0)}} for k in range(10)]
    comprobar(R.ultimas(yo, muchas[-1], muchas) == [1, 0, 1, 0, 1], f"como mucho {R.ULTIMAS}, la última al final")
    pedidas_antes = len(pedidas)
    muchos = [{"perfil": p, "numero": 1, "equipo": 1, "color": 0, "civ": 1, "nombre": ""} for p in range(1, 10)]
    R.completar([{"id": "x", "fecha": regs[0]["fecha"], "jugadores": muchos}], yo, None, pedir, ahora, forzar=True)
    comprobar(len(pedidas) - pedidas_antes == 3, "con muchos jugadores, se pregunta en grupos (la respuesta tiene tope)")
    comprobar("resultado" not in regs[1], "una partida sin su pareja en la API se queda sin resultado")
    comprobar(R.leer(sg, cache)[0]["resultado"] == "victoria", "el resultado queda guardado")
    comprobar(not R.completar(regs, yo, cache, pedir, ahora) and len(pedidas) == pedidas_antes + 3,
              "no se vuelve a preguntar enseguida")
    comprobar(R.leer(sg, cache)[0]["jugadores_api"] == regs[0]["jugadores_api"], "los datos de los jugadores quedan guardados")

    # Lo que pasó en la partida, de los comandos de la repetición.
    an = A.analizar(sg / ranked)
    comprobar(an["duracion"] == 75, f"duración en tiempo de juego ({an['duracion']} s)")
    j1, j2 = an["jugadores"][1], an["jugadores"][2]
    comprobar(j1["eventos"] == [[10.0, A.EDIFICIO, 70, 1], [15.0, A.EDAD, 101, 1], [15.0, A.EDIFICIO, 70, 1],
                                [15.0, A.TECNOLOGIA, 22, 1]], "build order: edificios, edad e investigaciones")
    comprobar(j1["edades"] == {"2": [15.0, 145.0]}, "Feudal: clic y llegada estimada")
    comprobar(j1["aldeanos"] == [[10.0, 1]] and j2["aldeanos"] == [[65.0, 2]], "aldeanos en cola, acumulados")
    comprobar(j2["eventos"] == [[65.0, A.EDIFICIO, 12, 1], [65.0, A.UNIDAD, 4, 3]], "unidades con su cantidad")
    comprobar(j1["acciones"] == [5] and j2["acciones"] == [0, 3], "acciones por minuto")
    comprobar(A.aldeanos_en(j2["aldeanos"], 64) == 0 and A.aldeanos_en(j2["aldeanos"], 70) == 2, "aldeanos en un momento")
    comprobar(HU.agrupar(j1["eventos"], {A.EDIFICIO}) == [[10.0, A.EDIFICIO, 70, 2]] and
              HU.texto_evento(A.EDIFICIO, 70, 2) == "Casa ×2", "lo mismo seguido va en una fila: «Casa ×2»")
    try:
        A.analizar_bytes(open(sg / "MP Replay v101.103.57257.0 @2026.11.12 131309 (1).aoe2record", "rb").read())
        comprobar(False, "una repetición sin partida da error")
    except A.AnalisisError:
        comprobar(True, "una repetición sin partida da error")
    comprobar(R.pendientes(regs, datetime(2026, 12, 30).timestamp()) == [], "pasados unos días ya no se pregunta")
    import estadisticas as E

    def falla(url):
        raise E.EstadisticasError("sin conexión", reintentable=True)
    comprobar(not R.completar(regs, yo, cache, falla, ahora, forzar=True), "sin conexión, no pasa nada")

    h = H.historial_de_ejemplo(GUIA, 3)
    repeticiones.poner_perfil(sg.parent)
    try:
        c = HU.ContenidoHistorial(h, lambda: yo)
        c._ranked_leidas_en = time.monotonic()  # sin hilo: se ponen a mano
        c._poner_ranked(regs)
        c.abrir()
        comprobar(len(c.lista.registros) == 5 and c.barra_filtros.isVisibleTo(c), "Todas: ranked y prácticas juntas")
        c.filtrar_tipo(HU.RANKED)
        comprobar(len(c.lista.registros) == 2 and c.vista_ranked.isVisibleTo(c), "Ranked: solo ranked, con su resumen")
        comprobar(c.conteo_rivales.filas == [("Rook", 1), ("Otro", 1)], "resumen: rivales")
        c.filtrar_tipo(HU.PRACTICA)
        comprobar(len(c.lista.registros) == 3 and all(not HU.es_ranked(r) for r in c.lista.registros),
                  "Práctica: solo prácticas")
        c.elegir(ranked)
        comprobar(c.tipo is None and c.vista_partida.isVisibleTo(c) and c.cuerpo_ranked.isVisibleTo(c)
                  and not c.cuerpo_practica.isVisibleTo(c) and not c.borrar.isVisibleTo(c),
                  "elegir una ranked desde Práctica vuelve a Todas y muestra sus jugadores (sin Borrar)")
        c.resize(1300, 900)
        c.jugadores.grab()
        anchos = [round(zona.width()) for zona, _ in c.jugadores.rachas]
        punto = 2 * HU.TablaJugadores.PUNTO + 5
        comprobar(anchos and all(a == round(R.ULTIMAS * punto + 8) for a in anchos),
                  f"siempre {R.ULTIMAS} puntos de forma, en gris los que faltan ({anchos})")
        c.pulsar_copiar()
        comprobar(QGuiApplication.clipboard().text() == ranked.removesuffix(".aoe2record")
                  and c.copiar.text() == "Copiado", "Copiar nombre deja el nombre de la repetición en el portapapeles")
        c.pulsar_borrar()
        c.pulsar_borrar()
        comprobar(c.buscar(ranked) is not None, "una ranked no se borra")
        comprobar(c.resultado_detalle.isVisibleTo(c) and c.resultado_detalle.text() == "Victoria",
                  "el detalle dice si ganaste")
        comprobar(HU.cambio_elo(c.buscar(ranked), yo)[0] == "+44", "y cuánto elo")
        limite = time.monotonic() + 5
        while ranked not in c.analisis and time.monotonic() < limite:
            app.processEvents()
            time.sleep(0.02)
        app.processEvents()
        comprobar(c.analisis.get(ranked) is not None and c.guia_detalle.text().endswith("1:15"),
                  f"la repetición se lee aparte y el detalle da la duración («{c.guia_detalle.text()}»)")
        lienzo = c.grafico_partida.lienzo
        comprobar([j["numero"] for j in lienzo.jugadores] == [1, 2], "gráfico con los dos jugadores, el propio primero")
        boton_unidades = [b for b in c.grafico_partida.findChildren(QPushButton) if b.text() == "Unidades"][0]
        boton_unidades.setChecked(True)
        comprobar(A.UNIDAD in lienzo.tipos, "el filtro de unidades las añade al gráfico")
        c.resize(1300, 900)
        lienzo._poner_vista(10, 40)
        comprobar(lienzo.vista == (10, 70), f"el zoom deja al menos un minuto ({lienzo.vista})")
        lienzo._poner_vista(-5, 200)
        comprobar(lienzo.vista is None, "con la partida entera a la vista no hay zoom")
        vs = c.comparativa
        app.processEvents()
        tu, el = vs.estados if len(vs.estados) == 2 else ({}, {})
        comprobar(vs.isVisibleTo(c) and vs.marca is None and tu.get("aldeanos") == 1 and el.get("aldeanos") == 2
                  and el.get("militares") == {4: 3} and tu.get("tecnologias") == [[15.0, 22]]
                  and tu.get("edades") == [[2, 15.0, 145.0]], f"comparativa: hasta el final por defecto ({vs.estados})")
        z = lienzo._zona()
        QTest.mouseClick(lienzo, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                         QPoint(int(z.left() + z.width() * 30 / 75), int(z.center().y())))
        comprobar(lienzo.marca is not None and abs(lienzo.marca - 30) < 1.5 and vs.marca == lienzo.marca
                  and vs.estados[1]["aldeanos"] == 0 and vs.estados[1]["militares"] == {}
                  and vs.estados[0]["aldeanos"] == 1, f"un clic en el gráfico marca ese momento ({lienzo.marca})")
        c.grab()  # se pinta con la marca
        x_marca, y_medio = lienzo._x(lienzo.marca, z), z.center().y()
        x_fin = z.left() + z.width() * 60 / 75
        QTest.mousePress(lienzo, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                         QPoint(int(x_marca + 2), int(y_medio)))
        for paso in range(1, 6):
            xp = x_marca + (x_fin - x_marca) * paso / 5
            QTest.mouseMove(lienzo, QPoint(int(xp), int(y_medio)))
            # QTest.mouseMove no lleva botones: el evento con el botón pulsado, a mano.
            lienzo.mouseMoveEvent(QMouseEvent(QMouseEvent.Type.MouseMove, QPointF(xp, y_medio),
                                              lienzo.mapToGlobal(QPointF(xp, y_medio)), Qt.MouseButton.NoButton,
                                              Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
            if paso == 3:
                comprobar(40 < lienzo.marca < 50 and vs.marca == lienzo.marca,
                          f"arrastrando, la marca y la comparativa siguen al ratón ({lienzo.marca})")
        QTest.mouseRelease(lienzo, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                           QPoint(int(x_fin), int(y_medio)))
        comprobar(abs(lienzo.marca - 60) < 1.5 and vs.marca == lienzo.marca,
                  f"al soltar, la marca queda donde se arrastró ({lienzo.marca})")
        QTest.mouseClick(lienzo, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier,
                         QPoint(int(z.center().x()), int(z.center().y())))
        comprobar(lienzo.marca is None and vs.marca is None and vs.estados[1]["aldeanos"] == 2,
                  "el clic derecho quita la marca y vuelve al final")
        comprobar(A.estado_en(c.analisis[ranked]["jugadores"][2], 75, 75)["apm"] == 2,
                  "eAPM medio de toda la partida")
        c.grafico_partida._metrica("apm")
        comprobar(lienzo.metrica == "apm" and lienzo._valor(2, 70) == 3, "eAPM en el gráfico")
        c.resize(1300, 900)
        c.grab()  # se pinta sin errores
        c.filtrar_tipo(HU.RANKED)
        comprobar("1 V · 0 D" in c.rotulo_ranked.text() and "ELO 993" in c.rotulo_ranked.text(),
                  f"resumen: balance y elo actual («{c.rotulo_ranked.text()}»)")
        c.elegir(h.registros[0]["id"])
        comprobar(c.cuerpo_practica.isVisibleTo(c) and c.borrar.isVisibleTo(c) and not c.copiar.isEnabled(),
                  "una práctica sin repetición: Copiar desactivado")
    finally:
        repeticiones.poner_perfil(None)
    app.processEvents()


def ranked_inventada(k: int, resultado: str | None, jugadores: int = 2, mapa: str = "Arabia") -> dict:
    """Una ranked del jugador 7: +15 si gana y -15 si pierde, desde 1000."""
    r = {"id": f"MP {jugadores} {k}", "tipo": "ranked", "fecha": f"2026-11-{k + 1:02d}T10:00:00", "mapa": mapa, "modo": "rm",
         "jugadores": [{"nombre": f"J{n}", "perfil": 7 + n, "equipo": n % 2 + 2, "color": n, "civ": 1, "numero": n + 1}
                       for n in range(jugadores)]}
    if resultado:
        gana = resultado == "victoria"
        r.update(resultado=resultado, elo={"7": [1000, 1015 if gana else 985]},
                 jugadores_api={"7": {"victorias": 10 + k, "derrotas": 5, "racha": 2 if gana else -1,
                                      "ultimas": [0, 1, 1] if gana else [1, 0]}})
    return r


def test_inicio(tmp: Path):
    print("Inicio: estadísticas de las ranked")
    import clasificatorias as R
    import config as C
    import dashboard as D
    import estadisticas as E
    import inicio_ui as IU
    import repeticiones
    uno = [ranked_inventada(0, None), ranked_inventada(1, "victoria"), ranked_inventada(2, "derrota", mapa="Arena"),
           ranked_inventada(3, "victoria")]
    equipos = [ranked_inventada(0, "derrota", 4)]
    comprobar([R.clasificacion(r) for r in (uno[0], equipos[0], dict(uno[0], modo="otro"))] == ["rm_1v1", "rm_team", None],
              "cada partida, en su clasificación")
    comprobar(R.balance(uno, lambda r: r["mapa"]) == [("Arabia", 2, 0), ("Arena", 0, 1)],
              "balance por mapa, sin contar las que no tienen resultado")
    s = R.situacion(uno, 7, None, "rm_1v1")
    comprobar((s["elo"], s["victorias"], s["derrotas"], s["rango"]) == (1015, 13, 5, None), "sin API: la última partida")

    def ficha(v: int) -> E.Ficha:
        return E.Ficha(7, "Yo", None, {3: E.Rating(1100, 40, 1200, v, 5)})
    comprobar(R.situacion(uno, 7, ficha(14), "rm_1v1")["elo"] == 1100, "con la API al día: lo que dice la API")
    vieja = R.situacion(uno, 7, ficha(12), "rm_1v1")
    comprobar(vieja["elo"] == 1015 and vieja["maximo"] == 1200, "ficha anterior a la última partida: manda la partida")
    cache, otro = tmp / "inicio_clas.json", tmp / "otro_perfil"
    otro.mkdir()
    R._guardar(cache, {uno[0]["id"]: uno[0], uno[1]["id"]: uno[1], "normal": None})
    comprobar(R.leer(otro, cache) == [] and list(R._cargar(cache)) == [uno[1]["id"]],
              "leer la carpeta de otro perfil no borra los resultados guardados")
    comprobar(R.situacion(uno[:1], 7, None, "rm_1v1") is None, "sin resultados ni API, no se inventa nada")
    for valores in ([1000], [587, 651], [771, 899], [100, 2900]):
        lo, hi, paso = IU.escala_elo(valores)
        comprobar(lo <= min(valores) and hi >= max(valores) and hi > lo and (hi - lo) / paso <= 4,
                  f"eje del elo para {valores}: {lo}–{hi} de {paso} en {paso}")

    config = dict(C.cargar(tmp / "nada.json"), match_perfil=7)
    inst = apoyo.instalador_de_prueba(tmp, "inicio")
    p = D.Panel(config, H.Historial(None), inst.guias(), inst, segundo_plano=False, guardar_config=lambda: None,
                comprobar_juego=False)
    ini = p.p_inicio
    comprobar(ini.vacio.isVisibleTo(p) and not ini.barra.isVisibleTo(p), "sin partidas: solo lo dice")
    ini.lector._ranked_leidas_en = time.monotonic()  # sin hilo: se ponen a mano
    repeticiones.poner_perfil(otro)
    try:
        ini.lector.ranked_leidas.emit(equipos + uno)
        comprobar([b.text() for b in ini.grupo.buttons()] == ["1v1", "Equipos"] and ini.grupo.buttons()[0].isChecked(),
                  "una vista por clasificación y se abre la de la última partida")
        comprobar((ini.d_elo.valor, ini.d_victorias.valor, ini.d_racha.valor) == ("1015", "72%", "2 V"),
                  "elo, victorias y racha del 1v1")
        comprobar([v for _, v in ini.grafico_elo.puntos] == [1015, 985, 1015], "el gráfico, solo con las que tienen elo")
        p.resize(1240, 800)
        ini.grafico_elo.encima = 1
        p.grab()
        ini.grupo.buttons()[1].click()
        comprobar(ini.d_elo.valor == "985" and ini.d_racha.valor == "1 D" and ini.grupo.buttons()[1].isChecked(),
                  "Equipos tiene sus propios números")
        p.ver_partida(equipos[0])
        comprobar(p.pagina == "historial" and p.p_historial.contenido.seleccion == equipos[0]["id"],
                  "un punto del gráfico abre la partida en el historial")
    finally:
        repeticiones.poner_perfil(None)


def test_cu_parado(tmp: Path):
    """El centro urbano parado, simulado con los clics de la repetición."""
    import analisis as A
    import cabecera as CB
    sin_edades: dict = {}
    # Dos aldeanos a los 10 s (el segundo espera casa: 4 de población con 5 de sitio), la
    # casa se pone a los 40 (lista a los 65) y otro aldeano a los 100. La partida dura 200.
    trabajos = [(10.0, (5,), None, 2), (100.0, (5,), None, 1)]
    paradas = A.paradas_cu(trabajos, [(40.0, A.CASA)], [], sin_edades, 1, 200)
    comprobar(paradas == [[0.0, 10.0, A.COLA], [35.0, 65.0, A.CASAS], [90.0, 100.0, A.COLA],
                          [125.0, 200.0, A.COLA]], f"sin cola, esperando casa y hasta el final ({paradas})")
    datos = {"cu_paradas": paradas, "edades": sin_edades}
    comprobar(A.cu_parado(datos, 200) == {"total": 125, "casas": 30, "edades": {1: 125}}, "total y por casas")
    comprobar(A.cu_parado(datos, 50)["total"] == 25, "solo hasta el momento marcado")
    comprobar(A.paradas_cu(trabajos, [], [], sin_edades, A.HUNOS, 200)[1] == [60.0, 100.0, A.COLA],
              "los hunos no necesitan casas")
    persas = A.paradas_cu([(0.0, (5,), None, 1)], [], [], sin_edades, A.PERSAS, 100)
    comprobar(persas == [[23.8, 100.0, A.COLA]], f"el centro urbano persa trabaja más rápido ({persas})")
    # Otro centro urbano: sin contar antes de su primer trabajo ni después del último.
    dos = A.paradas_cu([(0.0, (5,), None, 1), (50.0, (6,), None, 1), (90.0, (6,), None, 1)],
                       [(0.0, A.CASA)], [], sin_edades, 1, 200)
    comprobar(dos == [[25.0, 200.0, A.COLA], [75.0, 90.0, A.COLA]], f"dos centros urbanos ({dos})")
    comprobar(A.paradas_cu([(0.0, (5,), 101, 1), (0.0, (5,), 101, 1)], [], [], {"2": [0.0, 130.0]}, 1, 300)
              == [[130.0, 300.0, A.COLA]], "la edad, una sola vez y ocupando el centro urbano")
    # Desde una repetición: aldeano, telar detrás y nada más.
    J = CB.JugadorCabecera
    ruta = A.escribir_prueba(tmp / "cu.aoe2record", [J(1, "Yo", 1, 2, 0, 1), J(2, "Otro", 2, 3, 1, 1)], b"".join([
        A.sync_prueba(2_000), A.cola_prueba(1, A.ALDEANO), A.investigar_prueba(1, 22), A.sync_prueba(98_000)]))
    cu = A.estado_en(A.analizar(ruta)["jugadores"][1], 100, 100)["cu"]
    comprobar(cu == {"total": 50, "casas": 0, "edades": {1: 50}}, f"desde la repetición ({cu})")


def main():
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        test_partida_completa(tmp)
        test_pausa_y_nueva(tmp)
        test_overlay_reiniciado(tmp)
        test_overlay_tarde(tmp)
        test_importar(tmp)
        test_estadisticas()
        test_archivo_roto(tmp)
        test_lector_y_seguimiento(tmp)
        test_overlay(tmp)
        test_ranked(tmp)
        test_inicio(tmp)
        test_cu_parado(tmp)
    print("\nTodo bien.")


if __name__ == "__main__":
    main()
