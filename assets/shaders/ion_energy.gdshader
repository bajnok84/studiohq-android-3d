// SPDX-License-Identifier: MIT
// StudioHQ — Restrained anodized industrial housing & micro-indicator shader (Godot 4.7 Mobile Vulkan)
shader_type spatial;
render_mode cull_back, diffuse_lambert, specular_schlick_ggx;

uniform vec4 base_color : source_color = vec4(0.266667, 0.313725, 0.345098, 1.0);
uniform vec4 rim_color : source_color = vec4(0.721569, 0.615686, 0.419608, 1.0);
uniform float pulse_speed : hint_range(0.0, 8.0) = 1.6;
uniform float emission_strength : hint_range(0.0, 0.5) = 0.25;
uniform float fresnel_power : hint_range(1.0, 8.0) = 3.2;
uniform float pulse_depth : hint_range(0.0, 0.5) = 0.15;
uniform float roughness_value : hint_range(0.2, 1.0) = 0.36;
uniform float metallic_value : hint_range(0.0, 1.0) = 0.72;

varying vec3 world_pos;

void vertex() {
	world_pos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}

void fragment() {
	float ndotv = clamp(dot(normalize(NORMAL), normalize(VIEW)), 0.0, 1.0);
	float fresnel = pow(1.0 - ndotv, fresnel_power);

	float pulse = 1.0 - pulse_depth * 0.5 + pulse_depth * 0.5 * sin(TIME * pulse_speed);
	float band = 0.94 + 0.06 * sin(world_pos.y * 3.0);

	vec3 surface = mix(base_color.rgb, rim_color.rgb, fresnel * 0.35);
	float safe_emit = clamp(emission_strength, 0.0, 0.5);

	ALBEDO = clamp(surface, vec3(0.125490), vec3(0.921569));
	METALLIC = clamp(metallic_value, 0.0, 0.95);
	ROUGHNESS = clamp(roughness_value, 0.2, 0.95);
	EMISSION = clamp(rim_color.rgb * fresnel * safe_emit * pulse * band, vec3(0.0), vec3(0.5));
}
