# The test context and gameplay fixture are the existing dynamic test facades.
@warning_ignore_start("unsafe_property_access", "unsafe_method_access")
extends RefCounted

const Rain := preload("res://scripts/presentation/rain_streaks.gd")
const Quality := preload("res://scripts/presentation/overworld_quality.gd")
const Clock := preload("res://scripts/presentation/weather_visual_clock.gd")
const Fixture := preload("res://tests/suites/post_motion_frame_suite.gd")
const CAMERA := Vector2(401.25, 552.75)


## Проверяет профили, проекцию и изоляцию состояния дождя.
static func run(context: SceneTree) -> void:
	_profiles_and_weather(context)
	_world_projection(context)
	_capped_pan(context)
	_boot_low(context)
	_clock_and_game_state(context)


## Сверяет число слоёв, плотность и контраст дождя в двух окнах и масштабах.
static func _profiles_and_weather(c: SceneTree) -> void:
	for size: Vector2 in [Vector2(1152, 648), Vector2(1280, 720)]:
		for zoom: float in [1.0, 1.2]:
			var normal := Rain.batches(size, CAMERA, zoom, 1.83, 0.0, Rain.STANDARD, false)
			var storm := Rain.batches(size, CAMERA, zoom, 1.83, 0.0, Rain.STANDARD, true)
			var low := Rain.batches(size, CAMERA, zoom, 1.83, 0.0, Rain.LOW, true)
			c.expect(normal.size() == 3 and storm.size() == 3, "rain and storm have three planes")
			c.expect(low.size() == 1 and _count(low) <= 70, "low has only the middle rain plane")
			c.expect(_count(normal) <= 180, "ordinary rain obeys the 180-stroke limit")
			c.expect(_count(storm) > _count(normal) and _count(storm) <= 260, "storm is denser")
			for batches: Array[Dictionary] in [normal, storm]:
				var near: PackedColorArray = batches[2].colors
				c.expect(
					near.size() > 0 and near.size() * 100 <= _count(batches) * 15,
					"near rain stays sparse"
				)
				var segments_valid := true
				for batch: Dictionary in batches:
					var points: PackedVector2Array = batch.points
					var colors: PackedColorArray = batch.colors
					var width: float = batch.width
					segments_valid = segments_valid and points.size() == colors.size() * 2
					segments_valid = (segments_valid and width >= 0.6 and width <= 1.2)
					for i: int in range(0, points.size(), 2):
						var delta := points[i + 1] - points[i]
						segments_valid = segments_valid and delta.y > 0.0 and delta.x < 0.0
						segments_valid = (
							segments_valid and delta.length() >= 5.99 and delta.length() <= 18.01
						)
				c.expect(segments_valid, "strokes fall with shared wind and measured length/width")
			var dark := Rain.batches(size, CAMERA, zoom, 1.83, 0.75, Rain.STANDARD, false)
			c.expect(dark[1].points == normal[1].points, "night tint keeps the world geometry")
			c.expect(dark[1].colors[0].a < normal[1].colors[0].a, "night softens rain contrast")
			c.expect(
				Rain.batches(size, CAMERA, zoom, 1.83, 0.0, Rain.OFF, false).is_empty(),
				"off emits no batches"
			)


## Считает штрихи по одному цвету на каждый отрезок.
static func _count(batches: Array[Dictionary]) -> int:
	var result := 0
	for batch: Dictionary in batches:
		var colors: PackedColorArray = batch.colors
		result += colors.size()
	return result


## Проверяет смещение слоёв при движении камеры, смене масштаба и течении времени.
static func _world_projection(c: SceneTree) -> void:
	var size := Vector2(1152, 648)
	var original := Rain.batches(size, CAMERA, 1.0, 1.83, 0.4, Rain.STANDARD, false)
	var middle := _central_head(_points(original[1]))
	var far := _central_head(_points(original[0]))
	for motion: Vector2 in [Vector2(29, 0), Vector2(-29, 0), Vector2(19, 33)]:
		var moved := Rain.batches(size, CAMERA + motion, 1.0, 1.83, 0.4, Rain.STANDARD, false)
		c.expect(
			_has_head(_points(moved[1]), middle - motion),
			"mid-plane rain keeps its world anchor as camera moves"
		)
		c.expect(
			_has_head(_points(moved[0]), far - motion * 0.94), "far rain follows its own parallax"
		)
	var enlarged := Rain.batches(size, CAMERA, 1.2, 1.83, 0.4, Rain.STANDARD, false)
	c.expect(_has_head(_points(enlarged[1]), middle * 1.2), "zoom reprojects the same rain")
	var advanced := Rain.batches(size, CAMERA, 1.0, 1.85, 0.4, Rain.STANDARD, false)
	c.expect(advanced[1].points != original[1].points, "elapsed local time moves the rain")


