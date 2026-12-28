extends SceneTree
## Headless Zero-Trust QA & Optical PBR automated test suite (Room 06 — Verifier).
## Run: godot --headless --path . --script res://tests/run_tests.gd

const GLB_ASSETS: Array[String] = [
	"res://assets/characters/barrier_concrete_1m.glb",
	"res://assets/characters/sensor_pylon_alu.glb",
	"res://assets/characters/articulated_unit_rig.glb",
]

const SHADER_ASSETS: Array[String] = [
	"res://assets/shaders/solar_track.gdshader",
	"res://assets/shaders/ion_energy.gdshader",
	"res://assets/shaders/canyon_stylized.gdshader",
]

const MATERIAL_ASSETS: Array[String] = [
	"res://assets/materials/mat_asphalt_road.tres",
	"res://assets/materials/mat_concrete_raw.tres",
	"res://assets/materials/mat_brushed_alu.tres",
	"res://assets/materials/mat_hazard_barrier.tres",
	"res://assets/materials/mat_solar_track.tres",
	"res://assets/materials/mat_ion_boost.tres",
	"res://assets/materials/mat_ion_prism.tres",
	"res://assets/materials/mat_canyon_rock.tres",
]

const PBR_IMPORT_PREFIXES: Array[String] = [
	"res://assets/third_party/pbr_textures/asphalt_road",
	"res://assets/third_party/pbr_textures/concrete_raw",
	"res://assets/third_party/pbr_textures/brushed_alu",
]

const VFX_SCENES: Array[String] = [
	"res://assets/vfx/thruster_vfx.tscn",
	"res://assets/vfx/pickup_burst.tscn",
]

const REQUIRED_MAIN_NODES: Array[String] = [
	"WorldEnvironment",
	"SunLight",
	"CameraRig/MainCamera",
	"TrackVisuals/TrackDeck",
	"ProvingGroundModules",
	"GameplayRoot",
	"UILayer",
]

const REQUIRED_I18N_KEYS: Array[String] = [
	"title",
	"play",
	"retry",
	"pause",
	"resume",
	"score",
	"best",
	"combo",
	"speed",
	"shield",
	"boost_ready",
	"hint_drag",
	"lang_label",
	"game_over",
	"fps_label",
]

const ALLOWED_SPDX: Array[String] = [
	"CC0-1.0",
	"MIT",
	"APACHE-2.0",
	"BSD-3-CLAUSE",
	"ZLIB",
]

const CAMERA_FOV_MIN: float = 39.6
const CAMERA_FOV_MAX: float = 54.4
const TEST_SAVE_PATH: String = "user://test_solar_drift_qa_save.cfg"

var _passed: int = 0
var _failed: int = 0
var _failures: Array[String] = []


func _init() -> void:
	print("=== StudioHQ Zero-Trust Optical PBR & Gameplay Headless Test Suite ===")
	_test_glb_lod_and_rig()
	_test_optical_pbr_and_imports()
	_test_main_sandbox_and_camera()
	_test_shader_warmup()
	_test_safe_area_and_hud()
	_test_virtual_office_security()
	_test_licenses_and_export_presets()
	_test_game_manager()
	_test_track_spawner_patterns()
	_test_i18n_strings()

	var total: int = _passed + _failed
	print("----------------------------------------------------------------------")
	print("SUMMARY: %d/%d assertions passed (%d failed)" % [_passed, total, _failed])
	if _failed > 0:
		for msg in _failures:
			printerr("  [FAIL] %s" % msg)
		quit(1)
	else:
		print("ALL TESTS PASSED")
		quit(0)


func _check(condition: bool, label: String) -> void:
	if condition:
		_passed += 1
	else:
		_failed += 1
		_failures.append(label)
		printerr("[FAIL] %s" % label)


