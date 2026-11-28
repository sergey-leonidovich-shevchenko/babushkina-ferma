extends "res://tests/suites/suite_base.gd"

const Grid := preload("res://scripts/systems/storage_grid_system.gd")
const Cabinet := preload("res://scripts/systems/dev_cabinet_system.gd")
const Controls := preload("res://scripts/systems/storage_grid_input.gd")
const Prepared := preload("res://scripts/presentation/prepared_item_icon_system.gd")
const View := preload("res://scripts/presentation/storage_view_cache.gd")

var _prepare: Callable


## Проверяет подготовку, переоткрытие и вытеснение через штатный цикл кадра.
func run(prepare_fixture: Callable) -> void:
	_prepare = prepare_fixture
	test_preview_draw_uses_only_ready_textures()
	test_rapid_input_keeps_only_latest_preview()
	test_reopening_discards_old_preview_request()
	test_preview_reloads_after_eviction_outside_draw()


## Проверяет холодный выбор, смену до обновления, повторный выбор и отмену при закрытии.
func test_preview_draw_uses_only_ready_textures() -> void:
	var game := make_game() as GameScript
	_prepare.call(game)
	Prepared.clear()
	var choices := Grid.items(game, true, 1)
	Grid.select(game, true, 1, choices.find("apple"))
	var first := Grid.selected(game, true)
	var thumbnail: Dictionary = game.VisualAssetSystem.item_draw_visual(first, 40)
	var cold_thumbnail_is_reused: bool = (
		View.preview(game, first, Grid.state(game, true)).texture == thumbnail.texture
		and Prepared.cache_info().preview_load_requests == 0
	)
	expect(
		cold_thumbnail_is_reused,
		"a cold detail draws its own ready thumbnail without loading a large texture"
	)
	Grid.select(game, true, 1, choices.find("bread"))
	var last := Grid.selected(game, true)
	game._process(0.0)
	var preview := View.preview(game, last, Grid.state(game, true))
	var latest_preview_is_ready: bool = (
		preview.get("prepared_role") == "preview"
		and Prepared.cache_info().preview_ids == [last]
		and Prepared.cache_info().preview_load_requests == 1
	)
	expect(
		latest_preview_is_ready,
		"the update loads only the latest selected item and the draw reuses it"
	)
	Prepared.clear()
	var after_clear := View.preview(game, last, Grid.state(game, true))
	var old_preview_is_cleared: bool = (
		after_clear.texture == null and Prepared.cache_info().preview_load_requests == 0
	)
	expect(
		old_preview_is_cleared,
		"a cleared catalogue never draws a stale texture or loads a replacement during draw"
	)
	Cabinet.close(game)
	game._process(0.0)
	var pending_preview_is_cleared: bool = (
		not game.has_meta(View.PREVIEW_META) and Prepared.cache_info().preview_load_requests == 0
	)
	expect(pending_preview_is_cleared, "closing the cabinet discards the pending preview")
	game.free()


## Быстрые клавиши возвращают выбор к A до того, как обновление прочитает заявку.
func test_rapid_input_keeps_only_latest_preview() -> void:
	var game := make_game() as GameScript
	_prepare.call(game)
	Prepared.clear()
	var choices := Grid.items(game, true, 1)
	var index := choices.find("apple")
	Grid.select(game, true, 1, index)
	var grid := Grid.state(game, true)
	var first := Grid.selected(game, true)
	var thumbnail: Dictionary = game.VisualAssetSystem.item_draw_visual(first, 40)
	View.preview(game, first, grid)
	game._input(key_event(KEY_RIGHT, KEY_RIGHT, true))
	var second := Grid.selected(game, true)
	var second_waiting := View.preview(game, second, grid)
	game._input(key_event(KEY_LEFT, KEY_LEFT, true))
	expect(
		first != second and Grid.selected(game, true) == first and second_waiting.texture == null,
		"normal cabinet keyboard input selects B, then returns to A"
	)
	var return_keeps_thumbnail: bool = (
		View.preview(game, first, grid).texture == thumbnail.texture
		and Prepared.cache_info().preview_load_requests == 0
	)
	expect(return_keeps_thumbnail, "return to A cannot display or synchronously load B")
	game._process(0.0)
	var final_preview_is_cached: bool = (
		View.preview(game, first, grid).get("prepared_role") == "preview"
		and Prepared.cache_info().preview_ids == [first]
	)
	expect(final_preview_is_cached, "only the final selected item enters the large preview cache")
	game.free()


