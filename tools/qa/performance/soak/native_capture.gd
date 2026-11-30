@warning_ignore_start(
	"unsafe_cast", "unsafe_call_argument", "unsafe_method_access", "unsafe_property_access"
)
extends SceneTree

const Scene := preload("res://main.tscn")
const Session := preload("res://tools/qa/performance/soak/stock_session.gd")
const Cycle := preload("res://tools/qa/performance/soak/native_cycle.gd")
const Timeline := preload("res://tools/qa/performance/soak/cleanup_timeline.gd")
const Frames := preload("res://tools/qa/performance/soak/native_frames.gd")
const Save := preload("res://scripts/systems/save_system.gd")
const Settings := preload("res://scripts/systems/settings_system.gd")
const PLAN := "res://tools/qa/performance/soak/route.json"
const PROFILE := "^Codex-VPERF-009-[a-f0-9]{32}$"

var folder := ""
var identity: Dictionary
var session: Session
var sampler: Frames
var game: Node
var run_id := ""
var failure := ""
var finished := false


func _initialize() -> void:
	_start.call_deferred()


func _start() -> void:
	var args := OS.get_cmdline_user_args()
	if args.size() != 1 or not args[0].is_absolute_path() or DisplayServer.get_name() != "X11":
		_stop("one external QA output folder and native X11 are required")
		return
	folder = args[0]
	var request: Variant = JSON.parse_string(
		FileAccess.get_file_as_string(folder.path_join("request.json"))
	)
	if not request is Dictionary or not _matches_profile(request):
		_stop("X11 run requires the exact newly created QA profile and fixture hashes")
		return
	identity = request
	run_id = str(identity["run_id"])
	for _frame in 60:
		identity = JSON.parse_string(
			FileAccess.get_file_as_string(folder.path_join("request.json"))
		)
		if int(identity.get("process_start_ticks", 0)) > 0:
			break
		await create_timer(0.05).timeout
	if (
		int(identity.get("process_start_ticks", 0)) <= 0
		or int(identity.get("pid", 0)) != OS.get_process_id()
	):
		_stop("external sampler did not bind the exact game process")
		return
	await _run_route()


func _run_route() -> void:
	var plan: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(PLAN))
	var calibrate: bool = identity["mode"] == "calibration"
	var number := int(plan["cycles"]) if identity["mode"] == "measurement" else 1
	var seconds := int(plan["nominal_cycle_seconds"])
	var home_dwell_ms := int(plan["minimum_home_dwell_ms"])
	root.content_scale_mode = Window.CONTENT_SCALE_MODE_DISABLED
	root.content_scale_size = Vector2i.ZERO
	root.content_scale_factor = 1.0
	root.mode = Window.MODE_WINDOWED
	root.size = Session.SIZE
	root.title = "VPERF-009 | " + str(identity["mode"])
	DisplayServer.window_set_vsync_mode(DisplayServer.VSYNC_ENABLED)
	Engine.physics_ticks_per_second = 60
	seed(20261015)
	game = Scene.instantiate()
	game.set_meta("capture_windowed", true)
	root.add_child(game)
	current_scene = game
	session = Session.new(self, game, calibrate, identity.get("paths", {}), plan["phases"])
	root.show()
	root.grab_focus()
	create_timer(float(number * seconds + 70)).timeout.connect(
		func() -> void: _stop("route process deadline exceeded")
	)
	if not await _continue_game():
		_stop(session.error)
		return
	if not Timeline.arm(game, run_id, int(identity["process_start_ticks"])):
		_stop("runtime maintenance did not begin in its idle state")
		return
	sampler = Frames.new()
	sampler.start(session)
	for id in range(1, number + 1):
		session.cycle = id
		if sampler.window_changed or not await Cycle.run(session, seconds, home_dwell_ms):
			_stop(
				session.error if not session.error.is_empty() else "window changed during the cycle"
			)
			return
	if not await session.keys.wait_for(
		func() -> bool:
			var maintenance: Dictionary = game.get_meta("runtime_maintenance", {})
			return maintenance.get("active", false) == false,
		"final maintenance slice",
		2_000
	):
		_stop("final maintenance slice did not conclude")
		return
	_stop("")


func _matches_profile(request: Dictionary) -> bool:
	var actual := OS.get_user_data_dir().get_file()
	return (
		actual == request.get("profile")
		and RegEx.create_from_string(PROFILE).search(actual) != null
		and request.get("mode") in ["calibration", "replay", "measurement"]
		and len(str(request.get("run_id", ""))) == 32
		and FileAccess.get_sha256(Save.SAVE_PATH) == request.get("save_sha256")
		and FileAccess.get_sha256(Settings.SETTINGS_PATH) == request.get("settings_sha256")
	)


func _continue_game() -> bool:
	var good := 0
	var last := session.frame_id
	var good_since := 0
	var deadline := Time.get_ticks_msec() + 8_000
	while Time.get_ticks_msec() < deadline:
		await process_frame
		if not session.window_valid():
			good = 0
			good_since = 0
		elif session.frame_id > last:
			if good_since == 0:
				good_since = Time.get_ticks_msec()
			good += 1
			if good >= 8 and Time.get_ticks_msec() - good_since >= 500:
				break
		last = session.frame_id
	if good < 8 or Time.get_ticks_msec() - good_since < 500:
		return session.fail("X11 focus, window or framebuffer did not stabilize")
	if bool(game.get("language_screen")):
		session.keys.tap(KEY_ENTER)
		if (
			bool(game.get("language_screen"))
			or (await session.presented("language-accepted")).is_empty()
		):
			return session.fail("language picker did not accept the saved locale")
	if not bool(game.get("title_screen")) or int(game.menu_state.title_selected) != 0:
		return session.fail("title did not offer Continue as the selected action")
	session.keys.tap(KEY_ENTER)
	if bool(game.get("title_screen")) or (await session.presented("continue")).is_empty():
		return session.fail("stock Enter did not continue into the saved home")
	return Cycle.at_anchor(session.anchor()) or session.fail("Continue did not load the saved home")


func _stop(reason: String) -> void:
	if finished:
		return
	finished = true
	failure = reason
	if session != null:
		session.keys.release_all()
	if sampler != null:
		if not sampler.finish(folder) and failure.is_empty():
			failure = "frame trace truncated or could not be written"
	if game != null:
		_write("timeline.json", Timeline.finish(game))
	if session != null:
		if not session.save_calibration_frames(folder) and failure.is_empty():
			failure = session.error
		_write(
			"actions.json",
			{
				"schema": 1,
				"origin": "native-stock-route",
				"pid": OS.get_process_id(),
				"process_start_ticks": identity["process_start_ticks"],
				"run_id": run_id,
				"head": identity["head"],
				"mode": identity["mode"],
				"complete": failure.is_empty(),
				"failure": failure,
				"paths": session.path_map,
				"phases": session.action_rows,
				"loop_ends": session.loop_ends,
				"window": [root.size.x, root.size.y],
				"renderer": RenderingServer.get_video_adapter_name(),
				"engine": Engine.get_version_info()["string"],
				"vsync": int(DisplayServer.window_get_vsync_mode()),
			}
		)
	if not failure.is_empty():
		push_error(failure)
	quit(0 if failure.is_empty() else 1)


func _write(filename: String, data: Dictionary) -> void:
	var file := FileAccess.open(folder.path_join(filename), FileAccess.WRITE)
	if file == null:
		failure = "cannot write " + filename
	else:
		file.store_string(JSON.stringify(data, "\t", true, true) + "\n")
