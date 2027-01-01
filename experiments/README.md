# Experimentos

Trabajo que no forma parte del cliente 2D isométrico. Nada de esta carpeta se compila.
Se guarda para retomarlo más adelante.

| Carpeta | Qué hay |
| --- | --- |
| `3d-client/src/Models3D` | Carga de modelos glTF/GLB (usaba SharpGLTF). El cliente la inicializaba, pero nunca dibujaba un modelo. |
| `3d-client/src/Terrain3D` | Malla de terreno 3D por chunk. Se construía en cada chunk, pero nunca se dibujaba. |
| `3d-client/3D_VISUAL_ENGINE_ARCHITECTURE.md` | Plan del motor 3D. |
| `3d-client/skills` | Skills de agentes sobre 3D, Unity, Unreal y three.js. Para usarlas, volver a `.agents/skills`. |
| `scratch` | Scripts sueltos de prueba. |

El sombreado de terreno (opción "3D terrain") y el agua (opción "3D water") son efectos
sobre la vista isométrica y siguen en el cliente.

## El visor 3D

No está en esta rama. Vive en `viewer-3d-integration` de JulianUO/ClassicUO
(`tools/terrain-export/`), con los PR #2 y #8 abiertos.
