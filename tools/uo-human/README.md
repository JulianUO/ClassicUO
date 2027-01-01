# uo-human: la base del cuerpo humano

El flujo completo, de una imagen al juego, está en `../flujos/arma-ropa.md`.

Para armas, ropa nueva y razas que usen ropa humana. Lee los archivos del juego sin modificarlos.

    python3 base.py --uo "C:\Games\Ascension UO" --out base.json

Necesita Python 3 y numpy. Nada del arte del juego se guarda en el repositorio.

- `uofiles.py`: lee anim.mul (cuadros con su ancla), gumps, art y tiledata.
- `camera.py`: la cámara del juego (ortográfica, 27°, 5 orientaciones guardadas) y la triangulación.
- `base.py`: dónde están cabeza, pecho, cadera, manos, pies y el eje del arma de dos manos en cada acción,
  cuadro y orientación.

## Formato de base.json

`actions[<nombre>]` es una lista de cuadros (35 acciones, en el orden de `PEOPLE_ACTIONS`). Cada cuadro:

- `body.male` / `body.female`: por orientación 0..4, `[centerX, centerY, ancho, alto]` de body 400 / 401.
- `head`, `chest`, `hips`: `xyz` (un punto 3D), `residual` (error mediano en px) y `seen` (centro observado
  por orientación).
- `hands`, `feet`: lo mismo con dos puntos. El orden de los dos se mantiene dentro de un cuadro, no entre
  cuadros, y no dice cuál es izquierdo. `feet` falta cuando las dos botas se ven como una sola mancha.
- `pole`: punta y cola del eje de una lanza de dos manos.

Coordenadas en píxeles desde el ancla del personaje. 3D: x costado, y arriba, z adelante. La orientación `d`
es el personaje girado `-45·d` grados respecto de mirar a la cámara; `camera.matrix(d)` proyecta a (u, v).

## Armas nuevas (preliminar)

    python3 preview.py --uo "C:\Games\Ascension UO" --base base.json --out previas weapons/*.json

Necesita además Pillow. Un arma de asta nueva toma las manos y el movimiento de una original (el molde) y
cambia las puntas en las 35 acciones, en el gump y en el ítem del suelo. El diseño es un `.json` en
`weapons/`: `head` es medio contorno de la punta (`[distancia desde el extremo, medio ancho]`, en píxeles de
animación) o `mirror` para repetir la punta original; `tint` y `desaturate` cambian el metal. El sombreado
sale de la punta original.

## Sombreado

Los originales no tienen la misma luz en cada orientación, y una pieza nueva tiene que seguirla: el sombreado
sale siempre del arte original del molde, nunca de una luz calculada. `shading.py` compara, por orientación,
el brillo de la punta nueva con el de la original.

## Armaduras

Quitina, nómade, Rohan y Mordor. Solo las piezas distintivas tienen dibujo propio (`NEW`: yelmos y turbante,
capas, hombreras). Las comunes son la prenda original con un tono propio (`HUES`), sin animación ni ítem nuevos.

    python3 armor.py --uo "C:\Games\Ascension UO" --base base.json --out muestra.png        # lámina
    python3 armor_build.py --uo "C:\Games\Ascension UO" --base base.json --out armaduras    # juego

`armor_build.py` deja en `uoa-custom/armaduras` las 10 piezas nuevas (anim 2048-2057, las 35 acciones, gumps
de hombre y mujer, ítems 0x3403-0x340C) y los tonos 2900-2905, y en `sphere/iArmadurasSets.scp` los ítems,
las comunes teñidas y `.set_quitina`, `.set_nomade`, `.set_rohan`, `.set_mordor`. Cómo se arma cada pieza:
`armor.py` repinta la prenda original y le suma partes chicas ancladas en 3D a la pose de cada cuadro; los
hombros se resuelven en 3D contra el arte de los brazos (`solve_shoulders`).

## Nómade modelado de cero (muestra)

    python3 nomad.py --uo "C:\Games\Ascension UO" --out nomade.png

Turbante (layer 6), máscara (18), cuello (10) y capa con flecos (20) como mallas 3D propias, sin partir de una
prenda original; la tela cae por simulación. `cloth.py` tiene las mallas, la simulación y el pintado a pixel.
Por ahora solo parado: falta animarlo, después de la aprobación.

## Entregar al juego

    python3 build.py weapons/lanza-gemela.json --uo "C:\Games\Ascension UO" --base base.json --out lanza-gemela

La carpeta que sale (sin `sphere/`) va en `<carpeta UO>\uoa-custom\`. El cliente la lee al arrancar, sin
parchear los `.mul` (formato en `docs/custom-content.md`, rama `claude/project-thread-0rv3gj`). El `.scp` de
`sphere/` va en `items/custom` del server. El diseño necesita `slots` (body de animación y dos items libres),
`tile_name` y `sphere`; `build.py` rechaza números que ya use otra carpeta de `uoa-custom`.

Los números nuevos salen de la lista del proyecto (`/mnt/project-files/uo-numeros/numeros.md`, ver
`tools/flujos/README.md`): animación de 2048 a 5535, items desde 0x3400.