## Закрытие и открытие между обновлениями создают другую сетку даже с прежним выбором.
func test_reopening_discards_old_preview_request() -> void:
	var game := make_game() as GameScript
	_prepare.call(game)
	game.home_chest_owned = true
	for cabinet: bool in [true, false]:
		if not cabinet:
			expect(game.StorageSystem.open(game), "installed chest opens through the game system")
		Prepared.clear()
		var before := Grid.state(game, cabinet)
		var selected := Grid.selected(game, cabinet)
		expect(not selected.is_empty(), "storage fixture has a selection")
		View.preview(game, selected, before)
		Controls.close(game, cabinet)
		var opened: bool = Cabinet.open(game) if cabinet else game.StorageSystem.open(game)
		expect(
			opened and not is_same(before, Grid.state(game, cabinet)), "reopen replaces the grid"
		)
		game._process(0.0)
		var old_request_is_discarded: bool = (
			not game.has_meta(View.PREVIEW_META)
			and Prepared.cache_info().preview_load_requests == 0
		)
		expect(
			old_request_is_discarded, "reopening before the next update discards the old request"
		)
		var grid := Grid.state(game, cabinet)
		selected = Grid.selected(game, cabinet)
		View.preview(game, selected, grid)
		game._process(0.0)
		var fresh_window_preview_is_ready: bool = (
			View.preview(game, selected, grid).get("prepared_role") == "preview"
			and Prepared.cache_info().preview_ids == [selected]
		)
		expect(
			fresh_window_preview_is_ready,
			"new window draws the preview requested by its own selection"
		)
		Controls.close(game, cabinet)
	game.free()


## После вытеснения новый draw показывает миниатюру того же вида, затем принимает новое превью.
func test_preview_reloads_after_eviction_outside_draw() -> void:
	var game := make_game() as GameScript
	_prepare.call(game)
	Prepared.clear()
	var choices := Grid.items(game, true, 1)
	Grid.select(game, true, 1, choices.find("apple"))
	var selected := Grid.selected(game, true)
	var grid := Grid.state(game, true)
	var thumbnail: Dictionary = game.VisualAssetSystem.item_draw_visual(selected, 40)
	var prior: Dictionary = game.VisualAssetSystem.item_draw_visual(selected, 104)
	var others := choices.filter(func(kind: String) -> bool: return kind != selected)
	for other: String in others.slice(0, Prepared.PREVIEW_LIMIT):
		game.VisualAssetSystem.item_draw_visual(other, 104)
	var before: Dictionary = Prepared.cache_info()
	var old_preview_is_evicted: bool = (
		selected not in before.preview_ids and before.large == Prepared.PREVIEW_LIMIT
	)
	expect(old_preview_is_evicted, "LRU evicts the hidden preview")
	var eviction_uses_thumbnail: bool = (
		View.preview(game, selected, grid).texture == thumbnail.texture
		and Prepared.cache_info().preview_load_requests == before.preview_load_requests
	)
	expect(
		eviction_uses_thumbnail,
		"draw shows the selected thumbnail without loading the evicted preview"
	)
	game._process(0.0)
	var recovered := View.preview(game, selected, grid)
	var cached_ids: Array[String] = Prepared.cache_info().preview_ids
	var reloaded_preview_is_ready: bool = (
		recovered.get("prepared_role") == "preview"
		and recovered.texture != prior.texture
		and cached_ids.back() == selected
		and Prepared.cache_info().preview_load_requests == before.preview_load_requests + 1
	)
	expect(reloaded_preview_is_ready, "update restores the chosen preview and the draw reuses it")
	game.free()
