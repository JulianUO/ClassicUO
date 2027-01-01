# Flujo: de una imagen a una criatura en el juego

Herramienta: `tools/uo-anim/pipeline` (detalle en su `README.md`). Las reglas de estilo están en [README.md](README.md).

## Antes de empezar

- Es una criatura **nueva** salvo que se pida reemplazar una. Elegí `like`, la del juego más parecida (contra ella se compara y de ella sale el brillo), y un `body` libre: `python3 pipeline/libre.py --uo "<UO>"`.
- Número: de 1000 a 2047, y anotado en la lista del proyecto (ver «Números» en [README.md](README.md)). Sphere anima como monstruo todo body sin línea en `mobtypes.txt`, así que no hay que tocar nada más en el server.
- ¿Qué forma tiene? Hay familias para: `dragon` (cuatro patas, cuello, cola, con o sin alas), `scorpion` (ocho patas, pinzas, una o dos colas), `spider*` (arañas) y `cobra`/`cornuda`/`cascabel` (serpientes, una familia por forma enroscada, con el mismo esqueleto y movimientos). Las de desierto se pintan con rampas de color de los originales. Otra forma (bípedo, ave) pide una familia nueva con sus movimientos: es desarrollo aparte y mucho más caro. Avisalo antes de empezar.

## Archivos del juego

Las de los dragones (bodies 12 y 59) ya están extraídas en `/mnt/project-files/uo-originales/`: copiá la que sirva a `build/original-anim-12.vd` (para el fuego, además, a `build/body12.vd`) y no hace falta traer nada. Para otras, traé `anim.mul` y `anim.idx`. Para `libre.py`: `anim.idx`, `tiledata.mul`, `Body.def`, `Bodyconv.def`, `Corpse.def`, `Equipconv.def`, `mobtypes.txt` y `uoa-custom\`. Si `Bodyconv.def` manda el body original a otro archivo, traé ese (`anim2.mul`, ...) y poné `likeFile` y el índice que indique `Bodyconv.def` en `like`.

## Pasos

1. `tools/uo-anim/creatures/<nombre>/creature.json`:

   ```jsonc
   { "body": 1031,         // número libre (libre.py) y anotado en la lista
     "name": "wyrm de hueso", // cómo se llama en el juego
     "like": 12,           // original contra la que se compara (y de la que sale el brillo)
     "likeFile": "anim",
     "family": "dragon",
     "fire": false }       // true solo si escupe fuego
   // solo para reemplazar: "body": el de la que se reemplaza, y "replace": true
   ```

2. El modelo. Por código (`model.py`, la vía preferida): copiá `creatures/dragon-esqueleto/model.py` y escribí la geometría con las funciones de `models/skeletal_dragon/build.py` (`bone`, `curve`, `tube`, `ball`, `spike`, `membrane`). Desde un generador web (`model.glb`): ver el README del pipeline.

3. **Muestra, solo parado** (unos 10 segundos):

   ```bash
   python3 pipeline/run.py creatures/<nombre> --stand --uo "/mnt/user-data/uploads/Ascension UO"
   ```

   `build/compare.png` tiene, en las 5 vistas: la original, la nueva, y la nueva con el contorno de la original encima. El comando imprime además el brillo de las dos. Corregí hasta que cumpla las reglas y **mandá esa única imagen para aprobar**.

4. Con el visto bueno, todo:

   ```bash
   python3 pipeline/run.py creatures/<nombre> --uo "/mnt/user-data/uploads/Ascension UO"
   ```

   Sale `build/uoa-custom/<nombre>/` (`.vd` y `manifest.json`) y, si es nueva, `build/sphere/<nombre>.scp` (stats de un monstruo común; para otras, dejá un `sphere.scp` en la carpeta), listo para entregar como dice [README.md](README.md). Mirá `build/walk.png` una vez antes.

5. Commit de la carpeta de la criatura (`build/` queda afuera).

## Ajustes

En `creature.json`: `levels` (brillo del 5 % más oscuro, medio y más claro; por defecto, el de la original), `finish` (cualquier valor de `style_uo.json`, por ejemplo `{"shadow": 0.3}`), `height`, `without` (`["wings"]`), `turn`.
