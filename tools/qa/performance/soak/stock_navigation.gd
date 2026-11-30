# Stock map dictionaries use Variant values for door and passage coordinates.
@warning_ignore_start("unsafe_call_argument")
extends RefCounted

const Bounds := preload("res://scripts/systems/world_bounds_system.gd")
const Navigation := preload("res://scripts/systems/navigation_system.gd")
const Transitions := preload("res://scripts/systems/location_transition_system.gd")
const Buildings := preload("res://scripts/systems/building_system.gd")
const Village := preload("res://scripts/systems/village_region_data.gd")
const STEP := 24


## Only calibration searches the live collision map. The timed route reuses its waypoints.
static func plan(game: Node, destination: Vector2) -> PackedVector2Array:
	var start: Vector2 = game.get("player")
	var location := str(game.get("current_location"))
	var gates := _automatic_zones(location)
	if _line(game, start, destination, gates, start):
		return PackedVector2Array([destination])

	var grid := AStarGrid2D.new()
	grid.region = Rect2i(Vector2i.ZERO, Vector2i((Bounds.size(location) / float(STEP)).ceil()))
	grid.cell_size = Vector2(STEP, STEP)
	grid.diagonal_mode = AStarGrid2D.DIAGONAL_MODE_NEVER
	grid.update()
	var query := Navigation.location_query(game)
	for y in grid.region.size.y:
		for x in grid.region.size.x:
			var cell := Vector2i(x, y)
			var point := grid.get_point_position(cell)
			if not _open(game, point, gates, start, query):
				grid.set_point_solid(cell)
	var entry := _nearby(grid, game, start, gates, start)
	var goal := _nearby(grid, game, destination, gates, start)
	for from: Vector2i in entry:
		for to: Vector2i in goal:
			var route := grid.get_point_path(from, to)
			if route.is_empty():
				continue
			route.append(destination)
			var result := _shorten(game, start, route, gates)
			if not result.is_empty():
				return result
	return PackedVector2Array()


static func _automatic_zones(location: String) -> Array[Vector2]:
	var points: Array[Vector2] = []
	if Buildings.is_interior(location):
		var room: Dictionary = Buildings.INTERIORS[location]
		points.append(room["exit"])
		for link: Dictionary in room.get("links", []):
			points.append(link["position"])
	else:
		for name: String in Buildings.buildings_at(location):
			points.append(Buildings.BUILDINGS[name]["door"])
		for passage: Dictionary in Village.passages(location):
			points.append(passage["position"])
	return points


static func _open(
	game: Node, at: Vector2, gates: Array[Vector2], start: Vector2, query: Dictionary
) -> bool:
	if Navigation.walkability_reason(game, at, -1, true, true, query) != "walkable":
		return false
	for gate in gates:
		if at.distance_to(gate) < Transitions.TRIGGER_RADIUS + 6.0:
			if at.distance_to(gate) + 0.01 < start.distance_to(gate):
				return false
	return true


static func _line(
	game: Node, from: Vector2, to: Vector2, gates: Array[Vector2], start: Vector2
) -> bool:
	var steps := maxi(1, ceili(from.distance_to(to) / 8.0))
	var query := Navigation.location_query(game)
	for step in range(1, steps + 1):
		if not _open(game, from.lerp(to, float(step) / steps), gates, start, query):
			return false
	return true


static func _nearby(
	grid: AStarGrid2D, game: Node, point: Vector2, gates: Array[Vector2], start: Vector2
) -> Array[Vector2i]:
	var center := Vector2i((point / float(STEP)).round())
	var result: Array[Vector2i] = []
	for y in range(-1, 2):
		for x in range(-1, 2):
			var cell := center + Vector2i(x, y)
			if (
				grid.region.has_point(cell)
				and not grid.is_point_solid(cell)
				and _line(game, point, grid.get_point_position(cell), gates, start)
			):
				result.append(cell)
	result.sort_custom(
		func(a: Vector2i, b: Vector2i) -> bool:
			return (
				grid.get_point_position(a).distance_squared_to(point)
				< grid.get_point_position(b).distance_squared_to(point)
			)
	)
	return result


static func _shorten(
	game: Node, start: Vector2, points: PackedVector2Array, gates: Array[Vector2]
) -> PackedVector2Array:
	var result := PackedVector2Array()
	var prior := start
	var cursor := 0
	while cursor < points.size():
		var farthest := points.size() - 1
		while farthest >= cursor and not _line(game, prior, points[farthest], gates, start):
			farthest -= 1
		if farthest < cursor:
			return PackedVector2Array()
		prior = points[farthest]
		result.append(prior)
		cursor = farthest + 1
	return result
