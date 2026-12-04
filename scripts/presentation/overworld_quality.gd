extends RefCounted

const Light := preload("res://scripts/presentation/lighting_quality.gd")
const Rain := preload("res://scripts/presentation/rain_streaks.gd")
const Water := preload("res://scripts/presentation/village_water_surface.gd")
const Wind := preload("res://scripts/presentation/foliage_wind.gd")

const SETTING := "rendering/visual_overhaul/quality"
const STANDARD := &"standard"
const LOW := &"low"
const HIGH := &"high"
const FALLBACK := &"fallback"
const PROFILES: Array[StringName] = [STANDARD, LOW, HIGH, FALLBACK]


## Применяет настройки света, воды, ветра и дождя. Флаг визуального отката остаётся отдельным.
static func apply(game: CanvasItem, value: Variant) -> void:
	var requested := StringName(str(value)) if value is String or value is StringName else STANDARD
	if requested not in PROFILES:
		requested = STANDARD
	var lighting := requested
	var water := "normal"
	var wind := "normal"
	match requested:
		LOW:
			water = "low"
			wind = "low"
		FALLBACK:
			lighting = Light.OFF
			water = "static"
			wind = "low"
	game.set_meta(Light.OVERWORLD_META, lighting)
	game.set_meta(Water.QUALITY, water)
	game.set_meta(Wind.QUALITY, wind)
	game.set_meta(Rain.OVERWORLD_META, Rain.LOW if requested == LOW else Rain.STANDARD)
	game.queue_redraw()
	var background := game.get_node_or_null("WorldBackground") as CanvasItem
	if background != null:
		background.queue_redraw()
