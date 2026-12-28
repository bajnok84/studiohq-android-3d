class_name HudController
extends Control
## Anti-toy architectural mobile HUD, overlays, safe-area padding, and HU/EN localization.

signal play_pressed
signal retry_pressed
signal pause_pressed
signal resume_pressed
signal boost_pressed
signal language_toggled
signal mute_toggled
signal title_pressed

## Grounded architectural sRGB 30-240 neutral slate, steel, limestone, and signal amber palette.
const SIGNAL_AMBER: Color = Color("#C78A3B")
const OXIDE_RUST: Color = Color("#A8543A")
const LIMESTONE_INK: Color = Color("#DCDAD4")
const STEEL_ACCENT: Color = Color("#5F8796")
const ANODIZED_SLATE: Color = Color("#262C33")
const CONCRETE_BORDER: Color = Color("#5A636E")

const BASE_MARGIN: int = 24
const MIN_TOUCH_TARGET_PX: float = 48.0
const SHIELD_PIP_COUNT: int = 3

var _safe_margin: MarginContainer
var _hud_layer: Control
var _title_overlay: Control
var _pause_overlay: Control
var _gameover_overlay: Control

var _score_title_lbl: Label
var _score_val_lbl: Label
var _best_val_lbl: Label
var _combo_badge: PanelContainer
var _combo_lbl: Label
var _speed_lbl: Label
var _shield_pips: Array[Panel] = []
var _pause_btn: Button
var _fps_btn: Button
var _boost_btn: Button
var _boost_bar: ProgressBar
var _hint_panel: PanelContainer
var _hint_lbl: Label

var _title_main_lbl: Label
var _title_sub_lbl: Label
var _title_best_lbl: Label
var _play_btn: Button
var _title_lang_btn: Button
var _title_mute_btn: Button

var _pause_title_lbl: Label
var _resume_btn: Button
var _pause_retry_btn: Button
var _pause_lang_btn: Button
var _pause_mute_btn: Button

var _go_title_lbl: Label
var _go_new_best_lbl: Label
var _go_score_lbl: Label
var _go_best_lbl: Label
var _go_dist_lbl: Label
var _retry_btn: Button
var _menu_btn: Button

var _perf_expanded: bool = false
var _perf_accum: float = 0.0
var _hint_timer: float = 0.0
var _is_muted: bool = false
var _boost_ready_state: bool = false
var _boost_active_state: bool = false
var _cached_score: int = 0
var _cached_best: int = 0
var _cached_dist: float = 0.0
var _cached_new_best: bool = false
var _built: bool = false


func _ready() -> void:
	set_anchors_preset(PRESET_FULL_RECT)
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	I18nStrings.register_translations()
	_build_ui_if_needed()
	_apply_safe_area()
	if get_viewport() != null:
		get_viewport().size_changed.connect(_apply_safe_area)
	refresh_localization()
	apply_game_state(GameManager.GameState.TITLE)


func _process(delta: float) -> void:
	_perf_accum += delta
	if _perf_accum >= 0.35:
		_perf_accum = 0.0
		_update_perf_chip()
	if _hint_panel != null and _hint_panel.visible and _hint_timer > 0.0:
		_hint_timer -= delta
		if _hint_timer <= 1.0:
			_hint_panel.modulate.a = clampf(_hint_timer, 0.0, 1.0)
		if _hint_timer <= 0.0:
			_hint_panel.visible = false


