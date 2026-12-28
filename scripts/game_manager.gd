class_name GameManager
extends Node
## Core game state, scoring, combo multiplier, shields, boost, and local persistence.

signal state_changed(new_state: GameState)
signal stats_updated(
	score: int,
	best_score: int,
	combo: int,
	speed: float,
	shields: int,
	boost_energy: float,
)
signal boost_triggered(duration: float)
signal hit_taken(remaining_shields: int)
signal pickup_collected(points: int, combo: int)

enum GameState {
	TITLE,
	PLAYING,
	PAUSED,
	GAME_OVER,
}

const SAVE_PATH: String = "user://solar_drift_save.cfg"
const BASE_SPEED: float = 24.0
const MAX_SPEED: float = 56.0
const BOOST_SPEED_BONUS: float = 18.0
const MAX_SHIELDS: int = 3
const MAX_BOOST_ENERGY: float = 100.0
const BOOST_DURATION: float = 3.2
const INVULN_DURATION: float = 1.4
const COMBO_DECAY_TIME: float = 4.0
const MAX_COMBO: int = 12
const SPEED_RAMP_DISTANCE: float = 2600.0

var state: GameState = GameState.TITLE
var score: int = 0
var best_score: int = 0
var distance: float = 0.0
var best_distance: float = 0.0
var combo: int = 1
var combo_timer: float = 0.0
var current_speed: float = BASE_SPEED
var shields: int = MAX_SHIELDS
var invuln_timer: float = 0.0
var boost_energy: float = 0.0
var boost_timer: float = 0.0
var locale: String = "hu"
var muted: bool = false
var is_new_best: bool = false

var _distance_score_accum: float = 0.0
var _hud_emit_accum: float = 0.0


func _ready() -> void:
	locale = I18nStrings.detect_default_locale()
	load_data()


func _process(delta: float) -> void:
	if state == GameState.PLAYING:
		tick(delta)


func start_run() -> void:
	score = 0
	distance = 0.0
	combo = 1
	combo_timer = 0.0
	current_speed = BASE_SPEED
	shields = MAX_SHIELDS
	invuln_timer = 0.0
	boost_energy = 0.0
	boost_timer = 0.0
	is_new_best = false
	_distance_score_accum = 0.0
	_hud_emit_accum = 0.0
	_set_state(GameState.PLAYING)
	_emit_stats()


func pause_game() -> void:
	if state != GameState.PLAYING:
		return
	_set_state(GameState.PAUSED)


func resume_game() -> void:
	if state != GameState.PAUSED:
		return
	_set_state(GameState.PLAYING)
	_emit_stats()


func toggle_pause() -> void:
	if state == GameState.PLAYING:
		pause_game()
	elif state == GameState.PAUSED:
		resume_game()


func return_to_title() -> void:
	current_speed = BASE_SPEED
	boost_timer = 0.0
	invuln_timer = 0.0
	_set_state(GameState.TITLE)
	_emit_stats()


func tick(delta: float) -> void:
	if state != GameState.PLAYING or delta <= 0.0:
		return
	if invuln_timer > 0.0:
		invuln_timer = maxf(invuln_timer - delta, 0.0)
	if boost_timer > 0.0:
		boost_timer = maxf(boost_timer - delta, 0.0)
	if combo > 1:
		combo_timer -= delta
		if combo_timer <= 0.0:
			combo = maxi(combo - 1, 1)
			combo_timer = COMBO_DECAY_TIME * 0.65 if combo > 1 else 0.0

	var progress: float = clampf(distance / SPEED_RAMP_DISTANCE, 0.0, 1.0)
	var base_scaled: float = lerpf(BASE_SPEED, MAX_SPEED, progress)
	current_speed = base_scaled + (BOOST_SPEED_BONUS if boost_timer > 0.0 else 0.0)

	var step_dist: float = current_speed * delta
	distance += step_dist
	if distance > best_distance:
		best_distance = distance

	var dist_rate: float = 0.55 if boost_timer <= 0.0 else 0.95
	_distance_score_accum += step_dist * dist_rate
	if _distance_score_accum >= 1.0:
		var pts: int = int(floor(_distance_score_accum))
		_distance_score_accum -= float(pts)
		_add_score(pts)

	_hud_emit_accum += delta
	if _hud_emit_accum >= 0.05:
		_hud_emit_accum = 0.0
		_emit_stats()


