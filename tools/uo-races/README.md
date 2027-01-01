# uo-races: razas con cuerpo humano

Razas que visten toda la ropa humana, armadas desde el humano del cliente (body 400): piel, cabeza y contextura.
Para pedir o hacer una raza nueva: [tools/flujos/raza.md](../flujos/raza.md). Acá va cómo está hecho.

| raza | contextura | en el juego |
| --- | --- | --- |
| elfo de Lórien | fina | reemplaza el arte del elfo del cliente (body 605, hombre) |
| orco de Mordor | robusta | humano con tono de piel 2991, dibujado como body 1904 |
| Uruk-hai | robusta | humano con tono de piel 2992, dibujado como body 1905 |

Los orcos siguen siendo humanos para el server (Sphere solo trata como jugadores a humanos, elfos y gárgolas al
elegir las animaciones de ataque y hechizo). El cliente los distingue por la sección `races` del manifest de
`uoa-custom` (ver `docs/custom-content.md`).

- `races/*.json`: una raza por archivo. `spec.py` los lee y `ramps.py` arma los 32 tonos de piel a partir de un
  orco del juego, de un recorte de imagen o de colores dados.
- `body.py` compone cada cuadro de las 35 acciones y las 5 vistas guardadas; `shape.py` ensancha o afina,
  `head.py` dibuja la cabeza con la cámara del juego, girada como gira la columna.
- `face.py` y `race.py` hacen los gumps de paperdoll. `encode.py` escribe los `.vd` y los gumps sueltos.
- La luz de la cabeza (`body.HEAD_LIGHT`) está ajustada a las sombras de la cabeza humana original: de frente y
  de arriba, no de costado.

No hay versiones mujer. Nada de arte del juego va al repositorio: todo se lee de la carpeta del cliente.
