# uo-human: la base del cuerpo humano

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

## Instalable

    python3 build.py weapons/lanza-gemela.json --uo "C:\Games\Ascension UO" --base base.json --out lanza-gemela

El diseño necesita `slots` (body de animación y dos items libres), `tile_name` y `sphere`. La carpeta que sale
se copia dentro del juego y se corre `Instalar.bat`: copia anim.mul, anim.idx y tiledata.mul a `uoa-armas`,
les agrega el arma y apunta ahí `files_override` del cliente; el gump y el arte del suelo van sueltos en
`Gumps` y `Art\Statics`. `Desinstalar.bat` lo deshace. El `.scp` de `sphere/` va en `items/custom` del server.

Ocupados: animación 844; items 0x3400 y 0x3401. El cliente admite un solo `files_override`: otro instalable
que comparta `uoa-armas` suma lo suyo: las copias se crean desde el juego solo si faltan, cada instalador
escribe únicamente sus entradas, y al desinstalar las devuelve a como están en el juego; las copias y sus
líneas se borran recién cuando `anim.idx` y `tiledata.mul` quedan iguales a los originales. Si los originales
cambian, hay que borrar `uoa-armas` y reinstalar todo.
