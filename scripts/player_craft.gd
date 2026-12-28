class_name PlayerCraft
extends Area3D
## 1:1 metric player articulated unit with touch/mouse drag steering, keyboard fallback, and VFX.

signal boost_requested
signal hit_obstacle(entity: Node3D)
signal collected_prism(entity: Node3D)
signal passed_boost_arch(entity: Node3D)

const TRACK_HALF_WIDTH: float = 4.2
const STEER_LERP_SPEED: float = 14.0
const KEYBOARD_STEER_SPEED: float = 11.5
const MAX_BANK_ANGLE: float = 0.24
const HOVER_BASE_Y: float = 0.02
const HOVER_AMPLITUDE: float = 0.025
const HOVER_FREQ: float = 3.2
const CRAFT_GLB_PATH: String = "res://assets/characters/articulated_unit_rig.glb"
const FALLBACK_MAT_PATH: String = "res://assets/materials/mat_brushed_alu.tres"
const THRUSTER_VFX_PATH: String = "res://assets/vfx/thruster_vfx.tscn"

const COLOR_SLATE: Color = Color("#3A414A")
const COLOR_ALU: Color = Color("#B8BEC6")

var controls_enabled: bool = false
var target_x: float = 0.0
var is_boost_active: bool = false
var is_invulnerable: bool = false

var _dragging: bool = false
var _drag_pointer_id: int = -1
var _hover_time: float = 0.0
var _blink_time: float = 0.0
var _bank_angle: float = 0.0
var _visual_pivot: Node3D
var _thruster_mount: Node3D
var _thruster_particles: GPUParticles3D


func _ready() -> void:
	collision_layer = 1
	collision_mask = 2 | 4 | 8
	monitoring = true
	monitorable = true
	_ensure_structure()
	_load_visual_model()
	_load_thruster_vfx()
	area_entered.connect(_on_area_entered)
	reset_craft()


func _process(delta: float) -> void:
	_hover_time += delta
	if controls_enabled:
		var kb_axis: float = _read_keyboard_axis()
		if absf(kb_axis) > 0.01:
			target_x = clampf(
				target_x + kb_axis * KEYBOARD_STEER_SPEED * delta,
				-TRACK_HALF_WIDTH,
				TRACK_HALF_WIDTH,
			)

	var prev_x: float = position.x
	var next_x: float = lerpf(prev_x, target_x, clampf(STEER_LERP_SPEED * delta, 0.0, 1.0))
	position.x = clampf(next_x, -TRACK_HALF_WIDTH, TRACK_HALF_WIDTH)

	var lateral_vel: float = (position.x - prev_x) / maxf(delta, 0.001)
	var desired_bank: float = clampf(-lateral_vel * 0.035, -MAX_BANK_ANGLE, MAX_BANK_ANGLE)
	_bank_angle = lerpf(_bank_angle, desired_bank, clampf(10.0 * delta, 0.0, 1.0))

	if _visual_pivot != null:
		var bob_y: float = sin(_hover_time * HOVER_FREQ) * HOVER_AMPLITUDE
		_visual_pivot.position.y = bob_y
		var pitch_kick: float = -0.06 if is_boost_active else 0.0
		_visual_pivot.rotation = Vector3(pitch_kick, 0.0, _bank_angle)
		if is_invulnerable and not is_boost_active:
			_blink_time += delta * 24.0
			_visual_pivot.visible = sin(_blink_time) > -0.15
		else:
			_blink_time = 0.0
			_visual_pivot.visible = true

	if _thruster_particles != null:
		_thruster_particles.speed_scale = 2.0 if is_boost_active else 1.0


func _unhandled_input(event: InputEvent) -> void:
	if not controls_enabled:
		return
	if event is InputEventScreenTouch:
		var touch: InputEventScreenTouch = event as InputEventScreenTouch
		if touch.pressed:
			_dragging = true
			_drag_pointer_id = touch.index
		elif touch.index == _drag_pointer_id:
			_dragging = false
			_drag_pointer_id = -1
		return
	if event is InputEventScreenDrag:
		var drag: InputEventScreenDrag = event as InputEventScreenDrag
		if _dragging and drag.index == _drag_pointer_id:
			_apply_screen_drag_delta(drag.relative.x)
		return
	if event is InputEventMouseButton:
		var mb: InputEventMouseButton = event as InputEventMouseButton
		if mb.button_index == MOUSE_BUTTON_LEFT:
			_dragging = mb.pressed
		return
	if event is InputEventMouseMotion and _dragging:
		var mm: InputEventMouseMotion = event as InputEventMouseMotion
		_apply_screen_drag_delta(mm.relative.x)
		return
	if event is InputEventKey:
		var key_ev: InputEventKey = event as InputEventKey
		if key_ev.pressed and not key_ev.echo:
			if key_ev.keycode == KEY_SPACE or key_ev.keycode == KEY_UP or key_ev.keycode == KEY_W:
				boost_requested.emit()


func reset_craft() -> void:
	target_x = 0.0
	position = Vector3(0.0, HOVER_BASE_Y, 0.0)
	_dragging = false
	_drag_pointer_id = -1
	_bank_angle = 0.0
	is_boost_active = false
	is_invulnerable = false
	if _visual_pivot != null:
		_visual_pivot.visible = true
		_visual_pivot.rotation = Vector3.ZERO


func set_controls_enabled(enabled: bool) -> void:
	controls_enabled = enabled
	if not enabled:
		_dragging = false
		_drag_pointer_id = -1


func _apply_screen_drag_delta(delta_px: float) -> void:
	var viewport: Viewport = get_viewport()
	var width: float = 1080.0
	if viewport != null:
		width = maxf(viewport.get_visible_rect().size.x, 320.0)
	var world_delta: float = (delta_px / width) * (TRACK_HALF_WIDTH * 2.55)
	target_x = clampf(target_x + world_delta, -TRACK_HALF_WIDTH, TRACK_HALF_WIDTH)


