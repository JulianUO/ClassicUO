# Arquitectura del Motor Visual 3D y Pipeline de Terreno / Assets

Este documento detalla el plan arquitectónico, el funcionamiento interno y la guía de desarrollo del nuevo **subsistema gráfico 3D** de ClassicUO. Permite modernizar el renderizado del cliente, reemplazando la generación plana de mapa por **mallas 3D de terreno continuas** e introduciendo soporte nativo para **modelos 3D (glTF/GLB)** alineados con la vista isométrica clásica.

---

## 1. Visión y Objetivos

El cliente histórico de Ultima Online dibuja el mundo mediante primitivas 2D (rombos deformados por elevación $Z$) proyectados directamente en píxeles de pantalla. 

El objetivo de esta modernización es:
1. **Evitar reinventar la rueda**: Utilizar la aceleración de hardware de **FNA** (DirectX 11 / OpenGL / Vulkan) y el estándar de la industria **SharpGLTF (glTF 2.0)** en lugar de crear un motor 3D propietario desde cero.
2. **Generación 3D Continua del Mapa**: Convertir cada bloque (chunk) de $8 \times 8$ tiles en una malla tridimensional de altura (*Heightfield*) con normales suavizadas entre costuras.
3. **Pipeline Híbrido de Assets Progresivo**: Permitir reemplazar cualquier objeto estático o criatura por un modelo 3D real (`.glb` / `.gltf`) con materiales PBR y normales, manteniendo como fallback el sprite 2D original si el modelo aún no existe.
4. **Alineación Isométrica Perfecta**: Mantener las proporciones y la cuadrícula métrica del servidor intactas para que el gameplay, el movimiento y el targeting sigan siendo 100% compatibles con SphereServer.

---

## 2. Coordenadas y Alineación Isométrica $\leftrightarrow$ 3D

Para que los modelos 3D y las mallas de terreno encajen exactamente sobre la cuadrícula del mapa:

### 2.1 Escala Métrica
- **1 Tile de UO = 1.0 unidad métrica 3D**.
- **1 Unidad de elevación $Z$ de UO = 0.0909 unidades 3D** (equivalente al factor de escala clásico de 4 píxeles por nivel $Z$).

### 2.2 Transformación de Mundo (`Model3DManager.CreateWorldMatrix`)
La posición en el espacio 3D se calcula de la siguiente manera:
$$X_{mundo} = (X_{tile} + 0.5) \times 1.0$$
$$Y_{mundo} = Z_{tile} \times 0.0909$$
$$Z_{mundo} = (Y_{tile} + 0.5) \times 1.0$$

El ancla (pivot) de cada modelo 3D debe estar en el **centro inferior de su base**, de modo que al situarse en $(X_{tile}, Y_{tile}, Z_{tile})$ descanse con precisión sobre el suelo del tile.

---

## 3. Malla 3D Continua de Terreno (`TerrainChunkMesh`)

Ubicación: `src/ClassicUO.Renderer/Terrain3D/TerrainChunkMesh.cs`

### 3.1 Topología por Chunk
En lugar de dibujar 64 rombos aislados por chunk:
- Cada chunk de $8 \times 8$ tiles genera una rejilla de $(8+1) \times (8+1) = \mathbf{9 \times 9}$ **vértices** ($81$ vértices).
- La fila y columna extra ($x = 8$ o $y = 8$) toma la elevación del chunk vecino, eliminando completamente las grietas o costuras en pendientes pronunciadas.
- **Triangulación**: Cada celda se divide en 2 triángulos rectángulos. Total por chunk:
  $$8 \times 8 \times 2 = 128 \text{ triángulos} \quad (384 \text{ índices})$$

### 3.2 Buffer de Índices Estático Compartido (Zero VRAM Waste)
Como todos los chunks de $8 \times 8$ tiles tienen idéntica topología geométrica, el motor genera un **único `IndexBuffer` estático** de 384 índices que es compartido por todos los chunks cargados en memoria. Esto reduce drásticamente el consumo de VRAM y las transferencias de CPU a GPU.

### 3.1 Topología por Chunk
En lugar de dibujar 64 rombos aislados por chunk:
- Cada chunk de $8 \times 8$ tiles genera una rejilla de $(8+1) \times (8+1) = \mathbf{9 \times 9}$ **vértices** ($81$ vértices).
- La fila y columna extra ($x = 8$ o $y = 8$) toma la elevación del chunk vecino, eliminando completamente las grietas o costuras en pendientes pronunciadas.
- **Triangulación**: Cada celda se divide en 2 triángulos rectángulos. Total por chunk:
  $$8 \times 8 \times 2 = 128 \text{ triángulos} \quad (384 \text{ índices})$$

