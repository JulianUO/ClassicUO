// Realistic procedural water for the ClassicUO isometric world.
// Harmonious optical water gradient, translucent shallows, and seamless shoreline feathering.
//
// Compile:
//   fxc /nologo /T fx_2_0 /Fo Water.fxc Water.fx

const static float SHORE_RADIUS_TILES = 4.0f;

float4x4 MatrixTransform;
float4x4 WorldMatrix;
float2 Viewport;
float Time;

// Tunables (set every frame from Options > Exp. Graphics). Shore units: 1.0 = SHORE_RADIUS_TILES tiles.
// ShoreFade: x = edge fade width, y = soft foam intensity, z = soft foam falloff (higher = narrower), w = foam animation speed
float4 ShoreFade = float4(0.10f, 0.22f, 1.818f, 2.35f);
// ShoreRim (classic UO crisp foam line): x = intensity, y = distance from the bank, z = thickness, w = wobble amount
float4 ShoreRim = float4(0.10f, 0.04f, 0.10f, 0.68f);
// SurfaceParams: x = opacity multiplier, y = wave/normal strength, z = caustics strength, w = specular strength
float4 SurfaceParams = float4(1.0f, 0.75f, 1.0f, 1.0f);
// SurfaceParams2: x = sky reflection (fresnel) strength, y = rim brightness
float4 SurfaceParams2 = float4(1.0f, 0.75f, 0.0f, 0.0f);

struct VS_INPUT
{
	float4 Position : POSITION0;
	float2 Tile     : TEXCOORD0;
	float4 Attr     : TEXCOORD1;
};

struct PS_INPUT
{
	float4 Position : POSITION0;
	float2 Tile     : TEXCOORD0;
	float4 Attr     : TEXCOORD1;
};

PS_INPUT VertexShaderFunction(VS_INPUT IN)
{
	PS_INPUT OUT;

	OUT.Position = mul(mul(IN.Position, WorldMatrix), MatrixTransform);
	OUT.Position.x -= 0.5 / Viewport.x;
	OUT.Position.y += 0.5 / Viewport.y;

	OUT.Tile = IN.Tile;
	OUT.Attr = IN.Attr;

	return OUT;
}

// Trochoidal / Gerstner directional wavelet with crest sharpening
float2 Wave(float2 p, float2 dir, float freq, float speed, float amp)
{
	float phase = dot(dir, p) * freq + Time * speed;
	float s = sin(phase);
	float c = cos(phase);
	return dir * (c * (1.0f + 0.35f * s) * amp * freq);
}

float2 WaterGradient(float2 p)
{
	// Dual-frequency turbulent domain warp: breaks up straight grid/diagonal lines
	float2 warp = float2(
		sin(p.y * 1.9f + Time * 0.70f) + 0.40f * sin(p.x * 3.1f - Time * 0.95f),
		cos(p.x * 1.7f - Time * 0.60f) + 0.40f * cos(p.y * 2.9f + Time * 0.85f)
	);
	p += warp * 0.28f;

	// Multi-directional fine isometric wavelets, spaced out harmonically
	float2 g = 0;
	g += Wave(p, float2( 0.939f,  0.342f), 2.30f, 1.25f, 0.065f);
	g += Wave(p, float2(-0.380f,  0.925f), 3.50f, 1.65f, 0.045f);
	g += Wave(p, float2( 0.766f, -0.643f), 5.20f, 2.10f, 0.030f);
	g += Wave(p, float2(-0.924f, -0.383f), 8.00f, 2.65f, 0.018f);
	g += Wave(p, float2( 0.383f,  0.924f), 12.0f, 3.30f, 0.012f);
	return g;
}

float Caustic(float2 p)
{
	float2 q = p * 1.8f;
	float a = sin(q.x * 2.0f + Time * 1.10f)
	        + sin(q.y * 1.8f - Time * 0.90f)
	        + sin((q.x + q.y) * 1.4f + Time * 0.75f)
	        + sin((q.x - q.y) * 2.2f - Time * 0.60f);
	float v = abs(sin(a * 1.05f));
	return pow(saturate(1.0f - v), 7.0f);
}

