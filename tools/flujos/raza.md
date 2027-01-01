# Raza o humanoide con ropa humana (`tools/uo-races`)

Mismas medidas que el humano, así toda la ropa y las armas le calzan. Cada raza es un archivo de datos. No leas el
código salvo que un comando falle.

## Qué pedir (una sola vez, todo junto)

Imagen de referencia, nombre y contextura (`slim`, `human`, `strong`, `huge`). Si no lo dice, se **agrega** una
raza nueva; solo se reemplaza un cuerpo del juego cuando lo pide.

## Preparar

- `pip install -r tools/uo-races/requirements.txt`
- Traer con `device_stage_files` desde `C:\Games\Ascension UO` (solo lectura): `anim.mul`, `anim.idx`,
  `hues.mul`, `Gumpart.mul`, `Gumpidx.mul`, y los `uoa-custom\*\manifest.json` para ver números usados.
- `export UO_DIR="/mnt/user-data/uploads/Ascension UO"` y `export UO_BASE=/mnt/project-files/uo-human/base.json`
  (si no está, lo genera `tools/uo-human/base.py`).

## 1. Escribir la raza

Copiá `races/orco-mordor.json` a `races/<nombre>.json` y cambiá:

| campo | qué es |
|---|---|
| `name`, `defname`, `file` | nombre, `c_uoa_<algo>` de Sphere, nombre del `.vd` |
| `build` | contextura |
| `body`, `gump`, `hue` | números libres de la lista del proyecto ([README.md](README.md), «Números»): body de 5536 en adelante; próximos gump 51458 y hue 2993. Anotalos |
| `old_hues` | borrar (es de los orcos viejos) |
| `ramp` | piel: `{"body": 17}` (de una criatura del juego), `{"image": "ref.png", "box": [x0,y0,x1,y1]}` o `{"stops": [[0,[r,g,b]], …, [31,[r,g,b]]]}`; opcional `tint`, `gamma` |
| `head` | cabeza en la animación: `type` (`orc` o `elf`), `scale`, `eyes`, y en orco `jaw`, `tusk`, `ears`, `torn_ear` |
| `face` | cara del paperdoll (solo orco): `jaw`, `nose`, `mouth`, `skull`, `brow`, `iris`, `ears`, `long_tusks` |
| `outfit` | items con que nace el NPC |

Con `type: elf` no hace falta `face`. Para reemplazar un cuerpo existente: `replaces_body` en vez de `body`
(ver `races/elfo-lorien.json`). Rasgos que no salen de estos parámetros (cuernos, hocico, cola) requieren código
en `head.py`: avisalo antes de empezar.

## 2. Muestra (solo parado) y visto bueno

    python3 sample.py --out /tmp/muestra.png --reference ref.png --against 17 races/<nombre>.json

Una imagen: 5 vistas paradas y el paperdoll, con el cuerpo **sin ropa** para juzgar la contextura. `--against`
pone una criatura original al lado. Ajustá y mostrala; no animes antes del visto bueno.

## 3. Animar y entregar

    python3 pack.py --out /mnt/project-files/razas/<nombre> races/<nombre>.json

Tarda varios minutos (175 bloques por raza). Sale `<file>.vd`, el gump, `manifest.json` y `sphere/uoa_razas.scp`.

- Cargando **una** raza nueva, va en su propia carpeta `C:\Games\Ascension UO\uoa-custom\<nombre>\`. Las tres
  existentes viven en `uoa-custom\razas\` con un solo manifest: para actualizarlas, pasale a `pack.py` los
  tres archivos juntos (`races/elfo-lorien.json races/orco-mordor.json races/uruk-hai.json`).
- El `.scp` va a `SphereServer\scripts\custom\` (renombralo `uoa_<nombre>.scp` para no pisar el de las otras) y
  `.resync`. El cliente se cierra y se abre.

## Reglas (salieron de correcciones)

- Pixel de UO, pintado; nunca 3D de pocos polígonos. Nada de `#000` ni `#fff`.
- Sombras como las originales: luz de frente y de arriba, no de costado.
- Caras definidas y redondeadas. Deformar la cara humana; las esculpidas desde cero se rechazaron.
- La cabeza queda donde la del humano: el orco original de UO va encorvado, pero así no calzan cascos ni ropa.
- El body es humano para el server (400 + tono de piel). No le des un body de criatura: atacaría como animal.
