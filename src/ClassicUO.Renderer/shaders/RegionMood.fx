// SPDX-License-Identifier: BSD-2-Clause
// Regional mood: a colour grade laid over the finished game world (lights included, UI excluded).

float4x4 MatrixTransform;

float Exposure;
float Saturation;
float Contrast;          // around mid value 0.4
float3 Tint;
float3 ShadowColor;      // added to dark areas, weighted by (1 - luma)^2
float3 MistColor;
float MistAmount;
float Vignette;
float Amount;            // user strength
float Night;             // 0 day, 1 dark
float2 MistOrigin;       // world pixels
float2 MistScale;        // world pixels covered by the window
float Time;              // seconds, wraps at 6400

sampler decal : register(s0);

struct VS_INPUT
{
    float4 Position : POSITION0;
    float3 Normal   : NORMAL0;
    float3 TexCoord : TEXCOORD0;
    float3 Hue      : TEXCOORD1;
};

struct PS_INPUT
{
    float4 Position : POSITION0;
    float2 TexCoord : TEXCOORD0;
};

PS_INPUT main_vertex(VS_INPUT IN)
{
    PS_INPUT OUT;
    OUT.Position = mul(IN.Position, MatrixTransform);
    OUT.TexCoord = IN.TexCoord.xy;
    return OUT;
}

// Value noise on a lattice that repeats every 64 cells, so the origin can wrap without a seam.
float hash(float2 p)
{
    p = frac(p / 64.0) * 64.0;
    float3 q = frac(float3(p.x, p.y, p.x) * 0.1031);
    q += dot(q, q.yzx + 33.33);
    return frac((q.x + q.y) * q.z);
}

float noise(float2 p)
{
    float2 i = floor(p);
    float2 f = frac(p);
    f = f * f * (3.0 - 2.0 * f);
    return lerp(
        lerp(hash(i), hash(i + float2(1.0, 0.0)), f.x),
        lerp(hash(i + float2(0.0, 1.0)), hash(i + float2(1.0, 1.0)), f.x),
        f.y);
}

float4 main_fragment(PS_INPUT IN) : COLOR0
{
    static const float3 LUM = float3(0.299, 0.587, 0.114);

    float3 col = tex2D(decal, IN.TexCoord).rgb;

    // The moods are daylight grades. The night is dark enough already, so ease the darkening
    // and the contrast (which would crush what little light is left) and keep the hue.
    float3 m = col * lerp(Exposure, max(Exposure, 1.0), 0.8 * Night);
    m = lerp(dot(m, LUM).xxx, m, Saturation);
    m = (m - 0.4) * lerp(Contrast, min(Contrast, 0.97), Night) + 0.4;
    m *= Tint;

    float k = saturate(1.0 - dot(m, LUM));
    m = max(m + ShadowColor * k * k, 0.0);

    // Mist drifting over the ground; the cells are twice as wide as tall, like the tiles.
    float2 w = (MistOrigin + IN.TexCoord * MistScale) / float2(280.0, 140.0) + float2(Time * 0.05, Time * 0.02);
    float n = noise(w) * 0.65 + noise(w * 3.0 - Time * 0.07) * 0.35;
    m = lerp(m, MistColor * lerp(1.0, 0.35, Night), MistAmount * smoothstep(0.3, 0.8, n));

    float3 result = saturate(lerp(col, m, Amount));

    // Screen-edge darkness.
    float d = length(IN.TexCoord * 2.0 - 1.0) * 0.7071;
    float v = Vignette * saturate(Amount) * (1.0 - 0.6 * Night);
    float start = 0.68 - 0.36 * v;
    result *= 1.0 - v * saturate((d - start) / (1.0 - start));

    return float4(result, 1.0);
}

technique RegionMoodTechnique
{
    pass p0
    {
        VertexShader = compile vs_3_0 main_vertex();
        PixelShader = compile ps_3_0 main_fragment();
    }
}