static func compute_safe_area_margins(
	safe_rect: Rect2i,
	win_size: Vector2i,
	viewport_size: Vector2,
) -> Dictionary:
	var scale: Vector2 = Vector2.ONE
	if win_size.x > 0 and win_size.y > 0 and viewport_size.x > 0.0 and viewport_size.y > 0.0:
		scale = Vector2(
			viewport_size.x / float(win_size.x),
			viewport_size.y / float(win_size.y),
		)

	if safe_rect.size.x <= 0 or safe_rect.size.y <= 0 or win_size.x <= 0 or win_size.y <= 0:
		return {
			"left": BASE_MARGIN,
			"top": BASE_MARGIN,
			"right": BASE_MARGIN,
			"bottom": BASE_MARGIN,
			"scale": scale,
		}

	var left_px: int = maxi(safe_rect.position.x, 0)
	var top_px: int = maxi(safe_rect.position.y, 0)
	var right_px: int = maxi(win_size.x - (safe_rect.position.x + safe_rect.size.x), 0)
	var bottom_px: int = maxi(win_size.y - (safe_rect.position.y + safe_rect.size.y), 0)

	return {
		"left": BASE_MARGIN + int(round(float(left_px) * scale.x)),
		"top": BASE_MARGIN + int(round(float(top_px) * scale.y)),
		"right": BASE_MARGIN + int(round(float(right_px) * scale.x)),
		"bottom": BASE_MARGIN + int(round(float(bottom_px) * scale.y)),
		"scale": scale,
	}


func apply_game_state(state: GameManager.GameState) -> void:
	_build_ui_if_needed()
	var playing: bool = state == GameManager.GameState.PLAYING
	var paused: bool = state == GameManager.GameState.PAUSED
	var over: bool = state == GameManager.GameState.GAME_OVER
	var title: bool = state == GameManager.GameState.TITLE

	_hud_layer.visible = playing or paused
	_title_overlay.visible = title
	_pause_overlay.visible = paused
	_gameover_overlay.visible = over

	if playing:
		_hint_timer = 5.0
		_hint_panel.visible = true
		_hint_panel.modulate.a = 1.0
	if over:
		_update_gameover_summary()
	if title:
		_update_title_best()


func update_stats(
	score: int,
	best_score: int,
	combo: int,
	speed_kmh: int,
	shields: int,
	boost_energy: float,
	boost_active: bool,
	distance: float,
	new_best: bool,
) -> void:
	_build_ui_if_needed()
	_cached_score = score
	_cached_best = best_score
	_cached_dist = distance
	_cached_new_best = new_best
	_boost_active_state = boost_active
	_boost_ready_state = boost_energy >= GameManager.MAX_BOOST_ENERGY and not boost_active

	_score_val_lbl.text = str(score)
	_best_val_lbl.text = "%s %d" % [I18nStrings.translate_key("best"), best_score]
	_speed_lbl.text = "%d km/h" % speed_kmh

	_combo_badge.visible = combo > 1
	_combo_lbl.text = "%s x%d" % [I18nStrings.translate_key("combo"), combo]

	for i in range(_shield_pips.size()):
		var active_pip: bool = i < shields
		var fill: Color = STEEL_ACCENT if active_pip else Color(ANODIZED_SLATE, 0.88)
		var border: Color = LIMESTONE_INK if active_pip else Color(CONCRETE_BORDER, 0.72)
		_shield_pips[i].add_theme_stylebox_override("panel", _make_box(fill, border, 2, 3))

	_boost_bar.value = 100.0 if boost_active else clampf(boost_energy, 0.0, 100.0)
	_update_boost_button_visual()
	_update_title_best()


func set_muted_display(muted: bool) -> void:
	_is_muted = muted
	refresh_localization()


func refresh_localization() -> void:
	_build_ui_if_needed()
	_score_title_lbl.text = I18nStrings.translate_key("score")
	_best_val_lbl.text = "%s %d" % [I18nStrings.translate_key("best"), _cached_best]
	_hint_lbl.text = I18nStrings.translate_key("hint_drag")
	_title_main_lbl.text = I18nStrings.translate_key("title")
	_title_sub_lbl.text = I18nStrings.translate_key("subtitle")
	_play_btn.text = I18nStrings.translate_key("play")
	_title_lang_btn.text = I18nStrings.translate_key("lang_label")
	_pause_lang_btn.text = I18nStrings.translate_key("lang_label")
	var mute_key: String = "sound_off" if _is_muted else "sound_on"
	_title_mute_btn.text = I18nStrings.translate_key(mute_key)
	_pause_mute_btn.text = I18nStrings.translate_key(mute_key)

	_pause_title_lbl.text = I18nStrings.translate_key("pause")
	_resume_btn.text = I18nStrings.translate_key("resume")
	_pause_retry_btn.text = I18nStrings.translate_key("retry")

	_go_title_lbl.text = I18nStrings.translate_key("game_over")
	_go_new_best_lbl.text = I18nStrings.translate_key("new_best")
	_retry_btn.text = I18nStrings.translate_key("retry")
	_menu_btn.text = I18nStrings.translate_key("menu")
	_update_boost_button_visual()
	_update_title_best()
	_update_gameover_summary()
	_update_perf_chip()