func _read_keyboard_axis() -> float:
	var axis: float = 0.0
	if Input.is_physical_key_pressed(KEY_A) or Input.is_physical_key_pressed(KEY_LEFT):
		axis -= 1.0
	if Input.is_physical_key_pressed(KEY_D) or Input.is_physical_key_pressed(KEY_RIGHT):
		axis += 1.0
	return axis


func _ensure_structure() -> void:
	if get_node_or_null("CollisionShape3D") == null:
		var col: CollisionShape3D = CollisionShape3D.new()
		col.name = "CollisionShape3D"
		col.position = Vector3(0.0, 0.87, -0.32)
		var box: BoxShape3D = BoxShape3D.new()
		box.size = Vector3(0.92, 1.72, 1.64)
		col.shape = box
		add_child(col)

	_visual_pivot = get_node_or_null("VisualPivot") as Node3D
	if _visual_pivot == null:
		_visual_pivot = Node3D.new()
		_visual_pivot.name = "VisualPivot"
		add_child(_visual_pivot)

	_thruster_mount = _visual_pivot.get_node_or_null("ThrusterMount") as Node3D
	if _thruster_mount == null:
		_thruster_mount = get_node_or_null("ThrusterMount") as Node3D
	if _thruster_mount == null:
		_thruster_mount = Marker3D.new()
		_thruster_mount.name = "ThrusterMount"
		_thruster_mount.position = Vector3(0.0, 0.45, 0.55)
		_visual_pivot.add_child(_thruster_mount)


func _load_visual_model() -> void:
	if _visual_pivot.get_node_or_null("CraftModel") != null:
		return
	if ResourceLoader.exists(CRAFT_GLB_PATH):
		var packed: PackedScene = load(CRAFT_GLB_PATH) as PackedScene
		if packed != null:
			var inst: Node = packed.instantiate()
			inst.name = "CraftModel"
			_visual_pivot.add_child(inst)
			_play_idle_animation(inst)
			return
	_build_fallback_craft()


func _play_idle_animation(root: Node) -> void:
	var anim_player: AnimationPlayer = _find_animation_player(root)
	if anim_player == null:
		return
	if anim_player.has_animation("idle_scan"):
		anim_player.play("idle_scan")
	elif anim_player.has_animation("articulate_cycle"):
		anim_player.play("articulate_cycle")
	elif not anim_player.get_animation_list().is_empty():
		anim_player.play(anim_player.get_animation_list()[0])


func _find_animation_player(node: Node) -> AnimationPlayer:
	if node is AnimationPlayer:
		return node as AnimationPlayer
	for child in node.get_children():
		var found: AnimationPlayer = _find_animation_player(child)
		if found != null:
			return found
	return null


func _load_thruster_vfx() -> void:
	if _thruster_mount == null or _thruster_mount.get_node_or_null("ThrusterVfx") != null:
		return
	if not ResourceLoader.exists(THRUSTER_VFX_PATH):
		return
	var packed: PackedScene = load(THRUSTER_VFX_PATH) as PackedScene
	if packed == null:
		return
	var inst: Node = packed.instantiate()
	inst.name = "ThrusterVfx"
	_thruster_mount.add_child(inst)
	if inst is GPUParticles3D:
		_thruster_particles = inst as GPUParticles3D
	else:
		for child in inst.get_children():
			if child is GPUParticles3D:
				_thruster_particles = child as GPUParticles3D
				break


func _build_fallback_craft() -> void:
	var container: Node3D = Node3D.new()
	container.name = "CraftModel"
	_visual_pivot.add_child(container)

	var fallback_mat: Material = null
	if ResourceLoader.exists(FALLBACK_MAT_PATH):
		fallback_mat = load(FALLBACK_MAT_PATH) as Material

	var chassis: MeshInstance3D = MeshInstance3D.new()
	var chassis_mesh: BoxMesh = BoxMesh.new()
	chassis_mesh.size = Vector3(0.84, 0.55, 1.5)
	chassis.mesh = chassis_mesh
	chassis.position = Vector3(0.0, 0.35, -0.25)
	if fallback_mat != null:
		chassis.material_override = fallback_mat
	else:
		var mat_chassis: StandardMaterial3D = StandardMaterial3D.new()
		mat_chassis.albedo_color = COLOR_SLATE
		mat_chassis.roughness = 0.52
		mat_chassis.metallic = 0.15
		chassis.material_override = mat_chassis
	container.add_child(chassis)

	var mast: MeshInstance3D = MeshInstance3D.new()
	var mast_mesh: BoxMesh = BoxMesh.new()
	mast_mesh.size = Vector3(0.32, 1.05, 0.32)
	mast.mesh = mast_mesh
	mast.position = Vector3(0.0, 1.15, -0.25)
	if fallback_mat != null:
		mast.material_override = fallback_mat
	else:
		var mat_mast: StandardMaterial3D = StandardMaterial3D.new()
		mat_mast.albedo_color = COLOR_ALU
		mat_mast.metallic = 0.85
		mat_mast.roughness = 0.32
		mast.material_override = mat_mast
	container.add_child(mast)


func _on_area_entered(area: Area3D) -> void:
	if area == null:
		return
	if area.get_meta("consumed", false):
		return
	var kind: String = str(area.get_meta("entity_kind", ""))
	if kind.is_empty():
		return
	area.set_meta("consumed", true)
	if kind == "hazard":
		hit_obstacle.emit(area)
	elif kind == "prism":
		collected_prism.emit(area)
	elif kind == "boost":
		passed_boost_arch.emit(area)
