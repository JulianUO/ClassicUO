// Water: the port of the client's Water.fx plus the plain fallback. Owner: water / coast thread.
import * as THREE from 'three';
import { $ } from './util.js';

// ctx: { THREE, scene, data, light, mood, heights }. main.js adds `mesh` to the scene if there is
// one, calls update(seconds) every frame and setHeights() when the height scale or smoothing changes.
// terrain.js builds GLSL's simpleWater() and overWater() into the ground shader.
export function createWater(ctx) {
  const { waterFieldImg, waterCellsImg } = ctx.data;
  const hasWater = !!(waterFieldImg && waterCellsImg);
  const mkWaterTex = (img, filter) => {
    const t = new THREE.DataTexture(img ? new Uint8Array(img.data.buffer) : new Uint8Array(4), img ? img.width : 1, img ? img.height : 1, THREE.RGBAFormat, THREE.UnsignedByteType);
    t.minFilter = t.magFilter = filter; t.colorSpace = THREE.NoColorSpace; t.needsUpdate = true; return t;
  };
  const waterFieldTex = mkWaterTex(hasWater ? waterFieldImg : null, THREE.LinearFilter);
  const waterCellsTex = mkWaterTex(hasWater ? waterCellsImg : null, THREE.NearestFilter);
  if (!hasWater) $('waterStyle').disabled = true;

  const uniforms = {
    uWaterField: { value: waterFieldTex }, uWaterCells: { value: waterCellsTex }, uWaterStyle: { value: hasWater ? 1 : 0 },
  };
  $('waterStyle').onchange = (e) => { uniforms.uWaterStyle.value = e.target.checked ? 1 : 0; };

  // Needs the light GLSL and vnoise() declared before it.
  const GLSL = /* glsl */`
      uniform sampler2D uWaterField; uniform sampler2D uWaterCells; uniform int uWaterStyle;
      // ---- Custom water: port of ClassicUO.Renderer/shaders/Water.fx -------------------
      // Tile space: x, y along the map, z up. Three kinds of water blend continuously:
      // sea (map water tiles), traditional static water (harbours, lakes) and clear water (rivers).
      const vec4 W_SHORE_FADE = vec4(0.10, 0.22, 1.818, 2.35);   // edge fade, foam amount, foam falloff, foam speed
      const vec4 W_SHORE_RIM = vec4(0.10, 0.04, 0.10, 0.68);     // crisp UO foam line: amount, distance, thickness, wobble
      const vec4 W_SURF = vec4(1.0, 0.75, 1.0, 1.0);             // opacity, waves, caustics, specular
      const vec2 W_SURF2 = vec2(1.0, 0.75);                      // sky reflection, rim brightness
      vec2 wWave(vec2 p, vec2 dir, float freq, float speed, float amp) {
        float ph = dot(dir, p) * freq + uTime * speed;
        return dir * (cos(ph) * (1.0 + 0.35 * sin(ph)) * amp * freq);
      }
      vec2 wGradient(vec2 p) {
        vec2 warp = vec2(
          sin(p.y * 1.9 + uTime * 0.70) + 0.40 * sin(p.x * 3.1 - uTime * 0.95),
          cos(p.x * 1.7 - uTime * 0.60) + 0.40 * cos(p.y * 2.9 + uTime * 0.85));
        p += warp * 0.28;
        vec2 g = vec2(0.0);
        g += wWave(p, vec2( 0.939,  0.342), 2.30, 1.25, 0.065);
        g += wWave(p, vec2(-0.380,  0.925), 3.50, 1.65, 0.045);
        g += wWave(p, vec2( 0.766, -0.643), 5.20, 2.10, 0.030);
        g += wWave(p, vec2(-0.924, -0.383), 8.00, 2.65, 0.018);
        g += wWave(p, vec2( 0.383,  0.924), 12.0, 3.30, 0.012);
        return g;
      }
      float wCaustic(vec2 p) {
        vec2 q = p * 1.8;
        float a = sin(q.x * 2.0 + uTime * 1.10) + sin(q.y * 1.8 - uTime * 0.90)
                + sin((q.x + q.y) * 1.4 + uTime * 0.75) + sin((q.x - q.y) * 2.2 - uTime * 0.60);
        return pow(clamp(1.0 - abs(sin(a * 1.05)), 0.0, 1.0), 7.0);
      }
      // Returns premultiplied water colour (sRGB, as the client writes it) in rgb and coverage in a.
      vec4 customWater(vec2 p, float shore, float clearWater, float shadow, float sunlit) {
        vec2 g = wGradient(p) * W_SURF.y;
        vec3 N = normalize(vec3(-g.x, -g.y, 1.0));
        vec3 V = vec3(turned(vec2(0.5121)), 0.6891);
        vec3 L = normalize(vec3(-0.45, -0.30, 0.84));
        float NdotV = clamp(dot(N, V), 0.0, 1.0);
        float fresnel = 0.04 + 0.35 * pow(1.0 - NdotV, 3.0);
        float diffuse = 0.82 + 0.30 * dot(N, L);

        float depth01 = smoothstep(0.0, 1.0, shore);
        vec3 mapColor = mix(vec3(0.040, 0.280, 0.440), vec3(0.032, 0.210, 0.360), clamp(depth01 * 1.4, 0.0, 1.0));
        mapColor = mix(mapColor, vec3(0.024, 0.145, 0.280), clamp(depth01 * 1.4 - 0.4, 0.0, 1.0)) * diffuse;
        float mapAlpha = mix(0.88, 0.98, smoothstep(0.04, 0.35, shore));

        vec3 tradColor = mix(vec3(0.045, 0.310, 0.460), vec3(0.030, 0.220, 0.360), smoothstep(0.0, 0.75, shore)) * diffuse;
        float tradAlpha = mix(0.88, 0.96, smoothstep(0.04, 0.40, shore));

        vec3 clearColor = mix(vec3(0.055, 0.380, 0.480), vec3(0.036, 0.270, 0.400), smoothstep(0.0, 0.70, shore)) * diffuse;
        float clearAlpha = mix(0.80, 0.92, smoothstep(0.04, 0.40, shore));

        vec2 uvn = vec2(
          sin(p.x * 0.45 + p.y * 0.35 + uTime * 0.25) * 0.08 + sin(p.y * 0.9 - uTime * 0.35) * 0.03,
          cos(p.x * 0.35 - p.y * 0.45 - uTime * 0.20) * 0.08 + cos(p.x * 0.8 + uTime * 0.30) * 0.03);
        float cw = clamp(clearWater + uvn.x + uvn.y, 0.0, 1.0);
        vec3 color; float alpha;
        if (cw < 0.5) {
          float t = smoothstep(0.0, 1.0, cw * 2.0);
          color = mix(mapColor, tradColor, t); alpha = mix(mapAlpha, tradAlpha, t);
        } else {
          float t = smoothstep(0.0, 1.0, (cw - 0.5) * 2.0);
          color = mix(tradColor, clearColor, t); alpha = mix(tradAlpha, clearAlpha, t);
        }

        float causticMask = clamp(cw * 0.85 + (1.0 - depth01) * 0.5, 0.0, 1.0);
        color += wCaustic(p) * causticMask * 0.09 * W_SURF.z * mix(vec3(0.50, 0.80, 0.95), vec3(0.70, 0.99, 0.95), cw);
        // The client only shades by statics; the viewer's terrain shadows (hills) add to it.
        shadow = clamp(shadow + (1.0 - sunlit) * 0.35, 0.0, 1.0);
        color *= 1.0 - 0.70 * shadow;

        vec3 R = reflect(-L, N);
        float specBase = pow(clamp(dot(R, V), 0.0, 1.0), 90.0);
        float sparkleN = sin(p.x * 12.0 + uTime * 2.0) * cos(p.y * 12.0 - uTime * 1.7);
        float sparkle = pow(clamp(sparkleN * 0.5 + 0.5, 0.0, 1.0), 5.0) * specBase;
        float spec = (specBase * 0.40 + sparkle * 0.60) * 0.45 * W_SURF.w * (1.0 - 0.85 * shadow);
        color = mix(color, vec3(0.55, 0.76, 0.95), clamp(fresnel * (0.35 + 0.65 * depth01) * W_SURF2.x, 0.0, 1.0));

        float foamT = uTime * W_SHORE_FADE.w;
        float foamNoise = sin(foamT * 1.5 + p.x * 2.8 + sin(p.y * 3.0)) * cos(foamT * 1.2 + p.y * 2.9);
        float foam = exp(-shore * W_SHORE_FADE.z) * W_SHORE_FADE.y * clamp(foamNoise * 0.5 + 0.6, 0.0, 1.0);
        color = mix(color, vec3(0.92, 0.96, 0.98), clamp(foam * (1.0 - 0.5 * shadow), 0.0, 1.0));

        alpha = clamp(alpha * W_SURF.x, 0.0, 1.0) * smoothstep(0.0, max(W_SHORE_FADE.x, 0.001), shore);
        vec3 rgb = color * alpha + spec * vec3(1.0, 0.96, 0.85) * alpha;

        float wob = (sin(p.x * 3.1 + foamT * 0.9 + sin(p.y * 2.3)) * cos(p.y * 2.7 - foamT * 0.7)) * W_SHORE_RIM.w * 0.03;
        float rimD = abs(shore - (W_SHORE_RIM.y + wob));
        float rimT = max(W_SHORE_RIM.z, 0.001);
        float rim = clamp((1.0 - smoothstep(rimT * 0.35, rimT, rimD)) * W_SHORE_RIM.x * (1.0 - 0.5 * shadow), 0.0, 1.0);
        rgb = rgb * (1.0 - rim) + vec3(0.88, 0.94, 0.98) * W_SURF2.y * rim;
        alpha = alpha * (1.0 - rim) + rim;
        return vec4(rgb, alpha);
      }
      // The plain water used when "Custom water" is off (Modern look, linear light).
      vec3 simpleWater(vec2 c, vec3 alb, vec4 g, bool shore, float near) {
        float tm = uTime;
        vec2 w = vec2(0.0);
        w += vec2(1.0, 0.6) * cos(dot(c, vec2(1.0, 0.6)) * 2.1 + tm * 1.1) * 0.10;
        w += vec2(-0.7, 1.0) * cos(dot(c, vec2(-0.7, 1.0)) * 3.7 + tm * 1.6) * 0.07;
        w += vec2(0.4, -1.0) * cos(dot(c, vec2(0.4, -1.0)) * 7.3 + tm * 2.4) * 0.05;
        w += (vec2(vnoise(c * 3.0 + tm * 0.4), vnoise(c * 3.0 + 31.0 - tm * 0.4)) - 0.5) * 0.25;
        vec3 wn = normalize(vec3(-w.x, 1.0, -w.y));
        vec2 vr = turned(vec2(1.0));
      vec3 V = normalize(vec3(vr.x, 1.1, vr.y));
        float fres = 0.04 + 0.96 * pow(1.0 - max(dot(wn, V), 0.0), 5.0);
        vec3 deep = vec3(0.004, 0.018, 0.035);
        vec3 body = mix(deep, alb * 0.35, 0.25) * (uAmbSky + uSunCol * 0.25);
        vec3 hv = normalize(uSunDir + V);
        float spec = pow(max(dot(wn, hv), 0.0), 90.0) * g.b;
        vec3 land = body + uAmbSky * 0.5 * fres + uSunCol * spec * 1.2 + uLampCol * g.g * uLamp * 0.15;
        if (shore) land += (uAmbSky + uSunCol * 0.4) * near * (0.55 + 0.45 * sin(c.x * 9.0 + c.y * 7.0 + uTime * 1.5)) * 0.5;   // foam on the waterline
      return land;
      }
      // Custom water laid over whatever the terrain drew (all views but Types).
      vec3 overWater(vec3 col, vec2 c, ivec2 ci, vec3 gn, vec4 g) {
        vec4 wc = texelFetch(uWaterCells, ci, 0);
        if (wc.r > 0.5 && (1.0 - gn.y) < 0.2) {
          vec4 wf = texture(uWaterField, (c + 0.5) / uVSize);
          vec4 w = customWater(c, wf.r, wf.g, wf.b, g.b);
          vec3 wcol = w.rgb * uTint + uLampCol * g.g * uLamp * 0.15 * w.a;
          col = col * (1.0 - w.a) + wcol;
        }
        return col;
      }`;

  return { uniforms, GLSL, mesh: null, update(time) {}, setHeights() {} };
}