func _update_title_best() -> void:
	if _title_best_lbl != null:
		_title_best_lbl.text = "%s: %d" % [I18nStrings.translate_key("best"), _cached_best]


func _update_gameover_summary() -> void:
	if _go_score_lbl == null:
		return
	_go_new_best_lbl.visible = _cached_new_best and _cached_score > 0
	_go_score_lbl.text = "%s: %d" % [I18nStrings.translate_key("score"), _cached_score]
	_go_best_lbl.text = "%s: %d" % [I18nStrings.translate_key("best"), _cached_best]
	_go_dist_lbl.text = (
		"%s: %d m"
		% [
			I18nStrings.translate_key("distance"),
			int(round(_cached_dist)),
		]
	)


func _update_boost_button_visual() -> void:
	if _boost_btn == null:
		return
	if _boost_active_state:
		_boost_btn.text = I18nStrings.translate_key("boost_active")
		_style_button(_boost_btn, SIGNAL_AMBER, ANODIZED_SLATE, LIMESTONE_INK)
		_boost_btn.disabled = true
	elif _boost_ready_state:
		_boost_btn.text = I18nStrings.translate_key("boost_ready")
		_style_button(_boost_btn, STEEL_ACCENT, ANODIZED_SLATE, SIGNAL_AMBER)
		_boost_btn.disabled = false
	else:
		var pct: int = int(round(_boost_bar.value))
		_boost_btn.text = "%s %d%%" % [I18nStrings.translate_key("boost_charge"), pct]
		_style_button(_boost_btn, Color(ANODIZED_SLATE, 0.9), LIMESTONE_INK, CONCRETE_BORDER)
		_boost_btn.disabled = true


func _update_perf_chip() -> void:
	if _fps_btn == null:
		return
	var fps: int = int(Engine.get_frames_per_second())
	var label: String = I18nStrings.translate_key("fps_label")
	if _perf_expanded:
		var draws: int = int(
			RenderingServer.get_rendering_info(
				RenderingServer.RENDERING_INFO_TOTAL_DRAW_CALLS_IN_FRAME
			)
		)
		_fps_btn.text = "%s %d | DC %d" % [label, fps, draws]
	else:
		_fps_btn.text = "%s %d" % [label, fps]


func _apply_safe_area() -> void:
	if _safe_margin == null:
		return
	var safe: Rect2i = DisplayServer.get_display_safe_area()
	var win_size: Vector2i = DisplayServer.window_get_size()
	var viewport_size: Vector2 = Vector2(1080.0, 1920.0)
	var vp: Viewport = get_viewport()
	if vp != null:
		viewport_size = vp.get_visible_rect().size
	var margins: Dictionary = compute_safe_area_margins(safe, win_size, viewport_size)
	_safe_margin.add_theme_constant_override("margin_top", int(margins["top"]))
	_safe_margin.add_theme_constant_override("margin_bottom", int(margins["bottom"]))
	_safe_margin.add_theme_constant_override("margin_left", int(margins["left"]))
	_safe_margin.add_theme_constant_override("margin_right", int(margins["right"]))


