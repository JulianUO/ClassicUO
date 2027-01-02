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

Rohan y Mordor (`armor_build.py`). Solo las piezas distintivas tienen dibujo propio (`NEW`); las comunes son la
prenda original con un tono propio (`HUES`). Julian las rechazó por ser adaptaciones pobres: se rehacen de a un
set, como el nómade y la quitina.

    python3 armor.py --uo "C:\Games\Ascension UO" --base base.json --out muestra.png        # lámina
    python3 armor_build.py --uo "C:\Games\Ascension UO" --base base.json --out armaduras    # juego

## Set de quitina

    python3 chitin_build.py --uo "C:\Games\Ascension UO" --base base.json --out quitina

Deja `uoa-custom/quitina` (anim 2048-2050 y 2063-2065; ítems 0x3403-0x3405 y 0x3412-0x3414; hue 2911) y
`sphere/iQuitina.scp` (`.set_quitina`). `chitin.py` pinta sobre arte original: yelmo y brazales samurái (los
cuernos y las hombreras en láminas ya son de escarabajo), peto, guantes y grebas de dragón, y la capa como dos
élitros. El caparazón va en grises (teñible); púas, articulaciones e interior de la capa quedan fijos. Los
dibujos femeninos del cliente para el yelmo y el dragón son otra armadura, así que el paperdoll de mujer usa
los masculinos salvo en los brazales.

## Set nómade

    python3 nomad_build.py --uo "C:\Games\Ascension UO" --base base.json --out nomade

Deja `uoa-custom/nomade` (anim 2051, 2052, 2058-2060; ítems 0x3406, 0x3407, 0x340D-0x340F) y
`sphere/iNomade.scp` (`.set_nomade`).

- Turbante (layer 6), máscara (18, la de aros) y cuello (10) son mallas 3D propias (`nomad.py`, `cloth.py`).
- Robe (22) y capa (20) toman la silueta, los pliegues y el movimiento de la robe (anim 469) y la capa (468)
  originales: `prendas.py` angosta la robe, pasa sus grises a los tintes del set y pinta faja, guarda y
  flecos. Dos intentos dibujados desde cero (recorte del cuerpo y tela simulada) fueron rechazados: para
  ropa que cae, partir del original.
- Teñible como la GM Robe: la tela se guarda en grises y el ítem lleva el flag partial hue (manifest `flags`);
  dorado, marfil, turquesa y los rojos (faja, forro, rombos de la guarda) quedan en color. Tonos propios:
  2906 azul y 2908 arena (la robe se crea arena y el resto azul), 2907 amarillo (`.set_nomade_amarillo`); las
  tinas usan los tonos comunes del juego.
- El interior de la capa es rojo donde se ve: mirando al frente con la capa colgando y al caer de espaldas.
  Corriendo, montado en marcha o caído de frente se ve el exterior (`prendas.cape_frame`).

## Entregar al juego

    python3 build.py weapons/lanza-gemela.json --uo "C:\Games\Ascension UO" --base base.json --out lanza-gemela

La carpeta que sale (sin `sphere/`) va en `<carpeta UO>\uoa-custom\`. El cliente la lee al arrancar, sin
parchear los `.mul` (formato en `docs/custom-content.md`, rama `claude/project-thread-0rv3gj`). El `.scp` de
`sphere/` va en `items/custom` del server. El diseño necesita `slots` (body de animación y dos items libres),
`tile_name` y `sphere`; `build.py` rechaza números que ya use otra carpeta de `uoa-custom`.

Los números nuevos salen de la lista del proyecto (`/mnt/project-files/uo-numeros/numeros.md`, ver
`tools/flujos/README.md`): animación de 2048 a 5535, items desde 0x3400.
