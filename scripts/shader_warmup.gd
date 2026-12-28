class_name ShaderWarmup
extends Node3D
## 2-frame PSO shader & GPUParticles3D warm-up scene before entering MainSandbox.

const TARGET_SCENE_PATH: String = "res://scenes/levels/main_sandbox.tscn"
const WARMUP_FRAMES: int = 2
const CAMERA_FOV_DEG: float = 45.0

const CORE_MATERIALS: Array[String] = [
	"res://assets/materials/mat_concrete_raw.tres",
	"res://assets/materials/mat_asphalt_road.tres",
	"res://assets/materials/mat_brushed_alu.tres",
]

const CORE_VFX_SCENES: Array[String] = [
	"res://assets/vfx/thruster_vfx.tscn",
	"res://assets/vfx/pickup_burst.tscn",
]

var frames_elapsed: int = 0
var warmup_completed: bool = false
var _transition_queued: bool = false


func _ready() -> void:
	I18nStrings.register_translations()
	_update_status_label()
	_activate_warmup_particles(self)
	frames_elapsed = 0
	warmup_completed = false
	_transition_queued = false


func _process(_delta: float) -> void:
	if warmup_completed:
		return
	frames_elapsed += 1
	if frames_elapsed >= WARMUP_FRAMES:
		warmup_completed = true
		if not _transition_queued:
			_transition_queued = true
			call_deferred("_execute_scene_transition")


static func get_warmup_config() -> Dictionary:
	return {
		"target_scene_path": TARGET_SCENE_PATH,
		"warmup_frames": WARMUP_FRAMES,
		"camera_fov_deg": CAMERA_FOV_DEG,
		"materials": CORE_MATERIALS.duplicate(),
		"vfx_scenes": CORE_VFX_SCENES.duplicate(),
	}


func is_warmup_ready() -> bool:
	return warmup_completed or frames_elapsed >= WARMUP_FRAMES


func _update_status_label() -> void:
	var status_lbl: Label = get_node_or_null("LoadingLayer/CenterBox/VBox/StatusLabel") as Label
	if status_lbl != null:
		status_lbl.text = I18nStrings.translate_key("loading_shaders")


func _activate_warmup_particles(node: Node) -> void:
	if node is GPUParticles3D:
		var particles: GPUParticles3D = node as GPUParticles3D
		particles.restart()
		particles.emitting = true
	for child in node.get_children():
		_activate_warmup_particles(child)


func _execute_scene_transition() -> void:
	var tree: SceneTree = get_tree()
	if tree == null:
		return
	if not ResourceLoader.exists(TARGET_SCENE_PATH):
		push_error("ShaderWarmup: target scene missing: %s" % TARGET_SCENE_PATH)
		return
	var err: Error = tree.change_scene_to_file(TARGET_SCENE_PATH)
	if err != OK:
		push_error(
			"ShaderWarmup: change_scene_to_file failed (%d) for %s" % [err, TARGET_SCENE_PATH]
		)