float4 PixelShaderFunction(PS_INPUT IN) : COLOR0
{
	float2 p = IN.Tile;
	float shore = saturate(IN.Attr.x);      // 0 = coast / bank, 1 = deep water
	float clearWater = saturate(IN.Attr.y); // 1 = clear river water, 0 = deep ocean
	float hasFloor = IN.Attr.z;             // 1 = real ground beneath (river), 0 = open ocean
	float shadow = saturate(IN.Attr.w);     // 0 = lit, 1 = shadowed

	// --- surface normal (tile space: x,y horizontal, z up) ---
	float2 g = WaterGradient(p) * SurfaceParams.y;
	float3 N = normalize(float3(-g.x, -g.y, 1.0f));

	// Isometric camera sits at +x,+y,+z looking down towards the origin.
	const float3 V = float3(0.5121f, 0.5121f, 0.6891f);
	const float3 L = normalize(float3(-0.45f, -0.30f, 0.84f));

	float NdotV = saturate(dot(N, V));
	float fresnel = 0.04f + 0.35f * pow(1.0f - NdotV, 3.0f);
	float diffuse = 0.82f + 0.30f * dot(N, L);

	// --- 1. AGUA MAPA (Océano abierto / Mar profundo, Land.TileData.IsWet: clearWater = 0.0) ---
	const float3 oceanAzure  = float3(0.040f, 0.280f, 0.440f); // orilla oceánica
	const float3 oceanCobalt = float3(0.032f, 0.210f, 0.360f); // mar abierto medio (armónico con estáticas)
	const float3 oceanAbyss  = float3(0.024f, 0.145f, 0.280f); // alta mar profundo equilibrado

	float depth01 = smoothstep(0.0f, 1.0f, shore);
	float3 mapColor = lerp(oceanAzure, oceanCobalt, saturate(depth01 * 1.4f));
	mapColor = lerp(mapColor, oceanAbyss, saturate(depth01 * 1.4f - 0.4f));
	mapColor *= diffuse;
	float mapAlpha = lerp(0.88f, 0.98f, smoothstep(0.04f, 0.35f, shore));

	// --- 2. STATICS AGUA TRADICIONAL (Puertos, bahías, lagos costeros: clearWater = 0.5) ---
	// Tono intermedio armónico: azul marino zafiro suave
	const float3 staticTradShallow = float3(0.045f, 0.310f, 0.460f);
	const float3 staticTradDeep    = float3(0.030f, 0.220f, 0.360f);

	float3 staticTradColor = lerp(staticTradShallow, staticTradDeep, smoothstep(0.0f, 0.75f, shore));
	staticTradColor *= diffuse;
	float staticTradAlpha = lerp(0.88f, 0.96f, smoothstep(0.04f, 0.40f, shore));

	// --- 3. STATICS CLEAR WATER (Ríos de Britain, Minoc, canales cristalinos: clearWater = 1.0) ---
	// Tono turquesa brillante / aguamarina cristalino
	const float3 clearShallow = float3(0.055f, 0.380f, 0.480f);
	const float3 clearDeep    = float3(0.036f, 0.270f, 0.400f);

	float3 clearColor = lerp(clearShallow, clearDeep, smoothstep(0.0f, 0.70f, shore));
	clearColor *= diffuse;
	float clearAlpha = lerp(0.80f, 0.92f, smoothstep(0.04f, 0.40f, shore));

	// --- 4. MEZCLA CONTINUA ENTRE LAS 3 CATEGORÍAS SEGÚN clearWater (0.0 -> 0.5 -> 1.0) ---
	// Turbulencia suave y amplia para difuminar bordes sin crear manchas o parches de color
	float2 uvNoise = float2(
		sin(p.x * 0.45f + p.y * 0.35f + Time * 0.25f) * 0.08f + sin(p.y * 0.9f - Time * 0.35f) * 0.03f,
		cos(p.x * 0.35f - p.y * 0.45f - Time * 0.20f) * 0.08f + cos(p.x * 0.8f + Time * 0.30f) * 0.03f
	);
	float cwVal = saturate(clearWater + uvNoise.x + uvNoise.y);

	float3 color;
	float alpha;

	if (cwVal < 0.5f)
	{
		float t = smoothstep(0.0f, 1.0f, cwVal * 2.0f);
		color = lerp(mapColor, staticTradColor, t);
		alpha = lerp(mapAlpha, staticTradAlpha, t);
	}
	else
	{
		float t = smoothstep(0.0f, 1.0f, (cwVal - 0.5f) * 2.0f);
		color = lerp(staticTradColor, clearColor, t);
		alpha = lerp(staticTradAlpha, clearAlpha, t);
	}

	// Cáusticas luminosas suaves (más visibles en aguas claras y estáticas tradicionales)
	float causticMask = saturate(cwVal * 0.85f + (1.0f - depth01) * 0.5f);
	float caustic = Caustic(p) * causticMask;
	float3 causticTint = lerp(float3(0.50f, 0.80f, 0.95f), float3(0.70f, 0.99f, 0.95f), cwVal);
	color += caustic * 0.09f * SurfaceParams.z * causticTint;

	// Sombras arrojadas por objetos (árboles, muros, puentes)
	color *= (1.0f - 0.70f * shadow);

	// --- Reflexión del cielo + destello solar con destellos orgánicos (glitter) ---
	float3 R = reflect(-L, N);
	float specBase = pow(saturate(dot(R, V)), 90.0f);
	float sparkleNoise = sin(p.x * 12.0f + Time * 2.0f) * cos(p.y * 12.0f - Time * 1.7f);
	float sparkle = pow(saturate(sparkleNoise * 0.5f + 0.5f), 5.0f) * specBase;
	float spec = (specBase * 0.40f + sparkle * 0.60f) * 0.45f * SurfaceParams.w * (1.0f - 0.85f * shadow);

	float3 sky = float3(0.55f, 0.76f, 0.95f);
	color = lerp(color, sky, saturate(fresnel * (0.35f + 0.65f * depth01) * SurfaceParams2.x));

	// Espuma suave en la orilla
	float foamT = Time * ShoreFade.w;
	float foamNoise = sin(foamT * 1.5f + p.x * 2.8f + sin(p.y * 3.0f)) * cos(foamT * 1.2f + p.y * 2.9f);
	float shoreFoam = exp(-shore * ShoreFade.z) * ShoreFade.y * saturate(foamNoise * 0.5f + 0.6f);
	color = lerp(color, float3(0.92f, 0.96f, 0.98f), saturate(shoreFoam * (1.0f - 0.5f * shadow)));

	// Transición suave y orgánica de la orilla (evita los bordes duros / dentados)
	float shoreEdge = smoothstep(0.0f, max(ShoreFade.x, 0.001f), shore);
	alpha = saturate(alpha * SurfaceParams.x) * shoreEdge;

	// Premultiplied alpha output
	float3 rgb = color * alpha + spec * float3(1.0f, 0.96f, 0.85f) * alpha;

	// --- Borde clásico UO: línea de espuma nítida y ondulada sobre la orilla ---
	float rimWobble = (sin(p.x * 3.1f + foamT * 0.9f + sin(p.y * 2.3f)) * cos(p.y * 2.7f - foamT * 0.7f)) * ShoreRim.w * 0.03f;
	float rimDist = abs(shore - (ShoreRim.y + rimWobble));
	float rimThick = max(ShoreRim.z, 0.001f);
	float rim = (1.0f - smoothstep(rimThick * 0.35f, rimThick, rimDist)) * ShoreRim.x * (1.0f - 0.5f * shadow);
	rim = saturate(rim);
	float3 rimColor = float3(0.88f, 0.94f, 0.98f) * SurfaceParams2.y;
	rgb = rgb * (1.0f - rim) + rimColor * rim;
	alpha = alpha * (1.0f - rim) + rim;

	return float4(rgb, alpha);
}

technique WaterTechnique
{
	pass p0
	{
		VertexShader = compile vs_3_0 VertexShaderFunction();
		PixelShader = compile ps_3_0 PixelShaderFunction();
	}
}
