# Flujo: de una imagen a un arma (o prenda) en el juego

Para un hilo que arranca de cero. Herramienta: `tools/uo-human` (detalle en su `README.md`).
Gastá pocos tokens: mirá solo `sheet.png`, no abras `base.json` ni vuelques archivos del juego.

## Qué está probado y qué no

| | |
|---|---|
| Arma de asta a dos manos sobre la lanza larga, puntas iguales a ambos lados del eje | Probado. La lanza gemela está aprobada |
| Sacar la forma desde una imagen (`outline.py`) | Probado solo con una imagen dibujada de prueba |
| Espada, hacha, maza, arco, bastón, escudo, puntas asimétricas | **No hecho**: cada tipo necesita su molde y medir su eje |
| Armaduras | Hecho para cuatro sets repintando prendas originales (`tools/uo-human/armor_build.py`, ver su README); no hay generador desde una imagen |

No prometas lo que está en "no hecho". Decí que es desarrollo nuevo y mostrá una muestra antes de seguir.

## Qué pedir (en un solo mensaje, en castellano)

1. Imagen de referencia del arma, o solo de la punta, sobre fondo liso o transparente, con la punta hacia arriba.
2. Nombre.
3. ¿Punta en un extremo o en los dos?
4. Solo si no quiere los de la lanza larga: daño, velocidad, peso, fuerza requerida.

## Archivos del juego (solo lectura, `C:\Games\Ascension UO`)

Con `device_stage_files`, en dos tandas por el límite de tamaño:

- `anim.mul`, `anim.idx`, `tiledata.mul`, `Bodyconv.def`, `Body.def`, `Equipconv.def`, `mobtypes.txt`,
  `gump.def`, `art.def`, `artidx.mul`, `Gumpidx.mul`
- `art.mul`, `Gumpart.mul`
- **Todos** los `uoa-custom\*\manifest.json`: sin ellos se pueden repetir números ya ocupados.

Necesita Python 3 con numpy y Pillow.

## Comandos (desde `tools/uo-human`)

```bash
UO="/mnt/user-data/uploads/Ascension UO"; OUT=/mnt/project-files/uo-wear/salida
python3 outline.py referencia.png --name "Lanza X" --out weapons/lanza-x.json   # --ends tip | --head-only | --flip | --length 20
python3 make.py weapons/lanza-x.json --uo "$UO" --out $OUT --sample             # 1. muestra: gump, parado y suelo
```

Mandá `$OUT/lanza-x/sheet.png` y **esperá su OK antes de animar**. Los ajustes van en el `.json`:
`head` (`[distancia desde la punta, medio ancho]` en píxeles de animación), `tint`, `ends`.

```bash
python3 make.py weapons/lanza-x.json --uo "$UO" --out $OUT                      # 2. animación completa y entrega
```

Revisá `sheet.png` y la tabla de brillo: lo nuevo tiene que estar cerca del original en las 5 orientaciones.
`make.py` elige animación (2048 a 5535) e items libres y los guarda en el `.json`; commiteá ese `.json` y anotá los números en la lista del proyecto ([README.md](README.md), «Números»).

## Entrega

| De `$OUT/lanza-x/` | A |
|---|---|
| `uoa-custom\lanza-x\` (vd, gumps, art, `manifest.json`) | `C:\Games\Ascension UO\uoa-custom\lanza-x\` |
| `sphere\iLanzaX.scp` | la carpeta `scripts\items\custom\` de su Sphere (la ruta está en la memoria del proyecto) |

No se parchea ningún `.mul` y no hay instalador. Se cierra y abre el cliente (tiene que ser uno que lea
`uoa-custom`, ver `docs/custom-content.md` en la rama `claude/project-thread-0rv3gj`), hace `.resync` y
`.add i_lanza_x`. En el suelo rota con `.flip`. Resultado de la carga: `uoa-custom\uoa-custom.log`.

## Reglas fijas (salieron de correcciones)

- Estilo pixel de UO: plano y apagado. Nada que parezca 3D de pocos polígonos.
- Sombras como las originales **en cada orientación**. Por eso el sombreado sale del arte del molde, no de una
  luz calculada.
- Sin alpha parcial, sin blanco ni negro puros; el metal o el hueso, agrisados (hueso: blanco sucio, no marrón).
- Respetar las proporciones de la imagen de referencia.
- Siempre las cuatro cosas: animación puesta, gump, ítem del suelo rotable y `ITEMDEF` de Sphere.
- Los archivos del juego no se modifican. El repositorio es público: **nunca** subir arte de UO ni imágenes
  derivadas.