func _test_glb_lod_and_rig() -> void:
	print("[Suite 1/10] Checking 3 Room 04 GLBs (LOD0/LOD1/LOD2 + 10-bone rig)...")
	for path in GLB_ASSETS:
		var exists: bool = ResourceLoader.exists(path)
		_check(exists, "GLB exists: %s" % path)
		if not exists:
			continue
		var res: Resource = ResourceLoader.load(path)
		_check(res is PackedScene, "GLB loads as PackedScene: %s" % path)
		if not (res is PackedScene):
			continue
		var inst: Node = (res as PackedScene).instantiate()
		_check(inst != null, "GLB instantiates cleanly: %s" % path)
		if inst == null:
			continue
		for lod_name in ["LOD0", "LOD1", "LOD2"]:
			var lod_node: Node = inst.find_child(lod_name, true, false)
			_check(lod_node != null, "GLB %s contains explicit %s node" % [path, lod_name])
		if path.ends_with("articulated_unit_rig.glb"):
			var skel: Skeleton3D = _find_skeleton(inst)
			_check(skel != null, "articulated_unit_rig.glb contains Skeleton3D")
			if skel != null:
				_check(
					skel.get_bone_count() == 10,
					(
						"articulated_unit_rig.glb has exactly 10 bones (found %d)"
						% skel.get_bone_count()
					),
				)
		inst.free()


func _find_skeleton(node: Node) -> Skeleton3D:
	if node is Skeleton3D:
		return node as Skeleton3D
	for child in node.get_children():
		var found: Skeleton3D = _find_skeleton(child)
		if found != null:
			return found
	return null


func _test_optical_pbr_and_imports() -> void:
	print("[Suite 2/10] Checking AgX environment, materials, shaders, VFX & KTX2 imports...")
	var env_path: String = "res://assets/environment/photoreal_outdoor_env.tres"
	_check(ResourceLoader.exists(env_path), "AgX environment exists: %s" % env_path)
	if ResourceLoader.exists(env_path):
		var env_res: Resource = ResourceLoader.load(env_path)
		_check(env_res is Environment, "photoreal_outdoor_env.tres loads as Environment")
		if env_res is Environment:
			var env: Environment = env_res as Environment
			_check(
				env.tonemap_mode == Environment.TONE_MAPPER_AGX,
				"Environment tonemap_mode == 4 (AgX, found %d)" % env.tonemap_mode,
			)
			_check(not env.glow_enabled, "Environment glow_enabled == false (0% neon bloom)")

	for path in SHADER_ASSETS:
		_check(ResourceLoader.exists(path), "Shader exists: %s" % path)
		if ResourceLoader.exists(path):
			_check(ResourceLoader.load(path) is Shader, "Shader loads cleanly: %s" % path)

	for path in MATERIAL_ASSETS:
		_check(ResourceLoader.exists(path), "Material exists: %s" % path)
		if ResourceLoader.exists(path):
			_check(ResourceLoader.load(path) is Material, "Material loads cleanly: %s" % path)

	for path in VFX_SCENES:
		_check(ResourceLoader.exists(path), "VFX scene exists: %s" % path)
		if ResourceLoader.exists(path):
			var scene_res: Resource = ResourceLoader.load(path)
			_check(scene_res is PackedScene, "VFX loads as PackedScene: %s" % path)
			if scene_res is PackedScene:
				var inst: Node = (scene_res as PackedScene).instantiate()
				_check(inst != null, "VFX instantiates cleanly: %s" % path)
				if inst != null:
					inst.free()

	for prefix in PBR_IMPORT_PREFIXES:
		for suffix in ["_albedo.png.import", "_normal_gl.png.import", "_orm.png.import"]:
			var imp_path: String = prefix + suffix
			_verify_ktx2_import(imp_path, suffix == "_normal_gl.png.import")


func _verify_ktx2_import(imp_path: String, is_normal_gl: bool) -> void:
	var exists: bool = FileAccess.file_exists(imp_path)
	_check(exists, "KTX2 import exists: %s" % imp_path)
	if not exists:
		return
	var txt: String = FileAccess.get_file_as_string(imp_path)
	_check(txt.contains("compress/mode=2"), "%s sets compress/mode=2 (KTX2)" % imp_path)
	_check(txt.contains("mipmaps/generate=true"), "%s sets mipmaps/generate=true" % imp_path)
	if is_normal_gl:
		_check(
			txt.contains("compress/high_quality=true"),
			"%s sets compress/high_quality=true (UASTC)" % imp_path,
		)
		_check(txt.contains("compress/normal_map=1"), "%s sets compress/normal_map=1" % imp_path)


