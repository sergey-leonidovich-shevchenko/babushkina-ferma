# Use the cabinet and selected item from the stock UI state.
@warning_ignore_start("unsafe_call_argument")
extends RefCounted

const Session := preload("res://tools/qa/performance/soak/stock_session.gd")
const Cabinet := preload("res://scripts/systems/dev_cabinet_system.gd")
const Grid := preload("res://scripts/systems/storage_grid_system.gd")
const Events := preload("res://scripts/systems/world_event_system.gd")
const HOME := "cottage_interior"
const CABINET_AISLE := Vector2(204, 453)
const CABINET_APPROACH := Vector2(204, 402)


static func run(session: Session) -> bool:
	if not await session.move("cabinet-aisle", HOME, CABINET_AISLE):
		return false
	if not await session.move("cabinet-approach", HOME, CABINET_APPROACH):
		return false
	var game := session.game
	var nearest: String = game.call("nearest_interaction")
	var eclipse := Events.eclipse_active(int(game.get("day")), float(game.get("game_minutes")))
	if nearest != "interior_service:dev_cabinet":
		return session.fail("cabinet E context differs: %s (eclipse=%s)" % [nearest, eclipse])
	session.keys.tap(KEY_E)
	if not Cabinet.active(game) or int(Grid.state(game, true)["side"]) != 1:
		return session.fail("stock E did not open the cabinet on the supply side")
	var stocked := JSON.stringify(Cabinet.state(game)["stock"], "", true).sha256_text()
	var items: Array[String] = []
	var frames: Array[Dictionary] = []
	for input: Key in [KEY_NONE, KEY_RIGHT, KEY_LEFT]:
		if input != KEY_NONE:
			session.keys.tap(input)
		var selected := Grid.selected(game, true)
		var frame := await session.presented("cabinet-item " + selected)
		if (
			selected.is_empty()
			or frame.is_empty()
			or not Cabinet.active(game)
			or Grid.selected(game, true) != selected
		):
			return session.fail("cabinet selection changed before the displayed frame")
		items.append(selected)
		frames.append(frame)
	if items[0] == items[1] or items[0] != items[2]:
		return session.fail("Right/Left did not change and restore cabinet focus")
	if (
		session.calibration
		and (
			frames[0]["icon_sha256"] == frames[1]["icon_sha256"]
			or frames[0]["icon_sha256"] != frames[2]["icon_sha256"]
		)
	):
		return session.fail("cabinet icon did not visibly follow A/B/A focus")
	if not await (
		session
		. mark(
			"cabinet-open",
			{
				"side": 1,
				"nearest_before": nearest,
				"eclipse_active": eclipse,
				"first_item": items[0],
				"right_item": items[1],
				"left_item": items[2],
				"all_three_previews_presented": true,
				"selection_frames": frames,
				"stock_digest": stocked,
			}
		)
	):
		return false
	session.keys.tap(KEY_ESCAPE)
	var closing := JSON.stringify(Cabinet.state(game)["stock"], "", true).sha256_text()
	if Cabinet.active(game) or stocked != closing:
		return session.fail("cabinet Escape or stock conservation failed")
	if not await session.mark("cabinet-close", {"active": false, "stock_digest": closing}):
		return false
	return await session.move("cabinet-departure", HOME, CABINET_AISLE)