func _build_ui_if_needed() -> void:
	if _built:
		return
	_built = true
	_safe_margin = get_node_or_null("SafeMargin") as MarginContainer
	if _safe_margin == null:
		_safe_margin = MarginContainer.new()
		_safe_margin.name = "SafeMargin"
		_safe_margin.set_anchors_preset(PRESET_FULL_RECT)
		_safe_margin.mouse_filter = Control.MOUSE_FILTER_IGNORE
		add_child(_safe_margin)

	var root_stack: Control = Control.new()
	root_stack.name = "RootStack"
	root_stack.set_anchors_preset(PRESET_FULL_RECT)
	root_stack.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_safe_margin.add_child(root_stack)

	_build_hud_layer(root_stack)
	_build_title_overlay(root_stack)
	_build_pause_overlay(root_stack)
	_build_gameover_overlay(root_stack)


func _build_hud_layer(parent: Control) -> void:
	_hud_layer = Control.new()
	_hud_layer.name = "HudLayer"
	_hud_layer.set_anchors_preset(PRESET_FULL_RECT)
	_hud_layer.mouse_filter = Control.MOUSE_FILTER_IGNORE
	parent.add_child(_hud_layer)

	var vbox: VBoxContainer = VBoxContainer.new()
	vbox.set_anchors_preset(PRESET_FULL_RECT)
	vbox.mouse_filter = Control.MOUSE_FILTER_IGNORE
	vbox.add_theme_constant_override("separation", 14)
	_hud_layer.add_child(vbox)

	var top_bar: HBoxContainer = HBoxContainer.new()
	top_bar.mouse_filter = Control.MOUSE_FILTER_IGNORE
	top_bar.add_theme_constant_override("separation", 12)
	vbox.add_child(top_bar)

	var score_card: PanelContainer = _make_card(Color(ANODIZED_SLATE, 0.9), SIGNAL_AMBER, 2, 6)
	score_card.custom_minimum_size = Vector2(280.0, 0.0)
	top_bar.add_child(score_card)
	var sc_box: VBoxContainer = VBoxContainer.new()
	sc_box.add_theme_constant_override("separation", 2)
	score_card.add_child(sc_box)
	_score_title_lbl = _make_label("SCORE", 18, SIGNAL_AMBER)
	_score_val_lbl = _make_label("0", 44, LIMESTONE_INK)
	_best_val_lbl = _make_label("BEST 0", 18, Color(LIMESTONE_INK, 0.78))
	sc_box.add_child(_score_title_lbl)
	sc_box.add_child(_score_val_lbl)
	sc_box.add_child(_best_val_lbl)

	var spacer: Control = Control.new()
	spacer.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	spacer.mouse_filter = Control.MOUSE_FILTER_IGNORE
	top_bar.add_child(spacer)

	var right_col: VBoxContainer = VBoxContainer.new()
	right_col.add_theme_constant_override("separation", 10)
	right_col.mouse_filter = Control.MOUSE_FILTER_IGNORE
	top_bar.add_child(right_col)

	var right_top: HBoxContainer = HBoxContainer.new()
	right_top.alignment = BoxContainer.ALIGNMENT_END
	right_top.add_theme_constant_override("separation", 10)
	right_col.add_child(right_top)

	var speed_card: PanelContainer = _make_card(Color(ANODIZED_SLATE, 0.9), STEEL_ACCENT, 2, 6)
	_speed_lbl = _make_label("86 km/h", 24, LIMESTONE_INK)
	speed_card.add_child(_speed_lbl)
	right_top.add_child(speed_card)

	_pause_btn = Button.new()
	_pause_btn.name = "PauseButton"
	_pause_btn.text = "||"
	_pause_btn.custom_minimum_size = Vector2(72.0, 64.0)
	_pause_btn.add_theme_font_size_override("font_size", 26)
	_style_button(_pause_btn, Color(ANODIZED_SLATE, 0.94), LIMESTONE_INK, SIGNAL_AMBER)
	_pause_btn.pressed.connect(func() -> void: pause_pressed.emit())
	right_top.add_child(_pause_btn)

	var shield_row: HBoxContainer = HBoxContainer.new()
	shield_row.alignment = BoxContainer.ALIGNMENT_END
	shield_row.add_theme_constant_override("separation", 8)
	right_col.add_child(shield_row)
	_shield_pips.clear()
	for i in range(SHIELD_PIP_COUNT):
		var pip: Panel = Panel.new()
		pip.custom_minimum_size = Vector2(44.0, 16.0)
		pip.add_theme_stylebox_override("panel", _make_box(STEEL_ACCENT, LIMESTONE_INK, 2, 3))
		shield_row.add_child(pip)
		_shield_pips.append(pip)

	_fps_btn = Button.new()
	_fps_btn.name = "FpsChipButton"
	_fps_btn.text = "FPS 60"
	_fps_btn.custom_minimum_size = Vector2(148.0, 48.0)
	_fps_btn.size_flags_horizontal = Control.SIZE_SHRINK_END
	_fps_btn.add_theme_font_size_override("font_size", 18)
	_style_button(
		_fps_btn, Color(ANODIZED_SLATE, 0.85), Color(LIMESTONE_INK, 0.92), CONCRETE_BORDER
	)
	_fps_btn.pressed.connect(_on_fps_chip_pressed)
	right_col.add_child(_fps_btn)

	_combo_badge = _make_card(SIGNAL_AMBER, LIMESTONE_INK, 2, 6)
	_combo_badge.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	_combo_badge.visible = false
	_combo_lbl = _make_label("COMBO x2", 24, ANODIZED_SLATE)
	_combo_badge.add_child(_combo_lbl)
	vbox.add_child(_combo_badge)

	var mid_spacer: Control = Control.new()
	mid_spacer.size_flags_vertical = Control.SIZE_EXPAND_FILL
	mid_spacer.mouse_filter = Control.MOUSE_FILTER_IGNORE
	vbox.add_child(mid_spacer)

	var bottom_row: HBoxContainer = HBoxContainer.new()
	bottom_row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	bottom_row.add_theme_constant_override("separation", 16)
	vbox.add_child(bottom_row)

	_hint_panel = _make_card(Color(ANODIZED_SLATE, 0.88), CONCRETE_BORDER, 2, 6)
	_hint_panel.size_flags_vertical = Control.SIZE_SHRINK_END
	_hint_lbl = _make_label("DRAG TO STEER", 18, LIMESTONE_INK)
	_hint_panel.add_child(_hint_lbl)
	bottom_row.add_child(_hint_panel)

	var bot_spacer: Control = Control.new()
	bot_spacer.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	bot_spacer.mouse_filter = Control.MOUSE_FILTER_IGNORE
	bottom_row.add_child(bot_spacer)

	var boost_col: VBoxContainer = VBoxContainer.new()
	boost_col.add_theme_constant_override("separation", 8)
	bottom_row.add_child(boost_col)

	_boost_bar = ProgressBar.new()
	_boost_bar.min_value = 0.0
	_boost_bar.max_value = 100.0
	_boost_bar.value = 0.0
	_boost_bar.show_percentage = false
	_boost_bar.custom_minimum_size = Vector2(248.0, 18.0)
	_boost_bar.add_theme_stylebox_override(
		"background", _make_box(Color(ANODIZED_SLATE, 0.92), CONCRETE_BORDER, 2, 4)
	)
	_boost_bar.add_theme_stylebox_override("fill", _make_box(STEEL_ACCENT, SIGNAL_AMBER, 0, 3))
	boost_col.add_child(_boost_bar)

	_boost_btn = Button.new()
	_boost_btn.name = "BoostButton"
	_boost_btn.text = "BOOST 0%"
	_boost_btn.custom_minimum_size = Vector2(248.0, 84.0)
	_boost_btn.add_theme_font_size_override("font_size", 24)
	_style_button(_boost_btn, Color(ANODIZED_SLATE, 0.9), LIMESTONE_INK, CONCRETE_BORDER)
	_boost_btn.pressed.connect(func() -> void: boost_pressed.emit())
	boost_col.add_child(_boost_btn)


