// SPDX-License-Identifier: BSD-2-Clause
// AMD FidelityFX Contrast Adaptive Sharpening (CAS) Filter for FNA/ClassicUO

float2 textureSize;
float4x4 MatrixTransform;
float Sharpness;

sampler decal : register(s0);

struct VS_INPUT
{
    float4 Position : POSITION0;
    float3 Normal	: NORMAL0;
    float3 TexCoord : TEXCOORD0;
    float3 Hue		: TEXCOORD1;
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

float4 main_fragment(PS_INPUT IN) : COLOR0
{
    float2 uv = IN.TexCoord;
    float2 dx = float2(1.0 / textureSize.x, 0.0);
    float2 dy = float2(0.0, 1.0 / textureSize.y);

    // 3x3 Cross-pattern samples
    float3 a = tex2D(decal, uv - dy).rgb; // Top
    float3 b = tex2D(decal, uv - dx).rgb; // Left
    float3 e = tex2D(decal, uv).rgb;      // Center
    float3 d = tex2D(decal, uv + dx).rgb; // Right
    float3 c = tex2D(decal, uv + dy).rgb; // Bottom

    // Diagonal samples for enhanced edge preservation
    float3 nw = tex2D(decal, uv - dx - dy).rgb;
    float3 ne = tex2D(decal, uv + dx - dy).rgb;
    float3 sw = tex2D(decal, uv - dx + dy).rgb;
    float3 se = tex2D(decal, uv + dx + dy).rgb;

    // Calculate local bounds
    float3 minColor = min(min(min(min(a, b), min(c, d)), e), min(min(nw, ne), min(sw, se)));
    float3 maxColor = max(max(max(max(a, b), max(c, d)), e), max(max(nw, ne), max(sw, se)));

    // Second ring bounding to suppress ringing / halos
    float3 minColor2 = min(min(a, b), min(c, d));
    float3 maxColor2 = max(max(a, b), max(c, d));
    minColor = minColor + minColor2;
    maxColor = maxColor + maxColor2;

    // Contrast Adaptive Weight calculation
    float3 amp = saturate(min(minColor, 2.0 - maxColor) / max(maxColor, 0.0001));

    // Sharpness shaping: map from [0..1]
    float s = saturate(Sharpness);
    float peak = -lerp(0.125, 0.20, s);
    float3 w = amp * peak;

    // Normalized cross filter
    float3 weightSum = 1.0 + 4.0 * w;
    float3 result = (e + (a + b + c + d) * w) / weightSum;

    return float4(saturate(result), 1.0);
}

technique CASTechnique
{
    pass p0
    {
        VertexShader = compile vs_3_0 main_vertex();
        PixelShader = compile ps_3_0 main_fragment();
    }
}