### 3.2 Buffer de Índices Estático Compartido (Zero VRAM Waste)
Como todos los chunks de $8 \times 8$ tiles tienen idéntica topología geométrica, el motor genera un **único `IndexBuffer` estático** de 384 índices que es compartido por todos los chunks cargados en memoria. Esto reduce drásticamente el consumo de VRAM y las transferencias de CPU a GPU.

### 3.3 Suavizado de Normales mediante Filtro Sobel 3x3
Para cada vértice en $(x, y)$, el vector normal $\vec{N}$ no se calcula de forma plana ni con pendientes discretas, sino evaluando un **núcleo Sobel 3x3** sobre el mapa de alturas:
$$G_x = (Z_{x+1, y-1} + 2 Z_{x+1, y} + Z_{x+1, y+1}) - (Z_{x-1, y-1} + 2 Z_{x-1, y} + Z_{x-1, y+1})$$
$$G_z = (Z_{x-1, y+1} + 2 Z_{x, y+1} + Z_{x+1, y+1}) - (Z_{x-1, y-1} + 2 Z_{x, y-1} + Z_{x+1, y-1})$$
$$\vec{N} = \text{Normalize}(-G_x \times 0.0909, \; 8.0, \; -G_z \times 0.0909)$$

Esto produce montañas, colinas y pendientes redondeadas con iluminación suave bajo la luz solar, en vez de facetas planas angulosas.

### 3.4 Oclusión Ambiental por Vértice (Vertex AO)
Los valles, grietas y hendiduras reciben menos luz difusa del cielo. El motor evalúa la concavidad del terreno:
$$\text{concavity} = \frac{\sum_{i=1}^8 Z_{\text{vecinos}}}{8} - Z_{\text{centro}}$$
$$\text{AO} = \text{clamp}(1.0 - \text{concavity} \times 0.12, \; 0.35, \; 1.0)$$
Esto genera sombreado automático en zanjas y cañones, aportando una profunda tridimensionalidad topográfica realista.

### 3.5 Texturizado Automático por Pendiente (Slope-based Cliff Splatting)
En Ultima Online clásico, las pendientes pronunciadas estiran grotescamente las texturas de pasto verticalmente. El nuevo sistema calcula el factor de pendiente:
$$\text{slope} = 1.0 - \vec{N} \cdot \vec{Up}$$
Si $\text{slope} > 0.45$ (inclinación pronunciada), el motor mezcla automáticamente la textura de roca/acantilado (`Rock`), transformando laderas deformadas en paredones de piedra naturales.

---

## 4. Sistema de Texturas de Alta Definición y PBR (`TerrainMaterialManager`)

Ubicación: `src/ClassicUO.Renderer/Terrain3D/TerrainMaterialManager.cs`

### 4.1 Canales de Textura por Material
Cada tipo de terreno (Grass, Dirt, Rock, Sand, Snow, Cobblestone, Water) soporta texturas PBR completas:
- **`albedo.png`**: Color base fotorrealista ($512 \times 512$ o $1024 \times 1024$).
- **`normal.png`**: Mapa de normales para micro-relieve (hojas de pasto, guijarros, arena, grietas).
- **`height.png`**: Mapa de elevación para *Height-Based Splatting* (transiciones orgánicas donde la roca sobresale del barro o el pasto emerge entre grietas).
- **`roughness.png`**: Rugosidad y brillo especular (el agua brilla, el barro es mate, la roca tiene vetas minerales).

### 4.2 Estructura de Directorios de Texturas de Terreno
```
ClassicUO/
  └── Data/
        └── Client/
              └── CustomArt/
                    └── textures/
                          └── terrain/
                                ├── grass/       <-- albedo.png, normal.png, height.png, roughness.png
                                ├── dirt/
                                ├── rock/
                                ├── sand/
                                ├── snow/
                                ├── cobblestone/
                                └── water/
```
*(Si no se suministran archivos externos, el motor genera automáticamente texturas procedurales con micro-ruido y mapas de normales listos para usar).*

---

## 5. Pipeline de Modelos 3D (`Model3D` y `Model3DManager`)

