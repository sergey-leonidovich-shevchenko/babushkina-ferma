extends RefCounted

const Grid := preload("res://scripts/systems/storage_grid_system.gd")
const Layout := preload("res://scripts/presentation/storage_grid_layout.gd")
const Cabinet := preload("res://scripts/systems/dev_cabinet_system.gd")
const Locale := preload("res://scripts/systems/dev_cabinet_locale.gd")
const GameLocale := preload("res://scripts/systems/locale_system.gd")
const Style := preload("res://scripts/presentation/moon_theme.gd")
const View := preload("res://scripts/presentation/storage_view_cache.gd")
const Assets := preload("res://scripts/systems/visual_asset_system.gd")
const ItemPresentation := preload("res://scripts/systems/item_presentation_system.gd")
const Inventory := preload("res://scripts/systems/inventory_system.gd")
const UiScale := preload("res://scripts/systems/ui_scale_system.gd")
const FONT := preload("res://assets/game/fonts/ui_font.tres")
const AMOUNTS := [1, 10, 100, -1]


## Показывает полное имя, крупное превью, оба остатка и действие нужного направления.
static func draw(
	game: Node2D, cabinet: bool, kind: String, data: Dictionary, preview: Dictionary
) -> void:
	var counts: Array = data.counts
	var bag: Dictionary = counts[0]
	var chest: Dictionary = counts[1]
	var name: String = game.call("inventory_item_name", kind)
	var fitted: int = title_size(game, name)
	game.draw_multiline_string(
		FONT,
		Layout.TITLE.position + Vector2(0, FONT.get_ascent(fitted)),
		name,
		HORIZONTAL_ALIGNMENT_CENTER,
		Layout.TITLE.size.x,
		fitted,
		-1,
		Style.TEXT
	)
	_draw_preview(game, kind, preview)
	Style.text(
		game,
		Rect2(394, 374, 224, 22),
		Locale.text(game, "bag", [bag.get(kind, 0)]),
		12,
		Style.MUTED,
		HORIZONTAL_ALIGNMENT_CENTER
	)
	Style.text(
		game,
		Rect2(394, 400, 224, 22),
		(
			Locale.text(game, "stock", [chest.get(kind, 0)])
			if cabinet
			else GameLocale.ui("chest_column") + ": " + str(chest.get(kind, 0))
		),
		12,
		Style.ACCENT,
		HORIZONTAL_ALIGNMENT_CENTER
	)
	var detail := description(game, kind)
	var size: int = UiScale.fitted_multiline_font_size(game, FONT, detail, 224, 42, 11)
	game.call(
		"draw_ui_multiline_string",
		FONT,
		Vector2(394, 432 + FONT.get_ascent(size)),
		detail,
		HORIZONTAL_ALIGNMENT_CENTER,
		224,
		42,
		11,
		3,
		Style.MUTED
	)
	var side: int = Grid.state(game, cabinet).side
	for index in AMOUNTS.size():
		var amount: int = 999 if cabinet and index == 3 else AMOUNTS[index]
		var label: String = (
			Locale.text(game, "take" if side == 1 else "put", [amount])
			if amount > 0
			else Locale.text(game, "stack")
		)
		var stock: Dictionary = counts[side]
		var enabled: bool = stock.get(kind, 0) > 0
		if side == 1 and kind in Cabinet.UNIQUE:
			enabled = enabled and bag.get(kind, 0) == 0 and index == 0
		if not cabinet and side == 0 and kind == "home_chest":
			enabled = false
		Style.button(game, Layout.transfer(index), label, false, enabled)


## Вписывает полное имя по ширине, включая длинные слова без переноса.
static func title_size(game: Node, name: String) -> int:
	var size: int = UiScale.fitted_multiline_font_size(
		game, FONT, name, Layout.TITLE.size.x, Layout.TITLE.size.y, 18
	)
	while size > 6:
		var measured: Vector2 = FONT.get_multiline_string_size(
			name, HORIZONTAL_ALIGNMENT_CENTER, Layout.TITLE.size.x, size
		)
		if measured.x <= Layout.TITLE.size.x and measured.y <= Layout.TITLE.size.y:
			break
		size -= 1
	return size


## Даёт действующий эффект, характеристики снаряжения или описание назначения обычного материала.
static func description(game: Node, kind: String) -> String:
	var effect: String = ItemPresentation.effect_text(game, kind)
	if not effect.is_empty():
		return effect
	var stats: Dictionary = ItemPresentation.stats(game, kind)
	var rows: Array[String] = []
	for key: String in stats:
		rows.append(GameLocale.ui("item_stat_" + key) + " +" + str(stats[key]))
	return " · ".join(rows) if not rows.is_empty() else GameLocale.ui(Inventory.detail_key(kind))


## Рисует готовый пакет теми же цветами и в тех же границах, что и обычная иконка.
static func _draw_preview(game: Node2D, kind: String, visual: Dictionary) -> void:
	var rect := View.DETAIL_ICON
	var texture: Texture2D = visual.get("texture")
	if texture != null:
		var destination := Assets.fitted_icon_rect(rect) if visual.square else rect
		var tint: Color = visual.tint
		game.draw_texture_rect(texture, destination, false, tint)
		return
	var center := rect.get_center()
	var radius := minf(rect.size.x, rect.size.y) * 0.38
	var color: Color = game.call("inventory_item_color", kind)
	var glyph: String = game.call("fallback_item_glyph", kind)
	game.draw_circle(center, radius, color)
	game.draw_circle(center, radius, Color(0.95, 0.9, 0.72, 0.88), false, 2.0)
	game.draw_string(
		FONT,
		center + Vector2(-rect.size.x * 0.32, 4),
		glyph,
		HORIZONTAL_ALIGNMENT_CENTER,
		rect.size.x * 0.64,
		maxi(8, int(rect.size.y * 0.24)),
		Color("172b26")
	)
