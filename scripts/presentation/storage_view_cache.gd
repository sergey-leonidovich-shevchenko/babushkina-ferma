extends RefCounted

const Cabinet := preload("res://scripts/systems/dev_cabinet_system.gd")
const Sorting := preload("res://scripts/systems/storage_sort_system.gd")
const Grid := preload("res://scripts/systems/storage_grid_system.gd")
const Layout := preload("res://scripts/presentation/storage_grid_layout.gd")
const Prepared := preload("res://scripts/presentation/prepared_item_icon_system.gd")
const Assets := preload("res://scripts/systems/visual_asset_system.gd")
const Inventory := preload("res://scripts/systems/inventory_system.gd")
const GameLocale := preload("res://scripts/systems/locale_system.gd")
const GameState := preload("res://scripts/state/game_state.gd")
const META := "storage_view_cache"
const PREVIEW_META := "storage_preview"
const DETAIL_ICON := Rect2(446, 262, 120, 104)
const GLYPH := {"texture": null, "square": true}


## Сохраняет последний снимок, учитывая прямое изменение или загрузку состояния.
static func snapshot(game: Node, cabinet: bool) -> Dictionary:
	var cache: Dictionary = game.get_meta(META, {})
	var cabinet_state: Dictionary = Cabinet.state(game) if cabinet else {}
	var stock: Dictionary = cabinet_state.stock if cabinet else game.get("home_chest_counts")
	var game_state: GameState = game.get("state")
	var slots: Array = game.get("inventory_slots")
	var key: Array = [
		game_state.inventory.counts.duplicate(),
		slots.duplicate(),
		stock.duplicate(),
		game.get("sword_crafted"),
		game.get("has_pickaxe"),
		game.get("has_fishing_rod"),
		game.get("has_bow"),
		game.get("has_crystal_sword"),
		GameLocale.current,
		Sorting.mode(game, "container"),
		Inventory.ITEM_DATA.size()
	]
	if cabinet:
		key.append_array([cabinet_state.tab, cabinet_state.query])
	var slot := "cabinet" if cabinet else "chest"
	var entry: Dictionary = cache.get(slot, {})
	if entry.get("key", []) == key:
		entry.hits += 1
		var cached_data: Dictionary = entry.data
		return cached_data
	var entry_key: Array = entry.get("key", [])
	if cabinet and not entry_key.is_empty() and entry_key[2] != stock:
		var catalog_cache: Dictionary = cabinet_state.cache
		catalog_cache.clear()
	var counts: Dictionary = {}
	for kind: String in Inventory.ITEM_DATA:
		counts[kind] = game.call("inventory_item_count", kind)
	var all := false
	var matching := false
	for kind: String in counts:
		if counts[kind] <= 0 or (not cabinet and kind == "home_chest"):
			continue
		all = true
		if stock.get(kind, 0) > 0:
			matching = true
	var data: Dictionary = {
		"items": [Grid.items(game, cabinet, 0), Grid.items(game, cabinet, 1)],
		"counts": [counts, stock.duplicate()],
		"all": all,
		"matching": matching
	}
	cache[slot] = {
		"key": key, "data": data, "builds": entry.get("builds", 0) + 1, "hits": entry.get("hits", 0)
	}
	game.set_meta(META, cache)
	return data


## Выбирает центральный предмет из снимка обеих колонок.
static func selected(game: Node, cabinet: bool, data: Dictionary) -> String:
	var state := Grid.state(game, cabinet)
	var items: Array = data.items
	var side: int = state.side
	var choices: Array = items[side]
	var selection: Array = state.selected
	if choices.is_empty():
		return ""
	var index: int = selection[side]
	var kind: String = choices[clampi(index, 0, choices.size() - 1)]
	return kind


## Читает готовую иконку или оставляет одну заявку в состоянии текущей сетки.
static func preview(game: Node, kind: String, grid: Dictionary) -> Dictionary:
	if kind.is_empty():
		game.remove_meta(PREVIEW_META)
		return GLYPH
	var state: Dictionary = game.get_meta(PREVIEW_META, {})
	var current: bool = (
		state.get("kind") == kind
		and state.get("generation") == Prepared.generation
		and is_same(state.get("grid"), grid)
	)
	if current and state.has("packet"):
		var packet: Dictionary = state.packet
		return packet
	var cached: Dictionary = Assets.cached_item_draw_visual(kind, DETAIL_ICON.size.y)
	if not cached.is_empty():
		game.remove_meta(PREVIEW_META)
		return cached
	if not current:
		game.set_meta(PREVIEW_META, {"kind": kind, "generation": Prepared.generation, "grid": grid})
	var thumbnail: Dictionary = Assets.cached_item_draw_visual(kind, Layout.icon(0, 0).size.y)
	return GLYPH if thumbnail.is_empty() else thumbnail


## Готовит последний выбор, пока открыта та же сетка и действует тот же каталог.
static func prepare_preview(game: Node) -> void:
	if not game.has_meta(PREVIEW_META):
		return
	var cabinet := Cabinet.active(game)
	if not cabinet and not game.get("storage_open"):
		game.remove_meta(PREVIEW_META)
		return
	var state: Dictionary = game.get_meta(PREVIEW_META)
	if (
		state.generation != Prepared.generation
		or not is_same(state.grid, Grid.state(game, cabinet))
	):
		game.remove_meta(PREVIEW_META)
		return
	if state.has("packet"):
		return
	var kind := Grid.selected(game, cabinet)
	if kind.is_empty():
		game.remove_meta(PREVIEW_META)
		return
	var packet: Dictionary = Assets.item_draw_visual(kind, DETAIL_ICON.size.y)
	if packet.get("prepared_role") == "preview":
		game.remove_meta(PREVIEW_META)
	else:
		state.kind = kind
		state.packet = packet
	game.call("queue_redraw")


## Даёт счётчики перестроений без доступа к изменяемым спискам и количествам.
static func statistics(game: Node, cabinet: bool) -> Dictionary:
	var cache: Dictionary = game.get_meta(META, {})
	var entry: Dictionary = cache.get("cabinet" if cabinet else "chest", {})
	return {"builds": entry.get("builds", 0), "hits": entry.get("hits", 0)}
