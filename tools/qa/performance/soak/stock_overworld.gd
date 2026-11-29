@warning_ignore_start("unsafe_method_access", "unsafe_call_argument", "unsafe_property_access")
extends RefCounted

const Session := preload("res://tools/qa/performance/soak/stock_session.gd")
const HOME := "cottage_interior"
const VILLAGE := "overworld"
const MARKET := "village_market"
const POTION := "healing_potion"
const HEALING_APPROACH := Vector2(1668, 744)
const MARKET_NORTH_TURN := Vector2(1668, 624)
const MARKET_SOUTH_LANE := Vector2(2160, 720)
# Leave the trash pile on the west approach outside the player’s reach.
const MARKET_APPROACH := Vector2(2220, 720)


static func run(session: Session) -> bool:
	if not await session.transition(
		"first-overworld", HOME, VILLAGE, Vector2(576, 500), "interior_exit"
	):
		return false
	if not await _block(session) or not await _heal(session):
		return false
	if not await session.move("market-north-turn", VILLAGE, MARKET_NORTH_TURN):
		return false
	if not await session.move("market-south-lane", VILLAGE, MARKET_SOUTH_LANE):
		return false
	if not await session.transition(
		"market-enter", VILLAGE, MARKET, MARKET_APPROACH, "village_passage:right"
	):
		return false
	if not await session.transition(
		"market-exit", MARKET, VILLAGE, Vector2(172, 624), "village_passage:left"
	):
		return false
	return await session.transition(
		"cottage-enter", VILLAGE, HOME, Vector2(360, 604), "building:cottage"
	)


static func _block(session: Session) -> bool:
	var game := session.game
	if not await session.move("slime-approach", VILLAGE, Vector2(1740, 750)):
		return false
	if not bool(game.slime_alive) or Vector2(game.player).distance_to(game.slime_position) > 72.0:
		return session.fail("story slime is outside the stock impact radius")
	var hp := int(game.player_hp)
	var energy := int(game.energy)
	var enemy_hp := int(game.slime_hp)
	session.keys.key(KEY_G, true)
	if not bool(game.state.player.blocking):
		return session.fail("stock G did not enable block")
	var pending := await session.keys.wait_for(
		func() -> bool: return bool(game.slime_attack_pending), "slime wind-up", 2_600
	)
	var impact := (
		pending
		and await session.keys.wait_for(
			func() -> bool: return not bool(game.slime_attack_pending), "slime impact", 1_000
		)
	)
	var hp_after := int(game.player_hp)
	var energy_after := int(game.energy)
	var blocking := bool(game.state.player.blocking)
	var slime_hit: bool = String(game.message).begins_with(game.LocaleSystem.entity("slime") + ":")
	session.keys.key(KEY_G, false)
	if not impact or not slime_hit or hp_after >= hp or not blocking or energy - energy_after != 1:
		return session.fail(
			(
				"blocked slime impact missing: hp %d -> %d, stamina %d -> %d"
				% [hp, hp_after, energy, energy_after]
			)
		)
	return await (
		session
		. mark(
			"combat-block",
			{
				"source": "story_slime",
				"impact_count": 1,
				"blocking_at_impact": blocking,
				"block_released": not bool(game.state.player.blocking),
				"enemy_hp_before": enemy_hp,
				"enemy_hp_after": game.slime_hp,
				"hp_before": hp,
				"hp_after": hp_after,
				"energy_before": energy,
				"energy_after": energy_after,
			}
		)
	)


static func _heal(session: Session) -> bool:
	var game := session.game
	# Leave both the slime’s hit radius and the bridge’s interaction radius.
	if not await session.move("healing-approach", VILLAGE, HEALING_APPROACH):
		return false
	var nearest: String = game.nearest_interaction()
	if not nearest.is_empty():
		return session.fail("healing waypoint has context " + nearest)
	session.keys.tap(KEY_1)
	if game.hotbar_slots[game.selected_hotbar] != POTION:
		return session.fail("stock hotbar key did not select healing potion")
	var count: int = game.inventory_item_count(POTION)
	var hp := int(game.player_hp)
	var maximum := int(game.player_max_hp)
	session.keys.tap(KEY_E)
	var after_count: int = game.inventory_item_count(POTION)
	if after_count != count - 1 or int(game.player_hp) != mini(maximum, hp + 60):
		return session.fail("stock E did not consume and apply a healing potion")
	return await (
		session
		. mark(
			"heal-consumed",
			{
				"kind": POTION,
				"nearest_context": nearest,
				"count_before": count,
				"count_after": after_count,
				"hp_before": hp,
				"hp_after": game.player_hp,
				"max_hp": maximum,
			}
		)
	)
