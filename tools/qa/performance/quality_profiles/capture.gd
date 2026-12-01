extends "res://tools/qa/performance/pass_cost/capture.gd"

const Quality := preload("res://scripts/presentation/overworld_quality.gd")
const Version := preload("res://scripts/presentation/visual_version.gd")
const Water := preload("res://scripts/presentation/village_water_surface.gd")
const Native := preload("res://tools/qa/performance/quality_profiles/native_origin.gd")
const SCRIPT := "res://tools/qa/performance/quality_profiles/capture.gd"
const RAW_FILES := [
	"frames.csv", "trajectory.csv", "save-before.json", "save-after.json", "before.png", "after.png"
]

var _origin := {}


func _task_id() -> String:
	return "VPERF-010"


func _profiles() -> Array:
	return ["standard", "low", "high", "fallback"]


func _start() -> void:
	_origin = Native.read(SCRIPT, omitted, seconds)
	if _origin.is_empty() or route_only:
		push_error("VPERF-010 requires exact native origin and a real display")
		quit(2)
		return
	await super._start()


## Runs after the timestamp boundary and after the base class writes every raw input.
func _write(name: String, content: String) -> void:
	if name == "run.json" and error.is_empty():
		var metadata: Dictionary = JSON.parse_string(content)
		metadata["native_origin"] = Native.record(_origin, profile, output, RAW_FILES)
		content = JSON.stringify(metadata) + "\n"
	super._write(name, content)


## Apply after ordinary scene startup and before the inherited warmup.
func _configure_lighting() -> void:
	Quality.apply(game, omitted)


## Observe the effective settings at each inherited native boundary.
func _conditions() -> Dictionary:
	var result := super._conditions()
	var surface := game.get_node_or_null("WorldBackground/WaterSurface/Ripples") as Water
	result["quality"] = {
		"requested": omitted,
		"lighting": str(Light.profile(game)),
		"decorative_lighting": Light.decorative_enabled(game),
		"water_surface": surface._quality if surface != null else "",
		"water_shader": surface != null and surface.material is ShaderMaterial,
		"wind_allowed": Wind.allowed(game),
		"visual_overhaul": Version.enabled(game),
		"rendering_method": RenderingServer.get_current_rendering_method(),
	}
	return result


func _pass_matches(conditions: Dictionary) -> bool:
	var actual: Dictionary = conditions["quality"]
	var light := "off" if omitted == "fallback" else omitted
	var water := "normal"
	if omitted == "low":
		water = "low"
	elif omitted == "fallback":
		water = "static"
	var decorated := omitted in ["standard", "high"]
	return (
		actual["requested"] == omitted
		and actual["lighting"] == light
		and actual["water_surface"] == water
		and actual["water_shader"] == (water != "static")
		and actual["decorative_lighting"] == decorated
		and actual["wind_allowed"] == decorated
		and actual["visual_overhaul"] == true
		and actual["rendering_method"] == "gl_compatibility"
		and conditions["water"] == true
		and conditions["shadows"] == true
		and conditions["ui"] == true
	)
