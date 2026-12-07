# Idea 6: Fuente legible

- **Estado:** v1 construida e instalada en `mods\local\fuente-legible`. **Falta probarla en el juego.**
- **Tipo de mod:** gráfico (solo visual, no toca datos: vale en clasificatorias)
- **Código:** [content/mods/fuente-legible/build.py](../content/mods/fuente-legible/build.py)
- **Nombre en el juego:** "Fuente legible"

## Qué hace

Cambia la letra de los textos de la partida (descripciones, ayudas, recursos...) por **Inter SemiBold**, una fuente sin serifa hecha para pantallas. Se aplica tanto a la fuente normal del juego (Times New Roman Negrita) como a la de la opción sans serif (Arial).

![Original arriba, Inter abajo](../content/mods/fuente-legible/preview/comparacion.png)

## Cómo dibuja el juego los textos

No usa los `.ttf` para la partida, sino un atlas ya generado en `resources\_common\fonts`:

- `combined.box` + `combined_0000..0005.dds`: la fuente normal. `combined_sansserif.*`: la de la opción sans serif.
- Las páginas son de 2048×2048, BGRA sin comprimir con mipmaps. Cada píxel guarda la **distancia al borde de la letra** (128 = borde, sube 77 por píxel hacia dentro). El juego carga `%s_%04d.dds` por página.
- `.box` (sin documentar): cabecera `versión, nº de glyphs, nº de páginas` (int32) + tamaño de origen (float, 64); un registro de 40 bytes por glyph (`ancho, alto, u0, u1, v0, v1`, página int32, `desplazamiento x, desplazamiento y, avance`); al final, por glyph, `(código, índice)` en uint16.
- Las letras están a 53 px por em, con la línea base a 39 px del origen vertical y 4 px de margen. Los `.txt` y `.png` de la carpeta son resúmenes; el juego lee `.box` y `.dds`.
- Los menús (WPF, `wpfg\fonts`) usan otras fuentes y el mod no los cambia.

## Cómo funciona

- Inter la trae el propio juego (`wpfg\WPFUI\Common\Resources\Fonts\Inter.ttf`, licencia OFL, que va copiada en el mod). Es variable: el grosor se elige con `PESO`.
- Se redibujan los 503 glyphs latinos, griegos y cirílicos y la puntuación. El campo de distancia se calcula con supermuestreo ×12; es de un solo canal (el original es multicanal), lo que solo redondea un poco las esquinas.
- Los glyphs nuevos van en una **página nueva** (`_0006.dds`) y el `.box` apunta a ella. Las páginas 0-5 del juego no se tocan, así que el mod pesa 43 MB (1,3 MB comprimido) y el chino, japonés, coreano, etc. siguen igual.
- Tras escribir, el script relee el `.box` y la página y comprueba que solo cambian los glyphs redibujados.

## Cómo reconstruir e instalar

```bash
py content/mods/fuente-legible/build.py --install
```

- `--peso 500` prueba otro grosor (400 normal, 500 media, 600 seminegrita).
- Cada construcción regenera `preview/comparacion.png`.

## Cómo probarlo en el juego

1. Con el juego cerrado, instálalo desde **MODs** en AoE2C (o actívalo en el menú Mods del juego).
2. Abre una partida contra la IA y mira la descripción de unidades y tecnologías, los recursos y el chat.
3. Prueba también con la opción de fuente sans serif del juego (Opciones → Interfaz).

## Riesgos y pendiente

- **El juego tiene que aceptar una 7.ª página.** Si las letras salen vacías o rotas, el plan B es reempaquetar las páginas que tienen glyphs latinos (más pesado).
- Inter es un ~8 % más ancha que Arial: revisar que ningún texto de ancho fijo se corte.
- Negrita y cursiva (`<b>`, `<i>`) el juego las simula sobre la misma fuente: revisar cómo quedan.
