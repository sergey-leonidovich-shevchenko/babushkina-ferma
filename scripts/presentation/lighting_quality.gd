extends RefCounted

const Version := preload("res://scripts/presentation/visual_version.gd")
const META := &"lighting_quality"
const OVERWORLD_META := &"overworld_lighting_quality"
const STANDARD := &"standard"
const HIGH := &"high"
const LOW := &"low"
const OFF := &"off"
const LOW_ALPHA := 0.65
const LOCATIONS: Array[String] = ["overworld", "cottage_interior"]


## Неизвестное значение сохраняет обычный рисунок вместо случайного выключения света.
static func normalize(value: Variant) -> StringName:
	if value is String or value is StringName:
		if value == HIGH:
			return HIGH
		if value == LOW:
			return LOW
		if value == OFF:
			return OFF
	return STANDARD


## Наследует профиль ближайшего canvas, ограничивая изменение первой картой и существующим домом.
static func profile(canvas: Node) -> StringName:
	var owner := canvas
	var selected := STANDARD
	var found := false
	while owner != null:
		if not found and owner.has_meta(META):
			selected = normalize(owner.get_meta(META))
			found = true
		var location: Variant = owner.get("current_location")
		if location is String:
			if location == "overworld":
				if not found:
					selected = normalize(owner.get_meta(OVERWORLD_META, STANDARD))
				return selected if Version.enabled(owner) else STANDARD
			if location not in LOCATIONS:
				return STANDARD
			break
		owner = owner.get_parent()
	return STANDARD if selected == HIGH else selected


## Меняет только временные метаданные владельца и обновляет оба его рисующих слоя.
static func set_profile(canvas: CanvasItem, value: Variant) -> void:
	var selected := normalize(value)
	canvas.set_meta(META, selected)
	canvas.queue_redraw()
	var background := canvas.get_node_or_null("WorldBackground") as CanvasItem
	if background != null:
		background.queue_redraw()


## Сохраняет форму календарной кривой; low меняет только alpha, off пропускает затемнение.
static func tint(canvas: Node, color: Color) -> Color:
	var selected := profile(canvas)
	if selected == OFF:
		return Color.TRANSPARENT
	if selected == LOW:
		color.a *= LOW_ALPHA
	return color


## Включает декоративный свет профилей Standard и High.
static func decorative_enabled(canvas: Node) -> bool:
	var selected := profile(canvas)
	return selected == STANDARD or selected == HIGH
