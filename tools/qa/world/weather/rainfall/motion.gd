extends "res://tools/qa/world/moving_pilot/capture.gd"

const GameScript := preload("res://scripts/game.gd")
const WeatherClock := preload("res://scripts/presentation/weather_visual_clock.gd")
const WEST_START := Vector2(864, 600)
const SECONDS := 30


func _initialize() -> void:
	for arg: String in OS.get_cmdline_user_args():
		if arg.begins_with("--output="):
			output = arg.trim_prefix("--output=")
		elif arg.begins_with("--profile="):
			profile = arg.trim_prefix("--profile=")
		elif arg.begins_with("--mode="):
			mode = arg.trim_prefix("--mode=")
		elif arg == "--wide":
			size = Vector2i(1280, 720)
	if size == Vector2i.ZERO:
		size = Vector2i(1152, 648)
	if (
		OS.get_name() != "Linux"
		or DisplayServer.get_name() != "X11"
		or not output.is_absolute_path()
		or DirAccess.dir_exists_absolute(output)
		or FileAccess.file_exists(output)
		or not profile.begins_with("Codex-VWEATHER-002-")
		or OS.get_user_data_dir().get_file() != profile
		or mode not in ["baseline", "candidate"]
	):
		quit(2)
		return
	_run.call_deferred()


func _run() -> void:
	if DirAccess.make_dir_recursive_absolute(output.path_join("frames")) != OK:
		quit(2)
		return
	root.mode = Window.MODE_WINDOWED
	root.size = size
	root.title = "VWEATHER-002 | rain in motion · " + mode
	root.show()
	root.grab_focus()
	DisplayServer.window_set_vsync_mode(DisplayServer.VSYNC_DISABLED)
	var route_game := Points.create_game() as GameScript
	game = route_game
	root.add_child(game)
	current_scene = game
	var points: Array = Points.registry()["points"]
	var first_point: Dictionary = points[0]
	var start := first_point.duplicate()
	start.player = Points.pair(WEST_START)
	start.day = 3
	start.minutes = 720.0
	Points.configure(game, start)
	route_game.slime_alive = false
	route_game.settings_state.reduced_motion = false
	route_game.settings_state.vsync_enabled = false
	WorldProjection.set_reference_zoom(game, 1.2)
	route_game.update_camera()
	Pose.reset(game)
	await _settle()
	_require(route_game.is_position_walkable(WEST_START), "blocked rain route start")
	await _hold("idle", HZ)
	if not await _route():
		_write()
		return
	await _hold("end", maxi(0, SECONDS * HZ - tick))
	_require(tick >= SECONDS * HZ, "rain route shorter than 30 simulated seconds")
	_write()


## Ведёт через оба моста по дороге, обходя кучу хлама у северного поворота.
func _route() -> bool:
	var waypoints := {
		"left": Vector2(810, 600),
		"right": WEST_START,
		"north-bridge-approach": Vector2(864, 552),
		"north-bridge-cross": Vector2(864, 360),
		"square-turn": Vector2(1128, 360),
		"square-approach-north": Vector2(1128, 528),
		"square-approach": Vector2(1128, 744),
		"square": Vector2(1320, 744),
		"diagonal": Vector2(1572, 768),
		"lower-bridge-approach": Vector2(1588, 840),
		"lower-bridge-cross": Vector2(1588, 1080),
	}
	for label: String in waypoints:
		if label == "north-bridge-approach":
			await _zoom(1.0)
		if label == "square-turn":
			await _zoom(1.2)
		var target: Vector2 = waypoints[label]
		if not await _walk_outside(label, target):
			return false
	return true


func _zoom(amount: float) -> void:
	_require(WorldProjection.set_reference_zoom(game, amount), "camera zoom rejected")
	var route_game := game as GameScript
	route_game.update_camera()
	Pose.reset(game)
	await _hold("zoom", 9)


func _frame(label: String) -> void:
	var previous := rows.size()
	await super._frame(label)
	if rows.size() == previous + 1:
		var row: Dictionary = rows[-1]
		row["weather_seconds"] = WeatherClock.seconds(game)
		var route_game := game as GameScript
		row["weather"] = route_game.WorldEventSystem.weather(route_game)
		_require(root.has_focus(), "native rain window lost focus")


func _write() -> void:
	var manifest := FileAccess.open(output.path_join("capture.json"), FileAccess.WRITE)
	if manifest == null:
		quit(2)
		return
	(
		manifest
		. store_string(
			(
				(
					JSON
					. stringify(
						{
							"schema": 1,
							"task": "VWEATHER-002",
							"pass": "motion",
							"variant": mode,
							"profile": profile,
							"display": DisplayServer.get_name(),
							"rendering_method": RenderingServer.get_current_rendering_method(),
							"adapter": RenderingServer.get_video_adapter_name(),
							"engine": Engine.get_version_info().string,
							"window": Points.pair(size),
							"physics_hz": HZ,
							"video_hz": float(HZ) / FRAME_TICKS,
							"ticks": tick,
							"frames": rows,
							"errors": errors,
						}
					)
				)
				+ "\n"
			)
		)
	)
	quit(0 if errors.is_empty() else 1)
