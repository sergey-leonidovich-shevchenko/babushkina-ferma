extends RefCounted

const Grid := preload("res://scripts/systems/storage_grid_system.gd")
const Layout := preload("res://scripts/presentation/storage_grid_layout.gd")
const Cabinet := preload("res://scripts/systems/dev_cabinet_system.gd")
const Locale := preload("res://scripts/systems/dev_cabinet_locale.gd")
const GameLocale := preload("res://scripts/systems/locale_system.gd")
const Style := preload("res://scripts/presentation/moon_theme.gd")
const View := preload("res://scripts/presentation/storage_view_cache.gd")
const Actions := preload("res://scripts/presentation/storage_actions_renderer.gd")
const Detail := preload("res://scripts/presentation/storage_detail_renderer.gd")


## Рисует обе сетки и общую центральную карточку в уже принятой лунной теме.
static func draw(game: Node2D, cabinet: bool) -> void:
	var value := Grid.state(game, cabinet)
	var data := View.snapshot(game, cabinet)
	var items: Array = data.items
	var right_items: Array = items[1]
	var focused_side: int = value.side
	game.draw_rect(Rect2(0, 0, 1152, 648), Style.BACKGROUND)
	Style.title(
		game,
		Rect2(32, 22, 850, 36),
		Locale.text(game, "title") if cabinet else GameLocale.ui("home_storage"),
		27
	)
	Style.text(
		game,
		Rect2(32, 62, 1000, 22),
		Locale.text(game, "subtitle") if cabinet else Locale.text(game, "storage_subtitle"),
		12,
		Style.MUTED
	)
	Style.button(game, Layout.CLOSE, "×")
	if cabinet:
		draw_catalog_controls(game)
	for side in 2:
		var panel: Rect2 = Layout.PANELS[side]
		Style.panel(game, panel, Style.PANEL, Style.ACCENT if focused_side == side else Style.EDGE)
		var label: String = (
			GameLocale.ui("backpack_column")
			if side == 0
			else (Locale.text(game, "title") if cabinet else GameLocale.ui("chest_column"))
		)
		if side == 1:
			label += " · " + str(right_items.size())
		Style.text(
			game,
			Rect2(
				Layout.grid(side).position + Vector2(0, -34),
				Vector2(Layout.grid(side).size.x - 4, 22)
			),
			label,
			14,
			Style.TEXT
		)
		draw_grid(game, cabinet, side, data)
	Style.panel(game, Layout.DETAIL, Style.INSET)
	var kind := View.selected(game, cabinet, data)
	var preview := View.preview(game, kind, value)
	if not kind.is_empty():
		Detail.draw(game, cabinet, kind, data, preview)
	else:
		Style.text(
			game,
			Layout.TITLE,
			empty_text(game, cabinet, focused_side),
			13,
			Style.MUTED,
			HORIZONTAL_ALIGNMENT_CENTER
		)
	Actions.draw(game, cabinet, data)
	var notice: String = Cabinet.state(game).notice if cabinet else game.get("message")
	Style.text(
		game, Rect2(32, 618, 1088, 13), notice, 10, Style.ACCENT, HORIZONTAL_ALIGNMENT_CENTER
	)
	Style.text(
		game,
		Rect2(32, 632, 1088, 12),
		Locale.text(game, "grid_help"),
		9,
		Style.MUTED,
		HORIZONTAL_ALIGNMENT_CENTER
	)


## Сохраняет восемь категорий и поиск только для содержимого шкафа; рюкзак всегда виден целиком.
static func draw_catalog_controls(game: Node2D) -> void:
	var value := Cabinet.state(game)
	var tab: int = value.tab
	var query: String = value.query
	for index in Cabinet.TABS.size():
		var category: String = Cabinet.TABS[index]
		Style.button(
			game, Rect2(40 + index * 134, 96, 128, 34), Locale.text(game, category), tab == index
		)
	Style.panel(game, Layout.SEARCH, Style.INSET, Style.ACCENT if value.searching else Style.EDGE)
	var text: String = (
		query + ("▏" if value.searching else "")
		if not query.is_empty() or value.searching
		else Locale.text(game, "search")
	)
	Style.text(
		game, Layout.SEARCH.grow(-6), text, 12, Style.TEXT if not query.is_empty() else Style.MUTED
	)
	Style.button(game, Layout.REFILL, Locale.text(game, "refill"))


## Выводит только пять текущих строк и независимый бегунок, а не весь каталог шкафа.
static func draw_grid(game: Node2D, cabinet: bool, side: int, data: Dictionary) -> void:
	var items: Array = data.items
	var choices: Array = items[side]
	var counts: Array = data.counts
	var stock: Dictionary = counts[side]
	var value := Grid.state(game, cabinet)
	var rows: Array = value.rows
	var selected: Array = value.selected
	var focused_side: int = value.side
	var selected_index: int = selected[side]
	var row: int = rows[side]
	var max_row := maxi(0, ceili(choices.size() / float(Layout.columns(side))) - Layout.ROWS)
	row = clampi(row, 0, max_row)
	rows[side] = row
	var first := row * Layout.columns(side)
	var visible_items := mini(Layout.columns(side) * Layout.ROWS, choices.size() - first)
	# Рамки, атлас и глифы рисуются отдельными пакетами.
	for visible in Layout.columns(side) * Layout.ROWS:
		var index := first + visible
		var rect := Layout.slot(side, visible)
		Style.slot(
			game, rect, focused_side == side and index == selected_index and index < choices.size()
		)
	for visible in visible_items:
		game.call("draw_item_icon", choices[first + visible], Layout.icon(side, visible))
	for visible in visible_items:
		var kind: String = choices[first + visible]
		Style.text(
			game,
			Layout.count(side, visible),
			"×" + str(stock.get(kind, 0)),
			11,
			Style.ACCENT,
			HORIZONTAL_ALIGNMENT_CENTER
		)
	if choices.is_empty():
		Style.text(
			game,
			Layout.grid(side).grow(-12),
			empty_text(game, cabinet, side),
			13,
			Style.MUTED,
			HORIZONTAL_ALIGNMENT_CENTER
		)
	Style.panel(game, Layout.track(side), Style.INSET, Style.EDGE)
	game.draw_rect(
		Layout.thumb(side, row, choices.size()),
		Style.ACCENT if focused_side == side else Style.MUTED
	)


## Возвращает размер заголовка существующим проверкам сетки.
static func title_size(game: Node, name: String) -> int:
	return Detail.title_size(game, name)


## Отличает пустой рюкзак или сундук от отсутствующего результата текстового поиска шкафа.
static func empty_text(game: Node, cabinet: bool, side: int) -> String:
	return (
		Locale.text(game, "empty")
		if cabinet and side == 1 and Cabinet.state(game).query != ""
		else GameLocale.ui("empty")
	)
