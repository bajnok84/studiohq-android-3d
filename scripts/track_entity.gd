class_name TrackEntity
extends Area3D
## Reusable 1:1 metric barrier, sensor pylon, or paired induction gate with GLB + PBR fallback.

const COLOR_CONCRETE: Color = Color("#8C8982")
const COLOR_ALU: Color = Color("#B8BEC6")
const COLOR_SLATE: Color = Color("#3A414A")
const DEFAULT_CONCRETE_MAT: String = "res://assets/materials/mat_concrete_raw.tres"
const DEFAULT_ALU_MAT: String = "res://assets/materials/mat_brushed_alu.tres"
const BOOST_GATE_HALF_SPAN_M: float = 1.15

@export var entity_kind: String = "hazard"
@export var glb_path: String = ""
@export var material_path: String = ""
@export var anim_clip: String = ""
@export var spin_speed: float = 0.0

var _visual_root: Node3D
var _has_anim: bool = false


func _ready() -> void:
	set_meta("entity_kind", entity_kind)
	set_meta("consumed", false)
	monitoring = false
	monitorable = true
	_configure_layers()
	_visual_root = get_node_or_null("VisualRoot") as Node3D
	if _visual_root == null:
		_visual_root = Node3D.new()
		_visual_root.name = "VisualRoot"
		add_child(_visual_root)
	_load_visual()


func _process(delta: float) -> void:
	if _visual_root != null and spin_speed != 0.0 and not _has_anim:
		_visual_root.rotate_y(spin_speed * delta)


func _configure_layers() -> void:
	collision_mask = 1
	if entity_kind == "hazard":
		collision_layer = 2
	elif entity_kind == "prism":
		collision_layer = 4
	else:
		collision_layer = 8


func _load_visual() -> void:
	if _visual_root.get_child_count() > 0:
		return
	var loaded_glb: bool = false
	if not glb_path.is_empty() and ResourceLoader.exists(glb_path):
		var packed: PackedScene = load(glb_path) as PackedScene
		if packed != null:
			if entity_kind == "boost":
				_mount_boost_gate_pair(packed)
			else:
				var inst: Node = packed.instantiate()
				inst.name = "Model"
				_visual_root.add_child(inst)
				_start_animation(inst)
			loaded_glb = true
	if not loaded_glb:
		_build_fallback_mesh()


func _mount_boost_gate_pair(packed: PackedScene) -> void:
	var left_pylon: Node = packed.instantiate()
	left_pylon.name = "GatePylonLeft"
	if left_pylon is Node3D:
		(left_pylon as Node3D).position = Vector3(-BOOST_GATE_HALF_SPAN_M, 0.0, 0.0)
	_visual_root.add_child(left_pylon)
	_start_animation(left_pylon)

	var right_pylon: Node = packed.instantiate()
	right_pylon.name = "GatePylonRight"
	if right_pylon is Node3D:
		var rp: Node3D = right_pylon as Node3D
		rp.position = Vector3(BOOST_GATE_HALF_SPAN_M, 0.0, 0.0)
		rp.rotation.y = PI
	_visual_root.add_child(right_pylon)
	_start_animation(right_pylon)


func _start_animation(root: Node) -> void:
	var player: AnimationPlayer = _find_animation_player(root)
	if player == null:
		return
	if not anim_clip.is_empty() and player.has_animation(anim_clip):
		player.play(anim_clip)
		_has_anim = true
	elif not player.get_animation_list().is_empty():
		player.play(player.get_animation_list()[0])
		_has_anim = true


func _find_animation_player(node: Node) -> AnimationPlayer:
	if node is AnimationPlayer:
		return node as AnimationPlayer
	for child in node.get_children():
		var found: AnimationPlayer = _find_animation_player(child)
		if found != null:
			return found
	return null


func _load_fallback_material() -> Material:
	if not material_path.is_empty() and ResourceLoader.exists(material_path):
		return load(material_path) as Material
	var default_path: String = DEFAULT_CONCRETE_MAT if entity_kind == "hazard" else DEFAULT_ALU_MAT
	if ResourceLoader.exists(default_path):
		return load(default_path) as Material
	var std: StandardMaterial3D = StandardMaterial3D.new()
	if entity_kind == "hazard":
		std.albedo_color = COLOR_CONCRETE
		std.metallic = 0.0
		std.roughness = 0.82
	elif entity_kind == "prism":
		std.albedo_color = COLOR_ALU
		std.metallic = 0.85
		std.roughness = 0.34
	else:
		std.albedo_color = COLOR_SLATE
		std.metallic = 0.15
		std.roughness = 0.52
	return std


func _build_fallback_mesh() -> void:
	var mesh_inst: MeshInstance3D = MeshInstance3D.new()
	mesh_inst.name = "FallbackMesh"
	var mat: Material = _load_fallback_material()

	if entity_kind == "hazard":
		var box: BoxMesh = BoxMesh.new()
		box.size = Vector3(1.0, 0.9, 0.6)
		mesh_inst.mesh = box
		mesh_inst.position.y = 0.45
	elif entity_kind == "prism":
		var pylon: BoxMesh = BoxMesh.new()
		pylon.size = Vector3(0.48, 2.4, 0.48)
		mesh_inst.mesh = pylon
		mesh_inst.position.y = 1.2
	else:
		var frame: BoxMesh = BoxMesh.new()
		frame.size = Vector3(2.4, 2.4, 0.45)
		mesh_inst.mesh = frame
		mesh_inst.position.y = 1.2

	mesh_inst.material_override = mat
	_visual_root.add_child(mesh_inst)
