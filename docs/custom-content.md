# Contenido propio sin parchear los .mul (`uoa-custom`)

Al arrancar, el cliente lee la carpeta `<carpeta UO>\uoa-custom` y agrega lo que describen sus
manifiestos: animaciones (.vd), items, gumps, tonos y razas. No escribe ni copia ningún archivo del
juego. Lo que está en un manifiesto **gana** sobre los .mul, verdata y `files_override`.

## Cómo se agrega algo

1. Crear una subcarpeta dentro de `uoa-custom` (por ejemplo `uoa-custom\lich`).
2. Poner ahí el `.vd` y un `manifest.json`.
3. Cerrar y abrir el cliente. No hace falta recompilar.

```json
{ "animations": [ { "body": 371, "vd": "lich.vd" } ] }
```

Para sacarlo, borrar la subcarpeta (o sacarla de `uoa-custom`).

Se leen todos los `*.json` de `uoa-custom` y de sus subcarpetas (un nivel). Se puede usar una
carpeta por cosa o un único `manifest.json` general en la raíz. Las rutas de archivos son relativas
a la carpeta del manifiesto. Los números pueden escribirse como `13314` o `"0x3402"`. Se admiten
comentarios `//` y comas finales.

El resultado queda en `uoa-custom\uoa-custom.log`: qué número salió de qué manifiesto y, en las
líneas `PROBLEM`, lo que se salteó y por qué. Una entrada rota no impide abrir el cliente.

## Secciones

Todas son opcionales.

### `animations`

| campo | |
|---|---|
| `body` | número de body (criatura o raza) o de anim (ropa y armas) |
| `vd` | archivo `.vd` |
| `type` | opcional: `monster`, `sea_monster`, `animal`, `human`, `equipment` |
| `flags` | opcional: flags de mobtypes, p. ej. `"0x20000"` |

El `.vd` ya dice cuántas acciones trae (monstruo 22, animal 13, humano 35), así que `type` casi
nunca hace falta. Si `mobtypes.txt` tiene ese body con la misma cantidad de acciones, se conservan
su tipo y sus flags (por ejemplo, que el dragón vuela).

### `items`

| campo | |
|---|---|
| `id` | número de item |
| `copy` | opcional: item del que copiar los datos antes de aplicar el resto |
| `name`, `layer`, `weight`, `height`, `hue`, `light`, `count` | como en tiledata |
| `anim` | número de animación (para una montura, su body) |
| `flags` | número, o nombres: `["Wearable", "Weapon"]` |
| `art` | opcional: archivo `.art` |

Lo que no se pone queda como estaba (o como en el item de `copy`).

### `gumps`

`{ "id": 50844, "file": "50844.gump" }`. El gump de paperdoll de un arma o prenda es `50000 + anim`
(hombre) y `60000 + anim` (mujer).

### `hues`

`{ "id": 2990, "colors": [ ...32 colores... ] }`, cada uno `"#rrggbb"` o el número de 15 bits del
cliente.

### `races`

`{ "serverBody": 400, "hue": 1803, "body": 1904, "gump": 51456 }`: un personaje con ese body y ese
tono de piel se dibuja con `body` y usa `gump` de paperdoll. `serverBody` es 400 si no se pone.

## El server

El manifiesto es solo del cliente. Sphere sigue necesitando sus scripts (`ITEMDEF`, `CHARDEF`) para
cada item o criatura nueva, igual que antes.

Sphere también decide con el tipo de cada body qué número de acción manda (atacar, golpe, morir):

- **Monstruo** (`.vd` de 22 acciones): no hay que hacer nada. Un body que no está en
  `mobtypes.txt` se anima como monstruo.
- **Animal** (13 acciones, p. ej. una montura) u otro tipo: una línea en
  `<UO>\uoa-custom\mobtypes.txt`, con el formato del `mobtypes.txt` del juego
  (`370 ANIMAL 0`). El del juego no se toca. Lo lee el Sphere de UOAscension al arrancar
  (`CUOMobtypes.cpp`); un Sphere sin ese cambio lo ignora.

## Números asignados

Cada pieza nueva toma un número libre de su rango. La lista de lo ya asignado es una sola y está en
los archivos del proyecto, `uo-numeros/numeros.md`: se anota ahí antes de armar la pieza.

| Qué | Rango |
|---|---|
| Criaturas y monturas (body que ve el server) | 1000 a 2047 |
| Ropa y armas puestas (`anim`; gumps 50000+anim y 60000+anim) | 2048 a 5535 |
| Razas que solo dibuja el cliente (`races.body`) | 5536 en adelante |
| Ítems | 0x3400 en adelante, en huecos de `tiledata.mul` |

El server nunca recibe el `anim` de la ropa. Sphere no acepta bodies de 2048 para arriba.
