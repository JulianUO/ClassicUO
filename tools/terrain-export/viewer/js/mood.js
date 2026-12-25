// Mood of each area. Owner: regional mood thread.
//   applyMood(col, cell, height, lampGlow)  last step of everything drawn (land, water, statics).
//     col = sRGB colour, cell = region cell coordinates (map cell = region origin + cell),
//     height = metres above z 0, lampGlow = 0..1 torch and fire light reaching the point.
//   update(cellX, cellY)  called every frame with the cell at the centre of the view.
export function createMood(data) {
  const uniforms = {};
  const GLSL = /* glsl */`
      vec3 applyMood(vec3 col, vec2 cell, float height, float lampGlow) { return col; }`;
  return { uniforms, GLSL, update(cellX, cellY) {} };
}
