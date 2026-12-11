# Idea 7: Menú ranked

- **Estado:** v1 probada: el juego acepta los XAML del mod y el menú nuevo se ve. v1.1 (versión pequeña, iconos oscuros) probada. **Falta probar** las ayudas cortas, que no salgan los anuncios de DLC y la ventana de perfil. En el catálogo desde la 1.0.0 (`catalogo.json`).
- **Tipo de mod:** interfaz (solo cambia el menú principal, no toca datos: vale en clasificatorias)
- **Código:** [content/mods/menu-ranked/](../content/mods/menu-ranked/)
- **Nombre en el juego:** "Menú ranked"

## Qué hace

Menú principal minimalista pensado para clasificatorias y escaramuzas:

- **Centro:** dos tarjetas grandes, *Multijugador* (clasificatorias) y *Un jugador* (escaramuza).
- **Riel izquierdo:** el selector AoE II / Return of Rome / Chronicles arriba y, abajo, el resto de botones como iconos con ayuda al pasar el ratón: Aprende a jugar, Campañas cooperativas, Editores, Mods, Más contenido y Salir.
- **Barra superior:** los mismos controles (opciones, Xbox, noticias, invitaciones, perfil, nombre), sobre un panel oscuro a juego.
- **Abajo a la derecha:** la versión del juego, pequeña. Los anuncios de DLC (carrusel) no se muestran.
- **Ventana de perfil:** fondo negro cálido con filo dorado, cabecera con degradado granate, lista de secciones sobria (la elegida con barra dorada) y, en Estadísticas, una tabla limpia con el ELO en dorado y los modos sin jugar atenuados. Colores del panel de AoE2C; títulos en Cinzel.
- **Ayudas al pasar el ratón:** solo el nombre del botón ("Mods", "Editores"...) en vez de la descripción larga. Los botones desactivados conservan el aviso de iniciar sesión en Xbox.

![Maqueta](../content/mods/menu-ranked/preview/d-hibrida-hover.png)

Las maquetas que se compararon están en `preview/` (A, B, C y la elegida, `d-hibrida.html`).

## Cómo funciona

- Los menús del juego son XAML (NoesisGUI) en `resources\_common\wpfg`. El mod sustituye cuatro:
  - `screen\screensimplemainmenu.xaml`: el menú principal.
  - `panel\panelplayerlogin.xaml`: la barra superior (solo cambia el fondo).
  - `dialog\dialogprofilehub.xaml`: el marco de la ventana de perfil y su lista de secciones. Las medidas no cambian (las pestañas son archivos aparte que esperan ese hueco), así que las demás pestañas siguen igual por dentro.
  - `tab\tabprofilehubstatistics.xaml`: la pestaña Estadísticas.
- Añade `fonts\Cinzel-Bold.ttf` (licencia OFL, la misma letra de títulos del panel y de la web).
- En Estadísticas, las columnas de puntos y posición se titulan «ELO» y «#»: en español el juego tiene cruzados esos dos textos («Clasificación» sobre los puntos y «Punt.» sobre la posición), y no trae otros que sirvan en todos los idiomas.
- Las filas de modos sin posición (`---`) se atenúan con una regla sobre ese texto. Pintar en rojo los porcentajes bajos no se puede: el juego da el porcentaje como texto y XAML no compara números sin código.
- **El código del juego busca los botones por `x:Name`** y alterna cada pareja normal/«Disabled» según la sesión de Xbox. Por eso el mod conserva todos los nombres: los mueve o los colapsa, nunca los borra.
- Las tarjetas usan el mismo estilo que los botones con imagen del original (`ButtonImageMix`), solo más grandes, con las imágenes `button_image_ranked.png` y `button_image_skirmish.png` del juego. Los iconos usan el estilo del engranaje de la barra (`ButtonImage`) con un `Path` vectorial dentro; el texto de ayuda sale de `HelpLocale`.
- Los iconos usan el estilo `ButtonImage` con sus capas de estado cambiadas (`NormalBrush` transparente, brillo dorado al pasar el ratón) y fondo oscuro, en vez del marco claro del juego.
- El carrusel de DLC (`Carousel`) sigue existiendo porque el juego lo rellena por nombre, pero dentro de un contenedor colapsado.
- Las ayudas usan como `HelpLocale` el mismo texto del nombre del botón (`9503`, `9256`...): son textos que ya traduce el juego.
- En modo Chronicles se ven sus tres tarjetas (Multijugador, Un jugador, Gran campaña) y se ocultan Aprende a jugar y Cooperativas, como en el original.
- El lienzo sigue siendo de 3840×2160: el juego lo escala entero, así que se ve igual en 1080p y 1440p.
- `build.py` comprueba que los XAML están bien formados, que no falta ningún `x:Name` del original y que todos los `StaticResource` existen en el juego.

## Cómo reconstruir e instalar

```bash
py content/mods/menu-ranked/build.py --install
```

## Cómo probarlo en el juego

1. Activa "Menú ranked" en el menú **Mods** del juego y reinícialo.
2. Pulsa cada tarjeta e icono y comprueba que abre lo mismo que antes: Multijugador, Un jugador, Aprende a jugar, Campañas cooperativas, Editores, Mods, Más contenido y Salir (que pide confirmación).
3. Pasa el ratón por los iconos: deben salir sus ayudas.
4. Opciones, Xbox, noticias, perfil y nombre de la barra superior.
5. Cambia a Return of Rome y a Chronicles (si los tienes) y vuelve a AoE II.
6. Sin sesión en Xbox y con sesión: el juego cambia los botones por sus versiones desactivadas.
7. Otra resolución (1080p / 1440p) y otra escala de interfaz.
8. Ventana de perfil (clic en tu nombre): todas las secciones abren su pestaña, la elegida se marca con la barra dorada, la tabla se desplaza si hay muchas filas, los títulos salen en Cinzel y la ✕ y el clic fuera cierran la ventana.

## Cómo quitarlo

Desactívalo en el menú **Mods** del juego (o borra `mods\local\menu-ranked`) y reinicia el juego.

## Riesgos y pendiente

- El panel de eventos (desafíos, a la derecha) puede quedar encima de la tarjeta *Un jugador* cuando hay eventos activos.
- El pie de las tarjetas mide lo mismo que en el original (100 px a 4K): con tarjetas tan grandes el texto queda pequeño. Agrandarlo exige una plantilla propia, y el código del juego podría buscar piezas de la plantilla original.
- **Cinzel puede no cargar:** el juego busca las letras por nombre en `wpfg\fonts` y no se sabe si mira los archivos de los mods. Si no carga, los títulos salen con la letra por defecto.
- La ventana de ayuda es la del juego (su estilo no se cambia: es global y afectaría a todos los menús).
