extends "res://tests/suites/suite_base.gd"

const Chapter := preload("res://scripts/systems/first_chapter_system.gd")


## Запускает сценарии последовательности главы, ремонта, наград, локализации и сохранения.
func run() -> void:
	preload("res://tests/suites/first_week_route_suite.gd").new(context).run()
	test_five_day_route_uses_real_events_in_order()
	test_bridge_repair_gates_only_first_forest_departure()
	test_ship_and_cave_return_keep_their_routes()
	preload("res://tests/suites/world_gate_input_suite.gd").new(context).run()
	test_guardian_secret_and_reward_complete_chapter()
	test_chapter_copy_and_state_survive_locale_and_save()


## Сценарий: выполненные действия продвигают главу без искусственных календарных замков.
## Исходное состояние: новая игра на первом дне без выполненных сюжетных событий.
## Ожидаемый результат: порядок целей сохраняется, а готовый этап не требует лишнего сна.
func test_five_day_route_uses_real_events_in_order() -> void:
	var game := make_game() as GameScript
	var value: Dictionary = Chapter.state(game)
	expect(
		Chapter.stage(game) == 0 and Chapter.objective(game).contains("бабуш"),
		"first chapter begins with the grandmother objective"
	)
	for event_name: String in ["talk", "plant", "shop"]:
		Chapter.observe(game, event_name)
	expect(
		(
			Chapter.stage(game) == 3
			and Chapter.objective(game).contains("Полей")
			and is_equal_approx(Chapter.progress(game), 0.25)
		),
		"harvest objective explains watering instead of an artificial day gate"
	)
	Chapter.observe(game, "harvest")
	Chapter.observe(game, "quest_complete")
	var events: Dictionary = value["events"]
	expect(
		(
			Chapter.stage(game) == 5
			and is_same(events["harvest"], true)
			and is_same(events["quest_complete"], true)
		),
		"real harvest and delivery advance immediately"
	)
	game.day = 2
	Chapter.update(game)
	expect(
		Chapter.stage(game) == 5 and Chapter.objective(game).contains("Агаф"),
		"next objective names the relevant villager"
	)
	Chapter.observe(game, "mission_accept")
	expect(Chapter.stage(game) == 6, "a real request opens bridge repair without waiting")
	game.day = 3
	Chapter.update(game)
	expect(Chapter.stage(game) == 6, "third day opens the physical bridge repair objective")
	game.free()


## Сценарий: восточная граница до ремонта объясняет блокировку, а строительный узел списывает
## точную стоимость.
## Исходное состояние: глава дошла до ремонта, в рюкзаке сначала нет, затем достаточно
## древесины и камня.
## Ожидаемый результат: ресурсы не списываются частично, после ремонта переход в лес
## становится доступен.
func test_bridge_repair_gates_only_first_forest_departure() -> void:
	var game := make_game() as GameScript
	var value := Chapter.state(game)
	value["stage"] = 6
	game.day = 3
	game.game_minutes = 720.0
	game.state.player.adventure_ui.creation_open = false
	GameScript.FarmLifeSystem.state(game).cutscene = ""
	GameScript.InputSystem.apply_control_preset("standard")
	game.current_location = "overworld"
	expect(
		not Chapter.can_use_world_gate(game) and game.message.contains("переправ"),
		"unrepaired first departure gives a clear gate reason"
	)
	var wood_before: int = game.inventory_item_count("wood")
	var stone_before: int = game.inventory_item_count("stone")
	Chapter.repair_bridge(game)
	expect(
		(
			is_same(value["bridge_repaired"], false)
			and game.inventory_item_count("wood") == wood_before
			and game.inventory_item_count("stone") == stone_before
		),
		"failed repair never consumes a partial cost"
	)
	game.change_inventory_count("wood", Chapter.REPAIR_WOOD)
	game.change_inventory_count("stone", Chapter.REPAIR_STONE)
	game.player = Chapter.REPAIR_POSITION
	expect(
		(
			GameScript.NavigationSystem.is_walkable(game, game.player)
			and game.nearest_interaction() == "chapter_bridge"
		),
		"repair marker is a reachable context near the bridge"
	)
	game._input(key_event(KEY_E, KEY_E, true))
	game._input(key_event(KEY_E, KEY_E, false))
	expect(
		is_same(value["bridge_repaired"], true) and Chapter.stage(game) == 7,
		"exact materials restore the bridge and advance the chapter"
	)
	expect(
		(
			game.inventory_item_count("wood") == wood_before
			and game.inventory_item_count("stone") == stone_before
		),
		"successful bridge repair consumes the exact added materials"
	)
	expect(
		Chapter.can_use_world_gate(game) and game.tutorial_events_completed.has("chapter_bridge"),
		"repaired crossing unlocks the automatic forest gate and tutorial"
	)
	game.player = Vector2(2216, 792)
	_press_world_gate(game)
	expect(
		(
			game.current_location == "forest"
			and Chapter.stage(game) == 8
			and game.player == Vector2(220, 430)
		),
		"forest gate completes the crossing milestone and preserves the forest spawn"
	)
	game.player = Vector2(2160, 760)
	_press_world_gate(game)
	var arrival := game.player
	expect(
		(
			game.current_location == "overworld"
			and Chapter.stage(game) == 8
			and is_same(value["bridge_repaired"], true)
			and is_same(value["completed"], false)
			and GameScript.NavigationSystem.is_walkable(game, arrival)
		),
		"early return preserves the chapter and places the hero on walkable village ground"
	)
	game._input(key_event(KEY_D, KEY_D, true))
	GameScript.GameLoop.update_player(game, 1.0 / float(Engine.physics_ticks_per_second))
	game._input(key_event(KEY_D, KEY_D, false))
	expect(
		game.current_location == "overworld" and game.player.x > arrival.x,
		"the first rightward step after early forest return is possible"
	)
	game.free()


