# Aura nueva desde una imagen

Para un hilo que no sabe nada. Un aura **son datos** (colores y efectos): no hay arte que dibujar, no
se compila y sirve sobre cualquier montura o boss. Lo único que hay que mirar es `muestra.png`.

Necesita en el cliente el sistema de auras (rama `claude/project-thread-ykw3p3`: `docs/auras.md`,
`tools/aura/`). Si la copia local del usuario todavía no lo tiene compilado, avisarlo.

## 1. Qué pedir (solo lo que no haya dado, todo junto)

- La imagen de referencia (o una descripción) y el nombre.
- Dónde se usa: montura, boss o los dos.

No hace falta preguntar el nivel: las auras traen los 5 (1 = tono y borde, 4 = completa, 5 = boss).

## 2. Preparar

.NET 10 y Python con Pillow. Traer `anim.mul`, `anim.idx` y los `uoa-custom\*\manifest.json` de
`C:\Games\Ascension UO` (solo lectura) a una carpeta.

    python3 tools/aura/ver.py libre --uo <carpeta>      # primer id sin usar

## 3. Escribir `manifest.json`

Partir de la aura de `Data/Client/auras.json` que más se parezca a la imagen y cambiar colores y
efectos. Una sola aura, `name` en minúsculas y sin espacios, `id` el libre. JSON sin comentarios.

    {
      "auras": [
        {
          "id": 8, "name": "vacio",
          "tint": ["#06080e", "#1a3a40", "#6ad2c4"], "amount": 0.7, "rim": "#7ee8d8",
          "effects": [
            { "type": "ground", "color": "#0e2a2c", "alpha": 0.6 },
            { "type": "smoke", "colors": ["#123034", "#0c2024", "#081418"], "radius": 10 },
            { "type": "halo", "color": "#3ab0a4", "radii": [1, 2, 4], "alphas": [0.75, 0.38, 0.18] },
            { "type": "motes", "colors": ["#a8f0e4", "#5cc8bc"], "count": 14 }
          ]
        }
      ]
    }

`tint` es el tono que toma el animal (oscuro, medio, claro) y `amount` cuánto lo tapa. `rim` es el
borde de luz. Colores de cada efecto:

| Efecto | Qué es | Colores (orden) |
|---|---|---|
| `ground` | resplandor en el piso (`rx`, `ry`, `alpha`) | 1 |
| `halo` | brillo pegado al contorno (`radii`, `alphas`) | 1 |
| `flames` | llamas que suben (`height`) | 4, de oscuro a claro |
| `rays` | rayos de luz (`count`) | 3 |
| `mist` | niebla al ras del piso | 3 |
| `cloud` | nube alrededor (`radius`) | 3 |
| `smoke` | humo que sube (`radius`) | 3, de claro a oscuro |
| `ghosts` | copias que quedan atrás | 3 |
| `bolts` | relámpagos (`count`) | 2: núcleo, borde |
| `veins` | venas sobre el cuerpo | 1 |
| `embers`, `bubbles`, `motes` | partículas que suben (`count`) | 2 |
| `snow`, `sparks` | partículas (`count`) | 1 |
| `drips` | gotas que caen (`count`) | 2 |

`"pulse": "flicker"` o `"heartbeat"` en `ground` o `halo` lo hace titilar o latir. Con 3 a 5 efectos
alcanza. Si la imagen pide algo que esta lista no hace (una forma, un símbolo), decirlo antes: es
código nuevo en `AuraPainter.cs` y hay que compilar.

## 4. Muestra (una sola imagen por vuelta)

    python3 tools/aura/ver.py muestra manifest.json --uo <carpeta>            # caballo con jinete, nivel 4
    python3 tools/aura/ver.py muestra manifest.json --uo <carpeta> --body 59 --sin-jinete --niveles 5   # boss

Mostrarla y esperar el visto bueno. Los 5 niveles (`--niveles 1,2,3,4,5`) solo si los piden. Es una
imagen quieta: el movimiento se ve en el juego.

## 5. Entregar (se AGREGA; no toca las auras de fábrica)

1. `manifest.json` a `C:\Games\Ascension UO\uoa-custom\aura-<nombre>\manifest.json` (pasando por
   `/mnt/project-files/` y `device_commit_files`).
2. `python3 tools/aura/ver.py sphere manifest.json` y copiar `build/sphere/aura_<nombre>.scp` a
   `SphereServer\scripts\custom\`. Sin eso el server no conoce el nombre.
3. Probar: `-aura reload` y `-aura <nombre> 4` en el cliente; con server, `.aura <nombre> 4`
   (montura) o `.aurafija <nombre> 5` (boss). Un boss o montura que nazca con ella: en un CHARDEF
   **nuevo**, `ON=@Create` con `TAG.AURA=aura_<nombre>`, `TAG.AURA_LV=5` y, si es boss,
   `TAG.AURA_FIJA=1`.

Para mejorar una de fábrica (solo si lo piden): mismo `name` en el manifest, y su mismo `id`.
