extends RefCounted

const Session := preload("res://tools/qa/performance/soak/stock_session.gd")

const COLUMNS := [
	"frame",
	"monotonic_us",
	"physics_frame",
	"frame_interval_us",
	"draw_calls",
	"static_bytes",
	"texture_bytes",
]
const WIDTH := 7
const CAPACITY := 360_000

var rows := PackedInt64Array()
var count := 0
var previous_usec := 0
var overflow := false
var window_changed := false
var session: Session


## Reserve before timing. Reuse the presented frame ID and clock seen by the route.
func start(owner: Session) -> void:
	session = owner
	rows.resize(CAPACITY * WIDTH)
	RenderingServer.frame_post_draw.connect(_capture)


func _capture() -> void:
	if not session.window_valid():
		window_changed = true
	var now := session.frame_usec
	if count == CAPACITY:
		overflow = true
		return
	var offset := count * WIDTH
	rows[offset] = session.frame_id
	rows[offset + 1] = now
	rows[offset + 2] = Engine.get_physics_frames()
	rows[offset + 3] = now - previous_usec if count > 0 else 0
	rows[offset + 4] = int(Performance.get_monitor(Performance.RENDER_TOTAL_DRAW_CALLS_IN_FRAME))
	rows[offset + 5] = int(Performance.get_monitor(Performance.MEMORY_STATIC))
	rows[offset + 6] = int(Performance.get_monitor(Performance.RENDER_TEXTURE_MEM_USED))
	count += 1
	previous_usec = now


func finish(out: String) -> bool:
	RenderingServer.frame_post_draw.disconnect(_capture)
	var file := FileAccess.open(out.path_join("frames.csv"), FileAccess.WRITE)
	if file == null:
		return false
	file.store_line(",".join(COLUMNS))
	for row in count:
		var base := row * WIDTH
		(
			file
			. store_line(
				(
					"%d,%d,%d,%d,%d,%d,%d"
					% [
						rows[base],
						rows[base + 1],
						rows[base + 2],
						rows[base + 3],
						rows[base + 4],
						rows[base + 5],
						rows[base + 6],
					]
				)
			)
		)
	return not overflow and not window_changed and file.get_error() == OK and count > 0
