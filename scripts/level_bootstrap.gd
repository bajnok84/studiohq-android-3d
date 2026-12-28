class_name LevelBootstrap
extends Node3D
## Scene bootstrapper for MainSandbox: wires gameplay, HUD, and 35-50mm portrait camera optics.

const PLAYER_SCENE_PATH: String = "res://scenes/gameplay/player_craft.tscn"
const HUD_SCENE_PATH: String = "res://scenes/ui/hud.tscn"

## 35-50 mm Full-Frame equivalent portrait optics (strictly inside 39.6-54.4 deg).
const BASE_CAMERA_FOV: float = 45.0
const BOOST_CAMERA_FOV: float = 52.0

var game_manager: GameManager
var audio_synth: AudioSynth
var player_craft: PlayerCraft
var track_spawner: TrackSpawner
var hud: HudController

var _camera: Camera3D
var _camera_base_pos: Vector3 = Vector3(0.0, 2.2, 6.8)
var _shake_trauma: float = 0.0
var _shake_rng: RandomNumberGenerator = RandomNumberGenerator.new()


func _ready() -> void:
	_shake_rng.seed = 2026
	I18nStrings.register_translations()
	_setup_camera_ref()
	_mount_gameplay_nodes()
	_mount_hud()
	_wire_signals()
	_sync_initial_state()


func _process(delta: float) -> void:
	if game_manager != null and track_spawner != null:
		var is_playing: bool = game_manager.state == GameManager.GameState.PLAYING
		(
			track_spawner
			. update_spawner(
				delta,
				game_manager.current_speed,
				game_manager.get_difficulty(),
				is_playing,
			)
		)
	if game_manager != null and player_craft != null:
		player_craft.is_boost_active = game_manager.is_boost_active()
		player_craft.is_invulnerable = game_manager.is_invulnerable()

	_update_camera(delta)


func _setup_camera_ref() -> void:
	_camera = get_node_or_null("CameraRig/MainCamera") as Camera3D
	if _camera == null:
		_camera = get_node_or_null("Camera3D") as Camera3D
	if _camera != null:
		_camera_base_pos = _camera.position
		_camera.fov = BASE_CAMERA_FOV


func _mount_gameplay_nodes() -> void:
	var root: Node3D = get_node_or_null("GameplayRoot") as Node3D
	if root == null:
		root = Node3D.new()
		root.name = "GameplayRoot"
		add_child(root)

	game_manager = GameManager.new()
	game_manager.name = "GameManager"
	root.add_child(game_manager)

	audio_synth = AudioSynth.new()
	audio_synth.name = "AudioSynth"
	root.add_child(audio_synth)

	if ResourceLoader.exists(PLAYER_SCENE_PATH):
		var packed: PackedScene = load(PLAYER_SCENE_PATH) as PackedScene
		if packed != null:
			player_craft = packed.instantiate() as PlayerCraft
	if player_craft == null:
		player_craft = PlayerCraft.new()
	player_craft.name = "PlayerCraft"
	root.add_child(player_craft)

	track_spawner = TrackSpawner.new()
	track_spawner.name = "TrackSpawner"
	root.add_child(track_spawner)


func _mount_hud() -> void:
	var ui_layer: Node = get_node_or_null("UILayer")
	if ui_layer == null:
		var canvas: CanvasLayer = CanvasLayer.new()
		canvas.name = "UILayer"
		canvas.layer = 10
		add_child(canvas)
		ui_layer = canvas

	if ResourceLoader.exists(HUD_SCENE_PATH):
		var packed: PackedScene = load(HUD_SCENE_PATH) as PackedScene
		if packed != null:
			hud = packed.instantiate() as HudController
	if hud == null:
		hud = HudController.new()
	hud.name = "Hud"
	ui_layer.add_child(hud)


func _wire_signals() -> void:
	game_manager.state_changed.connect(_on_game_state_changed)
	game_manager.stats_updated.connect(_on_stats_updated)
	game_manager.boost_triggered.connect(_on_boost_triggered)
	game_manager.hit_taken.connect(_on_hit_taken)
	game_manager.pickup_collected.connect(_on_pickup_collected)

	player_craft.boost_requested.connect(_on_boost_requested)
	player_craft.hit_obstacle.connect(_on_player_hit_obstacle)
	player_craft.collected_prism.connect(_on_player_collected_prism)
	player_craft.passed_boost_arch.connect(_on_player_passed_boost_arch)

	hud.play_pressed.connect(_on_play_pressed)
	hud.retry_pressed.connect(_on_retry_pressed)
	hud.pause_pressed.connect(_on_pause_pressed)
	hud.resume_pressed.connect(_on_resume_pressed)
	hud.boost_pressed.connect(_on_boost_requested)
	hud.language_toggled.connect(_on_language_toggled)
	hud.mute_toggled.connect(_on_mute_toggled)
	hud.title_pressed.connect(_on_title_pressed)


