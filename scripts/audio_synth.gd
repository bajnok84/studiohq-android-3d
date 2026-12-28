class_name AudioSynth
extends Node
## Procedural 16-bit PCM AudioStreamWAV SFX synthesizer (100% commercial-safe, zero files).

const SAMPLE_RATE: int = 22050
const PLAYER_POOL_SIZE: int = 6

var muted: bool = false

var _players: Array[AudioStreamPlayer] = []
var _next_player_idx: int = 0
var _pickup_base_wav: AudioStreamWAV
var _boost_wav: AudioStreamWAV
var _hit_wav: AudioStreamWAV
var _click_wav: AudioStreamWAV


func _ready() -> void:
	_build_streams()
	_ensure_player_pool()


func set_muted(value: bool) -> void:
	muted = value


func is_muted() -> bool:
	return muted


func toggle_mute() -> bool:
	muted = not muted
	return muted


func play_pickup(combo: int = 1) -> void:
	var pitch_step: float = 1.0 + clampf(float(combo - 1) * 0.06, 0.0, 0.55)
	_play_stream(_pickup_base_wav, -6.0, pitch_step)


func play_boost() -> void:
	_play_stream(_boost_wav, -4.5, 1.0)


func play_hit() -> void:
	_play_stream(_hit_wav, -3.0, 1.0)


func play_ui_click() -> void:
	_play_stream(_click_wav, -8.0, 1.0)


func _ensure_player_pool() -> void:
	if not _players.is_empty():
		return
	for i in range(PLAYER_POOL_SIZE):
		var player: AudioStreamPlayer = AudioStreamPlayer.new()
		player.name = "SfxPlayer_%d" % i
		add_child(player)
		_players.append(player)


func _play_stream(stream: AudioStreamWAV, volume_db: float, pitch_scale: float) -> void:
	if muted or stream == null or not is_inside_tree():
		return
	_ensure_player_pool()
	if _players.is_empty():
		return
	var player: AudioStreamPlayer = _players[_next_player_idx]
	_next_player_idx = (_next_player_idx + 1) % _players.size()
	player.stream = stream
	player.volume_db = volume_db
	player.pitch_scale = pitch_scale
	player.play()


func _build_streams() -> void:
	if _pickup_base_wav != null:
		return
	_pickup_base_wav = _generate_chime_wav(0.18, 660.0, 1180.0)
	_boost_wav = _generate_whoosh_wav(0.42, 220.0, 1040.0)
	_hit_wav = _generate_impact_wav(0.24, 150.0, 48.0)
	_click_wav = _generate_click_wav(0.05, 920.0)


func _make_wav_from_samples(samples: PackedFloat32Array) -> AudioStreamWAV:
	var pcm: PackedByteArray = PackedByteArray()
	pcm.resize(samples.size() * 2)
	for i in range(samples.size()):
		var clamped: float = clampf(samples[i], -1.0, 1.0)
		var val: int = int(round(clamped * 32767.0))
		pcm[i * 2] = val & 0xFF
		pcm[i * 2 + 1] = (val >> 8) & 0xFF
	var wav: AudioStreamWAV = AudioStreamWAV.new()
	wav.format = AudioStreamWAV.FORMAT_16_BITS
	wav.mix_rate = SAMPLE_RATE
	wav.stereo = false
	wav.data = pcm
	return wav


func _generate_chime_wav(duration: float, freq_a: float, freq_b: float) -> AudioStreamWAV:
	var count: int = int(duration * float(SAMPLE_RATE))
	var buf: PackedFloat32Array = PackedFloat32Array()
	buf.resize(count)
	var phase_a: float = 0.0
	var phase_b: float = 0.0
	var inv_rate: float = 1.0 / float(SAMPLE_RATE)
	for i in range(count):
		var t: float = float(i) / float(maxi(count - 1, 1))
		var freq: float = lerpf(freq_a, freq_b, minf(t * 1.4, 1.0))
		phase_a += TAU * freq * inv_rate
		phase_b += TAU * (freq * 1.5) * inv_rate
		var attack: float = minf(t * 25.0, 1.0)
		var decay: float = pow(1.0 - t, 1.8)
		var wave: float = (sin(phase_a) * 0.65 + sin(phase_b) * 0.35) * attack * decay
		buf[i] = wave * 0.65
	return _make_wav_from_samples(buf)


func _generate_whoosh_wav(duration: float, start_freq: float, end_freq: float) -> AudioStreamWAV:
	var count: int = int(duration * float(SAMPLE_RATE))
	var buf: PackedFloat32Array = PackedFloat32Array()
	buf.resize(count)
	var phase: float = 0.0
	var inv_rate: float = 1.0 / float(SAMPLE_RATE)
	var rng: RandomNumberGenerator = RandomNumberGenerator.new()
	rng.seed = 4072
	var smooth_noise: float = 0.0
	for i in range(count):
		var t: float = float(i) / float(maxi(count - 1, 1))
		var freq: float = lerpf(start_freq, end_freq, t * t)
		phase += TAU * freq * inv_rate
		smooth_noise = lerpf(smooth_noise, rng.randf_range(-1.0, 1.0), 0.18)
		var env: float = sin(t * PI)
		var tone: float = sin(phase) * 0.55 + sin(phase * 2.0) * 0.20
		buf[i] = (tone + smooth_noise * 0.35) * env * 0.6
	return _make_wav_from_samples(buf)


func _generate_impact_wav(duration: float, start_freq: float, end_freq: float) -> AudioStreamWAV:
	var count: int = int(duration * float(SAMPLE_RATE))
	var buf: PackedFloat32Array = PackedFloat32Array()
	buf.resize(count)
	var phase: float = 0.0
	var inv_rate: float = 1.0 / float(SAMPLE_RATE)
	var rng: RandomNumberGenerator = RandomNumberGenerator.new()
	rng.seed = 9091
	for i in range(count):
		var t: float = float(i) / float(maxi(count - 1, 1))
		var freq: float = lerpf(start_freq, end_freq, pow(t, 0.5))
		phase += TAU * freq * inv_rate
		var env: float = pow(1.0 - t, 2.2)
		var noise: float = rng.randf_range(-1.0, 1.0) * pow(1.0 - t, 3.5) * 0.45
		buf[i] = (sin(phase) * 0.8 + noise) * env * 0.75
	return _make_wav_from_samples(buf)


func _generate_click_wav(duration: float, freq: float) -> AudioStreamWAV:
	var count: int = int(duration * float(SAMPLE_RATE))
	var buf: PackedFloat32Array = PackedFloat32Array()
	buf.resize(count)
	var inv_rate: float = 1.0 / float(SAMPLE_RATE)
	for i in range(count):
		var t: float = float(i) / float(maxi(count - 1, 1))
		var env: float = pow(1.0 - t, 3.0)
		var s: float = sin(TAU * freq * float(i) * inv_rate)
		buf[i] = s * env * 0.5
	return _make_wav_from_samples(buf)
