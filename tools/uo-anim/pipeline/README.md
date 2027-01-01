# De una imagen a una animación de UO

    python3 pipeline/run.py creatures/<nombre> --stand   # solo parado, para aprobar
    python3 pipeline/run.py creatures/<nombre>           # todo

El flujo completo, desde el pedido hasta el juego, está en [tools/flujos](../../flujos/README.md).

Cada criatura es una carpeta. El comando escribe todo en `creatures/<nombre>/build/`: el `.vd` con las acciones en las 8 orientaciones, vistas previas (`walk.png`, `stand.png`, `cast.png`), la carpeta para `uoa-custom`, `compare.png` (contra la criatura del juego) y `report.txt` con los hashes. La misma carpeta da siempre los mismos bytes.

Necesita Python 3 y el SDK de .NET 10. No usa paquetes de Python.

## Qué es automático

| Paso | Vía "por código" | Vía "generador web" |
|---|---|---|
| Imagen → modelo 3D | Claude escribe `model.py` mirando la imagen | Subís la imagen a un generador y bajás el `.glb` (a mano) |
| Articulaciones | Las pone el script | Primera detección automática; se corrigen arrastrando puntos |
| Huesos, piel, movimientos | Automático | Automático |
| Estilo UO | Automático (`style_uo.json`) | Automático |
| Fuego de Cast, 8 orientaciones, `.vd`, `uoa-custom` | Automático | Automático |

La parte determinística empieza en el modelo: el paso de imagen a 3D no lo es (ni un generador ni una persona dan dos veces lo mismo), por eso el modelo queda guardado en la carpeta y todo sale de él.

## La carpeta de una criatura

`creature.json`, todo opcional:

```jsonc
{
  "body": 1031,             // número de la criatura en el juego (libre: pipeline/libre.py); sin él no se arma la carpeta
  "replace": false,         // true solo si toma el lugar de una del juego; si no, se agrega y sale su script de Sphere
  "name": "wyrm de hueso",  // cómo se llama en el script
  "like": 12,               // la del juego contra la que se compara y de la que sale el brillo (por defecto, body)
  "likeFile": "anim",       // archivo donde está "like" ("anim2", ... según Bodyconv.def, con su índice)
  "original": "x.vd",       // en vez de like + uo: la original ya extraída
  "levels": [36, 84, 144],  // brillo propio en vez del de la original
  "finish": {},             // valores de style_uo.json que cambian para esta criatura
  "uo": "C:\\Games\\Ascension UO",  // carpeta del juego (o --uo al correr)
  "family": "dragon",       // esqueleto y movimientos
  "height": 170,            // alto en píxeles, de los pies al punto más alto (por defecto, el del dragón)
  "without": ["wings"],     // partes que no tiene: "wings", "tail"
  "fire": true,             // aliento de fuego en Cast
  "turn": 180,              // grados para que un .glb mire hacia adelante (+Z)
  "model": "model.glb"      // nombre del modelo bajado
}
```

## Vía "por código"

La carpeta lleva un `model.py` que escribe `model.glb` (con el hueso de cada vértice ya puesto) y `marks.json`. `creatures/dragon-esqueleto/` es el ejemplo: reproduce byte por byte el dragón esqueleto aprobado. Para otra criatura, pedíselo a Claude con la imagen: escribe la geometría reutilizando las funciones de `models/skeletal_dragon/build.py`, la compara superpuesta con la imagen y ajusta hasta que coincida. Es la vía para huesos, membranas y detalles finos.

## Vía "generador web"

1. Subí la imagen a un generador de imagen a 3D y bajá el modelo como `.glb`. Por ejemplo, [TRELLIS.2](https://huggingface.co/spaces/microsoft/TRELLIS.2) (la imagen sale a un servicio externo). Conviene una imagen con la criatura sola, entera, parada y sin fondo.
2. Guardalo como `creatures/<nombre>/model.glb` y creá `creature.json` (puede ser `{}`).
3. Corré el comando. La primera vez adivina las articulaciones y escribe `build/marks.html`.
4. Abrí esa página, arrastrá los puntos, tocá "Descargar marks.json", poné el archivo junto a `creature.json` y volvé a correr.
5. Mirá `build/walk.png`. Si el modelo camina de costado o para atrás, ajustá `turn`.

No está probada con un modelo de un generador de verdad: se probó con el dragón sin su esqueleto (como si fuera un modelo bajado), también con texturas WebP. Los generadores suelen fallar en piezas finas, así que para esqueletos va mejor la vía por código. No lee modelos comprimidos con Draco o meshopt.

## El estilo

`style_uo.json` es el acabado: pintado y suave, sin aspecto de 3D de pocos polígonos, con negros marcados y algunas luces. El negro puro y el blanco puro están prohibidos (`uoanim` no los dibuja). Con `levels` el brillo de la criatura entra en el rango del dragón del juego (parados y sin el borde, el original da 28, 69 y 109 en el 5 % más oscuro, el medio y el 5 % más claro; el esqueleto, que es de hueso y pide algo más de luz, usa `[36, 84, 144]`), así nada brilla de más. Si reemplaza a otra criatura, conviene usar el rango de esa. El fuego es la llama del dragón del juego.

### Sombras de volumen

Las animaciones originales tienen zonas en sombra que un render parejo no tiene. Medido sobre el dragón del juego (cuerpos 12 y 59) en las 5 orientaciones: la luz viene de cerca de la cámara y un poco de arriba (no de arriba a la izquierda), el lado lejano es cerca de 15 % más oscuro, cada forma se apaga hacia su borde y lo que queda bajo un ala o la panza está en sombra. `style_uo.json` lo reproduce con cuatro valores, que sirven para cualquier criatura y para los wearables:

| Valor | Qué hace | En el estilo |
|---|---|---|
| `light.direction` | Luz principal, casi de frente | `[-0.3, 0.6, 0.72]` |
| `shadow` + `shadowLight` | Sombra que una parte tira sobre otra | `0.4`, desde `[0.1, 0.8, 0.6]` |
| `depth` | Oscurece lo lejano | `0.3` |
| `round` | Oscurece los 2 píxeles pegados al borde | `0.2` |

Es todo determinista. En un wearable el cuerpo (`occluder`) también tira sombra sobre la prenda.

## Familias

Una familia (`families/<nombre>.json`) es un esqueleto con sus movimientos. Además de las arañas (`spider*`, body 28) y las serpientes (`cobra`, `cornuda`, `cascabel`, body 21), que comparten el método de la del escorpión, están: `scorpion`, las 13 acciones del escorpión del juego (body 48), con sus colores tomados de los sprites originales (`"ramps"` en la familia; el script está en `models/desert_ramps.py`); `dragon`, las 17 acciones del body 12, que sirve para dragones y bestias de cuatro patas con cuello y cola, con o sin alas; y `horse`, las 13 acciones del caballo del juego (body 200), para monturas. Los humanoides necesitan su propia familia (pendiente, junto con los wearables).

## Monturas

Una criatura con `"mount": {"item": "0x3402", "name": "..."}` en `creature.json` suma al manifiesto el ítem de la montura y escribe además `build/sphere/<slug>.scp` (las stats salen del `sphere.scp` de la carpeta, o de `mount_sphere.scp`). El flujo completo, desde la imagen de referencia, está en [`tools/flujos/montura.md`](../../flujos/montura.md). `creatures/caballo-esqueleto/` es el ejemplo.

## En el juego

`build/uoa-custom/<nombre>/` va dentro de `<carpeta UO>\uoa-custom\`. El cliente la lee al arrancar; no se parchea ningún `.mul`.
