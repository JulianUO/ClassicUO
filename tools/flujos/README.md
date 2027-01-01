# Flujos: de una imagen de referencia a una animación en el juego

Punto de entrada. Para un hilo que arranca de cero: leé **este archivo y el del tipo pedido**, nada más.

## Cómo se pide

> «Quiero *esto* como en la imagen (adjunta). Es una *criatura / montura / arma / ropa / raza*.»

**Por defecto se AGREGA**: número propio y su script de Sphere, sin tocar nada de lo que ya existe. Solo se reemplaza algo del juego si se pide expresamente (son unas pocas que se quieren mejorar).

Si falta algo de eso, preguntalo una sola vez, todo junto, antes de empezar.

| Tipo | Flujo | Estado |
|---|---|---|
| Criatura (monstruo) | [criatura.md](criatura.md) | Probado con el dragón esqueleto (aprobado) |
| Montura | [montura.md](montura.md) | Probado con el caballo esqueleto; sin probar en juego |
| Arma o ropa | [arma-ropa.md](arma-ropa.md) | Probado solo con armas de asta a dos manos |
| Aura (montura o boss) | [aura.md](aura.md) | Muestra probada en la nube; sin probar en juego. Su vista previa compila contra `src/ClassicUO.Client/Game/Auras/`, que por ahora está en la rama `claude/project-thread-ykw3p3`: corré ese flujo desde ella |
| Raza | [raza.md](raza.md) | Probado con elfo y orcos; sin probar en juego |

## Gastar pocos tokens

- No investigues formatos ni releas el código de las herramientas: ya está resuelto. Abrilo solo si un comando falla.
- Primero **solo la pose parada**, en una sola imagen de comparación. Animá recién con el visto bueno.
- Generá solo lo que se entrega. Nada de gifs, tableros ni variantes que no se hayan pedido.
- Una imagen por vuelta para mostrar y para mirar. No vuelques archivos del juego ni JSON grandes.
- Sin subagentes.

## Reglas fijas de estilo (salieron de correcciones, no se vuelven a discutir)

1. Pixel de UO, pintado y plano. Nunca se tiene que ver como 3D de pocos polígonos. Sin canal alpha.
2. Blanco puro (`#fff`) y negro puro (`#000`) prohibidos.
3. **Sombras de orientación como las originales** en las 5 vistas: luz casi de frente y de arriba, lado lejano más oscuro, cada forma se apaga hacia el borde, sombra bajo alas y panza. Es la falencia que delata a toda animación no original.
4. Mate: sin blancos ni contraste brilloso. El brillo se mide sobre el original; el hueso puede ir apenas por encima (dragón aprobado: 36, 84, 144 contra 28, 69, 109 del original).
5. Hueso: blanco sucio grisáceo, envejecido («sacado de Tierra Media»). Ni marrón ni blanco.
6. Las proporciones son las de la imagen de referencia. No agrandar cabeza ni pecho por cuenta propia.
7. Anatomía real: un esqueleto tiene las costillas claras y se calca de uno verdadero, no se inventa.
8. El contorno sigue la línea del animal original (sobre todo entre pecho y cadera), con la cola redonda. Se controla en las 5 vistas.
9. Curvas suaves: los huesos largos y los dedos de las alas van curvos, no rectos ni cortados.
10. Que se lea a tamaño de juego: huesos de 3 px o más, superficie oscura detrás de las costillas, patas más oscuras hacia el piso.
11. Los efectos (fuego) se recortan de la animación original. Nunca en 3D.
12. Alas membranosas en tono oscuro y gastado.

## Entorno

- Rama con todas las herramientas: la que contiene este archivo.
- Archivos del juego: `C:\Games\Ascension UO`, **solo lectura**. Se traen con `device_stage_files` (quedan en `/mnt/user-data/uploads/Ascension UO/`).
- .NET 10 para `uo-anim` (si falta: `apt-get install -y dotnet-sdk-10.0`). Python 3.
- El repositorio es público: nunca subir arte del juego, imágenes derivadas ni datos personales.

## Números (regla fija)

Hay **una sola lista** de números asignados: `/mnt/project-files/uo-numeros/numeros.md`. Antes de armar una pieza nueva: releela, tomá el primer número libre de su rango y **anotalo ahí**; esperá unos segundos y volvé a leerla.

| Qué | Rango |
|---|---|
| Criaturas y monturas (body que ve el server) | 1000 a 2047 (`python3 tools/uo-anim/pipeline/libre.py --uo "<UO>"`) |
| Ropa y armas puestas (`anim`; gumps 50000+anim y 60000+anim) | 2048 a 5535 |
| Razas que solo dibuja el cliente (`races.body`) | 5536 en adelante |
| Ítems | 0x3400 a 0x3FFF, solo huecos de `tiledata.mul` |

Lo ya asignado fuera de rango se queda como está. Sphere no acepta bodies de 2048 para arriba. Que el cliente dibuje esos números está leído en el código, sin probar en juego.

## Entrega (todos los tipos)

Sin parchear `.mul` y sin instaladores: una carpeta `uoa-custom\<nombre>\` con el `.vd`, lo que haga falta y `manifest.json`.

1. Copiá la carpeta a `/mnt/project-files/uo-anim/<nombre>/` y desde ahí, con `device_commit_files`, a `C:\Games\Ascension UO\uoa-custom\<nombre>\`.
2. Los números salen de la lista de arriba; además no deben estar en ningún `uoa-custom\*\manifest.json`.
3. El cliente lee la carpeta al arrancar (cerrar y abrir). Tiene que ser un cliente que lea `uoa-custom`: `docs/custom-content.md` en la rama `claude/project-thread-0rv3gj`.
4. Server (Sphere): lo **nuevo** lleva su `CHARDEF` o `ITEMDEF`; cada flujo lo genera (`build/sphere/*.scp`) y va a `scripts\items\custom\` de su Sphere como archivo nuevo. Si **reemplaza**, no hay que tocar nada.