func _sync_initial_state() -> void:
	var active_locale: String = I18nStrings.set_language(game_manager.locale)
	game_manager.locale = active_locale
	audio_synth.set_muted(game_manager.muted)
	hud.set_muted_display(game_manager.muted)
	hud.refresh_localization()
	_push_hud_stats()
	hud.apply_game_state(game_manager.state)
	player_craft.set_controls_enabled(false)


func _update_camera(delta: float) -> void:
	if _camera == null:
		return
	var follow_x: float = 0.0
	if player_craft != null:
		follow_x = player_craft.position.x * 0.32

	_shake_trauma = maxf(_shake_trauma - delta * 2.4, 0.0)
	var shake_mag: float = _shake_trauma * _shake_trauma * 0.25
	var shake_offset: Vector3 = Vector3(
		_shake_rng.randf_range(-shake_mag, shake_mag),
		_shake_rng.randf_range(-shake_mag, shake_mag),
		0.0,
	)

	var desired_pos: Vector3 = _camera_base_pos + Vector3(follow_x, 0.0, 0.0) + shake_offset
	_camera.position = _camera.position.lerp(desired_pos, clampf(8.5 * delta, 0.0, 1.0))

	var target_fov: float = BASE_CAMERA_FOV
	if game_manager != null and game_manager.is_boost_active():
		target_fov = BOOST_CAMERA_FOV
	_camera.fov = lerpf(_camera.fov, target_fov, clampf(6.0 * delta, 0.0, 1.0))


func _push_hud_stats() -> void:
	if hud == null or game_manager == null:
		return
	(
		hud
		. update_stats(
			game_manager.score,
			game_manager.best_score,
			game_manager.combo,
			game_manager.get_speed_kmh(),
			game_manager.shields,
			game_manager.boost_energy,
			game_manager.is_boost_active(),
			game_manager.distance,
			game_manager.is_new_best,
		)
	)


func _on_game_state_changed(new_state: GameManager.GameState) -> void:
	hud.apply_game_state(new_state)
	player_craft.set_controls_enabled(new_state == GameManager.GameState.PLAYING)


func _on_stats_updated(
	_score: int,
	_best_score: int,
	_combo: int,
	_speed: float,
	_shields: int,
	_boost_energy: float,
) -> void:
	_push_hud_stats()


func _on_boost_triggered(_duration: float) -> void:
	audio_synth.play_boost()


func _on_hit_taken(_remaining_shields: int) -> void:
	_shake_trauma = 1.0
	audio_synth.play_hit()


func _on_pickup_collected(_points: int, combo_val: int) -> void:
	audio_synth.play_pickup(combo_val)


func _on_player_hit_obstacle(entity: Node3D) -> void:
	var was_damaged: bool = game_manager.apply_hit(1)
	if not was_damaged and game_manager.is_boost_active():
		track_spawner.consume_entity(entity, true)
		audio_synth.play_pickup(game_manager.combo)


func _on_player_collected_prism(entity: Node3D) -> void:
	game_manager.add_pickup(100, 25.0)
	track_spawner.consume_entity(entity, true)


func _on_player_passed_boost_arch(entity: Node3D) -> void:
	game_manager.add_boost_arch(150, 35.0)
	track_spawner.spawn_pickup_burst(entity.global_position)


func _on_play_pressed() -> void:
	audio_synth.play_ui_click()
	_begin_fresh_run()


func _on_retry_pressed() -> void:
	audio_synth.play_ui_click()
	_begin_fresh_run()


func _on_pause_pressed() -> void:
	audio_synth.play_ui_click()
	game_manager.pause_game()


func _on_resume_pressed() -> void:
	audio_synth.play_ui_click()
	game_manager.resume_game()


func _on_boost_requested() -> void:
	game_manager.trigger_boost()


func _on_language_toggled() -> void:
	audio_synth.play_ui_click()
	game_manager.locale = I18nStrings.toggle_language()
	game_manager.save_data()
	hud.refresh_localization()


func _on_mute_toggled() -> void:
	var now_muted: bool = audio_synth.toggle_mute()
	game_manager.muted = now_muted
	game_manager.save_data()
	hud.set_muted_display(now_muted)
	if not now_muted:
		audio_synth.play_ui_click()


func _on_title_pressed() -> void:
	audio_synth.play_ui_click()
	track_spawner.reset_track()
	player_craft.reset_craft()
	game_manager.return_to_title()


func _begin_fresh_run() -> void:
	track_spawner.reset_track()
	player_craft.reset_craft()
	track_spawner.prime_initial_rows()
	game_manager.start_run()