func _build_title_overlay(parent: Control) -> void:
	_title_overlay = _make_modal_center("TitleOverlay")
	parent.add_child(_title_overlay)

	var card: PanelContainer = _make_card(Color(ANODIZED_SLATE, 0.94), CONCRETE_BORDER, 2, 8)
	card.custom_minimum_size = Vector2(680.0, 0.0)
	_title_overlay.add_child(card)

	var box: VBoxContainer = VBoxContainer.new()
	box.add_theme_constant_override("separation", 20)
	card.add_child(box)

	var accent_bar: ColorRect = ColorRect.new()
	accent_bar.color = SIGNAL_AMBER
	accent_bar.custom_minimum_size = Vector2(0.0, 4.0)
	box.add_child(accent_bar)

	_title_main_lbl = _make_label("SOLAR DRIFT 3D", 50, LIMESTONE_INK)
	_title_main_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	box.add_child(_title_main_lbl)

	_title_sub_lbl = _make_label("1:1 METRIC PROVING GROUND", 22, SIGNAL_AMBER)
	_title_sub_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	box.add_child(_title_sub_lbl)

	_title_best_lbl = _make_label("BEST: 0", 24, STEEL_ACCENT)
	_title_best_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	box.add_child(_title_best_lbl)

	_play_btn = Button.new()
	_play_btn.name = "PlayButton"
	_play_btn.text = "PLAY"
	_play_btn.custom_minimum_size = Vector2(360.0, 88.0)
	_play_btn.add_theme_font_size_override("font_size", 32)
	_style_button(_play_btn, SIGNAL_AMBER, ANODIZED_SLATE, LIMESTONE_INK)
	_play_btn.pressed.connect(func() -> void: play_pressed.emit())
	box.add_child(_play_btn)

	var util_row: HBoxContainer = HBoxContainer.new()
	util_row.alignment = BoxContainer.ALIGNMENT_CENTER
	util_row.add_theme_constant_override("separation", 18)
	box.add_child(util_row)

	_title_lang_btn = Button.new()
	_title_lang_btn.name = "TitleLangButton"
	_title_lang_btn.text = "HU / EN"
	_title_lang_btn.custom_minimum_size = Vector2(210.0, 64.0)
	_title_lang_btn.add_theme_font_size_override("font_size", 22)
	_style_button(_title_lang_btn, CONCRETE_BORDER, LIMESTONE_INK, STEEL_ACCENT)
	_title_lang_btn.pressed.connect(func() -> void: language_toggled.emit())
	util_row.add_child(_title_lang_btn)

	_title_mute_btn = Button.new()
	_title_mute_btn.name = "TitleMuteButton"
	_title_mute_btn.text = "SFX: ON"
	_title_mute_btn.custom_minimum_size = Vector2(210.0, 64.0)
	_title_mute_btn.add_theme_font_size_override("font_size", 22)
	_style_button(_title_mute_btn, Color(ANODIZED_SLATE, 0.96), LIMESTONE_INK, CONCRETE_BORDER)
	_title_mute_btn.pressed.connect(func() -> void: mute_toggled.emit())
	util_row.add_child(_title_mute_btn)


