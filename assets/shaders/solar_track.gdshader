// SPDX-License-Identifier: MIT
// StudioHQ — Physically calibrated metric test-track deck shader (0% neon, Godot 4.7 Mobile Vulkan)
shader_type spatial;
render_mode cull_back, diffuse_lambert, specular_schlick_ggx;

uniform vec4 base_color : source_color = vec4(0.196078, 0.203922, 0.211765, 1.0);
uniform vec4 deck_panel_color : source_color = vec4(0.243137, 0.250980, 0.258824, 1.0);
uniform vec4 lane_color : source_color = vec4(0.764706, 0.752941, 0.721569, 1.0);
uniform vec4 rail_color : source_color = vec4(0.568627, 0.584314, 0.596078, 1.0);
uniform float scroll_speed : hint_range(0.0, 120.0) = 28.0;
uniform float track_half_width : hint_range(1.0, 20.0) = 6.0;
uniform float lane_spacing : hint_range(1.0, 6.0) = 3.5;
uniform float emission_strength : hint_range(0.0, 0.5) = 0.0;
uniform float base_roughness : hint_range(0.5, 1.0) = 0.84;
uniform float metallic_amount : hint_range(0.0, 1.0) = 0.0;

varying vec3 world_pos;

void vertex() {
	world_pos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}

void fragment() {
	float x = world_pos.x;
	float abs_x = abs(x);
	float z_scroll = world_pos.z - TIME * scroll_speed;

	// Distance fade prevents moire aliasing on far expansion joints and paint stripes.
	float dist_fade = 1.0 - smoothstep(75.0, 195.0, abs(world_pos.z));

	// Metric concrete/asphalt slab expansion joints (8m pitch) with strict sRGB >= 32 floor.
	float panel_z = fract(z_scroll * 0.125);
	float seam_z = 1.0 - smoothstep(0.0, 0.025, min(panel_z, 1.0 - panel_z));
	float checker = step(0.5, fract(floor(z_scroll * 0.125) * 0.5 + floor((x + track_half_width) / lane_spacing) * 0.5));
	vec3 deck_albedo = mix(base_color.rgb, deck_panel_color.rgb, checker * 0.35);
	vec3 seam_color = vec3(0.145098, 0.149020, 0.156863);
	deck_albedo = mix(deck_albedo, seam_color, seam_z * 0.45 * dist_fade);

	// Painted dashed lane markings at +/- (lane_spacing * 0.5).
	float divider_x = abs(abs_x - lane_spacing * 0.5);
	float divider_line = 1.0 - smoothstep(0.045, 0.08, divider_x);
	float divider_dash = smoothstep(0.18, 0.24, fract(z_scroll * 0.2)) * (1.0 - smoothstep(0.68, 0.74, fract(z_scroll * 0.2)));
	float lane_divider_mask = divider_line * divider_dash * dist_fade;

	// Solid shoulder edge line and galvanized curb trim.
	float inner_rail_dist = abs(abs_x - (track_half_width - 0.85));
	float shoulder_line = (1.0 - smoothstep(0.05, 0.09, inner_rail_dist)) * dist_fade;
	float outer_trim = smoothstep(track_half_width - 0.45, track_half_width - 0.15, abs_x);

	vec3 final_albedo = mix(deck_albedo, lane_color.rgb, clamp(lane_divider_mask + shoulder_line, 0.0, 1.0) * 0.82);
	final_albedo = mix(final_albedo, rail_color.rgb, outer_trim * 0.85);

	// Physically plausible dielectric albedo clamp (sRGB 32..235).
	ALBEDO = clamp(final_albedo, vec3(0.125490), vec3(0.921569));
	METALLIC = clamp(metallic_amount + outer_trim * 0.45, 0.0, 0.6);
	float rough_var = (checker - 0.5) * 0.05 + seam_z * 0.08 - outer_trim * 0.28;
	ROUGHNESS = clamp(base_roughness + rough_var, 0.48, 0.95);
	// Restrained optical cap: emission defaults to 0.0 and is hard-capped <= 0.5.
	EMISSION = lane_color.rgb * shoulder_line * clamp(emission_strength, 0.0, 0.5) * 0.25;
}