func _test_main_sandbox_and_camera() -> void:
	print("[Suite 3/10] Checking main_sandbox.tscn optics, camera FOV & 1 shadow light...")
	var main_path: String = "res://scenes/levels/main_sandbox.tscn"
	_check(ResourceLoader.exists(main_path), "Scene exists: %s" % main_path)
	if ResourceLoader.exists(main_path):
		var main_scene: Resource = ResourceLoader.load(main_path)
		_check(main_scene is PackedScene, "main_sandbox.tscn loads as PackedScene")
		if main_scene is PackedScene:
			var root_node: Node = (main_scene as PackedScene).instantiate()
			_check(root_node != null, "main_sandbox.tscn instantiates non-null")
			if root_node != null:
				for node_path in REQUIRED_MAIN_NODES:
					_check(
						root_node.get_node_or_null(node_path) != null,
						"main_sandbox has critical node: %s" % node_path,
					)
				var cam: Camera3D = root_node.get_node_or_null("CameraRig/MainCamera") as Camera3D
				_check(cam != null, "MainCamera is Camera3D")
				if cam != null:
					_check(
						cam.fov >= CAMERA_FOV_MIN and cam.fov <= CAMERA_FOV_MAX,
						"MainCamera fov %.1f within 39.6..54.4 deg" % cam.fov,
					)
				var shadow_lights: int = _count_shadow_lights(root_node)
				_check(
					shadow_lights == 1,
					"Exactly 1 shadow-casting light in main_sandbox (found %d)" % shadow_lights,
				)
				var sun: DirectionalLight3D = (
					root_node.get_node_or_null("SunLight") as DirectionalLight3D
				)
				_check(sun != null, "SunLight is DirectionalLight3D")
				if sun != null:
					_check(
						sun.directional_shadow_mode == DirectionalLight3D.SHADOW_PARALLEL_2_SPLITS,
						"SunLight uses 2 shadow cascades (mode=1)",
					)
				root_node.free()

	var boot_script: GDScript = ResourceLoader.load("res://scripts/level_bootstrap.gd") as GDScript
	_check(boot_script != null, "level_bootstrap.gd loads cleanly")
	if boot_script != null:
		var consts: Dictionary = boot_script.get_script_constant_map()
		var base_fov: float = float(consts.get("BASE_CAMERA_FOV", 0.0))
		var boost_fov: float = float(consts.get("BOOST_CAMERA_FOV", 0.0))
		_check(
			base_fov >= CAMERA_FOV_MIN and base_fov <= CAMERA_FOV_MAX,
			"LevelBootstrap.BASE_CAMERA_FOV (%.1f) within 39.6..54.4 deg" % base_fov,
		)
		_check(
			boost_fov >= CAMERA_FOV_MIN and boost_fov <= CAMERA_FOV_MAX,
			"LevelBootstrap.BOOST_CAMERA_FOV (%.1f) within 39.6..54.4 deg" % boost_fov,
		)


func _count_shadow_lights(node: Node) -> int:
	var count: int = 0
	if node is Light3D and (node as Light3D).shadow_enabled:
		count += 1
	for child in node.get_children():
		count += _count_shadow_lights(child)
	return count


