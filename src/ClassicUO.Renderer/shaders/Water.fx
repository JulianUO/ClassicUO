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
	float2 g = WaterGradient(p) * 0.75f;
	float3 N = normalize(float3(-g.x, -g.y, 1.0f));

	// Isometric camera sits at +x,+y,+z looking down towards the origin.
	const float3 V = float3(0.5121f, 0.5121f, 0.6891f);
	const float3 L = normalize(float3(-0.45f, -0.30f, 0.84f));

	float NdotV = saturate(dot(N, V));
	float fresnel = 0.04f + 0.35f * pow(1.0f - NdotV, 3.0f);
	float diffuse = 0.82f + 0.30f * dot(N, L);

	// --- 1. AGUA OCEÁNICA (Gradiente armónico: orilla clara -> mar cobalto -> corazón abierto) ---
	const float3 oceanAzure  = float3(0.045f, 0.320f, 0.480f); // orilla oceánica / bajío
	const float3 oceanCobalt = float3(0.040f, 0.240f, 0.420f); // mar abierto medio
	const float3 oceanAbyss  = float3(0.032f, 0.170f, 0.340f); // corazón de alta mar (aclarado)

	float depth01 = smoothstep(0.0f, 1.0f, shore);
	float3 oceanColor = lerp(oceanAzure, oceanCobalt, saturate(depth01 * 1.6f));
	oceanColor = lerp(oceanColor, oceanAbyss, saturate(depth01 * 1.6f - 0.7f));
	oceanColor *= diffuse;

	// Alpha oceánico: traslúcido en la orilla (permite ver lecho costero e ítems sumergidos), 0.78 en alta mar
	float oceanAlpha = lerp(0.48f, 0.78f, smoothstep(0.0f, 0.75f, shore));

	// --- 2. AGUA CLARA (Ríos cristalinos / canales, Minoc) ---
	// Tonos turquesa/aguamarina profundos, menos brillantes y con cuerpo
	const float3 clearShallow = float3(0.040f, 0.360f, 0.440f); // turquesa bosque / río medio
	const float3 clearDeep    = float3(0.025f, 0.280f, 0.380f); // cian turquesa profundo

	float3 clearColor = lerp(clearShallow, clearDeep, smoothstep(0.0f, 0.85f, shore));
	clearColor *= diffuse;

	// Alpha para agua clara: mayor densidad para evitar lavado y permitir ver el fondo con riqueza
	float clearAlpha = lerp(0.48f, 0.68f, saturate(shore * 1.2f));

	// --- 3. TRANSICIÓN CONTINUA Y ARMÓNICA ENTRE AGUAS ---
	// Difuminado orgánico: modulación fluida para que la frontera entre mar y agua clara sea natural y sin cortes rectos
	float cwWarp = (sin(p.x * 1.6f + Time * 0.40f) * cos(p.y * 1.6f - Time * 0.30f)) * 0.10f;
	float blendCW = smoothstep(0.0f, 1.0f, saturate(clearWater + cwWarp));
	float3 color = lerp(oceanColor, clearColor, blendCW);
	float alpha = lerp(oceanAlpha, clearAlpha, blendCW);

	// Cáusticas luminosas suaves (solo en aguas claras / bajíos)
	float causticMask = saturate(blendCW * 0.9f + (1.0f - depth01) * 0.6f);
	float caustic = Caustic(p) * causticMask;
	float3 causticTint = lerp(float3(0.50f, 0.80f, 0.95f), float3(0.65f, 0.98f, 0.92f), blendCW);
	color += caustic * 0.08f * causticTint;

	// Sombras arrojadas por objetos (árboles, muros, puentes)
	color *= (1.0f - 0.70f * shadow);

	// --- Reflexión del cielo + destello solar con destellos orgánicos (glitter) ---
	float3 R = reflect(-L, N);
	float specBase = pow(saturate(dot(R, V)), 90.0f);
	float sparkleNoise = sin(p.x * 12.0f + Time * 2.0f) * cos(p.y * 12.0f - Time * 1.7f);
	float sparkle = pow(saturate(sparkleNoise * 0.5f + 0.5f), 5.0f) * specBase;
	float spec = (specBase * 0.40f + sparkle * 0.60f) * 0.45f * (1.0f - 0.85f * shadow);

	float3 sky = float3(0.55f, 0.76f, 0.95f);
	color = lerp(color, sky, fresnel * (0.35f + 0.65f * depth01));

	// Espuma suave en la orilla
	float foamNoise = sin(Time * 1.5f + p.x * 2.8f + sin(p.y * 3.0f)) * cos(Time * 1.2f + p.y * 2.9f);
	float shoreFoam = exp(-shore * 7.5f) * 0.14f * saturate(foamNoise * 0.5f + 0.6f);
	color = lerp(color, float3(0.92f, 0.96f, 0.98f), shoreFoam * (1.0f - 0.5f * shadow));

	// Fundido suave en la orilla de tierra firme (elimina por completo los bordes dentados / aserrados)
	float shoreEdge = smoothstep(0.0f, 0.28f, shore);
	alpha *= shoreEdge;

	// Premultiplied alpha output
	float3 rgb = color * alpha + spec * float3(1.0f, 0.96f, 0.85f) * alpha;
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
