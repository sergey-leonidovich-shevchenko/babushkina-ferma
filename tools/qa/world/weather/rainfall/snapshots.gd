# The capture drives the same dynamically composed game used by VWEATHER-001.
@warning_ignore_start("unsafe_property_access", "unsafe_method_access", "unsafe_call_argument")
extends SceneTree

const Cases := preload("res://tools/qa/world/weather/scenarios.gd")
const Fixture := preload("res://tools/qa/world/weather/game.gd")
const Points := preload("res://tools/qa/camera/visual_camera_points.gd")
const Clock := preload("res://scripts/presentation/weather_visual_clock.gd")
const PLACES := {
	"plaza": Vector2(1320, 744),
	"grass": Vector2(1776, 780),
	"water": Vector2(1668, 780),
	"facade": Vector2(1320, 600),
}
const LIGHT := {"day": 720.0, "dusk": 1140.0, "night": 1320.0}
const PROFILE := &"rain_streak_quality"

var output := ""
var profile := ""
var variant := ""
var size := Vector2i(1152, 648)
var frames: Dictionary = {}
var failures: Array[String] = []


func _initialize() -> void:
	for arg: String in OS.get_cmdline_user_args():
		if arg.begins_with("--output="):
			output = arg.trim_prefix("--output=")
		elif arg.begins_with("--profile="):
			profile = arg.trim_prefix("--profile=")
		elif arg.begins_with("--variant="):
			variant = arg.trim_prefix("--variant=")
		elif arg == "--wide":
			size = Vector2i(1280, 720)
	if (
		OS.get_name() != "Linux"
		or DisplayServer.get_name() != "X11"
		or not output.is_absolute_path()
		or DirAccess.dir_exists_absolute(output)
		or FileAccess.file_exists(output)
		or not profile.begins_with("Codex-VWEATHER-002-")
		or OS.get_user_data_dir().get_file() != profile
		or variant not in ["baseline", "candidate"]
	):
		quit(2)
		return
	_run.call_deferred()


func _run() -> void:
	if DirAccess.make_dir_recursive_absolute(output) != OK:
		quit(2)
		return
	root.mode = Window.MODE_WINDOWED
	root.size = size
	root.title = "VWEATHER-002 | " + variant
	root.show()
	root.grab_focus()
	DisplayServer.window_set_vsync_mode(DisplayServer.VSYNC_DISABLED)
	if not await _settle_window():
		failures.append("X11 focus, window and framebuffer did not stabilize")
		_write()
		quit(1)
		return
	var game := Cases.create(root, "rain")
	current_scene = game
	for place: String in PLACES:
		for light: String in LIGHT:
			_pose(game, PLACES[place], LIGHT[light], 3, "standard")
			await _capture(place + "-" + light, game, "standard")
	if variant == "candidate":
		for mode: String in ["low", "off", "reduced"]:
			_pose(game, PLACES.facade, LIGHT.night, 3, mode)
			await _capture("facade-night-" + mode, game, mode)
	if variant == "candidate":
		Cases.isolated(game, true)
		for mode: String in ["standard", "off", "reduced"]:
			_pose(game, PLACES.facade, LIGHT.night, 3, mode)
			await _capture("weather-only-" + mode, game, mode)
		Cases.isolated(game, false)
	for mode: String in ["standard", "reduced"]:
		_pose(game, PLACES.water, LIGHT.dusk, 6, mode)
		await _capture("water-dusk-storm-" + mode, game, mode)
	_write()
	quit(0 if failures.is_empty() else 1)


func _settle_window() -> bool:
	var stable := 0
	for _draw: int in 180:
		await process_frame
		await RenderingServer.frame_post_draw
		var ready := (
			root.has_focus()
			and DisplayServer.window_get_size() == size
			and Vector2i(root.get_texture().get_size()) == size
		)
		stable = stable + 1 if ready else 0
		if stable >= 3:
			return true
	return false


func _pose(game: Fixture, position: Vector2, minutes: float, day: int, mode: String) -> void:
	var point: Dictionary = Points.registry().points[0].duplicate()
	point.player = Points.pair(position)
	point.day = day
	point.minutes = minutes
	Points.configure(game, point)
	game.remove_meta(&"camera_reference_zoom")
	game.settings_state.reduced_motion = false
	game.settings_state.vsync_enabled = false
	game.set_meta(PROFILE, mode if mode != "reduced" else "standard")
	game.update_camera()
	Clock.reset(game)
	Clock.advance(game, 1.83)
	game.settings_state.reduced_motion = mode == "reduced"


func _capture(id: String, game: Fixture, mode: String) -> void:
	var before := Cases.state(game)
	var start_draw := game.draw_count
	for _iteration: int in 4:
		game.queue_redraw()
		await process_frame
		await RenderingServer.frame_post_draw
	var image := root.get_texture().get_image()
	var after := Cases.state(game)
	var actual := DisplayServer.window_get_size()
	if (
		before != after
		or not is_equal_approx(float(before.phase), 1.83)
		or not is_equal_approx(float(before.zoom), 1.2)
		or actual != size
		or image.get_size() != size
		or game.draw_count <= start_draw
		or not root.has_focus()
	):
		failures.append(id + ": state, focus, frame or physical window differs")
	image.convert(Image.FORMAT_RGBA8)
	var hasher := HashingContext.new()
	if hasher.start(HashingContext.HASH_SHA256) != OK or hasher.update(image.get_data()) != OK:
		failures.append(id + ": failed to hash framebuffer readback")
		return
	var readback_sha256 := hasher.finish().hex_encode()
	if image.save_png(output.path_join(id + ".png")) != OK:
		failures.append(id + ": failed PNG readback")
	frames[id] = {
		"image": id + ".png",
		"readback_rgba_sha256": readback_sha256,
		"mode": mode,
		"draws": game.draw_count - start_draw,
		"window": [actual.x, actual.y],
		"framebuffer": [image.get_width(), image.get_height()],
		"logical_viewport": Points.pair(game.get_viewport_rect().size),
		"before": before,
		"after": after,
	}


func _write() -> void:
	var row := {
		"schema": 2,
		"task": "VWEATHER-002",
		"pass": "static-comparison",
		"variant": variant,
		"engine": Engine.get_version_info().string,
		"renderer": RenderingServer.get_current_rendering_method(),
		"adapter": RenderingServer.get_video_adapter_name(),
		"display": DisplayServer.get_name(),
		"profile": profile,
		"frames": frames,
		"errors": failures,
	}
	FileAccess.open(output.path_join("capture.json"), FileAccess.WRITE).store_string(
		JSON.stringify(row, "\t") + "\n"
	)
	print("RAIN STREAKS SNAPSHOTS: ", frames.size(), " frames; ", failures.size(), " failures")
