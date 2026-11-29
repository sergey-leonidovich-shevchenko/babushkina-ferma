@warning_ignore_start("unsafe_method_access", "unsafe_call_argument", "unsafe_cast")
extends RefCounted

const Inputs := preload("res://tools/qa/performance/soak/native_input.gd")
const Navigation := preload("res://tools/qa/performance/soak/stock_navigation.gd")
const Timeline := preload("res://tools/qa/performance/soak/cleanup_timeline.gd")
const WorldProjection := preload("res://scripts/systems/world_projection_system.gd")
const GameLoop := preload("res://scripts/core/game_loop.gd")
const Basement := preload("res://scripts/systems/basement_system.gd")
const SIZE := Vector2i(1152, 648)
const PATH_TIMEOUT_MS := 26_000
const PRESENT_LIMIT_MS := 2_500
const CALIBRATION_FRAMES := ["continue", "combat-block", "workbench-reserved", "workbench-ready"]
const CABINET_ICON := Rect2i(446, 262, 120, 104)

var root: Window
var game: Node
var keys: Inputs
var path_map: Dictionary
var calibration: bool
var action_rows: Array[Dictionary] = []
var loop_ends: Array[Dictionary] = []
var cycle := 0
var phase := 0
var cycles_complete := 0
var phase_names: Array
var error := ""
var frame_id := 0
var frame_usec := 0
var calibration_images: Dictionary[String, Image] = {}


func _init(tree: SceneTree, scene: Node, calibrate: bool, routes: Dictionary, plan: Array) -> void:
	root = tree.root
	game = scene
	keys = Inputs.new(tree, scene)
	path_map = routes
	calibration = calibrate
	phase_names = plan
	RenderingServer.frame_post_draw.connect(_frame)


func _frame() -> void:
	frame_id += 1
	frame_usec = Time.get_ticks_usec()


func window_valid() -> bool:
	return (
		root.has_focus()
		and DisplayServer.window_is_focused()
		and root.mode == Window.MODE_WINDOWED
		and root.size == SIZE
		and Vector2i(root.get_texture().get_size()) == SIZE
	)


func fail(message: String) -> bool:
	error = message
	return false


func move(label: String, location: String, destination: Vector2) -> bool:
	var path := PackedVector2Array()
	if calibration:
		path = Navigation.plan(game, destination)
		var entries: Array[Array] = []
		for point in path:
			entries.append(_pair(point))
		path_map[label] = entries
	else:
		var entries: Array = path_map.get(label, [])
		for entry: Array in entries:
			path.append(Vector2(entry[0], entry[1]))
	if path.is_empty() or not path[path.size() - 1].is_equal_approx(destination):
		return fail(
			"no calibrated path for %s from %s to %s" % [label, game.get("player"), destination]
		)
	if not await keys.walk(path, location, PATH_TIMEOUT_MS):
		return fail(
			(
				"%s: %s on day %s at minute %.2f"
				% [label, keys.error, game.get("day"), float(game.get("game_minutes"))]
			)
		)
	return true


func transition(name: String, from: String, to: String, target: Vector2, context: String) -> bool:
	if not await move(name, from, target):
		return false
	var nearest: String = game.nearest_interaction()
	if nearest != context:
		return fail("%s expected %s, got %s" % [name, context, nearest])
	keys.tap(KEY_E)
	if not await keys.wait_for(
		func() -> bool: return game.get("current_location") == to, name, 2_500
	):
		return fail("stock E did not reach %s (%s)" % [to, game.get("message")])
	return await mark(name, {"nearest_before": nearest, "from": from}, to)


func presented(label: String) -> Dictionary:
	var row := await _shown_state(label)
	if row.is_empty() or not _remember_frame(label, row):
		return {}
	return row


func _shown_state(label: String) -> Dictionary:
	var observed := Time.get_ticks_usec()
	var last := frame_id
	var deadline := Time.get_ticks_msec() + PRESENT_LIMIT_MS
	while frame_id == last:
		if Time.get_ticks_msec() > deadline or not window_valid():
			fail("missing focused frame for " + label)
			return {}
		await keys.tree.process_frame
	var actual := Vector2(game.get("player"))
	return {
		"location": String(game.get("current_location")),
		"player": _pair(actual),
		"camera": _pair(Vector2(game.get("camera_offset"))),
		"zoom": WorldProjection.zoom(game),
		"observed_us": observed,
		"presented_us": frame_usec,
		"frame": frame_id,
	}


func _remember_frame(label: String, row: Dictionary) -> bool:
	if not calibration or not (label in CALIBRATION_FRAMES or label.begins_with("cabinet-item ")):
		return true
	var image := root.get_texture().get_image()
	if image == null or image.get_size() != SIZE:
		return fail("could not read the shown frame for " + label)
	var filename := "frame-%d.png" % int(row["frame"])
	calibration_images[filename] = image
	row["png"] = filename
	if label.begins_with("cabinet-item "):
		row["icon_sha256"] = _image_digest(image.get_region(CABINET_ICON))
	return true


func save_calibration_frames(folder: String) -> bool:
	for filename: String in calibration_images:
		if calibration_images[filename].save_png(folder.path_join(filename)) != OK:
			return fail("could not persist the shown frame " + filename)
	return true


func _image_digest(image: Image) -> String:
	image.convert(Image.FORMAT_RGBA8)
	var context := HashingContext.new()
	context.start(HashingContext.HASH_SHA256)
	context.update(image.get_data())
	return context.finish().hex_encode()


func mark(name: String, data: Dictionary, expected_location: String = "") -> bool:
	if phase >= phase_names.size() or phase_names[phase] != name:
		return fail("out-of-order phase " + name)
	var row := await _shown_state(name)
	if row.is_empty():
		return false
	if not expected_location.is_empty() and row["location"] != expected_location:
		return fail("%s presented %s instead of %s" % [name, row["location"], expected_location])
	# Keep the phase receipt outside calibration image readback and encoding.
	if phase == 0:
		Timeline.loop_begin(game, cycle)
	else:
		Timeline.phase(game, phase)
	if not _remember_frame(name, row):
		return false
	row.merge({"cycle": cycle, "phase": name, "data": data})
	action_rows.append(row)
	phase += 1
	return true


func end_cycle(data: Dictionary) -> bool:
	var row := await presented("loop-end")
	if row.is_empty():
		return false
	Timeline.loop_end(game)
	row.merge({"cycle": cycle, "data": data})
	loop_ends.append(row)
	cycles_complete += 1
	return true


func anchor() -> Dictionary:
	return {
		"location": game.get("current_location"),
		"player": _pair(Vector2(game.get("player"))),
		"camera": _pair(Vector2(game.get("camera_offset"))),
		"zoom": WorldProjection.zoom(game),
		"held": keys.held.duplicate(),
		"visible_modal": GameLoop.modal_active(game) or GameLoop.gameplay_window_open(game),
		"route_station_count": Basement.state(game).objects.size(),
	}


func _pair(point: Vector2) -> Array[float]:
	return [point.x, point.y]