func _test_shader_warmup() -> void:
	print("[Suite 4/10] Checking shader_warmup.tscn & 2-frame transition config...")
	var main_scene_setting: String = String(
		ProjectSettings.get_setting("application/run/main_scene")
	)
	_check(
		main_scene_setting == "res://scenes/ui/shader_warmup.tscn",
		"project.godot run/main_scene == res://scenes/ui/shader_warmup.tscn",
	)
	var warmup_scene_path: String = "res://scenes/ui/shader_warmup.tscn"
	var warmup_script_path: String = "res://scripts/shader_warmup.gd"
	_check(ResourceLoader.exists(warmup_scene_path), "shader_warmup.tscn exists")
	_check(ResourceLoader.exists(warmup_script_path), "shader_warmup.gd exists")
	if (
		not ResourceLoader.exists(warmup_scene_path)
		or not ResourceLoader.exists(warmup_script_path)
	):
		return

	var warmup_script: GDScript = ResourceLoader.load(warmup_script_path) as GDScript
	_check(warmup_script != null, "shader_warmup.gd loads cleanly")
	if warmup_script != null:
		var cfg: Dictionary = warmup_script.call("get_warmup_config")
		_check(
			int(cfg.get("warmup_frames", 0)) == 2,
			"ShaderWarmup config enforces 2-frame warmup",
		)
		_check(
			String(cfg.get("target_scene_path", "")) == "res://scenes/levels/main_sandbox.tscn",
			"ShaderWarmup targets res://scenes/levels/main_sandbox.tscn",
		)
		var fov_deg: float = float(cfg.get("camera_fov_deg", 0.0))
		_check(
			fov_deg >= CAMERA_FOV_MIN and fov_deg <= CAMERA_FOV_MAX,
			"ShaderWarmup camera_fov_deg %.1f within 39.6..54.4 deg" % fov_deg,
		)

	var packed: PackedScene = ResourceLoader.load(warmup_scene_path) as PackedScene
	_check(packed != null, "shader_warmup.tscn loads as PackedScene")
	if packed != null:
		var inst: Node = packed.instantiate()
		_check(inst != null, "shader_warmup.tscn instantiates non-null")
		if inst != null:
			_check(
				not inst.call("is_warmup_ready"), "ShaderWarmup starts not-ready before 2 frames"
			)
			inst.call("_process", 0.016)
			_check(not inst.call("is_warmup_ready"), "ShaderWarmup not-ready after 1 frame")
			inst.call("_process", 0.016)
			_check(inst.call("is_warmup_ready"), "ShaderWarmup ready after 2 frames")
			inst.free()


func _test_safe_area_and_hud() -> void:
	print("[Suite 5/10] Checking Safe Area zero-division guard, 20:9 expand math & HUD...")
	var aspect_setting: String = String(
		ProjectSettings.get_setting("display/window/stretch/aspect")
	)
	_check(aspect_setting == "expand", "project.godot stretch/aspect == 'expand'")

	var hud_script: GDScript = ResourceLoader.load("res://scripts/hud_controller.gd") as GDScript
	_check(hud_script != null, "hud_controller.gd loads cleanly")
	if hud_script != null:
		var zero_res: Dictionary = (
			hud_script
			. call(
				"compute_safe_area_margins",
				Rect2i(0, 0, 0, 0),
				Vector2i.ZERO,
				Vector2(1080.0, 1920.0),
			)
		)
		_check(
			int(zero_res.get("top", -1)) == 24 and int(zero_res.get("bottom", -1)) == 24,
			"Safe Area guard handles Vector2i.ZERO without zero-division",
		)
		var tall_res: Dictionary = (
			hud_script
			. call(
				"compute_safe_area_margins",
				Rect2i(0, 120, 1080, 2220),
				Vector2i(1080, 2400),
				Vector2(1080.0, 2400.0),
			)
		)
		_check(
			int(tall_res.get("top", -1)) == 144 and int(tall_res.get("bottom", -1)) == 84,
			"Safe Area 20:9 1:1 inset math computes top=144, bottom=84",
		)
		var scaled_res: Dictionary = (
			hud_script
			. call(
				"compute_safe_area_margins",
				Rect2i(0, 100, 1080, 2240),
				Vector2i(1080, 2400),
				Vector2(1080.0, 1920.0),
			)
		)
		var sc: Vector2 = scaled_res.get("scale", Vector2.ZERO)
		_check(
			is_equal_approx(sc.y, 0.8) and int(scaled_res.get("top", -1)) == 104,
			"Safe Area 20:9 expand scale math computes scale.y=0.8, top=104",
		)

	var hud_path: String = "res://scenes/ui/hud.tscn"
	_check(ResourceLoader.exists(hud_path), "Scene exists: %s" % hud_path)
	if ResourceLoader.exists(hud_path):
		var hud_scene: Resource = ResourceLoader.load(hud_path)
		_check(hud_scene is PackedScene, "hud.tscn loads as PackedScene")
		if hud_scene is PackedScene:
			var hud_node: Node = (hud_scene as PackedScene).instantiate()
			_check(hud_node is Control, "hud.tscn instantiates as Control")
			if hud_node != null:
				_check(hud_node.get_script() != null, "hud.tscn root has controller script")
				hud_node.free()


