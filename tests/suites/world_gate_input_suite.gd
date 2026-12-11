extends "res://tests/suites/suite_base.gd"

const Chapter := preload("res://scripts/systems/first_chapter_system.gd")
const TeleportStone := preload("res://scripts/systems/qa_teleport_system.gd")
const POTION := "healing_potion"


## Запускает проверки ручного и автоматического действия у общих ворот.
func run() -> void:
	test_blocked_return_preserves_manual_item()


## Проверяет отказ посадки через клавиатуру, геймпад, тач и автоматический переход.
func test_blocked_return_preserves_manual_item() -> void:
	var game := make_game() as GameScript
	game.state.player.profile.created = true
	game.state.player.adventure_ui.creation_open = false
	GameScript.FarmLifeSystem.state(game).cutscene = ""
	GameScript.InputSystem.apply_control_preset("standard")
	game.day = 3
	game.game_minutes = 720.0
	var chapter := Chapter.state(game)
	chapter["stage"] = 8
	chapter["bridge_repaired"] = true
	chapter["completed"] = false
	game.current_location = "forest"
	var forest_approach := Vector2(2160, 760)
	game.player = forest_approach
	game.enemy_nodes.clear()
	game.change_inventory_count(POTION, 6)
	game.hotbar_slots[game.selected_hotbar] = POTION
	game.player_hp = 10
	var initial_count := game.inventory_item_count(POTION)
	var original_hazards := game.hazard_nodes.size()
	_cover_village_arrival(game)

	expect(game.nearest_interaction() == "world_gate", "manual input selects the forest gate")
	expect(
		Chapter.early_return_location(game) == "overworld", "forest gate attempts village arrival"
	)
	var tap := InputEventScreenTouch.new()
	tap.position = Vector2(600, 400)
	tap.pressed = true
	var actions: Array[InputEvent] = [
		key_event(KEY_E, KEY_E, true), joypad_button_event(JOY_BUTTON_A, true), tap
	]
	var devices := PackedStringArray(["E", "A", "touch"])
	var locales := PackedStringArray(["ru", "en", "zh"])
	var messages := PackedStringArray(
		["Место прибытия занято.", "The arrival point is blocked.", "到达点被挡住了。"]
	)
	var prior_locale: String = GameScript.LocaleSystem.current
	for index: int in range(actions.size()):
		GameScript.LocaleSystem.set_locale(locales[index], false)
		game.message = "previous message"
		_dispatch_action(game, actions[index])
		expect(
			game.message == messages[index],
			"%s explains blocked arrival in %s" % [devices[index], locales[index]]
		)
		expect(
			game.current_location == "forest" and game.player == forest_approach,
			"%s leaves the hero at the source when village arrival is blocked" % devices[index]
		)
		expect(
			game.inventory_item_count(POTION) == initial_count and game.player_hp == 10,
			"%s handles blocked arrival without applying the potion" % devices[index]
		)

	GameScript.LocaleSystem.set_locale(prior_locale, false)
	game.message = "previous message"
	var automatic_approach := game.world_gate_position + Vector2(-16, 0)
	game.player = automatic_approach
	game.location_transition_armed = true
	game.location_transition_cooldown = 0.0
	expect(
		GameScript.LocationTransitionSystem.nearest_transition(game) == "world_gate",
		"automatic approach selects the same world gate"
	)
	expect(
		(
			not GameScript.LocationTransitionSystem.update(game, 0.0)
			and game.current_location == "forest"
			and game.player == automatic_approach
			and game.message == "previous message"
			and not game.location_transition_armed
			and (
				game.location_transition_cooldown
				== GameScript.LocationTransitionSystem.REENTRY_DELAY
			)
		),
		"blocked automatic arrival reports no transfer and keeps the reentry delay"
	)
	_check_manual_item_controls(game, actions, devices, forest_approach, original_hazards)
	chapter["bridge_repaired"] = false
	expect(
		(
			not GameScript.LocationTransitionSystem.interact_world_gate(game)
			and game.message == Chapter.word(game, "gate_locked")
		),
		"unavailable world gate keeps the first-chapter message and false result"
	)
	game.free()


## Закрывает весь поисковый круг штатными коллизиями угроз, включая центральную опору.
func _cover_village_arrival(game: GameScript) -> void:
	var start: Vector2 = GameScript.VillageLayoutSystem.MapData.START
	for y: int in range(-288, 289, 48):
		for x: int in range(-288, 289, 48):
			game.hazard_nodes.append({"location": "overworld", "position": start + Vector2(x, y)})


## Отдельно проверяет приоритет QA-камня и штатное применение зелья без контекста ворот.
func _check_manual_item_controls(
	game: GameScript,
	actions: Array[InputEvent],
	devices: PackedStringArray,
	forest_approach: Vector2,
	original_hazards: int
) -> void:
	game.player = forest_approach
	game.change_inventory_count(TeleportStone.KIND, 1)
	game.hotbar_slots[game.selected_hotbar] = TeleportStone.KIND
	for index: int in range(actions.size()):
		_dispatch_action(game, actions[index])
		expect(
			TeleportStone.active(game) and game.inventory_item_count(TeleportStone.KIND) == 1,
			"%s opens the selected QA stone even at the world gate" % devices[index]
		)
		TeleportStone.close(game)

	game.hazard_nodes.resize(original_hazards)
	game.current_location = "overworld"
	game.player = GameScript.VillageLayoutSystem.MapData.START
	game.hotbar_slots[game.selected_hotbar] = POTION
	expect(
		game.nearest_interaction().is_empty(),
		"village control position has no contextual interaction"
	)
	for index: int in range(actions.size()):
		var count := game.inventory_item_count(POTION)
		game.player_hp = 10
		_dispatch_action(game, actions[index])
		expect(
			game.inventory_item_count(POTION) == count - 1 and game.player_hp > 10,
			"%s still applies the selected potion away from the gate" % devices[index]
		)


## Пропускает нажатие и отпускание через обычный ввод игры.
func _dispatch_action(game: GameScript, press: InputEvent) -> void:
	game._input(press)
	var release := press.duplicate() as InputEvent
	release.set("pressed", false)
	game._input(release)
