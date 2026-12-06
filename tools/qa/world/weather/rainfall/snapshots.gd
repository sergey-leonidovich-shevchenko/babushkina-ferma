# The capture drives the same dynamically composed game used by VWEATHER-001.
@warning_ignore_start("unsafe_property_access", "unsafe_method_access", "unsafe_call_argument")
extends SceneTree

const Cases := preload("res://tools/qa/world/weather/scenarios.gd")
const Fixture := preload("res://tools/qa/world/weather/game.gd")
const Points := preload("res://tools/qa/camera/visual_camera_points.gd")
const Quality := preload("res://scripts/presentation/overworld_quality.gd")
const Clock := preload("res://scripts/presentation/weather_visual_clock.gd")
const PLACES := {
	"plaza": Vector2(1320, 744),
	"grass": Vector2(1776, 780),
	"water": Vector2(1668, 780),
	"facade": Vector2(1320, 600),
}
const LIGHT := {"day": 720.0, "dusk": 1140.0, "night": 1320.0}
const PROFILE := &"rain_streak_quality"
const GAME_PROFILE := &"overworld_rain_quality"
const WINDOW_READY_MS := 12_000
const WINDOW_RETRY_MS := 500
const REQUIRED_DRAWS := 3

var output := ""
var profile := ""
var variant := ""
var size := Vector2i(1152, 648)
var frames: Dictionary = {}
var failures: Array[String] = []
var completed_draws := 0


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
	var game := Cases.create(root, "rain")
	current_scene = game
	if not await _settle_window(game):
		failures.append("X11 focus, window and framebuffer did not stabilize")
		_write()
		quit(1)
		return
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


## Ждёт отдельные завершённые кадры после настройки окна и повторяет запрос фокуса.
func _settle_window(game: Fixture) -> bool:
	var first := _window_state()
	var started := Time.get_ticks_msec()
	var next_retry := started + WINDOW_RETRY_MS
	var last_draws := 0
	var stable := 0
	var ready := false
	var requested := Points.pair(size)
	var observed := first
	var readback_size := Vector2i.ZERO
	completed_draws = 0
	RenderingServer.frame_post_draw.connect(_record_draw)
	while Time.get_ticks_msec() - started < WINDOW_READY_MS and not ready:
		game.queue_redraw()
		await process_frame
		observed = _window_state()
		var window_matches: bool = observed.focus == true and observed.window == requested
		if not window_matches:
			stable = 0
		elif completed_draws != last_draws:
			# ViewportTexture.get_size() масштабирует метаданные окна. Читаем готовый Image.
			var image := root.get_texture().get_image()
			readback_size = Vector2i.ZERO if image == null or image.is_empty() else image.get_size()
			stable = stable + 1 if readback_size == size else 0
		last_draws = completed_draws
		var now := Time.get_ticks_msec()
		ready = stable >= REQUIRED_DRAWS and now - started < WINDOW_READY_MS
		if not ready and now >= next_retry and now - started < WINDOW_READY_MS:
			if observed.window != requested:
				DisplayServer.window_set_size(size)
			if observed.focus != true:
				root.grab_focus()
				DisplayServer.window_move_to_foreground()
			next_retry = now + WINDOW_RETRY_MS
	RenderingServer.frame_post_draw.disconnect(_record_draw)
	print(
		"RAIN WINDOW ",
		(
			JSON
			. stringify(
				{
					"requested": requested,
					"first": first,
					"last": observed,
					"last_readback": Points.pair(readback_size),
					"elapsed_ms": Time.get_ticks_msec() - started,
					"callbacks": completed_draws,
					"stable_draws": stable,
					"ready": ready,
				}
			)
		)
	)
	return ready


## Учитывает только завершившуюся отрисовку окна.
func _record_draw() -> void:
	completed_draws += 1


## Сохраняет наблюдения раздельно по фокусу, окну и буферу.
func _window_state() -> Dictionary:
	var texture := root.get_texture()
	return {
		"focus": root.has_focus(),
		"display_focus": DisplayServer.window_is_focused(),
		"window": Points.pair(DisplayServer.window_get_size()),
		"root_size": Points.pair(root.size),
		"texture_size": null if texture == null else Points.pair(texture.get_size()),
		"logical_viewport": Points.pair(root.get_visible_rect().size),
		"mode": root.mode,
		"visible": root.visible,
	}


func _pose(game: Fixture, position: Vector2, minutes: float, day: int, mode: String) -> void:
	var point: Dictionary = Points.registry().points[0].duplicate()
	point.player = Points.pair(position)
	point.day = day
	point.minutes = minutes
	Points.configure(game, point)
	game.remove_meta(&"camera_reference_zoom")
	game.settings_state.reduced_motion = false
	game.settings_state.vsync_enabled = false
	if mode == "low":
		game.remove_meta(PROFILE)
		Quality.apply(game, Quality.LOW)
	else:
		if game.has_meta(GAME_PROFILE):
			Quality.apply(game, Quality.STANDARD)
		game.set_meta(PROFILE, mode if mode != "reduced" else "standard")
	game.update_camera()
	Clock.reset(game)
	Clock.advance(game, 1.83)
	game.settings_state.reduced_motion = mode == "reduced"


func _capture(id: String, game: Fixture, mode: String) -> void:
	var before := Cases.state(game)
	if mode == "low" and (game.has_meta(PROFILE) or game.get_meta(GAME_PROFILE, "") != Quality.LOW):
		failures.append(id + ": stock Low rain was not selected")
	var start_draw := game.draw_count
	for _iteration: int in 4:
		game.queue_redraw()
		await process_frame
		await RenderingServer.frame_post_draw
	var image := root.get_texture().get_image()
	if image == null or image.is_empty():
		failures.append(id + ": framebuffer readback missing")
		return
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