func _test_virtual_office_security() -> void:
	print("[Suite 6/10] Checking docs/virtual_office.html Zero-Trust CSP & DOM hygiene...")
	var html_path: String = "res://docs/virtual_office.html"
	var exists: bool = FileAccess.file_exists(html_path)
	_check(exists, "docs/virtual_office.html exists")
	if not exists:
		return
	var html: String = FileAccess.get_file_as_string(html_path)
	_check(
		html.contains("Content-Security-Policy") and html.contains("default-src 'none'"),
		"virtual_office.html enforces strict CSP default-src 'none'",
	)
	_check(not html.contains("FALLBACK_STATE"), "virtual_office.html has 0 FALLBACK_STATE")
	_check(not html.contains("innerHTML"), "virtual_office.html has 0 innerHTML calls")


func _test_licenses_and_export_presets() -> void:
	print("[Suite 7/10] Checking 6-col SPDX+SHA256 licenses & v1.1 export_presets.cfg...")
	_check_licenses_table()
	_check_export_presets_file()
	_check_export_presets_negative_cases()


func _check_licenses_table() -> void:
	var lic_path: String = "res://assets/third_party/THIRD_PARTY_LICENSES.md"
	_check(FileAccess.file_exists(lic_path), "THIRD_PARTY_LICENSES.md exists")
	if not FileAccess.file_exists(lic_path):
		return
	var content: String = FileAccess.get_file_as_string(lic_path)
	var rows_checked: int = 0
	for raw_line in content.split("\n"):
		var line: String = raw_line.strip_edges()
		if not line.begins_with("|") or line.begins_with("|---") or line.begins_with("| ---"):
			continue
		var parts: PackedStringArray = line.trim_prefix("|").trim_suffix("|").split("|")
		if parts.size() == 0:
			continue
		var col0: String = parts[0].strip_edges().to_lower()
		if col0 == "pack":
			continue
		_check(parts.size() == 6, "License table row has 6 columns: %s" % col0)
		if parts.size() != 6:
			continue
		var asset_rel: String = parts[1].strip_edges().trim_prefix("`").trim_suffix("`")
		var spdx: String = parts[3].strip_edges().trim_prefix("`").trim_suffix("`").to_upper()
		var expected_sha: String = (
			parts[4].strip_edges().trim_prefix("`").trim_suffix("`").to_lower()
		)
		_check(ALLOWED_SPDX.has(spdx), "Approved SPDX '%s' for %s" % [spdx, asset_rel])
		var res_file: String = "res://" + asset_rel
		_check(FileAccess.file_exists(res_file), "Licensed file exists on disk: %s" % asset_rel)
		if FileAccess.file_exists(res_file):
			var actual_sha: String = FileAccess.get_sha256(res_file).to_lower()
			_check(actual_sha == expected_sha, "SHA-256 matches disk for %s" % asset_rel)
		rows_checked += 1
	_check(rows_checked >= 13, "Verified >= 13 rows in THIRD_PARTY_LICENSES.md (%d)" % rows_checked)


func _check_export_presets_file() -> void:
	var cfg_path: String = "res://export_presets.cfg"
	_check(FileAccess.file_exists(cfg_path), "export_presets.cfg exists")
	if not FileAccess.file_exists(cfg_path):
		return
	var cfg_text: String = FileAccess.get_file_as_string(cfg_path)
	var errs: Array[String] = _validate_export_presets_text(cfg_text)
	_check(errs.is_empty(), "export_presets.cfg passes v1.1 3-preset rules (%s)" % str(errs))