func _build_pause_overlay(parent: Control) -> void:
	_pause_overlay = _make_modal_center("PauseOverlay")
	_pause_overlay.visible = false
	parent.add_child(_pause_overlay)

	var card: PanelContainer = _make_card(Color(ANODIZED_SLATE, 0.95), STEEL_ACCENT, 2, 8)
	card.custom_minimum_size = Vector2(580.0, 0.0)
	_pause_overlay.add_child(card)

	var box: VBoxContainer = VBoxContainer.new()
	box.add_theme_constant_override("separation", 18)
	card.add_child(box)

	_pause_title_lbl = _make_label("PAUSE", 42, SIGNAL_AMBER)
	_pause_title_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	box.add_child(_pause_title_lbl)

	_resume_btn = Button.new()
	_resume_btn.name = "ResumeButton"
	_resume_btn.text = "RESUME"
	_resume_btn.custom_minimum_size = Vector2(320.0, 78.0)
	_resume_btn.add_theme_font_size_override("font_size", 28)
	_style_button(_resume_btn, STEEL_ACCENT, ANODIZED_SLATE, LIMESTONE_INK)
	_resume_btn.pressed.connect(func() -> void: resume_pressed.emit())
	box.add_child(_resume_btn)

	_pause_retry_btn = Button.new()
	_pause_retry_btn.name = "PauseRetryButton"
	_pause_retry_btn.text = "RETRY"
	_pause_retry_btn.custom_minimum_size = Vector2(320.0, 68.0)
	_pause_retry_btn.add_theme_font_size_override("font_size", 26)
	_style_button(_pause_retry_btn, OXIDE_RUST, LIMESTONE_INK, SIGNAL_AMBER)
	_pause_retry_btn.pressed.connect(func() -> void: retry_pressed.emit())
	box.add_child(_pause_retry_btn)

	var util_row: HBoxContainer = HBoxContainer.new()
	util_row.alignment = BoxContainer.ALIGNMENT_CENTER
	util_row.add_theme_constant_override("separation", 16)
	box.add_child(util_row)

	_pause_lang_btn = Button.new()
	_pause_lang_btn.name = "PauseLangButton"
	_pause_lang_btn.custom_minimum_size = Vector2(190.0, 58.0)
	_pause_lang_btn.add_theme_font_size_override("font_size", 20)
	_style_button(_pause_lang_btn, CONCRETE_BORDER, LIMESTONE_INK, STEEL_ACCENT)
	_pause_lang_btn.pressed.connect(func() -> void: language_toggled.emit())
	util_row.add_child(_pause_lang_btn)

	_pause_mute_btn = Button.new()
	_pause_mute_btn.name = "PauseMuteButton"
	_pause_mute_btn.custom_minimum_size = Vector2(190.0, 58.0)
	_pause_mute_btn.add_theme_font_size_override("font_size", 20)
	_style_button(_pause_mute_btn, ANODIZED_SLATE, LIMESTONE_INK, CONCRETE_BORDER)
	_pause_mute_btn.pressed.connect(func() -> void: mute_toggled.emit())
	util_row.add_child(_pause_mute_btn)


