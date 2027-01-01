# De una imagen a una animación de UO

    python3 pipeline/run.py creatures/<nombre>

Cada criatura es una carpeta. El comando escribe todo en `creatures/<nombre>/build/`: el `.vd` con las acciones en las 8 orientaciones, vistas previas (`walk.png`, `stand.png`, `cast.png`), un instalador y `report.txt` con los hashes. La misma carpeta da siempre los mismos bytes.

Necesita Python 3 y el SDK de .NET 10. No usa paquetes de Python.

## Qué es automático

| Paso | Vía "por código" | Vía "generador web" |
|---|---|---|
| Imagen → modelo 3D | Claude escribe `model.py` mirando la imagen | Subís la imagen a un generador y bajás el `.glb` (a mano) |
| Articulaciones | Las pone el script | Primera detección automática; se corrigen arrastrando puntos |
| Huesos, piel, movimientos | Automático | Automático |
| Estilo UO | Automático (`style_uo.json`) | Automático |
| Fuego de Cast, 8 orientaciones, `.vd`, instalador | Automático | Automático |

La parte determinística empieza en el modelo: el paso de imagen a 3D no lo es (ni un generador ni una persona dan dos veces lo mismo), por eso el modelo queda guardado en la carpeta y todo sale de él.

## La carpeta de una criatura

`creature.json`, todo opcional:

```jsonc
{
  "body": 13,               // body al que reemplaza en el archivo (menor a 200); sin él no hay instalador
  "file": "anim2",          // "anim" o "anim2", según Bodyconv.def
  "uo": "C:\\Games\\Ascension UO",  // carpeta del juego, de donde se toma el fuego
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

`style_uo.json` es el acabado: pintado y suave, sin aspecto de 3D de pocos polígonos, con negros marcados y algunas luces. El negro puro y el blanco puro están prohibidos (`uoanim` no los dibuja). Tiene además un tope de contraste (`contrast`) para que un modelo con luces horneadas no se despegue del resto del juego. El fuego es la llama del dragón del juego.

## Familias

Una familia (`families/<nombre>.json`) es un esqueleto con sus movimientos. Hoy hay una: `dragon`, las 17 acciones del body 12. Sirve para dragones y bestias de cuatro patas con cuello y cola, con o sin alas. Los humanoides necesitan su propia familia (pendiente, junto con los wearables).

## Instalar

`build/instalar/` se copia dentro de la carpeta del juego y se corre `Instalar.bat`: deja la copia modificada en `listo/` y el respaldo en `originales/`, sin tocar los archivos del juego.