func _check_export_presets_negative_cases() -> void:
	var bad_debug_sdk: String = (
		'[preset.0]\nname="Android Debug APK"\nplatform="Android"\n'
		+ "[preset.0.options]\ncustom_template/use_gradle_build=false\n"
		+ 'gradle_build/min_sdk="26"\ngradle_build/target_sdk="35"\n'
		+ "architectures/arm64-v8a=true\npackage/uses_cleartext_traffic=false\n"
		+ 'permissions/internet=false\nkeystore/release=""\n'
		+ 'keystore/release_user=""\nkeystore/release_password=""\n'
	)
	_check(
		not _validate_export_presets_text(bad_debug_sdk).is_empty(),
		"Negative test: non-empty debug min_sdk/target_sdk rejected",
	)
	var bad_placeholder: String = (
		'[preset.1]\nname="Android Release APK"\nplatform="Android"\n'
		+ "[preset.1.options]\ncustom_template/use_gradle_build=true\n"
		+ 'gradle_build/min_sdk="26"\ngradle_build/target_sdk="35"\n'
		+ "architectures/arm64-v8a=true\npackage/uses_cleartext_traffic=false\n"
		+ 'permissions/internet=false\nkeystore/release="__RELEASE_KEYSTORE_PATH__"\n'
		+ 'keystore/release_user=""\nkeystore/release_password=""\n'
	)
	_check(
		not _validate_export_presets_text(bad_placeholder).is_empty(),
		"Negative test: __RELEASE_*__ keystore placeholder rejected",
	)


func _validate_export_presets_text(text: String) -> Array[String]:
	var errs: Array[String] = []
	var sections: Dictionary = {}
	var current: String = ""
	for raw in text.split("\n"):
		var line: String = raw.strip_edges()
		if line.is_empty() or line.begins_with(";"):
			continue
		if line.begins_with("[") and line.ends_with("]"):
			current = line.substr(1, line.length() - 2)
			if not sections.has(current):
				sections[current] = {}
		elif line.contains("="):
			var idx: int = line.find("=")
			var k: String = line.substr(0, idx).strip_edges()
			var v: String = line.substr(idx + 1).strip_edges()
			if not sections.has(current):
				sections[current] = {}
			sections[current][k] = v

	var expected_names: Dictionary = {
		"preset.0": "Android Debug APK",
		"preset.1": "Android Release APK",
		"preset.2": "Android Release AAB",
	}
	for pid in expected_names.keys():
		if not sections.has(pid) or not sections.has(pid + ".options"):
			errs.append("Missing " + pid)
			continue
		var meta: Dictionary = sections[pid]
		var opts: Dictionary = sections[pid + ".options"]
		var pname: String = String(meta.get("name", "")).trim_prefix('"').trim_suffix('"')
		if pname != expected_names[pid]:
			errs.append("%s name mismatch: %s" % [pid, pname])
		var use_gradle: bool = (
			String(opts.get("custom_template/use_gradle_build", "false")) == "true"
		)
		var min_sdk: String = (
			String(opts.get("gradle_build/min_sdk", '""')).trim_prefix('"').trim_suffix('"')
		)
		var tgt_sdk: String = (
			String(opts.get("gradle_build/target_sdk", '""')).trim_prefix('"').trim_suffix('"')
		)
		if not use_gradle and (not min_sdk.is_empty() or not tgt_sdk.is_empty()):
			errs.append("%s non-Gradle preset has non-empty SDKs" % pid)
		if use_gradle and (int(min_sdk) < 26 or int(tgt_sdk) < 35):
			errs.append("%s Gradle preset SDK too low" % pid)
		for ks in ["keystore/release", "keystore/release_user", "keystore/release_password"]:
			var kval: String = String(opts.get(ks, '""')).trim_prefix('"').trim_suffix('"')
			if not kval.is_empty():
				errs.append("%s has non-empty %s" % [pid, ks])
		if String(opts.get("architectures/arm64-v8a", "false")) != "true":
			errs.append("%s missing arm64-v8a=true" % pid)
		if String(opts.get("package/uses_cleartext_traffic", "true")) != "false":
			errs.append("%s cleartext traffic not false" % pid)
		if String(opts.get("permissions/internet", "true")) != "false":
			errs.append("%s permissions/internet not false" % pid)
	return errs


