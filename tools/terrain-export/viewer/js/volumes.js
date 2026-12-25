// Measured 3D volumes of the statics (width, depth, height). Owner: statics volumes thread.
// Contract used by main.js; replace the body, keep the shape.
//   covers(graphicId)  true if this graphic is drawn as a volume (its sprite is then hidden)
//   setVisible(on)     on = the statics are shown and the view is turned away from the classic one
//   update()           the height scale changed
// ctx: { THREE, scene, renderer, data, light, mood, heights, statics, camera }
export function createVolumes(ctx) {
  return {
    covers: () => false,
    setVisible(on) {},
    update() {},
  };
}