func add_pickup(base_points: int = 100, energy_gain: float = 25.0) -> int:
	if state != GameState.PLAYING:
		return 0
	combo = mini(combo + 1, MAX_COMBO)
	combo_timer = COMBO_DECAY_TIME
	var mult: float = 1.5 if boost_timer > 0.0 else 1.0
	var earned: int = int(round(float(base_points * combo) * mult))
	_add_score(earned)
	boost_energy = minf(boost_energy + energy_gain, MAX_BOOST_ENERGY)
	pickup_collected.emit(earned, combo)
	_emit_stats()
	return earned


func add_boost_arch(base_points: int = 150, energy_gain: float = 35.0) -> int:
	return add_pickup(base_points, energy_gain)


func is_boost_ready() -> bool:
	return boost_energy >= MAX_BOOST_ENERGY and boost_timer <= 0.0


func is_boost_active() -> bool:
	return boost_timer > 0.0


func is_invulnerable() -> bool:
	return invuln_timer > 0.0 or boost_timer > 0.0


func trigger_boost() -> bool:
	if state != GameState.PLAYING or not is_boost_ready():
		return false
	boost_energy = 0.0
	boost_timer = BOOST_DURATION
	var bonus: int = 250 * combo
	_add_score(bonus)
	boost_triggered.emit(BOOST_DURATION)
	_emit_stats()
	return true


func apply_hit(damage: int = 1) -> bool:
	if state != GameState.PLAYING or is_invulnerable():
		return false
	shields = maxi(shields - maxi(damage, 1), 0)
	combo = 1
	combo_timer = 0.0
	invuln_timer = INVULN_DURATION
	hit_taken.emit(shields)
	if shields <= 0:
		trigger_game_over()
	else:
		_emit_stats()
	return true


func trigger_game_over() -> void:
	if score > best_score:
		best_score = score
		is_new_best = true
	if distance > best_distance:
		best_distance = distance
	save_data()
	_set_state(GameState.GAME_OVER)
	_emit_stats()


func get_difficulty() -> float:
	return clampf(distance / SPEED_RAMP_DISTANCE, 0.0, 1.0)


func get_speed_kmh() -> int:
	return int(round(current_speed * 3.6))


func save_data(path: String = SAVE_PATH) -> Error:
	var cfg: ConfigFile = ConfigFile.new()
	cfg.set_value("records", "best_score", best_score)
	cfg.set_value("records", "best_distance", best_distance)
	cfg.set_value("prefs", "locale", I18nStrings.normalize_locale(locale))
	cfg.set_value("prefs", "muted", muted)
	return cfg.save(path)


func load_data(path: String = SAVE_PATH) -> Error:
	var cfg: ConfigFile = ConfigFile.new()
	var err: Error = cfg.load(path)
	if err != OK:
		return err
	best_score = int(cfg.get_value("records", "best_score", 0))
	best_distance = float(cfg.get_value("records", "best_distance", 0.0))
	locale = I18nStrings.normalize_locale(str(cfg.get_value("prefs", "locale", locale)))
	muted = bool(cfg.get_value("prefs", "muted", false))
	return OK


func _add_score(points: int) -> void:
	score += maxi(points, 0)
	if score > best_score:
		best_score = score
		is_new_best = true


func _set_state(new_state: GameState) -> void:
	if state == new_state:
		return
	state = new_state
	state_changed.emit(state)


func _emit_stats() -> void:
	stats_updated.emit(score, best_score, combo, current_speed, shields, boost_energy)