func _test_game_manager() -> void:
	print("[Suite 8/10] Running GameManager unit tests...")
	var gm_path: String = "res://scripts/game_manager.gd"
	_check(ResourceLoader.exists(gm_path), "Script exists: %s" % gm_path)
	if not ResourceLoader.exists(gm_path):
		return

	var gm_script: GDScript = ResourceLoader.load(gm_path) as GDScript
	_check(gm_script != null, "GameManager script loads cleanly")
	if gm_script == null:
		return

	var gm: Node = gm_script.new()
	_test_gm_states_and_scoring(gm, gm_script)
	_test_gm_boost_and_damage(gm, gm_script)
	_test_gm_save_load(gm_script)
	gm.free()


func _test_gm_states_and_scoring(gm: Node, gm_script: GDScript) -> void:
	var st_title: int = gm_script.GameState.TITLE
	var st_playing: int = gm_script.GameState.PLAYING
	var st_paused: int = gm_script.GameState.PAUSED

	_check(gm.state == st_title, "GameManager initializes in TITLE state")
	gm.start_run()
	_check(gm.state == st_playing, "start_run transitions to PLAYING")
	_check(gm.shields == gm_script.MAX_SHIELDS, "start_run restores max shields")
	_check(gm.score == 0 and gm.combo == 1, "start_run resets score=0 and combo=1")

	gm.pause_game()
	_check(gm.state == st_paused, "pause_game transitions to PAUSED")
	gm.resume_game()
	_check(gm.state == st_playing, "resume_game transitions back to PLAYING")

	var pts1: int = gm.add_pickup(100, 25.0)
	_check(gm.combo == 2 and pts1 == 200, "First pickup increments combo=2 and earns 200")
	_check(gm.score == 200, "Score accumulates first pickup (200)")

	var pts2: int = gm.add_pickup(100, 25.0)
	_check(gm.combo == 3 and pts2 == 300, "Second pickup increments combo=3 and earns 300")
	_check(gm.score == 500, "Score accumulates second pickup (500)")


func _test_gm_boost_and_damage(gm: Node, gm_script: GDScript) -> void:
	var st_game_over: int = gm_script.GameState.GAME_OVER

	gm.add_pickup(100, 80.0)
	_check(
		is_equal_approx(gm.boost_energy, gm_script.MAX_BOOST_ENERGY),
		"Boost energy caps at MAX_BOOST_ENERGY (100.0)",
	)
	_check(gm.is_boost_ready(), "Boost reports ready at full energy")

	var triggered: bool = gm.trigger_boost()
	_check(triggered, "trigger_boost succeeds when full")
	_check(gm.is_boost_active(), "Boost is active after trigger")
	_check(is_equal_approx(gm.boost_energy, 0.0), "Boost energy drains to 0 on trigger")
	_check(not gm.trigger_boost(), "Cannot double-trigger boost while active")

	gm.tick(gm_script.BOOST_DURATION + 0.5)
	_check(not gm.is_boost_active(), "Boost expires after BOOST_DURATION")
	_check(gm.distance > 0.0, "tick advances run distance")

	gm.invuln_timer = 0.0
	_check(gm.apply_hit(1), "First hit applies damage")
	_check(gm.shields == gm_script.MAX_SHIELDS - 1, "Shields decrement after hit")
	_check(gm.combo == 1, "Hit resets combo back to 1")
	_check(not gm.apply_hit(1), "Invulnerability blocks immediate repeat hit")

	gm.tick(gm_script.INVULN_DURATION + 0.2)
	_check(gm.apply_hit(1), "Second hit applies after invulnerability expires")
	gm.tick(gm_script.INVULN_DURATION + 0.2)
	_check(gm.apply_hit(1), "Third hit applies and depletes final shield")
	_check(gm.shields == 0, "Shields reach 0 on final hit")
	_check(gm.state == st_game_over, "Depleting shields triggers GAME_OVER")


func _test_gm_save_load(gm_script: GDScript) -> void:
	var writer: Node = gm_script.new()
	writer.best_score = 4321
	writer.best_distance = 512.5
	writer.locale = "en"
	writer.muted = true
	var save_err: Error = writer.save_data(TEST_SAVE_PATH)
	_check(save_err == OK, "GameManager save_data succeeds")
	writer.free()

	var reader: Node = gm_script.new()
	var load_err: Error = reader.load_data(TEST_SAVE_PATH)
	_check(load_err == OK, "GameManager load_data succeeds")
	_check(reader.best_score == 4321, "Save/load preserves best_score")
	_check(is_equal_approx(reader.best_distance, 512.5), "Save/load preserves best_distance")
	_check(reader.locale == "en", "Save/load preserves locale")
	_check(reader.muted == true, "Save/load preserves muted flag")
	reader.free()

	var abs_save: String = ProjectSettings.globalize_path(TEST_SAVE_PATH)
	if FileAccess.file_exists(TEST_SAVE_PATH):
		DirAccess.remove_absolute(abs_save)


