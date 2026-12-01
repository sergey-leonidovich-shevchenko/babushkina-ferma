extends RefCounted

const STATE := &"vperf010_night_halo_trace"


## Each production draw_lights call carries its own sequence.
static func begin(canvas: CanvasItem) -> void:
	if canvas.has_meta(STATE):
		var state: Dictionary = canvas.get_meta(STATE)
		state.sequence += 1
		state.rows = []


static func record(
	canvas: CanvasItem,
	mesh: ArrayMesh,
	center: Vector2,
	zoom: float,
	strength: float,
	request_high: bool,
	circles: int
) -> void:
	if not canvas.has_meta(STATE):
		return
	var state: Dictionary = canvas.get_meta(STATE)
	var rows: Array = state.rows
	var vertex_count := 0 if mesh == null else mesh.surface_get_array_len(0)
	(
		rows
		. append(
			{
				"center": [center.x, center.y],
				"zoom": zoom,
				"strength": strength,
				"backend": "legacy" if mesh == null else "mesh",
				"mesh": "0" if mesh == null else str(mesh.get_instance_id()),
				"vertices": vertex_count,
				"circles": circles,
				"requested_mesh_high": request_high,
			}
		)
	)
