---
name: classicuo-3d-visual-engine
description: >-
  Architectural guidelines and implementation blueprints for modernizing the ClassicUO visual engine
  from 2D/2.5D isometric sprite-batching to a 3D heightfield mesh terrain, custom PBR/HLSL shaders,
  dynamic lighting, and progressive 3D asset (glTF/OBJ) integration with FNA/XNA.
---

# ClassicUO 3D Visual Engine Architecture & Modernization Blueprint

This skill guides the evolution of ClassicUO's visual rendering pipeline from legacy 2.5D isometric sprite batching into a hybrid 3D engine capable of high-definition terrain rendering, multi-texture splatting, dynamic lighting, and drop-in 3D asset replacements (glTF/models).

---

## 1. Core Architecture & Foundations

### 1.1 The FNA Graphics Framework
ClassicUO runs on **FNA** (`Microsoft.Xna.Framework.Graphics`), which provides full DirectX 11 / OpenGL / Vulkan hardware acceleration:
- `GraphicsDevice` supports complete 3D pipelines: `DrawIndexedPrimitives`, `VertexBuffer`, `IndexBuffer`, vertex declarations, depth/stencil buffers, sampler states, rasterizer states.
- Shaders are HLSL (`fx_2_0`, `vs_3_0`, `ps_3_0` / MojoShader bytecode), compiled with `fxc.exe`.

### 1.2 Coordinate System Bridging: UO Isometric to 3D World

Classic UO coordinates:
- Grid: Tile $X, Y \in [0, \text{Width}]$, Elevation $Z \in [-128, 127]$.
- Legacy Screen Projection:
  $$\text{Screen } X = (X - Y) \times 22$$
  $$\text{Screen } Y = (X + Y) \times 22 - (Z \times 4)$$

3D World Coordinates:
To maintain 1:1 isometric alignment while using a hardware 3D camera:
- Let cell size be $L = 31.1127$ units (such that diagonal projected width matches 44 pixels).
- World position:
  $$\mathbf{P}_{world} = (X \times L, Z \times S_z, Y \times L)$$
- Camera View Matrix:
  Isometric orthographic camera positioned at:
  $$\text{Yaw} = 45^\circ, \quad \text{Pitch} = 30^\circ \text{ (or } 35.264^\circ \text{ true isometric)}$$
  $$\mathbf{V} = \text{Matrix.CreateLookAt}(\mathbf{Eye}, \mathbf{Target}, \mathbf{Up})$$
- Camera Projection Matrix:
  $$\mathbf{P} = \text{Matrix.CreateOrthographic}(\text{ViewportWidth}, \text{ViewportHeight}, \text{NearPlane}, \text{FarPlane})$$

---

## 2. Terrain & Map Modernization

### 2.1 Chunk Mesh Architecture (From Sprites to True 3D Meshes)
Instead of treating each land tile as an isolated diamond sprite:
1. **$8 \times 8$ Chunk Heightfield Grid:**
   - A chunk is represented as a $(8+1) \times (8+1) = 9 \times 9$ vertex grid sharing corner elevations with neighboring chunks.
   - For each quad $(x, y)$, two triangles: $(v_{0,0}, v_{1,0}, v_{0,1})$ and $(v_{1,0}, v_{1,1}, v_{0,1})$.
   - Indices: $8 \times 8 \times 6 = 384$ indices per chunk.
2. **Normal Calculation across Seams:**
   - Calculate vertex normals by averaging adjacent triangle face normals across chunk boundaries, yielding perfectly smooth rolling hills without lighting tears.
3. **Seam-Free LOD & Frustum Culling:**
   - Chunks outside the camera frustum (`BoundingFrustum`) are culled immediately.

### 2.2 Modern Terrain Shading & Splatting
Legacy UO draws multiple transparent quads for transitions (`CollectNeighborBlends`). The modernized 3D approach:
- **Texture Arrays / Texture Atlases:** Bind high-resolution terrain textures (PBR: Albedo, Normal, Roughness) in a 2D Texture Array or atlas.
- **Splatting Shader:**
  - Vertices encode terrain material IDs and corner blend weights $(w_0, w_1, w_2, w_3)$.
  - Pixel shader evaluates:
    $$\text{FinalColor} = \sum_{i=0}^3 w_i \times \text{Sample}(\text{Tex}_i, \text{UV})$$
  - Height-based blending: Apply height maps of textures to achieve sharp, organic transitions (e.g. pebbles showing through mud) instead of linear alpha blur.

---

## 3. Progressive 3D Asset Pipeline

### 3.1 Hybrid 2D/3D Asset Architecture
To allow progressive migration without breaking existing content:
```
CustomArt/
├── textures/
│   ├── terrain/       # HD Terrain textures (albedo_0x00A4.png, normal_0x00A4.png)
│   └── statics/       # HD 2D Statics
├── models/
│   ├── statics/       # 3D glTF/OBJ models (0x0E5C.glb, 0x0F4B.glb)
│   ├── mobiles/       # 3D Characters & Monsters
│   └── weapons/       # 3D Equipment
└── materials/         # Material definitions (JSON/PBR properties)
```

### 3.2 Asset Fallback Hierarchy
1. Check `CustomArt/models/statics/{GraphicId}.glb` $\to$ If present, render as 3D Mesh with lighting and materials.
2. Check `CustomArt/art/static/{GraphicId}.png` $\to$ If present, render as HD Billboard in 3D world.
3. Fallback to classic UO `art.mul` sprite $\to$ Render as legacy sprite quad.

### 3.3 Hardware Depth Testing (Z-Buffer)
- With world-space coordinates and depth buffering enabled (`DepthStencilState.Default`), 3D models and terrain naturally occlude each other with sub-pixel precision.
- No more sorting glitches behind walls or tall structures!

---

## 4. Performance & Memory Guidelines
- **Zero Allocations per Frame:** Keep all mesh buffers in GPU memory (`IndexBuffer`, `VertexBuffer`). Use double-buffering or dynamic buffers only when terrain tiles dynamically change.
- **Instanced Drawing for Foliage & Statics:** Group repetitive static items (trees, rocks, grass) and draw via `GraphicsDevice.DrawInstancedPrimitives`.
- **Cache Locality:** Keep vertex structures packed (`PositionNormalTextureTangentColor`).
