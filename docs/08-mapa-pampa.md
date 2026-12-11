# Idea 8: Mapa Pampa

- **Estado:** v5 instalada en `mods\local\mapa-pampa`. Las v1-v4 se probaron en el juego (ver «Historial»); **falta probar la v5.**
- **Tipo de mod:** mapa aleatorio (RMS). Se elige como mapa personalizado; todos los jugadores de la sala necesitan el mod.
- **Código:** [content/mods/mapa-pampa/Pampa.rms](../content/mods/mapa-pampa/Pampa.rms) y [build.py](../content/mods/mapa-pampa/build.py)
- **Nombre en el juego:** "Pampa" (mapa) y "Mapa Pampa" (mod)
- **Catálogo:** en desarrollo, sin `catalogo.json`, así que no se publica. Se añade cuando esté listo. La descripción de `info.json` va sin comillas: el juego la corta ahí y pierde el título.

## Qué es

Un mapa abierto al estilo Arabia, para competitivo de alto nivel (sobre todo 1v1, hasta 8 jugadores), ambientado en la pampa húmeda argentina.

| Pampa | En el mapa |
|---|---|
| Llanura casi plana | Lomadas bajas solo en tierra de nadie; la tierra de cada jugador es llana. **Sin acantilados** |
| Pastizales | Pasto verde con manchas de pasto alto, flores y pajonal seco |
| Lagunas pampeanas | Una por jugador, con orilla de playa y peces costeros |
| Montes de tala y ombúes solitarios | Montes en tierra de nadie y árboles sueltos (roble verde: el juego no tiene ombú) |
| Ganadería | **Vacas** (4 pelajes) en lugar de ovejas |
| Fauna | Ñandúes, venados de las pampas, yaguaretés (vivían en la pampa hasta el siglo XIX), caranchos |
| Jabalí | Introducido en Argentina; se mantiene porque atraer jabalíes es parte del juego en Arabia |

## Equilibrio: lo mismo para cada jugador

| Recurso | Cantidad | Distancia al centro urbano |
|---|---|---|
| Bosques propios | 3 manchas de monte, 210 casillas en total | desde 12 |
| Laguna | 1 (100 casillas con la orilla) | desde 13 |
| Peces costeros | 3, en la orilla de su laguna que mira al centro urbano | — |
| Bayas | 6 | 10-11 |
| Vacas | 4 + 2 sueltas | 7-8 y 18-26 |
| Jabalíes | 2 | 16-19 |
| Venados | 4 | 20-24 |
| Ñandúes | 3 | 30-38 |
| Oro | 7 + 4 + 4 | 13-15, 18-25, 24-30 |
| Piedra | 5 + 4 | 15-17, 20-27 |
| Yaguaretés | 2 | 32-40 |

Un RMS no hace mapas espejo: reparte las mismas cantidades dentro de rangos de distancia. Para competitivo, los rangos de lo que decide la apertura (bayas, oro y piedra principales, jabalíes, venados) son estrechos, de 1 a 4 casillas.

## Cómo está hecho

Todo se apoya en técnicas de los mapas oficiales de Forgotten Empires (`resources\_common\drs\gamedata_x2`):

- **Posición de los jugadores:** `create_player_lands` con el `circle_radius` de Arabia para cada tamaño. En 1v1 cada uno sale en su lado del mapa.
- **Laguna y bosques de cada jugador** (técnica de Arabia, `includes\forest.inc`): cada tierra de jugador se pinta con un terreno marcador distinto (`TIERRA_A`…`TIERRA_H`, con `land_percent 100` y `number_of_clumps 1`). Sobre *su* marcador se generan *su* laguna y *sus* 3 bosques, lejos del centro urbano (`set_avoid_player_start_areas`). Después el marcador vuelve a ser pasto, en dos pasadas con 9999 grupos.
- **Peces** (patrón de Canals y Border Dispute): `create_object` de un marcador invisible de una casilla (`1543`, `PLACEHOLDER_GENERIC_TILE`) con `second_object` pez costero, `set_place_for_every_player`, `find_closest` y `terrain_to_place_on LAGUNA`. Cada jugador recibe sus 3 peces en el agua más cercana, que es la de su laguna.
- **Sin acantilados:** `min_number_of_cliffs 0` y `max_number_of_cliffs 0`.
- La IA lo juega como Arabia (`ai_info_map_type ARABIA`).

