extends RefCounted


## Добавляет один нормализованный объект с общей геометрией, состоянием и техническими строками.
static func add(
	result: Array[Dictionary],
	id: String,
	category: String,
	name: String,
	position: Vector2,
	bounds: Rect2,
	priority: int,
	collision: String,
	state: String,
	details: Array[String] = []
) -> void:
	result.append(
		{
			"id": id,
			"category": category,
			"name": name,
			"position": position,
			"bounds": bounds,
			"priority": priority,
			"collision": collision,
			"state": state,
			"details": details
		}
	)


## Возвращает визуальный прямоугольник объекта, центрированного по мировой позиции.
static func centered_bounds(position: Vector2, size: Vector2) -> Rect2:
	return Rect2(position - size * 0.5, size)


## Форматирует прямоугольную коллизию без потери координат и размеров.
static func rect_description(rect: Rect2) -> String:
	return "rect %.0f/%.0f %.0f×%.0f" % [rect.position.x, rect.position.y, rect.size.x, rect.size.y]


## Читает константу из реального игрового контракта без обратного preload GameContext.
static func game_constant(game: Node, key: StringName) -> Variant:
	var script: Script = game.get_script()
	while script != null:
		var constants := script.get_script_constant_map()
		if constants.has(key):
			return constants[key]
		script = script.get_base_script()
	assert(false, "Unknown game constant: %s" % key)
	return null
