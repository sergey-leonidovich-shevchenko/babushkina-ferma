@warning_ignore_start("unsafe_method_access", "unsafe_call_argument")
extends RefCounted

const Session := preload("res://tools/qa/performance/soak/stock_session.gd")
const Basement := preload("res://scripts/systems/basement_system.gd")
const Menu := preload("res://scripts/systems/basement_input_system.gd")
const HOME := "cottage_interior"
const CELLAR := "cellar_workshop"
const CELLAR_APPROACH := Vector2(768, 500)
const CELL := Vector2i(25, 20)
const BOARD := Vector2(528, 442)
const MATERIALS := ["wood", "stone", "sawdust", "slag"]


static func run(session: Session) -> bool:
	if not await session.transition(
		"cellar-enter", HOME, CELLAR, CELLAR_APPROACH, "interior_link:cellar_workshop"
	):
		return false
	if not await _board(session, "blueprint-approach", 0):
		return false
	if Menu.selected(session.game).get("kind") != "workbench":
		return session.fail("first stock blueprint is no longer a workbench")
	if not await session.mark("blueprint-open", {"tab": 0, "kind": "workbench"}):
		return false
	var id := await _reserve(session)
	if id <= 0 or not await _build(session, id) or not await _remove(session, id):
		return false
	return await _leave_by_stairs(session)


static func _leave_by_stairs(session: Session) -> bool:
	if not await session.move("cellar-exit", CELLAR, Vector2(240, 352)):
		return false
	var game := session.game
	var nearest: String = game.nearest_interaction()
	if nearest != "interior_exit":
		return session.fail("stair approach does not offer the cellar exit")
	# Walking into the trigger disarms immediate re-entry at the linked spawn in the house.
	session.keys.key(KEY_W, true)
	var arrived := await session.keys.wait_for(
		func() -> bool: return game.get("current_location") == HOME, "cellar stairs", 2_500
	)
	session.keys.key(KEY_W, false)
	var disarmed: bool = game.get("location_transition_armed") == false
	if not arrived or not disarmed or float(game.get("location_transition_cooldown")) <= 0.0:
		return session.fail("automatic stair exit did not settle in the house")
	return await (
		session
		. mark(
			"cellar-exit",
			{
				"nearest_before": nearest,
				"from": CELLAR,
				"activation": "automatic",
				"reentry_disarmed": disarmed,
			},
			HOME
		)
	)


static func _board(session: Session, label: String, desired: int) -> bool:
	if not await session.move(label, CELLAR, BOARD):
		return false
	var game := session.game
	if game.nearest_interaction() != "basement_board":
		return session.fail("board E context is unavailable")
	session.keys.tap(KEY_E)
	var menu := Basement.ui(game)
	for _turn in 3:
		if bool(menu.open) and int(menu.tab) == desired:
			return true
		session.keys.tap(KEY_TAB)
	return session.fail("stock Tab did not select blueprint tab %d" % desired)


static func _counts(game: Node) -> Dictionary:
	var result := {}
	for kind: String in MATERIALS:
		result[kind] = int(game.inventory_item_count(kind))
	return result


static func _difference(before: Dictionary, after: Dictionary) -> Dictionary:
	var result := {}
	for kind: String in MATERIALS:
		var delta := int(after[kind]) - int(before[kind])
		if delta != 0:
			result[kind] = delta
	return result


static func _reserve(session: Session) -> int:
	var game := session.game
	var before := _counts(game)
	session.keys.tap(KEY_ENTER)
	var menu := Basement.ui(game)
	if not bool(menu.placing):
		session.fail("stock Enter did not open placement")
		return 0
	for _step in range(int(menu.x), CELL.x):
		session.keys.tap(KEY_RIGHT)
	for _step in range(int(menu.y), CELL.y):
		session.keys.tap(KEY_DOWN)
	if Vector2i(int(menu.x), int(menu.y)) != CELL:
		session.fail("placement cursor did not reach the requested cell")
		return 0
	session.keys.tap(KEY_ENTER)
	var objects: Array = Basement.state(game).objects
	if objects.size() != 1:
		session.fail("stock placement was refused: " + str(game.get("message")))
		return 0
	var item: Dictionary = objects[0]
	var id := int(item.id)
	var cost := _difference(_counts(game), before)
	if item.phase != "building" or int(item.id) <= 0 or cost != {"wood": 8, "stone": 6}:
		session.fail("placement did not reserve materials and create one paid pile")
		return 0
	if not await (
		session
		. mark(
			"workbench-reserved",
			{
				"id": id,
				"phase": item.phase,
				"kind": item.kind,
				"cell": [item.x, item.y],
				"direction": item.direction,
				"level": item.level,
				"cost": cost,
			}
		)
	):
		return 0
	return id


static func _build(session: Session, id: int) -> bool:
	var game := session.game
	var item := Basement.object(game, id)
	var target := Basement.Layout.center(Basement.Layout.approach_cell(item))
	if not await session.move("workbench-approach", CELLAR, target):
		return false
	var prior := int(game.get("energy"))
	session.keys.key(KEY_E, true)
	var held := int(Basement.ui(game).holding) == id
	var ready := (
		held
		and await session.keys.wait_for(
			func() -> bool: return item.phase == "ready", "held construction", 9_000
		)
	)
	var consumed := prior - int(game.get("energy"))
	session.keys.key(KEY_E, false)
	if not ready or consumed != 5 or float(item.work) != 5.0:
		return session.fail("held construction did not finish, stamina spent %d" % consumed)
	return await (
		session
		. mark(
			"workbench-ready",
			{
				"id": id,
				"phase": item.phase,
				"holding_observed": held,
				"work": item.work,
				"energy_spent": consumed,
			}
		)
	)


static func _remove(session: Session, id: int) -> bool:
	if not await _board(session, "dismantle-approach", 2):
		return false
	var game := session.game
	if int(Menu.selected(game).get("id", 0)) != id:
		return session.fail("dismantle tab selected the wrong bench")
	var before := _counts(game)
	session.keys.tap(KEY_ENTER)
	var salvage := _difference(before, _counts(game))
	session.keys.tap(KEY_ESCAPE)
	var absent := Basement.object(game, id).is_empty()
	if not absent or salvage != {"wood": 4, "stone": 3, "sawdust": 4, "slag": 3}:
		return session.fail("stock dismantle did not return the expected materials")
	return await session.mark(
		"workbench-dismantled", {"id": id, "tab": 2, "absent": absent, "salvage": salvage}
	)
