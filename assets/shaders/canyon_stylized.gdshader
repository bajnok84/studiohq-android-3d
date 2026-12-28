// SPDX-License-Identifier: MIT
// StudioHQ — Physically calibrated sedimentary rock strata shader (0% stylized, Godot 4.7 Mobile Vulkan)
shader_type spatial;
render_mode cull_back, diffuse_lambert, specular_schlick_ggx;

uniform vec4 rust_color : source_color = vec4(0.450980, 0.388235, 0.337255, 1.0);
uniform vec4 ochre_color : source_color = vec4(0.584314, 0.525490, 0.458824, 1.0);
uniform vec4 highlight_color : source_color = vec4(0.745098, 0.717647, 0.674510, 1.0);
uniform vec4 shadow_tint : source_color = vec4(0.250980, 0.258824, 0.274510, 1.0);
uniform float height_min : hint_range(-100.0, 50.0) = -18.0;
uniform float height_max : hint_range(0.0, 120.0) = 32.0;
uniform float strata_frequency : hint_range(0.1, 4.0) = 0.65;
uniform float strata_contrast : hint_range(0.0, 1.0) = 0.32;
uniform float roughness_value : hint_range(0.7, 1.0) = 0.88;

varying vec3 world_pos;
varying vec3 world_normal;

void vertex() {
	world_pos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	world_normal = normalize((MODEL_MATRIX * vec4(NORMAL, 0.0)).xyz);
}

void fragment() {
	float height_span = max(height_max - height_min, 0.001);
	float h = clamp((world_pos.y - height_min) / height_span, 0.0, 1.0);

	float warp = sin(world_pos.x * 0.07 + world_pos.z * 0.05) * 1.4;
	float strata_primary = 0.5 + 0.5 * sin((world_pos.y + warp) * strata_frequency * 6.283185);
	float strata_fine = 0.5 + 0.5 * sin((world_pos.y * 2.3 - warp * 0.5) * strata_frequency * 6.283185);
	float strata = mix(strata_primary, strata_fine, 0.35);

	float ochre_blend = clamp(h * 0.72 + (strata - 0.5) * strata_contrast, 0.0, 1.0);
	vec3 rock_col = mix(rust_color.rgb, ochre_color.rgb, ochre_blend);

	float top_mask = smoothstep(0.55, 0.92, world_normal.y) * smoothstep(0.4, 0.95, h);
	rock_col = mix(rock_col, highlight_color.rgb, top_mask * 0.24);

	float depth_shadow = 1.0 - smoothstep(0.0, 0.42, h);
	float overhang_shadow = 1.0 - smoothstep(-0.35, 0.25, world_normal.y);
	float shadow_mix = clamp(depth_shadow * 0.45 + overhang_shadow * 0.2, 0.0, 0.55);
	rock_col = mix(rock_col, shadow_tint.rgb, shadow_mix);

	ALBEDO = clamp(rock_col, vec3(0.125490), vec3(0.921569));
	METALLIC = 0.0;
	ROUGHNESS = clamp(roughness_value - strata * 0.06, 0.74, 0.96);
}
