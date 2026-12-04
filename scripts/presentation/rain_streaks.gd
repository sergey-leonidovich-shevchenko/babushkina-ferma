extends RefCounted

const WorldProjection := preload("res://scripts/systems/world_projection_system.gd")
const QUALITY := &"rain_streak_quality"
const STANDARD := &"standard"
const LOW := &"low"
const OFF := &"off"
const MAX_TRAVEL := Vector2(90.0, 275.0)
const CLIP_MARGIN := 20.0
const WIND_OMEGA := TAU / 5.2
const LAYERS := [
	{
		"cell": 120.0,
		"depth": 0.94,
		"speed": 192.0,
		"width": 0.72,
		"length": Vector2(6.0, 9.0),
		"alpha": Vector2(0.12, 0.19),
		"limit": 64,
	},
	{
		"cell": 103.0,
		"depth": 1.0,
		"speed": 304.0,
		"width": 0.90,
		"length": Vector2(8.0, 14.0),
		"alpha": Vector2(0.17, 0.29),
		"limit": 101,
	},
	{
		"cell": 260.0,
		"depth": 1.06,
		"speed": 405.0,
		"width": 1.08,
		"length": Vector2(12.0, 18.0),
		"alpha": Vector2(0.20, 0.34),
		"limit": 15,
	},
]


## Профиль принадлежит текущему игровому canvas, как отдельные профили воды и света.
static func profile(canvas: Node) -> StringName:
	var value: Variant = canvas.get_meta(QUALITY, STANDARD)
	if value is String or value is StringName:
		if value == LOW:
			return LOW
		if value == OFF:
			return OFF
	return STANDARD


## Рисует видимые слои дождя на игровом полотне с учётом камеры и масштаба.
static func draw(canvas: Node2D, seconds: float, darkness: float, storm: bool) -> void:
	var zoom := WorldProjection.zoom(canvas)
	var viewport := canvas.get_viewport_rect().size
	var camera := WorldProjection.screen_to_world(canvas, Vector2.ZERO)
	for batch: Dictionary in batches(
		viewport, camera, zoom, seconds, darkness, profile(canvas), storm
	):
		var points: PackedVector2Array = batch.points
		var colors: PackedColorArray = batch.colors
		if not points.is_empty():
			var width: float = batch.width
			canvas.draw_multiline_colors(points, colors, width, true)


## Дождь выводится из мировых ячеек и локальной фазы визита. Перемещение камеры
## только меняет видимые ячейки; перезапуск капель внутри окна от него не зависит.
static func batches(
	size: Vector2,
	camera: Vector2,
	zoom: float,
	seconds: float,
	darkness: float,
	quality: StringName,
	storm: bool
) -> Array[Dictionary]:
	var result: Array[Dictionary] = []
	if quality == OFF or size.x <= 0.0 or size.y <= 0.0 or zoom <= 0.0:
		return result
	var earlier := 0
	var shade := clampf(darkness * 1.45, 0.0, 1.0)
	var tint := Color("a6b6c2").lerp(Color("899aad"), shade)
	tint.a = lerpf(1.0, 0.69, shade)
	var drift := 82.0 if storm else 57.0
	var gust := 31.0 if storm else 23.0
	var wind := Vector3(drift, gust, drift + gust * sin(seconds * WIND_OMEGA))
	for index: int in range(1 if quality == LOW else 0, 2 if quality == LOW else LAYERS.size()):
		var layer: Dictionary = LAYERS[index]
		var spacing: float = layer.cell
		var limit: int = layer.limit
		if storm:
			spacing *= 0.82
			if index != 2:
				limit += 27
		if quality == LOW:
			spacing *= 1.35
			limit = 70
		elif index == 2:
			limit = mini(limit, floori(float(earlier) / 6.0))
		var extent := size / zoom
		# Не растим перебор ячеек вместе с нестандартно большим окном.
		spacing *= maxf(1.0, maxf(extent.x / 1280.0, extent.y / 720.0))
		var depth: float = layer.depth
		var batch := _layer(
			Rect2(camera * depth, extent), zoom, spacing, index, seconds, wind, tint, limit
		)
		var colors: PackedColorArray = batch.colors
		earlier += colors.size()
		result.append(batch)
	return result


## Собирает видимые штрихи слоя и ограничивает их число по всему экрану.
static func _layer(
	view: Rect2,
	zoom: float,
	spacing: float,
	index: int,
	seconds: float,
	wind: Vector3,
	tint: Color,
	limit: int
) -> Dictionary:
	var layer: Dictionary = LAYERS[index]
	var margin := CLIP_MARGIN / zoom
	var clip := view.grow(margin)
	var first := Vector2i(
		floori(clip.position.x / spacing), floori((clip.position.y - MAX_TRAVEL.y) / spacing)
	)
	var last := Vector2i(
		floori((clip.end.x + MAX_TRAVEL.x) / spacing), floori(clip.end.y / spacing)
	)
	var current_gust := cos(seconds * WIND_OMEGA)
	var lengths: Vector2 = layer.length
	var opacity: Vector2 = layer.alpha
	var speed_scale: float = layer.speed
	var points := PackedVector2Array()
	var colors := PackedColorArray()
	for row: int in range(first.y, last.y + 1):
		for column: int in range(first.x, last.x + 1):
			var cell := _mix(column * 73856093 ^ row * 19349663 ^ (index + 1) * 83492791)
			var lifetime := lerpf(0.32, 0.52, _byte(cell, 0))
			var phase := seconds / lifetime + _byte(cell, 8)
			var age := fposmod(phase, 1.0)
			var fade := minf(smoothstep(0.0, 0.16, age), 1.0 - smoothstep(0.72, 1.0, age))
			if fade <= 0.015:
				continue
			var seed := _mix(cell ^ floori(phase) * 2654435761)
			var lived := age * lifetime
			var speed := speed_scale * lerpf(0.82, 1.18, _byte(seed, 16))
			var gust_travel := (
				wind.y / WIND_OMEGA * (cos((seconds - lived) * WIND_OMEGA) - current_gust)
			)
			var head := (Vector2(column, row) + Vector2(_byte(seed, 0), _byte(seed, 8))) * spacing
			head += Vector2(-wind.x * lived - gust_travel, speed * lived)
			if not clip.has_point(head):
				continue
			var tip := (head - view.position) * zoom
			var length := lerpf(lengths.x, lengths.y, _byte(seed, 24))
			var direction := Vector2(-wind.z, speed).normalized()
			points.append(tip - direction * length)
			points.append(tip)
			colors.append(Color(tint, tint.a * fade * lerpf(opacity.x, opacity.y, _byte(seed, 16))))
	var count := colors.size()
	if count > limit:
		# При переполнении оставляем штрихи по всей видимой высоте.
		for i: int in limit:
			var source := floori(float(i * count) / float(limit))
			points[i * 2] = points[source * 2]
			points[i * 2 + 1] = points[source * 2 + 1]
			colors[i] = colors[source]
		points.resize(limit * 2)
		colors.resize(limit)
	return {"points": points, "colors": colors, "width": layer.width}


## Один локальный целочисленный seed на ячейку и рождение, без RNG мира.
static func _mix(value: int) -> int:
	var bits := value & 0xffffffff
	bits = (((bits >> 16) ^ bits) * 0x45d9f3b) & 0xffffffff
	bits = (((bits >> 16) ^ bits) * 0x45d9f3b) & 0xffffffff
	return (bits >> 16) ^ bits


## Преобразует выбранный байт числа в долю от нуля до единицы.
static func _byte(value: int, offset: int) -> float:
	return float((value >> offset) & 255) / 256.0
