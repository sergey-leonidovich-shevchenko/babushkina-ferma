# Add this only to a disposable QA export. The game never installs an observer.
extends RefCounted

const META := &"vperf_009_cleanup_timeline"
const MAX_ROWS := 4096
const EVENTS := [
	"loop-begin",
	"phase",
	"loop-end",
	"timer-begin",
	"timer-end",
	"transition-begin",
	"transition-end",
]
const LOCATIONS := ["cottage_interior", "overworld", "village_market", "cellar_workshop"]
const COLUMNS := [
	"event",
	"id",
	"cycle",
	"phase",
	"tick",
	"mono_us",
	"utc_us",
	"clock_span_us",
	"location",
	"from",
	"to",
	"forced",
	"static_bytes",
	"texture_bytes",
	"resources",
	"nodes",
	"scanned",
	"removed",
	"completed_cycles",
	"last_slice_us",
]


class Recorder:
	extends RefCounted

	var rows := PackedInt64Array()
	var count := 0
	var overflow := false
	var cycle := 0
	var phase := -1
	var transition_id := 0
	var run_id := ""
	var process_start_ticks := 0

	func reserve() -> void:
		rows.resize(MAX_ROWS * COLUMNS.size())

	func observe(
		event: int,
		id: int,
		location: String,
		from: String = "",
		to: String = "",
		forced: bool = false,
		counters: Dictionary = {}
	) -> void:
		if count == MAX_ROWS:
			overflow = true
			return
		var stamp := Time.get_ticks_usec()
		var utc := roundi(Time.get_unix_time_from_system() * 1_000_000.0)
		var span := Time.get_ticks_usec() - stamp
		var first := count * COLUMNS.size()
		rows[first] = event
		rows[first + 1] = id
		rows[first + 2] = cycle
		rows[first + 3] = phase
		rows[first + 4] = Engine.get_physics_frames()
		rows[first + 5] = stamp
		rows[first + 6] = utc
		rows[first + 7] = span
		rows[first + 8] = LOCATIONS.find(location)
		rows[first + 9] = LOCATIONS.find(from)
		rows[first + 10] = LOCATIONS.find(to)
		rows[first + 11] = int(forced)
		rows[first + 12] = int(Performance.get_monitor(Performance.MEMORY_STATIC))
		rows[first + 13] = int(Performance.get_monitor(Performance.RENDER_TEXTURE_MEM_USED))
		rows[first + 14] = int(Performance.get_monitor(Performance.OBJECT_RESOURCE_COUNT))
		rows[first + 15] = int(Performance.get_monitor(Performance.OBJECT_NODE_COUNT))
		rows[first + 16] = counters.get("scanned", -1)
		rows[first + 17] = counters.get("removed", -1)
		rows[first + 18] = counters.get("cycles", -1)
		rows[first + 19] = counters.get("last_usec", -1)
		count += 1


## The route driver calls this before the measured interval, while maintenance is idle.
static func arm(game: Node, run_id: String, process_start_ticks: int) -> bool:
	var maintenance: Dictionary = game.get_meta("runtime_maintenance", {})
	if (
		run_id.is_empty()
		or process_start_ticks <= 0
		or game.has_meta(META)
		or maintenance.get("active", false) == true
	):
		return false
	var recorder := Recorder.new()
	recorder.run_id = run_id
	recorder.process_start_ticks = process_start_ticks
	recorder.reserve()
	game.set_meta(META, recorder)
	return true


static func _recorder(game: Node) -> Recorder:
	var stored: Variant = game.get_meta(META, null) if game.has_meta(META) else null
	return stored if stored is Recorder else null


static func loop_begin(game: Node, id: int) -> void:
	var value := _recorder(game)
	if value != null:
		value.cycle = id
		value.phase = 0
		value.observe(0, id, str(game.get("current_location")))


static func phase(game: Node, id: int) -> void:
	var value := _recorder(game)
	if value != null:
		value.phase = id
		value.observe(1, id, str(game.get("current_location")))


static func loop_end(game: Node) -> void:
	var value := _recorder(game)
	if value != null:
		value.observe(2, value.cycle, str(game.get("current_location")))
		value.cycle = 0
		value.phase = -1


static func timer(
	game: Node, started: bool, id: int, counters: Dictionary, clock_injected: bool
) -> void:
	var value := _recorder(game)
	if value != null:
		value.observe(
			3 if started else 4,
			id,
			str(game.get("current_location")),
			"",
			"",
			clock_injected,
			counters
		)


static func transition_begin(game: Node, from: String, to: String, forced: bool) -> int:
	var value := _recorder(game)
	if value == null:
		return 0
	value.transition_id += 1
	value.observe(5, value.transition_id, to, from, to, forced)
	return value.transition_id


static func transition_end(game: Node, id: int, from: String, to: String, forced: bool) -> void:
	if id == 0:
		return
	var value := _recorder(game)
	if value != null:
		value.observe(6, id, to, from, to, forced)


## Serialize only after the measured interval. This API never writes a file or reads RSS.
static func finish(game: Node) -> Dictionary:
	var value := _recorder(game)
	if value == null:
		return {}
	game.remove_meta(META)
	var width := COLUMNS.size()
	var output: Array[Array] = []
	for row in value.count:
		var cells: Array[int] = []
		for column in width:
			cells.append(value.rows[row * width + column])
		output.append(cells)
	return {
		"schema": 2,
		"origin": "godot-soak-timeline",
		"columns": COLUMNS,
		"events": EVENTS,
		"locations": LOCATIONS,
		"overflow": value.overflow,
		"rows": output,
		"run_id": value.run_id,
		"pid": OS.get_process_id(),
		"process_start_ticks": value.process_start_ticks,
	}
