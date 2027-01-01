# Montura nueva desde una imagen

Para un hilo que no sabe nada. Seguí los pasos en orden y no leas código que el paso no pida. Gasto de tokens: lo único que hay que mirar es `muestra.png` y los números que imprimen los comandos.

## 1. Qué pedir (solo lo que no haya dado)

- La imagen de referencia y el nombre.
- Detalles que quiera: color, piezas que sobran o faltan, armadura, crin, cola.
- De qué montura de Sphere copiar stats y sonidos (si no le importa, caballo común).

Si la bestia **no tiene forma de caballo** (llama, ostard, insecto), avisale antes de empezar: no hay movimientos hechos y cuesta mucho más (esqueleto nuevo y recalcar los movimientos del original, ver el final).

## 2. Preparar

- Rama con `tools/uo-anim/pipeline/montura_ver.py`. Hace falta .NET 10, numpy y Pillow.
- `<UO>` es `C:\Games\Ascension UO`, **solo lectura**. Si trabajás en la nube, traé a una carpeta `anim.mul`, `anim.idx`, `tiledata.mul`, `Body.def`, `Bodyconv.def`, `mobtypes.txt` y los `uoa-custom\*\manifest.json`.
- Desde `tools/uo-anim`: `python3 pipeline/montura_ver.py libre --uo "<UO>"` da un body (1000 a 2047) y un ítem libres; anotalos en la lista de números ([README.md](README.md), «Números»).

## 3. La carpeta `creatures/<nombre>/`

`creature.json`:

```json
{ "family": "horse", "body": 1031, "mount": { "item": "0x3403", "name": "nombre en el juego" } }
```

`model.py` parte del caballo esqueleto (`models/skeletal_horse/build.py`) y cambia solo lo que pide la imagen:

```python
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "models" / "skeletal_horse"))
import build

build.MATERIALS["bone"] = (0.55, 0.50, 0.42)   # recolor: bone, bone_shade, bone_old, dark, inner, hair, tail
build.MATERIALS["horn"] = (0.24, 0.20, 0.16)   # material nuevo
build.triangles["horn"] = []
skull = build.skull


def horned_skull():
    skull()
    with build.on("skull"):                    # el hueso del que cuelga
        build.spike((0, 72, 38), (0, 84, 44), 2.0, "horn")  # (izquierda, alto, adelante) en píxeles


build.skull = horned_skull
build.hair = lambda: None                      # así se saca una parte
build.model(Path(sys.argv[1]))
```

Las partes son `backbone`, `ribs`, `skull`, `hair`, `tail` y `limbs`; las formas, `tube`, `ball`, `spike` y `bone`. Las articulaciones están en `fitted.json`. Para un caballo con carne o armadura, escribí volúmenes con `tube` y `ball` sobre esas articulaciones en lugar de costillas (todavía no se hizo ninguno).

`sphere.scp` (opcional): copiá `pipeline/mount_sphere.scp` y cambiá las stats. No toques las llaves `{label}`, `{item:x}`, `{body:x}`, `{itemdef}`, `{chardef}`, `{slug}`.

## 4. Muestra parada (antes de animar nada)

```
python3 pipeline/montura_ver.py muestra creatures/<nombre> --uo "<UO>" --ref imagen.png
```

Mandá `build/muestra.png` y **esperá el sí**. Antes de mandarla, mirá:

- la fila roja: la silueta sigue el contorno del original en las 5 orientaciones;
- el brillo: parecido al del original;
- "negro o blanco puro: no";
- si pide correr el modelo, el `shift` va en una copia de la familia (regla 7).

## 5. Animar y revisar

```
python3 pipeline/montura_ver.py prueba creatures/<nombre> --uo "<UO>"
```

Mandá `build/acciones.gif` y `build/con-jinete.gif`. Los cuadros tienen que ser iguales a los del original. "coincide" anda entre 0,75 y 0,80 en un esqueleto (los huecos restan); `Unknown` da un mínimo bajo porque ese cuadro está roto en el juego.

## 6. Entrega

- `build/uoa-custom/<nombre>/` → `<UO>\uoa-custom\<nombre>\` (formato en `docs/custom-content.md`).
- Sumá la línea `<body> ANIMAL 0` a `<UO>\uoa-custom\mobtypes.txt` (traelo primero: es compartido, no lo pises; si no existe, crealo). Sin ella Sphere la anima como monstruo. Lo lee el Sphere de UOAscension desde el cambio en `CUOMobtypes.cpp`, que tiene que estar compilado (`docs/custom-content.md`, rama `claude/project-thread-0rv3gj`, «El server»).
- `build/sphere/<slug>.scp` → la carpeta `scripts\items\custom\` de su Sphere (la ruta está en la memoria del proyecto), como archivo nuevo.
- Se reinician cliente y Sphere y se escribe `.add c_<slug>`. Si no aparece, mirá las líneas `PROBLEM` de `uoa-custom\uoa-custom.log`. El cliente tiene que estar compilado con soporte de `uoa-custom`.
- Anotá body e ítem usados en la memoria del proyecto.

## Reglas fijas (salieron de las correcciones)

1. Manda su imagen: proporciones, color y detalles pedidos.
2. Seguir el contorno del caballo del juego en todas las orientaciones, sobre todo de pecho a cadera, cola redonda, y con cuerpo en cola y patas traseras.
3. Anatomía real. Un esqueleto lleva costillas claras, huesos de 3 px o más y una superficie oscura debajo.
4. Mate y pintado: sin blancos fuertes ni contraste brilloso, nunca `#000` ni `#fff`. El hueso es gris blanco sucio, ni marrón ni blanco.
5. Sombras de orientación como las originales: ya las pone el estilo, no apagues `shadow`, `depth` ni `round`.
6. Pixel de UO, nunca aspecto de 3D de pocos polígonos.
7. No cambies `families/horse.json` ni `models/skeletal_horse/` para una montura nueva: cambiaría el caballo esqueleto ya aprobado. Si necesita otro acabado o `shift`, copiá la familia a `families/<nombre>.json`.

## Otra forma de bestia

Hace falta un `models/<bestia>/rig.py` y `build.py` nuevos, `joints.json` calcado sobre el original, adaptar `models/skeletal_horse/fit.py` para leer los movimientos de su body, y `families/<bestia>.json` con `"original": <body>`. Los pasos 4 a 6 son iguales.
