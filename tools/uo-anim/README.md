# uoanim: de un modelo 3D a una animación de UO

Toma un modelo glTF/GLB con esqueleto y clips de animación y escribe un `.vd`
(el formato que importa UOFiddler) o directamente una copia de `anim.mul` /
`anim.idx`. Con el mismo modelo y el mismo JSON, en la misma máquina, el
resultado es idéntico byte a byte: dibuja en CPU, sin GPU ni IA.

Requiere el SDK de .NET 10 (el mismo que compila el cliente).

## Probarlo

```
cd tools/uo-anim
python sample/make_sample.py                 # crea sample/sample.glb (figura de cajas)
dotnet run -- bake sample/monster.json --sheet walk.png --scale 3
dotnet run -- bake sample/wearable.json --sheet shirt.png --scale 3
```

`walk.png` muestra la animación como la dibuja el cliente: una fila por cada una
de las 8 orientaciones y una columna por cuadro.

## Direcciones y acciones

UO tiene **8 orientaciones**. Se guardan 5 (hacia la cámara, abajo-izquierda,
izquierda, arriba-izquierda y de espaldas) y el cliente espeja 3 para las de la
derecha (`Animations.GetAnimDirection`). Por eso un escudo o una espada cambian
de mano en las orientaciones espejadas, igual que en el arte original.

| `type` | Acciones | Body en `anim.mul` |
|---|---|---|
| `monster` | 22 | 0 a 199 |
| `animal` | 13 | 200 a 399 |
| `equipment` (ropa, armas, humanos) | 35 | 400 en adelante |

Los nombres de las acciones son los de `UoFormat.cs`, iguales a los del cliente.

## De una imagen a una animación

`python3 pipeline/run.py creatures/<nombre>` hace el recorrido completo, con el estilo del juego: ver [pipeline/README.md](pipeline/README.md).

## El JSON

```jsonc
{
  "type": "equipment",
  "model": "armadura.glb",          // relativo al JSON
  "render": ["Armadura"],           // mallas que se dibujan (vacío: todas)
  "occlude": ["Cuerpo"],            // tapan lo que queda detrás y no se dibujan
  "gray": false,                    // true: en grises, para colorear con hue
  "camera": { "elevation": 27, "pixelsPerUnit": 34, "yaw": 0, "anchorX": 0, "anchorY": 0 },
  "soften": 0,                      // 0 a 1: suaviza cada píxel con sus vecinos (aspecto plano, como el arte de UO)
  "contrast": 0,                    // tope de contraste entre 0 y 255, medido con el modelo parado (0: sin tope)
  "levels": [36, 76, 116],          // brillo del 5% más oscuro, del medio y del 5% más claro; reemplaza a contrast
  "edge": 0.4,                      // brillo del borde de la silueta (1: sin borde)
  "creaseDepth": 0, "crease": 0.55, // líneas internas entre piezas superpuestas (0: sin)
  "shadow": 0,                      // 0 a 1: sombra propia (lo que queda bajo un ala o la panza)
  "shadowLight": [0.25, 0.85, 0.45],// desde dónde cae esa sombra (espacio de cámara, como la luz)
  "depth": 0,                       // 0 a 1: oscurece el lado lejano frente al cercano
  "round": 0,                       // 0 a 1: oscurece el borde de cada forma para darle volumen
  "ramps": null,                    // material -> colores "rrggbb" de oscuro a claro (de sprites originales): fija tonos y contraste
  "grain": 0, "grainSize": 30,      // con ramps: grano fijo al modelo, y cuántas celdas entran en una unidad
  "gloss": 0,                       // con ramps: brillo duro, como en los caparazones originales
  "crisp": false,                   // cada píxel toma una sola muestra en vez del promedio (sin suavizado)
  "actions": {
    "WalkUnarmed": "walk",          // acción de UO -> nombre del clip
    "Die1": { "clip": "death", "frames": 6, "loop": false, "inPlace": false }
  },
  "fallback": "idle",               // clip para las acciones sin uno propio
  "framesFrom": "referencia.vd"     // cuadros por acción; si no, los habituales de UO
}
```

Una acción sin clip ni `fallback` queda vacía: el cliente no dibuja nada ahí.

## Preparar el modelo

Blender sirve de entrada para casi todo (FBX, OBJ, Mixamo) y exporta GLB.

- El origen es el centro del tile, a la altura de los pies. El frente mira hacia
  +Z del glTF (la vista *Front* de Blender).