## Проверяет ручные ворота через тот же маршрутизатор ввода, который обрабатывает E в игре.
func _press_world_gate(game: GameScript) -> void:
	expect(
		(
			game.nearest_interaction() == "world_gate"
			and GameScript.LocationTransitionSystem.nearest_transition(game).is_empty()
		),
		"E selects the manual world gate outside the automatic trigger"
	)
	game._input(key_event(KEY_E, KEY_E, true))
	game._input(key_event(KEY_E, KEY_E, false))


## Проверяет последний общий переход и отдельную дверь входной пещеры.
func test_ship_and_cave_return_keep_their_routes() -> void:
	var game := make_game() as GameScript
	game.current_location = "pirate_ship"
	game.player = game.world_gate_position
	var village_start: Vector2 = GameScript.VillageLayoutSystem.MapData.START
	game.slime_alive = true
	game.slime_position = village_start
	expect(
		(
			GameScript.LocationTransitionSystem.activate(game, "world_gate")
			and game.current_location == "overworld"
			and game.player != village_start
			and GameScript.NavigationSystem.is_walkable(game, game.player)
		),
		"the ship finds a safe village arrival when the usual fallback is occupied"
	)
	game.enter_cave()
	game.player = game.cave_exit_position
	expect(
		(
			GameScript.LocationTransitionSystem.activate(game, "cave_exit")
			and game.current_location == "overworld"
			and game.player == game.cave_entrance_position - Vector2(100, 0)
		),
		"the specialized cave exit keeps its own surface arrival"
	)
	game.free()


## Сценарий: лесной страж, тайник, поручение травницы и выбор награды завершают главу только
## один раз.
## Исходное состояние: четвёртый день, герой вошёл в лес и глава ждёт сильнейшее хищное растение.
## Ожидаемый результат: ранний противник не подходит, а страж и последующие события открывают
## уникальную награду пятого дня.
func test_guardian_secret_and_reward_complete_chapter() -> void:
	var game := make_game() as GameScript
	var value: Dictionary = Chapter.state(game)
	value["stage"] = 8
	game.day = 4
	Chapter.on_enemy_defeated(game, {"location": "forest", "kind": "plant", "level": 4})
	expect(Chapter.stage(game) == 8, "ordinary forest plant cannot replace the chapter guardian")
	Chapter.on_enemy_defeated(game, {"location": "forest", "kind": "plant", "level": 5})
	expect(
		Chapter.stage(game) == 9 and game.tutorial_events_completed.has("chapter_guardian"),
		"level five grove guardian advances the real combat objective"
	)
	Chapter.observe(game, "secret_puzzle")
	expect(Chapter.stage(game) == 10, "forest secret advances the rare seed objective")
	game.mission_states["side_seed"] = GameScript.QuestSystem.COMPLETED
	Chapter.update(game)
	expect(
		is_same(value["reward_pending"], true),
		"completed seed request opens the reward immediately"
	)
	game.day = 5
	Chapter.update(game)
	expect(
		is_same(value["reward_pending"], true) and Chapter.modal_active(game),
		"fifth day opens a modal three-way reward choice"
	)
	var saplings: int = game.inventory_item_count("fruit_sapling")
	var seeds: int = game.inventory_item_count("rare_seeds")
	var points: int = game.skill_points
	expect(Chapter.select_reward(game, 0), "farmer reward can be selected")
	expect(
		(
			is_same(value["completed"], true)
			and is_same(value["reward_choice"], "farmer")
			and is_same(value["reward_pending"], false)
		),
		"reward choice permanently completes the chapter"
	)
	expect(
		(
			game.inventory_item_count("fruit_sapling") == saplings + 3
			and game.inventory_item_count("rare_seeds") == seeds + 2
			and game.skill_points == points + 1
		),
		"farmer route grants physical items profession XP and one choice point"
	)
	expect(not Chapter.select_reward(game, 1), "completed chapter cannot duplicate another reward")
	game.free()


## Сценарий: весь текст главы доступен на шести языках, а вложенное состояние проходит
## обычный save/load.
## Исходное состояние: отремонтированный мост и незавершённая глава с выбранной локалью.
## Ожидаемый результат: строки непустые на каждом языке, после загрузки сохраняются этап,
## события и мост.
func test_chapter_copy_and_state_survive_locale_and_save() -> void:
	var game := make_game() as GameScript
	for locale: String in GameScript.LocaleSystem.LOCALES:
		GameScript.LocaleSystem.current = locale
		expect(
			not Chapter.word(game, "title").is_empty() and not Chapter.objective(game).is_empty(),
			"chapter title and objective are localized for %s" % locale
		)
	GameScript.LocaleSystem.current = "ru"
	var value: Dictionary = Chapter.state(game)
	value["stage"] = 7
	value["bridge_repaired"] = true
	var events: Dictionary = value["events"]
	events["bridge_repaired"] = true
	var path := "user://first-chapter-suite.json"
	expect(
		GameScript.SaveSystem.save_at(game, path),
		"chapter state is accepted by the regular save document"
	)
	var restored := make_game() as GameScript
	expect(GameScript.SaveSystem.load_at(restored, path), "chapter save can be loaded")
	var loaded: Dictionary = Chapter.state(restored)
	var loaded_events: Dictionary = loaded["events"]
	var correct_stage: bool = loaded["stage"] == 7
	expect(
		(
			correct_stage
			and is_same(loaded["bridge_repaired"], true)
			and is_same(loaded_events["bridge_repaired"], true)
		),
		"chapter stage bridge and event memory survive save roundtrip"
	)
	DirAccess.remove_absolute(ProjectSettings.globalize_path(path))
	game.free()
	restored.free()
