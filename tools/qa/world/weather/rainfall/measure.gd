extends "res://tools/qa/performance/pass_cost/capture.gd"

const GameScript := preload("res://scripts/game.gd")
const Rain := preload("res://scripts/presentation/rain_streaks.gd")

var source_revision := ""


func _initialize() -> void:
	source_revision = OS.get_environment("FARM_QA_SOURCE_REVISION")
	if (
		OS.get_name() != "Linux"
		or DisplayServer.get_name() != "X11"
		or RegEx.create_from_string("^[a-f0-9]{40}$").search(source_revision) == null
	):
		quit(2)
		return
	super._initialize()


func _task_id() -> String:
	return "VWEATHER-002"


func _profiles() -> Array:
	return ["off", "standard", "low"]


## Points.configure готовит тот же маршрут; дождевой день устанавливается ещё на прогреве.
func _configure_profile() -> void:
	game.set_meta(Rain.QUALITY, StringName(omitted))
	RenderingServer.frame_post_draw.connect(_rainy_start, CONNECT_ONE_SHOT)


func _rainy_start() -> void:
	var rain_game := game as GameScript
	rain_game.day = 3
	rain_game.game_minutes = 660.0
	rain_game.state.world.weather_day = 0
	rain_game.sync_background_environment()


func _conditions() -> Dictionary:
	var conditions := super._conditions()
	conditions["source_revision"] = source_revision
	conditions["streak_profile"] = Rain.profile(game)
	conditions["world_zoom"] = WorldProjection.zoom(game)
	var rain_game := game as GameScript
	conditions["reduced_motion"] = rain_game.settings_state.reduced_motion
	return conditions


func _pass_matches(conditions: Dictionary) -> bool:
	return (
		super._pass_matches(conditions)
		and conditions["weather"] == "rain"
		and conditions["streak_profile"] == omitted
		and conditions["world_zoom"] == 1.2
		and not conditions["reduced_motion"]
	)