Ubicación: 
- `src/ClassicUO.Renderer/Models3D/Model3D.cs`
- `src/ClassicUO.Renderer/Models3D/Model3DManager.cs`

### 5.1 Formato Estándar: glTF 2.0 / GLB
El motor utiliza la especificación abierta **glTF 2.0** vía **SharpGLTF**:
- Admite archivos `.glb` (binarios compactos con texturas y mallas empaquetadas) o `.gltf`.
- Extrae de forma automática:
  - Vértices: Posición (`POSITION`), Normales (`NORMAL`), UVs (`TEXCOORD_0`).
  - Texturas embebidas o referenciadas: Albedo / Color Base (`BaseColor`), Normal Maps (`Normal`).
- Genera en memoria `VertexBuffer` e `IndexBuffer` nativos de FNA listos para dibujar con llamadas directas `DrawIndexedPrimitives`.

### 5.2 Estructura de Directorios para Modelos 3D
Los modelos de reemplazo se ubican dentro de la carpeta `CustomArt`:
```
ClassicUO/
  └── Data/
        └── Client/
              └── CustomArt/
                    ├── models/
                    │     ├── statics/   <-- Modelos 3D para items y estructuras (ej: 0x0E5C.glb)
                    │     └── mobiles/   <-- Modelos 3D para personajes y monstruos (ej: 0x0190.glb)
                    ├── art/
                    │     ├── land/      <-- Texturas 2D HD para terreno
                    │     └── static/    <-- Sprites 2D HD de fallback
                    └── texmaps/         <-- Texturas de mapas
```

### 5.3 Nomenclatura de Archivos
Se nombran con el ID gráfico en formato hexadecimal (recomendado) o decimal:
- `0x0E5C.glb` (Cofre de madera en 3D)
- `0x0CD8.glb` (Árbol frondoso en 3D)
- `0x0190.glb` (Cuerpo masculino base en 3D)

---

## 6. Jerarquía de Fallback (Renderizado Híbrido)

Cuando el motor se prepara para dibujar un objeto o tile:
1. **Paso 1**: ¿Existe modelo 3D en `CustomArt/models/statics/{GraphicID}.glb`?
   - **SÍ**: Se calcula su matriz de mundo y se dibuja la malla 3D completa con sus texturas y mapas de normales.
2. **Paso 2**: Si no hay modelo 3D, ¿existe reemplazo 2D HD en `CustomArt/art/static/{GraphicID}.png`?
   - **SÍ**: Se dibuja como sprite en alta definición.
3. **Paso 3**: Si no hay ninguno de los anteriores:
   - Se utiliza el arte clásico original de Ultima Online (`art.mul`).

Gracias al **Z-Buffer de hardware** (`DepthStencilState.Default`), los modelos 3D y los sprites 2D se ocluyen mutuamente con precisión por píxel en el búfer de profundidad, eliminando los fallos históricos de ordenamiento de capas de UO.

---

## 7. Guía para Modeladores y Artistas 3D

Para crear o exportar assets compatibles desde **Blender**:
1. **Unidades de Blender**: Configurar en sistema Métrico, escala `1.0`.
2. **Dimensiones de 1 Tile**: La base de 1 celda de UO mide $1 \times 1$ metros en Blender.
3. **Orientación de Ejes**:
   - Frente del objeto hacia $-Y$ o $+Y$.
   - Arriba hacia $+Z$.
4. **Punto de Anclaje (Origin / Pivot)**:
   - Colocar el origen del modelo en el centro inferior de su base (`Z = 0`).
5. **Exportación glTF 2.0**:
   - Formato: **glTF Binary (`.glb`)**.
   - Incluir: Mallas, Normales, Coordenadas UV y Materiales.
   - Compresión: Opcional (DRACO no recomendado inicialmente).

---

## 8. Próximos Hitos del Roadmap

1. **Splatting de Texturas con Mapas de Altura**: Incorporar un shader de terreno que mezcle dinámicamente hasta 4 texturas PBR (pasto, barro, adoquines, nieve) con transición por relieve (*Height-based blending*).
2. **Iluminación Dinámica y Sombras**: Proyección de sombras direccionales (Shadow Maps) arrojadas por los modelos 3D sobre la malla del terreno.
3. **Animación Esquelética**: Soporte para reproducción de animaciones de huesos en modelos glTF de criaturas y personajes.