- Cada clip es una acción del GLB. `dotnet run -- inspect modelo.glb` lista
  mallas, clips y tamaño.
- Para un wearable, el GLB lleva el cuerpo y la prenda sobre el mismo esqueleto.
  Se dibuja la prenda (`render`) y el cuerpo solo tapa (`occlude`).
- En `Walk*` y `Run*` se quita el avance del esqueleto (`inPlace`).

## Ponerlo en el juego

```
dotnet run -- install orco.vd --uo "C:\Games\Ascension UO" --body 150 --out salida
```

Escribe **copias** de `anim.mul` y `anim.idx` en `salida`; los originales no se
tocan. También se puede importar el `.vd` con UOFiddler (sin probar todavía).

Elegir un body libre: si `Bodyconv.def` o un `.uop` redirigen ese número, el
cliente no va a leer `anim.mul`. Además hace falta:

- Monstruo: su línea en `mobtypes.txt` y el `CHARDEF` en Sphere.
- Wearable: una entrada en `tiledata.mul` con ese body como `AnimID`, el arte del
  objeto, el gump del paperdoll y el `ITEMDEF`. La herramienta no genera estos.

## Comparar con el arte real

```
dotnet run -- extract --uo "C:\Games\Ascension UO" --body 400 -o humano.vd
dotnet run -- sheet humano.vd -o humano.png --action 4 --scale 3
dotnet run -- info humano.vd
```

Los valores por defecto salen de medir el `anim.mul` del shard:

- **Ángulo:** 27° sobre el horizonte (caballo, body 200: 27,3°; vaca, 231: 26,9°),
  con 45° entre orientaciones.
- **Escala:** 34 píxeles por unidad. Una figura de 1,80 mide lo mismo que el
  humano 400 (unos 60 píxeles).
- **Borde:** el arte original tiene el contorno oscurecido.
- **Cuadros:** humano 400: 10 al caminar; animales: 5; monstruos: 10.

La luz es una aproximación a ojo.

## Dragón esqueleto

`models/skeletal_dragon/` arma un dragón esqueleto por código, como modelo con huesos y con las 17 acciones del dragón del juego (body 12). El aspecto sale de una imagen de referencia y los movimientos, del arte del juego.

    dotnet run -- extract --uo <carpeta UO> --body 12 -o models/skeletal_dragon/d12.vd
    cd models/skeletal_dragon
    python3 build.py                 # skeletal_dragon.glb
    python3 fire.py d12.vd           # fire_over.vd y fire_under.vd
    cd ../..
    dotnet run -- bake models/skeletal_dragon/dragon.json -o dragon-esqueleto.vd \
        --overlay models/skeletal_dragon/fire_over.vd --underlay models/skeletal_dragon/fire_under.vd

El fuego de Cast no se modela: un fuego en 3D queda como un objeto sólido y desentona. `fire.py` recorta la llama del dragón del juego y la pone en la boca del esqueleto (en las vistas de espalda, la de costado girada y por detrás). `--overlay` y `--underlay` dibujan cualquier `.vd` de efectos delante o detrás del modelo. Esos dos archivos contienen arte del juego y no se suben al repositorio.

El acabado copia al del juego, que es pintado: `soften`, manchas en la textura y contraste moderado, sin negro ni blanco puros.

El que está en el juego es el body 104, que `Bodyconv.def` manda al body 13 de `anim2`. Para reemplazarlo en una copia:

    dotnet run -- install dragon-esqueleto.vd --uo <carpeta UO> --body 13 --file anim2 --out <carpeta nueva>

Archivos:

- `joints_stand.py`, `poses.py`: marcas leídas a mano sobre el arte (pose de reposo y caminata).
- `rig.py`: el esqueleto. `build.py`: huesos, cráneo, alas, textura y el GLB.
- `motion.json`: los ángulos de cada cuadro. Lo escribe `fit.py`, que busca la pose que cubre los mismos píxeles que el dragón del juego en las 5 vistas. Solo hace falta para rehacer los movimientos; necesita numpy, gcc y el dragón extraído: el mismo `d12.vd`, y `python3 poses.py && python3 fit.py d12.vd`.

## Granny3D y los modelos originales

[Granny3D](https://github.com/Prapilk/Granny3D) es un plugin de UOFiddler que
abre los `.grn` del cliente 3D de UO, los anima y exporta `.vd` desde su
ventana. Su exportación a GLB no incluye animaciones, así que no sirve como paso
previo a esta herramienta. El repositorio no declara licencia: no se copió nada
de su código.