## Validación

El juego no avisa de los errores en un RMS: un comando mal escrito se ignora y el mapa sale distinto. `build.py` comprueba el script contra los mapas oficiales antes de empaquetarlo:

- llaves, `if`/`endif` y `start_random`/`end_random` cerrados, y secciones en orden;
- cada comando aparece en algún mapa oficial;
- cada nombre en mayúsculas está definido en el script o lo trae el juego (`random_map.def`), y el script no redefine ninguno del juego (por eso el yaguareté se llama `YAGUARETE` y no `JAGUAR`);
- solo ASCII (ningún mapa oficial usa tildes).

Esto no garantiza que el mapa salga bien: cuántos objetos caben y dónde se colocan solo se ve en el juego.

## Cómo reconstruir e instalar

```bash
py content/mods/mapa-pampa/build.py --install
```

## Cómo probarlo

1. Reiniciar el juego. Partida personalizada → Mapa: Personalizado → **Pampa**, 1v1 en mapa pequeño.
2. Revelar el mapa y comprobar, para **los dos** jugadores:
   - centros urbanos en lados opuestos;
   - 3 bosques, 1 laguna con 3 peces costeros, 6 bayas, 4 + 2 vacas, 2 jabalíes, 4 venados;
   - oro 7 + 4 + 4 y piedra 5 + 4, sin nada tapado por bosques;
   - ningún trozo de terreno «PLACEHOLDER».
3. Repetir varias veces (cada partida sale distinta) y probar también 4v4 en mapa grande.

## Pendiente de comprobar

- **Peces:** primera vez con el patrón oficial. Si siguen sin salir, se quitan y la laguna queda solo como paisaje.
- **Comida de las vacas:** 6 vacas frente a las 8 ovejas de Arabia, suponiendo unos 150 de comida por vaca. Sin comprobar.
- **Ñandúes:** no sé cuánta comida dan ni cómo huyen; por eso están lejos.

## Historial

| Versión | Qué se cambió | Qué se vio en el juego |
|---|---|---|
| v1 | Primera versión: bosques propios como bloques de árboles sueltos, lagunas solo en tierra de nadie | Bien en general, pero bosques cuadrados, pocos árboles y acantilados (con la sección vacía el juego pone los suyos) |
| v2 | Bosques de terreno con marcadores por jugador, laguna por jugador con borde de agua baja, sin acantilados | Bosques y lagunas bien. Sin peces; los «juncos» (objeto 1350) se veían como pinos dentro del agua |
| v3 | Orilla de barro, peces con `terrain_to_place_on`, sin juncos | Sin peces; un trozo de marcador «PLACEHOLDER» a la vista; lagunas chicas; el barro se veía sucio |
| v4 | Tierras creadas una por una (`assign_to_player`, `land_id`) y peces por `land_id` | **Peor:** los dos centros urbanos juntos en el medio y sin peces. Descartado |
| v5 | Vuelta a la base de la v3; peces con el patrón oficial (marcador + `second_object` + `find_closest`); lagunas de 100 casillas con orilla de playa; marcadores limpiados en dos pasadas; rangos de distancia más estrechos | — |

Lo aprendido:
- Un `create_object` de pez con `set_place_for_every_player` no se coloca en el agua. Para los peces hace falta el marcador de una casilla con `second_object`, como en los mapas oficiales.
- Crear las tierras una por una con `assign_to_player` (como Rampart) no respetó el `circle_radius`: los jugadores salieron juntos.
