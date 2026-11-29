extends RefCounted

const POSITION_TOLERANCE := 4.0

var tree: SceneTree
var game: Node
var held: Array[Key] = []
var error := ""


func _init(owner: SceneTree, scene: Node) -> void:
	tree = owner
	game = scene


## Inject an ordinary keyboard event through Godot's input and unhandled-input paths.
func key(code: Key, down: bool) -> void:
	if held.has(code) == down:
		return
	if down:
		held.append(code)
	else:
		held.erase(code)
	var event := InputEventKey.new()
	event.keycode = code
	event.physical_keycode = code
	event.pressed = down
	Input.parse_input_event(event)
	Input.flush_buffered_events()


func tap(code: Key) -> void:
	key(code, true)
	key(code, false)


func release_all() -> void:
	while not held.is_empty():
		key(held[held.size() - 1], false)


func wait_for(condition: Callable, label: String, timeout_ms: int) -> bool:
	var deadline := Time.get_ticks_msec() + timeout_ms
	while condition.call() != true:
		if Time.get_ticks_msec() >= deadline:
			error = label
			return false
		await tree.physics_frame
	return true


## The same stock movement used by a player. Refuse to steer across a late scene change.
func walk(path: PackedVector2Array, location: String, timeout_ms: int) -> bool:
	var deadline := Time.get_ticks_msec() + timeout_ms
	for point in path:
		var initial: Vector2 = game.get("player")
		var direction := initial.direction_to(point)
		var last_advance := Time.get_ticks_msec()
		var last_gap := initial.distance_to(point)
		while true:
			var current: Vector2 = game.get("player")
			var offset := point - current
			if str(game.get("current_location")) != location:
				error = "location changed while walking toward %s" % point
				release_all()
				return false
			if offset.length() <= POSITION_TOLERANCE:
				break
			var now := Time.get_ticks_msec()
			if offset.length() < last_gap - 2.0:
				last_gap = offset.length()
				last_advance = now
			if now >= deadline or now - last_advance >= 1_500:
				error = (
					"movement stalled at %s toward %s (%s)" % [game.get("player"), point, location]
				)
				release_all()
				return false
			var progress := (current - initial).dot(direction)
			var aim := initial + direction * minf(progress + 7.0, initial.distance_to(point))
			_steer(aim - current)
			await tree.physics_frame
		release_all()
	return true


func _steer(offset: Vector2) -> void:
	key(KEY_A, offset.x < -2.0)
	key(KEY_D, offset.x > 2.0)
	key(KEY_W, offset.y < -2.0)
	key(KEY_S, offset.y > 2.0)
