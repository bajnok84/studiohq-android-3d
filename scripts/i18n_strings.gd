class_name I18nStrings
extends RefCounted
## Programmatic Hungarian (hu) and English (en) TranslationServer registry for Solar Drift 3D.

const SUPPORTED_LOCALES: Array[String] = ["hu", "en"]

const STRINGS_HU: Dictionary = {
	"title": "SOLAR DRIFT 3D",
	"subtitle": "1:1 METRIKUS TESZTPÁLYA",
	"play": "INDÍTÁS",
	"retry": "ÚJRA",
	"pause": "SZÜNET",
	"resume": "FOLYTATÁS",
	"score": "PONT",
	"best": "REKORD",
	"combo": "KOMBÓ",
	"speed": "SEBESSÉG",
	"shield": "PAJZS",
	"boost_ready": "TURBÓ KÉSZ!",
	"boost_active": "HIPERTURBÓ",
	"boost_charge": "TURBÓ",
	"hint_drag": "HÚZD AZ UJJAD A KORMÁNYZÁSHOZ",
	"lang_label": "HU / EN",
	"game_over": "FUTAM VÉGE",
	"fps_label": "FPS",
	"distance": "TÁV",
	"sound_on": "HANG: BE",
	"sound_off": "HANG: KI",
	"new_best": "ÚJ REKORD!",
	"menu": "FŐMENÜ",
	"loading_shaders": "SHADEREK ELŐTÖLTÉSE...",
}

const STRINGS_EN: Dictionary = {
	"title": "SOLAR DRIFT 3D",
	"subtitle": "1:1 METRIC PROVING GROUND",
	"play": "PLAY",
	"retry": "RETRY",
	"pause": "PAUSE",
	"resume": "RESUME",
	"score": "SCORE",
	"best": "BEST",
	"combo": "COMBO",
	"speed": "SPEED",
	"shield": "SHIELD",
	"boost_ready": "BOOST READY!",
	"boost_active": "HYPER BOOST",
	"boost_charge": "BOOST",
	"hint_drag": "DRAG TO STEER • TAP BOOST",
	"lang_label": "EN / HU",
	"game_over": "RUN COMPLETE",
	"fps_label": "FPS",
	"distance": "DIST",
	"sound_on": "SFX: ON",
	"sound_off": "SFX: OFF",
	"new_best": "NEW RECORD!",
	"menu": "TITLE",
	"loading_shaders": "INITIALIZING SHADERS...",
}

static var _registered: bool = false


static func register_translations() -> void:
	if _registered:
		return
	_add_locale_table("hu", STRINGS_HU)
	_add_locale_table("en", STRINGS_EN)
	_registered = true


static func set_language(locale: String) -> String:
	register_translations()
	var normalized: String = normalize_locale(locale)
	TranslationServer.set_locale(normalized)
	return normalized


static func normalize_locale(locale: String) -> String:
	var lower: String = locale.strip_edges().to_lower()
	if lower.begins_with("en"):
		return "en"
	if lower.begins_with("hu"):
		return "hu"
	return "hu"


static func detect_default_locale() -> String:
	var os_lang: String = OS.get_locale_language().to_lower()
	if os_lang.begins_with("en"):
		return "en"
	return "hu"


static func get_current_locale() -> String:
	register_translations()
	return normalize_locale(TranslationServer.get_locale())


static func toggle_language() -> String:
	var current: String = get_current_locale()
	var next_locale: String = "en" if current == "hu" else "hu"
	return set_language(next_locale)


static func get_keys() -> PackedStringArray:
	var keys: PackedStringArray = PackedStringArray()
	for key_variant in STRINGS_EN.keys():
		keys.append(str(key_variant))
	return keys


static func translate_key(key: String) -> String:
	register_translations()
	return TranslationServer.translate(key)


static func _add_locale_table(locale_code: String, entries: Dictionary) -> void:
	var translation: Translation = Translation.new()
	translation.locale = locale_code
	for key_variant in entries.keys():
		var key_str: String = str(key_variant)
		var value_str: String = str(entries[key_variant])
		translation.add_message(key_str, value_str)
	TranslationServer.add_translation(translation)