func _build_gameover_overlay(parent: Control) -> void:
	_gameover_overlay = _make_modal_center("GameOverOverlay")
	_gameover_overlay.visible = false
	parent.add_child(_gameover_overlay)

	var card: PanelContainer = _make_card(Color(ANODIZED_SLATE, 0.95), OXIDE_RUST, 2, 8)
	card.custom_minimum_size = Vector2(640.0, 0.0)
	_gameover_overlay.add_child(card)

	var box: VBoxContainer = VBoxContainer.new()
	box.add_theme_constant_override("separation", 16)
	card.add_child(box)

	_go_title_lbl = _make_label("RUN COMPLETE", 42, OXIDE_RUST)
	_go_title_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	box.add_child(_go_title_lbl)

	_go_new_best_lbl = _make_label("NEW RECORD!", 26, SIGNAL_AMBER)
	_go_new_best_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_go_new_best_lbl.visible = false
	box.add_child(_go_new_best_lbl)

	_go_score_lbl = _make_label("SCORE: 0", 34, LIMESTONE_INK)
	_go_score_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	box.add_child(_go_score_lbl)

	_go_best_lbl = _make_label("BEST: 0", 26, SIGNAL_AMBER)
	_go_best_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	box.add_child(_go_best_lbl)

	_go_dist_lbl = _make_label("DIST: 0 m", 24, STEEL_ACCENT)
	_go_dist_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	box.add_child(_go_dist_lbl)

	_retry_btn = Button.new()
	_retry_btn.name = "RetryButton"
	_retry_btn.text = "RETRY"
	_retry_btn.custom_minimum_size = Vector2(340.0, 84.0)
	_retry_btn.add_theme_font_size_override("font_size", 32)
	_style_button(_retry_btn, SIGNAL_AMBER, ANODIZED_SLATE, LIMESTONE_INK)
	_retry_btn.pressed.connect(func() -> void: retry_pressed.emit())
	box.add_child(_retry_btn)

	_menu_btn = Button.new()
	_menu_btn.name = "MenuButton"
	_menu_btn.text = "TITLE"
	_menu_btn.custom_minimum_size = Vector2(240.0, 60.0)
	_menu_btn.add_theme_font_size_override("font_size", 22)
	_style_button(_menu_btn, CONCRETE_BORDER, LIMESTONE_INK, STEEL_ACCENT)
	_menu_btn.pressed.connect(func() -> void: title_pressed.emit())
	box.add_child(_menu_btn)