## При сдвиге камеры на шесть пикселей сравнивает одни и те же центральные штрихи грозы.
static func _capped_pan(c: SceneTree) -> void:
	var size := Vector2(1152, 648)
	var phase := 10.0 / 60.0
	var pan := Vector2(0.0, 6.0)
	var before := Rain.batches(size, CAMERA, 1.0, phase, 0.0, Rain.STANDARD, true)
	var after := Rain.batches(size, CAMERA + pan, 1.0, phase, 0.0, Rain.STANDARD, true)
	var old_points := _points(before[2])
	var new_points := _points(after[2])
	var near_depth: float = Rain.LAYERS[2].depth
	var shift := pan * near_depth
	var center := Rect2(Vector2(100, 100), size - Vector2(200, 200))
	c.expect(
		old_points.size() == 30 and new_points.size() == 30, "storm saturates its 15 near strokes"
	)
	var previous := _heads_in(old_points, center, Vector2.ZERO)
	var current := _heads_in(new_points, center, shift)
	var equal := previous.size() == current.size() and not previous.is_empty()
	for head: Vector2 in previous:
		equal = equal and _has_head(new_points, head - shift)
	c.expect(equal, "edge culling preserves the same central strokes at a fixed rain phase")


## Выбирает концы штрихов в общей области после поправки на параллакс.
static func _heads_in(
	points: PackedVector2Array, area: Rect2, offset: Vector2
) -> PackedVector2Array:
	var heads := PackedVector2Array()
	for index: int in range(1, points.size(), 2):
		var head := points[index] + offset
		if area.has_point(head):
			heads.append(head)
	return heads


## Проверяет дождь после штатного запуска с глобальным Low и без метки измерителя.
static func _boot_low(c: SceneTree) -> void:
	var previous: Variant = ProjectSettings.get_setting(Quality.SETTING, null)
	ProjectSettings.set_setting(Quality.SETTING, Quality.LOW)
	var game := Fixture.fixture()
	ProjectSettings.set_setting(Quality.SETTING, previous)
	var selected := Rain.profile(game)
	var layers := Rain.batches(Vector2(1152, 648), CAMERA, 1.2, 1.83, 0.0, selected, false)
	c.expect(
		selected == Rain.LOW and not game.has_meta(Rain.QUALITY), "ordinary boot applies rain Low"
	)
	var width: float = layers[0].width if layers.size() == 1 else 0.0
	c.expect(
		layers.size() == 1 and is_equal_approx(width, 0.90) and _count(layers) > 0,
		"ordinary Low renders only the middle rain plane"
	)
	game.set_meta(Rain.QUALITY, Rain.OFF)
	c.expect(Rain.profile(game) == Rain.OFF, "timed rain Off overrides the game profile")
	game.free()


## Возвращает пары концов дождевых штрихов одного слоя.
static func _points(batch: Dictionary) -> PackedVector2Array:
	var points: PackedVector2Array = batch.points
	return points


## Выбирает конец штриха в центре окна для сравнения проекций.
static func _central_head(points: PackedVector2Array) -> Vector2:
	for i: int in range(1, points.size(), 2):
		if Rect2(300, 220, 340, 170).has_point(points[i]):
			return points[i]
	return Vector2.INF


## Ищет ожидаемый конец штриха с допуском на вычисления.
static func _has_head(points: PackedVector2Array, head: Vector2) -> bool:
	if not head.is_finite():
		return false
	for i: int in range(1, points.size(), 2):
		if points[i].distance_to(head) < 0.002:
			return true
	return false


## Проверяет раздельные профили, остановку фазы при паузе и снимок сохранения.
static func _clock_and_game_state(c: SceneTree) -> void:
	var game := Fixture.fixture()
	game._physics_process(0.02)
	var save: Dictionary = game.SaveSystem.snapshot(game)
	var phase := Clock.seconds(game)
	var frame := Rain.batches(Vector2(1152, 648), CAMERA, 1.2, phase, 0.0, Rain.STANDARD, false)
	var twin := Fixture.fixture()
	twin.set_meta(Rain.QUALITY, Rain.LOW)
	c.expect(
		Rain.profile(game) == Rain.STANDARD and Rain.profile(twin) == Rain.LOW,
		"a second viewport cannot set this rain profile"
	)
	game.menu_state.pause_open = true
	Clock.advance(game, 4.0)
	c.expect(Clock.seconds(game) == phase, "paused rain uses the same visual phase")
	var repeated := Rain.batches(
		Vector2(1152, 648), CAMERA, 1.2, Clock.seconds(game), 0.0, Rain.STANDARD, false
	)
	c.expect(
		frame == repeated and game.SaveSystem.snapshot(game) == save,
		"rain sampling is deterministic and transient"
	)
	game.free()
	twin.free()
