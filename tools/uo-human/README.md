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
