// The classic UO projection, the same the 2D client draws with: a cell steps 22 px
// right and 22 px down per +x, 22 px left and 22 px down per +y, and every z lifts
// it 4 px. Owner: camera / integration thread.
export function projection(cellM, zM) {
  const K = 22 / cellM;          // screen px per metre along the ground
  const KZ = 4 / zM;             // screen px per metre of height
  const DEPTH_Y = (2 * K) / KZ;  // unturned view direction is (1, DEPTH_Y, 1): toward the viewer
  const upB = 1 / (K * DEPTH_Y + KZ), upA = -DEPTH_Y * upB / 2;   // world (upA, upB, upA) = one px up, no depth change
  return { K, KZ, DEPTH_Y, upA, upB };
}
