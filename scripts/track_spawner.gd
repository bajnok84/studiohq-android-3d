class_name TrackSpawner
extends Node3D
## Deterministic 3-lane track spawner for obstacles, energy prisms, boost arches, and VFX.

enum CellType {
	EMPTY = 0,
	HAZARD = 1,
	PRISM = 2,
	BOOST = 3,
}

const LANE_POSITIONS: Array[float] = [-3.0, 0.0, 3.0]
const SPAWN_Z: float = -135.0
const DESPAWN_Z: float = 16.0
const BASE_ROW_SPACING: float = 28.0
const MIN_ROW_SPACING: float = 19.0

const OBSTACLE_SCENE_PATH: String = "res://scenes/gameplay/obstacle.tscn"
const PICKUP_SCENE_PATH: String = "res://scenes/gameplay/pickup.tscn"
const BOOST_SCENE_PATH: String = "res://scenes/gameplay/boost_arch.tscn"
const PICKUP_BURST_PATH: String = "res://assets/vfx/pickup_burst.tscn"

var _rng: RandomNumberGenerator = RandomNumberGenerator.new()
var _dist_since_row: float = 0.0
var _active_entities: Array[Node3D] = []
var _obstacle_scene: PackedScene
var _pickup_scene: PackedScene
var _boost_scene: PackedScene
var _burst_scene: PackedScene


func _ready() -> void:
	_rng.randomize()
	_preload_scenes()


static func generate_row_pattern(
	rng: RandomNumberGenerator,
	difficulty: float,
) -> Array[int]:
	var d: float = clampf(difficulty, 0.0, 1.0)
	var row: Array[int] = [CellType.EMPTY, CellType.EMPTY, CellType.EMPTY]

	var roll: float = rng.randf()
	var two_hazard_chance: float = lerpf(0.18, 0.56, d)
	var one_hazard_chance: float = lerpf(0.55, 0.36, d)
	var hazard_count: int = 0
	if roll < two_hazard_chance:
		hazard_count = 2
	elif roll < two_hazard_chance + one_hazard_chance:
		hazard_count = 1

	var lanes: Array[int] = [0, 1, 2]
	for i in range(lanes.size() - 1, 0, -1):
		var swap_idx: int = rng.randi_range(0, i)
		var tmp: int = lanes[i]
		lanes[i] = lanes[swap_idx]
		lanes[swap_idx] = tmp

	for h in range(mini(hazard_count, 2)):
		row[lanes[h]] = CellType.HAZARD

	var boost_placed: bool = false
	for idx in range(mini(hazard_count, 2), 3):
		var lane_idx: int = lanes[idx]
		var reward_roll: float = rng.randf()
		if not boost_placed and reward_roll < 0.22:
			row[lane_idx] = CellType.BOOST
			boost_placed = true
		elif reward_roll < 0.72:
			row[lane_idx] = CellType.PRISM
		else:
			row[lane_idx] = CellType.EMPTY

	var passable_count: int = 0
	for cell in row:
		if cell != CellType.HAZARD:
			passable_count += 1
	if passable_count == 0:
		row[rng.randi_range(0, 2)] = CellType.PRISM
	return row


func reset_track(seed_override: int = -1) -> void:
	for entity in _active_entities:
		if is_instance_valid(entity):
			entity.queue_free()
	_active_entities.clear()
	_dist_since_row = 0.0
	if seed_override >= 0:
		_rng.seed = seed_override
	else:
		_rng.randomize()


func prime_initial_rows() -> void:
	for step in range(3):
		var z_pos: float = -48.0 - float(step) * BASE_ROW_SPACING
		var pattern: Array[int] = generate_row_pattern(_rng, 0.05 * float(step))
		_spawn_row_at(z_pos, pattern)


func update_spawner(
	delta: float,
	forward_speed: float,
	difficulty: float,
	active: bool,
) -> void:
	if not active or delta <= 0.0:
		return
	var step: float = forward_speed * delta
	var keep: Array[Node3D] = []
	for entity in _active_entities:
		if not is_instance_valid(entity):
			continue
		entity.position.z += step
		if entity.position.z > DESPAWN_Z:
			entity.queue_free()
		else:
			keep.append(entity)
	_active_entities = keep

	_dist_since_row += step
	var spacing: float = lerpf(BASE_ROW_SPACING, MIN_ROW_SPACING, clampf(difficulty, 0.0, 1.0))
	if _dist_since_row >= spacing:
		_dist_since_row = 0.0
		var pattern: Array[int] = generate_row_pattern(_rng, difficulty)
		_spawn_row_at(SPAWN_Z, pattern)


func consume_entity(entity: Node3D, spawn_burst: bool) -> void:
	if entity == null or not is_instance_valid(entity):
		return
	var burst_pos: Vector3 = entity.global_position
	var idx: int = _active_entities.find(entity)
	if idx >= 0:
		_active_entities.remove_at(idx)
	entity.queue_free()
	if spawn_burst:
		spawn_pickup_burst(burst_pos)


func spawn_pickup_burst(world_pos: Vector3) -> void:
	if _burst_scene == null or not is_inside_tree():
		return
	var vfx: Node = _burst_scene.instantiate()
	if not (vfx is Node3D):
		vfx.queue_free()
		return
	var vfx_3d: Node3D = vfx as Node3D
	add_child(vfx_3d)
	vfx_3d.global_position = world_pos
	if vfx_3d is GPUParticles3D:
		(vfx_3d as GPUParticles3D).restart()
		(vfx_3d as GPUParticles3D).emitting = true
	var timer: SceneTreeTimer = get_tree().create_timer(1.1)
	timer.timeout.connect(vfx_3d.queue_free)


func _preload_scenes() -> void:
	if ResourceLoader.exists(OBSTACLE_SCENE_PATH):
		_obstacle_scene = load(OBSTACLE_SCENE_PATH) as PackedScene
	if ResourceLoader.exists(PICKUP_SCENE_PATH):
		_pickup_scene = load(PICKUP_SCENE_PATH) as PackedScene
	if ResourceLoader.exists(BOOST_SCENE_PATH):
		_boost_scene = load(BOOST_SCENE_PATH) as PackedScene
	if ResourceLoader.exists(PICKUP_BURST_PATH):
		_burst_scene = load(PICKUP_BURST_PATH) as PackedScene


func _spawn_row_at(z_pos: float, pattern: Array[int]) -> void:
	for lane_idx in range(mini(pattern.size(), LANE_POSITIONS.size())):
		var cell: int = pattern[lane_idx]
		if cell == CellType.EMPTY:
			continue
		var node: Node3D = _instantiate_cell(cell)
		if node == null:
			continue
		node.position = Vector3(LANE_POSITIONS[lane_idx], 0.0, z_pos)
		add_child(node)
		_active_entities.append(node)


func _instantiate_cell(cell: int) -> Node3D:
	if cell == CellType.HAZARD and _obstacle_scene != null:
		return _obstacle_scene.instantiate() as Node3D
	if cell == CellType.PRISM and _pickup_scene != null:
		return _pickup_scene.instantiate() as Node3D
	if cell == CellType.BOOST and _boost_scene != null:
		return _boost_scene.instantiate() as Node3D
	return null