func _test_track_spawner_patterns() -> void:
	print("[Suite 9/10] Running TrackSpawner.generate_row_pattern property test (200 rows)...")
	var spawner_path: String = "res://scripts/track_spawner.gd"
	_check(ResourceLoader.exists(spawner_path), "Script exists: %s" % spawner_path)
	if not ResourceLoader.exists(spawner_path):
		return

	var spawner_script: GDScript = ResourceLoader.load(spawner_path) as GDScript
	_check(spawner_script != null, "TrackSpawner script loads cleanly")
	if spawner_script == null:
		return

	var spawner: Node = spawner_script.new()
	var has_fn: bool = spawner.has_method("generate_row_pattern")
	_check(has_fn, "TrackSpawner exposes generate_row_pattern")
	if not has_fn:
		spawner.free()
		return

	var hazard_code: int = _detect_hazard_code(spawner_script)
	var rng: RandomNumberGenerator = RandomNumberGenerator.new()
	rng.seed = 20261228

	var all_passable: bool = true
	var valid_lengths: bool = true
	var iterations: int = 200
	for i in range(iterations):
		var difficulty: float = float(i) / float(iterations - 1)
		var row: Array = spawner.call("generate_row_pattern", rng, difficulty)
		if row.size() != 3:
			valid_lengths = false
			break
		var passable_lanes: int = 0
		for cell in row:
			if int(cell) != hazard_code:
				passable_lanes += 1
		if passable_lanes < 1:
			all_passable = false
			break

	_check(valid_lengths, "All 200 generated rows have exactly 3 lanes")
	_check(all_passable, "All 200 rows (difficulty 0.0..1.0) leave >= 1 passable lane")
	spawner.free()


func _detect_hazard_code(spawner_script: GDScript) -> int:
	var consts: Dictionary = spawner_script.get_script_constant_map()
	for key in ["CELL_BARRIER", "CELL_HAZARD", "CELL_OBSTACLE", "ITEM_BARRIER", "ITEM_OBSTACLE"]:
		if consts.has(key):
			return int(consts[key])
	for enum_name in ["LaneItem", "CellType", "RowCell", "SpawnType"]:
		if consts.has(enum_name) and consts[enum_name] is Dictionary:
			var enum_dict: Dictionary = consts[enum_name]
			for item_key in ["BARRIER", "HAZARD", "OBSTACLE"]:
				if enum_dict.has(item_key):
					return int(enum_dict[item_key])
	return 1


func _test_i18n_strings() -> void:
	print("[Suite 10/10] Running I18nStrings localization tests (hu + en)...")
	var i18n_path: String = "res://scripts/i18n_strings.gd"
	_check(ResourceLoader.exists(i18n_path), "Script exists: %s" % i18n_path)
	if not ResourceLoader.exists(i18n_path):
		return

	var i18n_script: GDScript = ResourceLoader.load(i18n_path) as GDScript
	_check(i18n_script != null, "I18nStrings script loads cleanly")
	if i18n_script == null:
		return

	for locale_code in ["hu", "en"]:
		i18n_script.call("set_language", locale_code)
		for key in REQUIRED_I18N_KEYS:
			var translated: String = TranslationServer.translate(key)
			_check(
				not translated.is_empty() and translated != key,
				"I18n [%s] translates key '%s' -> '%s'" % [locale_code, key, translated],
			)

	i18n_script.call("set_language", "hu")
	var play_hu: String = TranslationServer.translate("play")
	i18n_script.call("set_language", "en")
	var play_en: String = TranslationServer.translate("play")
	_check(play_hu != play_en, "I18n hu/en produce distinct strings for 'play'")