func _on_fps_chip_pressed() -> void:
	_perf_expanded = not _perf_expanded
	_update_perf_chip()


func _make_modal_center(node_name: String) -> CenterContainer:
	var center: CenterContainer = CenterContainer.new()
	center.name = node_name
	center.set_anchors_preset(PRESET_FULL_RECT)
	center.mouse_filter = Control.MOUSE_FILTER_STOP
	return center


func _make_card(
	bg_color: Color,
	border_color: Color,
	border_px: int,
	radius: int,
) -> PanelContainer:
	var panel: PanelContainer = PanelContainer.new()
	var style: StyleBoxFlat = _make_box(bg_color, border_color, border_px, radius)
	style.content_margin_left = 20
	style.content_margin_right = 20
	style.content_margin_top = 14
	style.content_margin_bottom = 14
	panel.add_theme_stylebox_override("panel", style)
	return panel


func _make_box(
	bg_color: Color,
	border_color: Color,
	border_px: int,
	radius: int,
) -> StyleBoxFlat:
	var sb: StyleBoxFlat = StyleBoxFlat.new()
	sb.bg_color = bg_color
	sb.border_color = border_color
	sb.set_border_width_all(border_px)
	sb.set_corner_radius_all(radius)
	return sb


func _style_button(
	btn: Button,
	bg_color: Color,
	text_color: Color,
	border_color: Color,
) -> void:
	var normal: StyleBoxFlat = _make_box(bg_color, border_color, 2, 6)
	normal.content_margin_left = 16
	normal.content_margin_right = 16
	normal.content_margin_top = 8
	normal.content_margin_bottom = 8
	var hover: StyleBoxFlat = _make_box(bg_color.lightened(0.08), border_color, 2, 6)
	hover.content_margin_left = 16
	hover.content_margin_right = 16
	hover.content_margin_top = 8
	hover.content_margin_bottom = 8
	var pressed_sb: StyleBoxFlat = _make_box(bg_color.darkened(0.12), SIGNAL_AMBER, 2, 6)
	pressed_sb.content_margin_left = 16
	pressed_sb.content_margin_right = 16
	pressed_sb.content_margin_top = 8
	pressed_sb.content_margin_bottom = 8
	var disabled_sb: StyleBoxFlat = _make_box(
		Color(bg_color, 0.55), Color(border_color, 0.45), 2, 6
	)
	disabled_sb.content_margin_left = 16
	disabled_sb.content_margin_right = 16
	disabled_sb.content_margin_top = 8
	disabled_sb.content_margin_bottom = 8

	btn.add_theme_stylebox_override("normal", normal)
	btn.add_theme_stylebox_override("hover", hover)
	btn.add_theme_stylebox_override("pressed", pressed_sb)
	btn.add_theme_stylebox_override("disabled", disabled_sb)
	btn.add_theme_stylebox_override("focus", hover)
	btn.add_theme_color_override("font_color", text_color)
	btn.add_theme_color_override("font_hover_color", text_color)
	btn.add_theme_color_override("font_pressed_color", text_color)
	btn.add_theme_color_override("font_disabled_color", Color(text_color, 0.65))


func _make_label(text_val: String, font_size: int, color_val: Color) -> Label:
	var lbl: Label = Label.new()
	lbl.text = text_val
	lbl.add_theme_font_size_override("font_size", font_size)
	lbl.add_theme_color_override("font_color", color_val)
	return lbl
