extends RefCounted

const Session := preload("res://tools/qa/performance/soak/stock_session.gd")
const Outside := preload("res://tools/qa/performance/soak/stock_overworld.gd")
const Cabinet := preload("res://tools/qa/performance/soak/stock_cabinet.gd")
const Workshop := preload("res://tools/qa/performance/soak/stock_workshop.gd")
const HOME := Vector2(576, 500)
const LOCATION := "cottage_interior"
const HOME_DWELL_MS := 3_000


static func run(session: Session, seconds: int) -> bool:
	session.phase = 0
	if not at_anchor(session.anchor()):
		return session.fail("loop did not begin at the home anchor")
	if not await session.mark("home-start", session.anchor()):
		return false
	var start: int = session.action_rows.back()["presented_us"]
	if (
		not await Outside.run(session)
		or not await Cabinet.run(session)
		or not await Workshop.run(session)
	):
		return false
	if not await session.move("home-return", LOCATION, HOME):
		return false
	if (
		not at_anchor(session.anchor())
		or not await session.mark("home-checkpoint", session.anchor())
	):
		return session.fail("did not return to the home anchor")
	var deadline := start + seconds * 1_000_000
	if deadline - Time.get_ticks_usec() < HOME_DWELL_MS * 1_000:
		return session.fail("route missed the home dwell budget")
	while Time.get_ticks_usec() < deadline:
		if not session.window_valid() or not at_anchor(session.anchor()):
			return session.fail("settled home anchor changed")
		await session.keys.tree.create_timer(0.25).timeout
	return await session.end_cycle(session.anchor())


static func at_anchor(snapshot: Dictionary) -> bool:
	var point: Array = snapshot["player"]
	var held: Array = snapshot["held"]
	var x: float = point[0]
	var y: float = point[1]
	return (
		snapshot["location"] == LOCATION
		and (Vector2(x, y).distance_to(HOME) <= Session.Inputs.POSITION_TOLERANCE)
		and snapshot["camera"] == [0.0, 6.0]
		and snapshot["zoom"] == 1.0
		and held.is_empty()
		and snapshot["visible_modal"] == false
		and snapshot["route_station_count"] == 0
	)
