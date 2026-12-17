extends RefCounted

const DROP_SIZE := Vector2(44, 44)
const HOVER_CACHE_META := "debug_hover_cache"
const CaveAssets := preload("res://scripts/systems/cave_asset_system.gd")
const CaveLayout := preload("res://scripts/systems/cave_layout_system.gd")
const FarmObjects := preload("res://scripts/systems/debug_inspector_farm_objects.gd")
const Entry := preload("res://scripts/systems/debug_inspector_entry.gd")
const PresentationPose := preload("res://scripts/systems/presentation_pose_system.gd")
const WorldProjection := preload("res://scripts/systems/world_projection_system.gd")
const AnimationSystem := preload("res://scripts/systems/animation_system.gd")
const BuildingSystem := preload("res://scripts/systems/building_system.gd")
const BuildingVisualSystem := preload("res://scripts/systems/building_visual_system.gd")
const CaveVisualSystem := preload("res://scripts/systems/cave_visual_system.gd")
const CombatSystem := preload("res://scripts/systems/combat_system.gd")
const CompanionSystem := preload("res://scripts/systems/companion_system.gd")
const CreatureVisualProfileSystem := preload(
	"res://scripts/systems/creature_visual_profile_system.gd"
)
const DebugMissionSystem := preload("res://scripts/systems/debug_mission_system.gd")
const DebugOverlaySystem := preload("res://scripts/systems/debug_overlay_system.gd")
const DirectionalCharacterSystem := preload("res://scripts/systems/directional_character_system.gd")
const EnemyAnimationLibrary := preload("res://scripts/systems/enemy_animation_library.gd")
const EnvironmentHazardSystem := preload("res://scripts/systems/environment_hazard_system.gd")
const ForageSystem := preload("res://scripts/systems/forage_system.gd")
const GameState := preload("res://scripts/state/game_state.gd")
const HeroVisual := preload("res://scripts/systems/hero_visual_system.gd")
const InteriorVisualSystem := preload("res://scripts/systems/interior_visual_system.gd")
const LocaleSystem := preload("res://scripts/systems/locale_system.gd")
const OrchardSystem := preload("res://scripts/systems/orchard_system.gd")
const PlayerSystem := preload("res://scripts/systems/player_system.gd")
const QuestSystem := preload("res://scripts/systems/quest_system.gd")
const ResourceSystem := preload("res://scripts/systems/resource_system.gd")
const SkillSystem := preload("res://scripts/systems/skill_system.gd")
const StorageSystem := preload("res://scripts/systems/storage_system.gd")
const TreeSystem := preload("res://scripts/systems/tree_system.gd")
const VillageLayoutSystem := preload("res://scripts/systems/village_layout_system.gd")
const WildlifeSystem := preload("res://scripts/systems/wildlife_system.gd")
const WorldLootRenderer := preload("res://scripts/systems/world_loot_renderer.gd")
const WorldSystem := preload("res://scripts/systems/world_system.gd")
const WorldVisualProfileSystem := preload("res://scripts/systems/world_visual_profile_system.gd")


## Возвращает верхний видимый объект под экранным курсором или пустой словарь над интерфейсом.
static func hovered_object(game: Node, screen_point: Vector2) -> Dictionary:
	if pointer_over_debug_ui(game, screen_point):
		return {}
	var camera_offset: Vector2 = game.get("camera_offset")
	var location: String = game.get("current_location")
	var frame := Engine.get_process_frames()
	var now: int = Time.get_ticks_msec()
	var cached: Dictionary = game.get_meta(HOVER_CACHE_META, {})
	var cached_location: String = cached.get("location", "")
	var cached_point: Vector2 = cached.get("point", Vector2.INF)
	var cached_zoom: float = cached.get("zoom", 0.0)
	var cached_time: int = cached.get("time", 0)
	var cached_camera: Vector2 = cached.get("camera", Vector2.INF)
	var cached_frame: int = cached.get("frame", -1)
	var same_pointer: bool = (
		cached_location == location
		and cached_point == screen_point
		and cached_zoom == WorldProjection.zoom(game)
	)
	var fresh_enough: bool = (
		now - cached_time < 80 and cached_camera.distance_to(camera_offset) < 24.0
	)
	# F10 может перечитать рамку и INFO при неподвижном курсоре между фазами шага.
	var player_ground := PresentationPose.ground(game)
	var player_position: Vector2 = game.get("player")
	var same_player: bool = (
		cached.get("player_ground") == player_ground
		and cached.get("player_position") == player_position
	)
	if same_pointer and same_player and (cached_frame == frame or fresh_enough):
		return cached.get("target", {})
	var world_point := WorldProjection.screen_to_world(game, screen_point)
	var best: Dictionary = {}
	for candidate in candidates(game, world_point):
		var bounds: Rect2 = candidate.bounds
		if not bounds.has_point(world_point):
			continue
		if best.is_empty():
			best = candidate
			continue
		var priority: int = candidate.priority
		var best_priority: int = best.priority
		var best_bounds: Rect2 = best.bounds
		if (
			priority > best_priority
			or (priority == best_priority and bounds.get_area() < best_bounds.get_area())
		):
			best = candidate
	(
		game
		. set_meta(
			HOVER_CACHE_META,
			{
				"frame": frame,
				"time": now,
				"location": location,
				"camera": camera_offset,
				"zoom": WorldProjection.zoom(game),
				"point": screen_point,
				"player_ground": player_ground,
				"player_position": player_position,
				"target": best,
			}
		)
	)
	return best


## Не позволяет инспектору выбирать мир сквозь основную, миссионную или модальную debug-панель.
static func pointer_over_debug_ui(game: Node, screen_point: Vector2) -> bool:
	if DebugOverlaySystem.PANEL.has_point(screen_point):
		return true
	var state: Dictionary = game.get_meta(DebugOverlaySystem.META_KEY, {})
	var details: String = state.get("mission_details", "")
	var completion: Dictionary = state.get("mission_completion", {})
	if not details.is_empty() or completion.get("open", false):
		return true
	if DebugMissionSystem.HEADER.has_point(screen_point):
		return true
	return (
		state.get("missions_expanded", false) and DebugMissionSystem.PANEL.has_point(screen_point)
	)


## Собирает каталог runtime-объектов, вычисляя подробности только под probe либо для всех при
## специальном значении Vector2.INF.
static func candidates(game: Node, probe: Vector2 = Vector2.INF) -> Array[Dictionary]:
	var result: Array[Dictionary] = []
	append_buildings(game, result, probe)
	append_world_props(game, result, probe)
	append_trees(game, result, probe)
	append_forage(game, result, probe)
	append_resources(game, result, probe)
	append_containers(game, result, probe)
	append_drops(game, result, probe)
	append_hazards(game, result, probe)
	append_enemies(game, result, probe)
	append_wildlife(game, result, probe)
	append_npcs(game, result, probe)
	append_companions(game, result, probe)
	append_farm_life(game, result, probe)
	append_world_plots(game, result, probe)
	append_fences(game, result, probe)
	append_player(game, result, probe)
	return result


## Добавляет животных, кормушку, музей, тайники и установленную мебель из общего визуального
## профиля.
static func append_farm_life(
	game: Node, result: Array[Dictionary], probe: Vector2 = Vector2.INF
) -> void:
	FarmObjects.append_farm_life(game, result, probe)


## Добавляет построенные игроком секции и калитки с материалом, клетками и фактической коллизией.
static func append_fences(
	game: Node, result: Array[Dictionary], probe: Vector2 = Vector2.INF
) -> void:
	FarmObjects.append_fences(game, result, probe)


## Добавляет домашние и совместимые старые грядки с культурой, влагой и стадией роста.
static func append_world_plots(
	game: Node, result: Array[Dictionary], probe: Vector2 = Vector2.INF
) -> void:
	FarmObjects.append_world_plots(game, result, probe)


## Добавляет один нормализованный объект с общей геометрией, состоянием и техническими строками.
static func add(
	result: Array[Dictionary],
	id: String,
	category: String,
	name: String,
	position: Vector2,
	bounds: Rect2,
	priority: int,
	collision: String,
	state: String,
	details: Array[String] = []
) -> void:
	Entry.add(result, id, category, name, position, bounds, priority, collision, state, details)


## Добавляет героя с текущими RPG-ресурсами, направлением, движением и радиусом физики.
static func append_player(
	game: Node, result: Array[Dictionary], probe: Vector2 = Vector2.INF
) -> void:
	var facing: Vector2 = game.get("facing")
	var moving: bool = PlayerSystem.is_visually_moving(game)
	var pose := HeroVisual.current_pose(game, facing, moving)
	var bounds := HeroVisual.destination(PresentationPose.ground(game), pose)
	if probe == Vector2.INF or bounds.has_point(probe):
		var energy: int = game.get("energy")
		var equipped_weapon: String = game.get("equipped_weapon")
		var player: Vector2 = game.get("player")
		var player_hp: int = game.get("player_hp")
		var player_level: int = game.get("player_level")
		var player_mana: int = game.get("player_mana")
		var player_max_hp: int = game.get("player_max_hp")
		var player_max_mana: int = game.get("player_max_mana")
		var player_xp: int = game.get("player_xp")
		var selected_tool: int = game.get("selected_tool")
		var skill_points: int = game.get("skill_points")
		var game_state: GameState = game.get("state")
		var player_name: String = game_state.player.profile.get("name", "Герой")
		var radius: float = Entry.game_constant(game, "PLAYER_RADIUS")
		add(
			result,
			"player",
			"ГЕРОЙ",
			player_name,
			player,
			bounds,
			120,
			"круг r%.0f · твёрдый" % radius,
			"жив · %s" % ("идёт" if moving else "стоит"),
			[
				(
					"HP %d/%d · MP %d/%d · EN %d/%d"
					% [
						player_hp,
						player_max_hp,
						player_mana,
						player_max_mana,
						energy,
						SkillSystem.max_stamina(game)
					]
				),
				"ур. %d · XP %d · очков %d" % [player_level, player_xp, skill_points],
				"направление %.2f / %.2f" % [facing.x, facing.y],
				"оружие %s · инструмент %s" % [equipped_weapon, str(selected_tool)],
			]
		)


## Добавляет внешние здания по полному рисунку и показывает отдельный прямоугольник коллизии.
static func append_buildings(
	game: Node, result: Array[Dictionary], probe: Vector2 = Vector2.INF
) -> void:
	var location: String = game.get("current_location")
	for building_id in BuildingSystem.buildings_at(location):
		var data: Dictionary = BuildingSystem.BUILDINGS[building_id]
		var bounds: Rect2 = BuildingSystem.destination_rect(building_id)
		if probe != Vector2.INF and not bounds.has_point(probe):
			continue
		var collision: Rect2 = BuildingSystem.collision_rect(building_id)
		var profile: Dictionary = BuildingVisualSystem.profile(building_id)
		var names := {
			"cottage": "Дом бабушки",
			"shop_house": "Сельская лавка",
			"guild_hall": "Гильдия",
			"forge": "Кузница",
			"chapel": "Часовня",
			"prison": "Тюрьма",
			"wizard_tower": "Башня волшебника",
			"moon_castle": "Лунный замок"
		}
		var unlocked: bool = BuildingSystem.can_enter(game, building_id)
		if probe == Vector2.INF or bounds.has_point(probe):
			var display_name: String = names.get(building_id, building_id)
			var door: Vector2 = data.door
			var door_size: Vector2 = profile.door_size
			var visual_size: Vector2 = profile.visual_size
			var foundation: Vector2 = profile.foundation_size
			var unlock: String = data.unlock
			add(
				result,
				"building:%s" % building_id,
				"ЗДАНИЕ",
				display_name,
				door,
				bounds,
				20,
				rect_description(collision),
				"открыто" if unlocked else "закрыто",
				[
					(
						"дверь %.0f / %.0f · проём %.0f×%.0f"
						% [door.x, door.y, door_size.x, door_size.y]
					),
					(
						"фасад %.0f×%.0f · фундамент %.0f×%.0f"
						% [visual_size.x, visual_size.y, foundation.x, foundation.y]
					),
					"интерьер %s" % data.interior,
					"условие %s" % ("нет" if unlock.is_empty() else unlock),
				]
			)
	if not BuildingSystem.is_interior(location):
		return
	for index in InteriorVisualSystem.props(location).size():
		var prop: Dictionary = InteriorVisualSystem.props(location)[index]
		var kind: String = prop.kind
		var position: Vector2 = prop.position
		var direction: int = prop.get("direction", 0)
		var rect: Rect2 = InteriorVisualSystem.collision_rect(kind, position, direction)
		var visual: Rect2 = InteriorVisualSystem.destination_rect(kind, position, direction)
		var collision_label := (
			"декор · проходимо" if rect.size == Vector2.ZERO else "мебель · непроходимо"
		)
		if probe == Vector2.INF or (visual).has_point(probe):
			add(
				result,
				"interior_prop:%d:%s" % [index, kind],
				"ИНТЕРЬЕР",
				LocaleSystem.entity(kind),
				position,
				visual,
				16,
				rect_description(rect) if rect.size != Vector2.ZERO else "нет",
				collision_label,
				["комната %s" % location, "рисунок %.0f×%.0f" % [visual.size.x, visual.size.y]]
			)


## Добавляет деревья всех стадий по фактической кроне, включая здоровье и таймер отрастания.
static func append_trees(
	game: Node, result: Array[Dictionary], probe: Vector2 = Vector2.INF
) -> void:
	var location: String = game.get("current_location")
	var game_state: GameState = game.get("state")
	if location != "overworld":
		return
	for index in game_state.world.tree_nodes.size():
		var tree: Dictionary = game_state.world.tree_nodes[index]
		var stage: int = tree.stage
		var position: Vector2 = tree.position
		var bounds: Rect2 = TreeSystem.destination_rect(tree)
		if probe == Vector2.INF or bounds.has_point(probe):
			var collision := TreeSystem.collision_rect(tree)
			var tree_id: String = tree.get("id", "tree_%d" % index)
			add(
				result,
				tree_id,
				"ДЕРЕВО",
				"Лесное дерево",
				position,
				bounds,
				34,
				rect_description(collision) if TreeSystem.is_solid(tree) else "нет",
				"стадия %d/3" % stage,
				[
					"здоровье %d/%d" % [tree.health, TreeSystem.MAX_HEALTH],
					"отрастание %.1f/%.1f сек" % [tree.regrow_timer, TreeSystem.REGROW_DURATION],
					"прогресс %d%%" % roundi(TreeSystem.regrow_progress(tree) * 100.0),
				]
			)


## Добавляет собираемые растения и показывает готовность, урожай и время повторного роста.
static func append_forage(
	game: Node, result: Array[Dictionary], probe: Vector2 = Vector2.INF
) -> void:
	var location: String = game.get("current_location")
	var food_nodes: Array = game.get("food_nodes")
	for index in food_nodes.size():
		var node: Dictionary = food_nodes[index]
		var node_location: String = node.get("location", "overworld")
		if node_location != location:
			continue
		var bounds := forage_bounds(game, node)
		if probe == Vector2.INF or bounds.has_point(probe):
			var kind: String = node.kind
			var position: Vector2 = node.position
			var data: Dictionary = ForageSystem.TYPES[kind]
			var growth_minutes: float = data.growth_minutes
			var orchard_stage: int = (
				OrchardSystem.stage(node) if OrchardSystem.handles(kind) else -1
			)
			var collision: Rect2 = (
				OrchardSystem.collision_rect(position, orchard_stage)
				if orchard_stage >= 0
				else ForageSystem.collision_rect(node)
			)
			add(
				result,
				"forage:%d:%s" % [index, node.kind],
				"СБОР",
				LocaleSystem.entity(kind),
				position,
				bounds,
				55,
				rect_description(collision),
				(
					"готово"
					if ForageSystem.is_collectable(game, node)
					else ("зимний покой" if node.active else "растёт")
				),
				[
					"урожай %d · продажа %d" % [data.yield, data.sell],
					(
						"цикл %s · осталось %s"
						% [
							ForageSystem.duration_text(growth_minutes),
							ForageSystem.remaining_text(game, node)
						]
					),
					(
						"стадия %s"
						% (
							(
								"%d/3 · %d%%"
								% [
									orchard_stage,
									roundi(OrchardSystem.growth_progress(game, node, data) * 100.0)
								]
							)
							if orchard_stage >= 0
							else "нет"
						)
					),
					(
						"плодоношение %s"
						% (
							(
								"%d%%"
								% roundi(OrchardSystem.fruit_progress(game, node, data) * 100.0)
							)
							if orchard_stage == 3
							else "после взросления"
						)
					),
					"ready_at %.1f · active %s" % [node.ready_at, str(node.active)],
				]
			)


## Добавляет жилы и камни с оставшимися ударами и выдаваемым предметом.
static func append_resources(
	game: Node, result: Array[Dictionary], probe: Vector2 = Vector2.INF
) -> void:
	var location: String = game.get("current_location")
	var resource_nodes: Array = game.get("resource_nodes")
	for index in resource_nodes.size():
		var node: Dictionary = resource_nodes[index]
		var hits: int = node.hits
		if node.location != location or hits <= 0:
			continue
		var kind: String = node.kind
		var name: String = ResourceSystem.RESOURCE_NAMES.get(kind, kind)
		var position: Vector2 = node.position
		var bounds: Rect2 = ResourceSystem.destination_rect(node)
		if probe == Vector2.INF or bounds.has_point(probe):
			var collision := ResourceSystem.collision_rect(node)
			var drop_name: String = game.call("inventory_item_name", kind)
			add(
				result,
				"resource:%d:%s" % [index, node.kind],
				"РЕСУРС",
				name,
				position,
				bounds,
				70,
				rect_description(collision),
				"доступен",
				["ударов осталось %d" % node.hits, "добыча %s" % drop_name]
			)


## Добавляет закрытые и уже опустошённые мировые контейнеры с точным содержимым.
static func append_containers(
	game: Node, result: Array[Dictionary], probe: Vector2 = Vector2.INF
) -> void:
	var location: String = game.get("current_location")
	var world_loot_nodes: Array = game.get("world_loot_nodes")
	var world_loot_seed: int = game.get("world_loot_seed")
	for index in world_loot_nodes.size():
		var node: Dictionary = world_loot_nodes[index]
		if node.location != location:
			continue
		var kind: String = node.kind
		var position: Vector2 = node.position
		var bounds := WorldLootRenderer.visual_rect(kind, position)
		if probe == Vector2.INF or bounds.has_point(probe):
			var collision := WorldLootRenderer.collision_rect(kind, position)
			var contents: Dictionary = node.contents
			add(
				result,
				"container:%s" % node.get("id", index),
				"КОНТЕЙНЕР",
				LocaleSystem.entity(kind),
				position,
				bounds,
				75,
				rect_description(collision),
				"открыт и пуст" if node.opened else "закрыт",
				[
					"runtime index %d" % index,
					"содержимое %s" % dictionary_text(contents),
					"seed мира %d" % world_loot_seed,
				]
			)


## Добавляет лежащие предметы, их количество и читаемое имя инвентарного каталога.
static func append_drops(
	game: Node, result: Array[Dictionary], probe: Vector2 = Vector2.INF
) -> void:
	var location: String = game.get("current_location")
	var dropped_items: Array = game.get("dropped_items")
	for index in dropped_items.size():
		var item: Dictionary = dropped_items[index]
		if item.get("location", location) != location:
			continue
		var position: Vector2 = item.position
		var bounds := centered_bounds(position, DROP_SIZE)
		if probe == Vector2.INF or bounds.has_point(probe):
			var kind: String = item.kind
			var item_name: String = game.call("inventory_item_name", kind)
			add(
				result,
				"drop:%d:%s" % [index, item.kind],
				"ДОБЫЧА",
				item_name,
				position,
				bounds,
				95,
				"нет · можно подобрать",
				"лежит в мире",
				["количество %d" % item.count, "item id %s" % item.kind]
			)


## Добавляет статичные опасные растения с уровнем, уроном, режимом и cooldown.
static func append_hazards(
	game: Node, result: Array[Dictionary], probe: Vector2 = Vector2.INF
) -> void:
	var location: String = game.get("current_location")
	var hazard_nodes: Array = game.get("hazard_nodes")
	for index in hazard_nodes.size():
		var node: Dictionary = hazard_nodes[index]
		if node.location != location:
			continue
		var kind: String = node.kind
		var position: Vector2 = node.position
		var data: Dictionary = EnvironmentHazardSystem.TYPES[kind]
		var size := CreatureVisualProfileSystem.hazard_size(kind)
		var bounds := CreatureVisualProfileSystem.actor_rect(position, size)
		if probe == Vector2.INF or bounds.has_point(probe):
			var level: int = node.level
			add(
				result,
				"hazard:%d:%s" % [index, node.kind],
				"ОПАСНОСТЬ",
				LocaleSystem.entity(kind),
				position,
				bounds,
				82,
				"круг r30 · твёрдый",
				"активна",
				[
					"ур. %d · урон %d" % [node.level, EnvironmentHazardSystem.damage(kind, level)],
					"режим %s · радиус %.0f" % [data.mode, data.range],
					"cooldown %.2f · interval %.2f" % [node.cooldown, data.interval],
				]
			)


## Добавляет обычного слизня и всех data-driven противников с полным состоянием боя и AI.
static func append_enemies(
	game: Node, result: Array[Dictionary], probe: Vector2 = Vector2.INF
) -> void:
	var location: String = game.get("current_location")
	var enemy_nodes: Array = game.get("enemy_nodes")
	var loot_available: bool = game.get("loot_available")
	var slime_alive: bool = game.get("slime_alive")
	var slime_hp: int = game.get("slime_hp")
	var slime_position: Vector2 = game.get("slime_position")
	var slime_visual_state: String = game.get("slime_visual_state")
	if location == "overworld" and (slime_alive or AnimationSystem.slime_is_visible(game)):
		var bounds := WorldVisualProfileSystem.visual_rect("story_slime", slime_position)
		if probe == Vector2.INF or bounds.has_point(probe):
			add(
				result,
				"enemy:legacy_slime",
				"ВРАГ",
				LocaleSystem.entity("slime"),
				slime_position,
				bounds,
				90,
				"круг r28 · твёрдый",
				slime_visual_state,
				["HP %d/3" % slime_hp, "loot ready %s" % str(loot_available)]
			)
	for index in enemy_nodes.size():
		var enemy: Dictionary = enemy_nodes[index]
		if enemy.location != location or not AnimationSystem.enemy_is_visible(enemy):
			continue
		var sprite_rect := EnemyAnimationLibrary.actor_rect(enemy)
		var kind: String = enemy.kind
		var data: Dictionary = CombatSystem.TYPES.get(kind, {})
		if probe == Vector2.INF or sprite_rect.has_point(probe):
			var position: Vector2 = enemy.position
			var visual_state: String = enemy.get("visual_state", "idle")
			var level: int = enemy.level
			var direction: Vector2 = enemy.direction
			var home: Vector2 = enemy.home
			var damage := CombatSystem.attack_damage(kind, level)
			var xp := CombatSystem.xp_reward(kind, level)
			add(
				result,
				"enemy:%d:%s" % [index, enemy.kind],
				"ВРАГ",
				LocaleSystem.entity(kind),
				position,
				sprite_rect,
				92,
				"круг r30 · твёрдый" if enemy.alive else "нет",
				visual_state,
				[
					"HP %d/%d · ур. %d" % [enemy.hp, enemy.max_hp, enemy.level],
					"урон %d · XP %d" % [damage, xp],
					(
						"AI %s · mobile %s"
						% [enemy.get("action_kind", ""), str(data.get("mobile", false))]
					),
					(
						"dir %.2f / %.2f · moving %s"
						% [direction.x, direction.y, str(enemy.get("moving", false))]
					),
					"home %.0f / %.0f" % [home.x, home.y],
				]
			)


## Добавляет декоративных и охотничьих животных, включая поведение, здоровье и добычу.
static func append_wildlife(
	game: Node, result: Array[Dictionary], probe: Vector2 = Vector2.INF
) -> void:
	var location: String = game.get("current_location")
	var wildlife_nodes: Array = game.get("wildlife_nodes")
	for index in wildlife_nodes.size():
		var animal: Dictionary = wildlife_nodes[index]
		if animal.location != location:
			continue
		var kind: String = animal.kind
		var position: Vector2 = animal.position
		var data: Dictionary = WildlifeSystem.TYPES[kind]
		var size := CreatureVisualProfileSystem.wildlife_size()
		var bounds := CreatureVisualProfileSystem.actor_rect(position, size)
		if probe == Vector2.INF or bounds.has_point(probe):
			var visual_state: String = animal.get("visual_state", "idle")
			var loot: Dictionary = data.loot
			var home: Vector2 = animal.home
			add(
				result,
				"wildlife:%d:%s" % [index, animal.kind],
				"ЖИВОТНОЕ",
				LocaleSystem.entity(kind),
				position,
				bounds,
				85,
				"нет" if data.get("flying", false) else "круг r24",
				visual_state,
				[
					"HP %d/%d · alive %s" % [animal.hp, data.hp, str(animal.alive)],
					"speed %.0f · panic %.2f" % [data.speed, animal.panic],
					(
						"home %.0f / %.0f · moving %s"
						% [home.x, home.y, str(animal.get("moving", false))]
					),
					"loot %s" % dictionary_text(loot),
				]
			)


## Добавляет бабушку и всех квестовых NPC в их фактических местах дневного расписания.
static func append_npcs(
	game: Node, result: Array[Dictionary], probe: Vector2 = Vector2.INF
) -> void:
	var location: String = game.get("current_location")
	var npc_movement: Dictionary = game.get("npc_movement")
	var walk_animation_time: float = game.get("walk_animation_time")
	for actor_id: String in npc_movement:
		var actor: Dictionary = npc_movement[actor_id]
		var actor_location: String = actor.get("location", "")
		if actor_location != location:
			continue
		var npc: Dictionary = QuestSystem.NPCS.get(actor_id, {})
		var sprite_index: int = 0 if actor_id == "grandmother" else npc.get("sprite", 0)
		var position: Vector2 = actor.position
		var direction: Vector2 = actor.direction
		var moving: bool = actor.moving
		var bounds := DirectionalCharacterSystem.npc_rect(
			sprite_index, position, direction, walk_animation_time, moving
		)
		if probe == Vector2.INF or bounds.has_point(probe):
			var name: String = (
				LocaleSystem.entity("grandmother")
				if actor_id == "grandmother"
				else QuestSystem.npc_name(actor_id)
			)
			var missions: Array = [] if actor_id == "grandmother" else npc.get("missions", [])
			var schedule: String = actor.get("schedule", "без расписания")
			var home: Vector2 = actor.home
			add(
				result,
				"npc:%s" % actor_id,
				"NPC",
				name,
				position,
				bounds,
				100,
				"нет · диалог",
				schedule,
				[
					"home %.0f / %.0f · %s" % [home.x, home.y, actor.home_location],
					"dir %.2f / %.2f · moving %s" % [direction.x, direction.y, str(actor.moving)],
					"миссии %s" % (", ".join(missions) if not missions.is_empty() else "обучение"),
				]
			)


## Добавляет кандидатов тюрьмы или активных напарников с боевыми параметрами и приказом группы.
static func append_companions(
	game: Node, result: Array[Dictionary], probe: Vector2 = Vector2.INF
) -> void:
	var active_companions: Array[String] = game.get("active_companions")
	var companion_directions: Dictionary = game.get("companion_directions")
	var companion_moving: Dictionary = game.get("companion_moving")
	var companion_positions: Dictionary = game.get("companion_positions")
	var location: String = game.get("current_location")
	var player: Vector2 = game.get("player")
	var recruited_companions: Array[String] = game.get("recruited_companions")
	var game_state: GameState = game.get("state")
	var walk_animation_time: float = game.get("walk_animation_time")
	for companion_id: String in CompanionSystem.COMPANIONS:
		var visible: bool = location == "prison_interior" or companion_id in active_companions
		if not visible:
			continue
		var data: Dictionary = CompanionSystem.COMPANIONS[companion_id]
		var position: Vector2 = (
			data.position
			if location == "prison_interior"
			else companion_positions.get(companion_id, player)
		)
		var direction: Vector2 = companion_directions.get(companion_id, Vector2.DOWN)
		var moving: bool = companion_moving.get(companion_id, false)
		var bounds := DirectionalCharacterSystem.companion_rect(
			companion_id,
			position,
			direction,
			walk_animation_time,
			moving and location != "prison_interior"
		)
		if probe == Vector2.INF or bounds.has_point(probe):
			add(
				result,
				"companion:%s" % companion_id,
				"НАПАРНИК",
				CompanionSystem.name(game, companion_id),
				position,
				bounds,
				105,
				"нет · союзник",
				(
					"активен"
					if companion_id in active_companions
					else ("нанят" if companion_id in recruited_companions else "заключён")
				),
				[
					"урон %d · защита %d · лечение %d" % [data.damage, data.defense, data.heal],
					"лидерство %d · цена %d" % [data.leadership, data.price],
					"приказ %s" % game_state.player.companion_command,
				]
			)


## Добавляет видимые модульные стены и декор пещеры вместо старых невидимых кристальных групп.
static func append_cave_props(
	result: Array[Dictionary], probe: Vector2 = Vector2.INF, location: String = "cave"
) -> void:
	var walls := CaveLayout.walls(location)
	for index in walls.size():
		var wall: Dictionary = walls[index]
		var kind: String = wall.kind
		var position: Vector2 = wall.position
		var bounds := CaveAssets.destination_rect(kind, position)
		if probe != Vector2.INF and not bounds.has_point(probe):
			continue
		add(
			result,
			"cave_wall:%d" % index,
			"СКАЛА",
			"Скальная стена",
			position,
			bounds,
			32,
			"общий скальный контур · непроходимо",
			"стена",
			["модуль %s" % wall.kind, "опора скального контура %s" % str(wall.edge)]
		)
	var decorations := CaveLayout.Rooms.decorations(location)
	for index in decorations.size():
		var prop: Dictionary = decorations[index]
		var kind: String = prop.kind
		var position: Vector2 = prop.position
		var bounds := CaveAssets.destination_rect(kind, position)
		if probe != Vector2.INF and not bounds.has_point(probe):
			continue
		var solid := CaveAssets.collision_rect(kind, position)
		add(
			result,
			"cave_prop:%d" % index,
			"ПЕЩЕРА",
			"Пещерный декор: %s" % prop.kind,
			position,
			bounds,
			31,
			rect_description(solid) if solid.has_area() else "нет · декор",
			"твёрдый" if solid.has_area() else "проходимый"
		)


## Добавляет верстак, торговые точки, переход мира и домашний сундук как технические объекты.
static func append_world_props(
	game: Node, result: Array[Dictionary], probe: Vector2 = Vector2.INF
) -> void:
	var location: String = game.get("current_location")
	var home_chest_counts: Dictionary = game.get("home_chest_counts")
	var home_chest_owned: bool = game.get("home_chest_owned")
	var workbench_position: Vector2 = game.get("workbench_position")
	var world_gate_position: Vector2 = game.get("world_gate_position")
	if CaveLayout.Rooms.is_cave(location):
		append_cave_props(result, probe, location)
	if location == "cursed":
		for index in CaveVisualSystem.POSITIONS.size():
			var position: Vector2 = CaveVisualSystem.POSITIONS[index]
			var bounds: Rect2 = CaveVisualSystem.cluster_bounds(position)
			var collision: Rect2 = CaveVisualSystem.collision_rect(position)
			if probe == Vector2.INF or bounds.has_point(probe):
				add(
					result,
					"cave_decor:%d" % index,
					"ПЕЩЕРА",
					"Валунная кристальная группа",
					position,
					bounds,
					32,
					rect_description(collision),
					"декорация",
					["профиль 120×96", "камни 48×48 · кристалл 72×72"]
				)
	if location == "overworld":
		var village_props: Array = (
			VillageLayoutSystem.PROP_PLACEMENTS + VillageLayoutSystem.SCENIC_PLACEMENTS
		)
		for index in village_props.size():
			var prop: Dictionary = village_props[index]
			var position: Vector2 = prop.position
			var bounds: Rect2 = VillageLayoutSystem.prop_rect(prop)
			var collision: Rect2 = VillageLayoutSystem.prop_collision_rect(prop)
			if probe == Vector2.INF or bounds.has_point(probe):
				add(
					result,
					"village_prop:%d:%s" % [index, prop.kind],
					"ДЕКОР",
					"Деревенский объект: %s" % prop.kind,
					position,
					bounds,
					31,
					rect_description(collision) if collision.has_area() else "нет · декор",
					"твёрдый" if collision.has_area() else "проходимый",
					[
						"профиль %s" % VillageLayoutSystem.PROP_PROFILES[prop.kind],
						"ячейка %s" % str(VillageLayoutSystem.PROP_CELLS[prop.kind])
					]
				)
		var workbench := centered_bounds(workbench_position, Vector2(64, 44))
		if probe == Vector2.INF or workbench.has_point(probe):
			add(
				result,
				"prop:workbench",
				"ОБЪЕКТ",
				"Верстак",
				workbench_position,
				workbench,
				45,
				"прямоугольник 64×44 · твёрдый",
				"доступен"
			)
		var stall := centered_bounds(BuildingSystem.SHOP_STALL_POSITION, Vector2(76, 64))
		if probe == Vector2.INF or stall.has_point(probe):
			add(
				result,
				"prop:shop_stall",
				"ТОРГОВЛЯ",
				"Лавка",
				BuildingSystem.SHOP_STALL_POSITION,
				stall,
				42,
				"нет · взаимодействие",
				"доступна"
			)
		if probe == Vector2.INF or (BuildingSystem.SELL_CRATE_RECT).has_point(probe):
			add(
				result,
				"prop:sell_crate",
				"ТОРГОВЛЯ",
				"Ящик продажи",
				BuildingSystem.SELL_CRATE_POSITION,
				BuildingSystem.SELL_CRATE_RECT,
				48,
				rect_description(BuildingSystem.SELL_CRATE_RECT),
				"доступен"
			)
	var gate := centered_bounds(world_gate_position, Vector2(108, 108))
	if (
		(not CaveLayout.Rooms.is_cave(location) or CaveLayout.Rooms.has_world_exit(location))
		and (probe == Vector2.INF or gate.has_point(probe))
	):
		add(
			result,
			"prop:world_gate",
			"ПЕРЕХОД",
			"Переход: %s" % WorldSystem.name(WorldSystem.next_location(location)),
			world_gate_position,
			gate,
			38,
			"триггер",
			"доступен"
		)
	if location == "cottage_interior" and home_chest_owned:
		var stored_total := 0
		for count: int in home_chest_counts.values():
			stored_total += count
		var bounds: Rect2 = InteriorVisualSystem.destination_rect(
			"home_chest", StorageSystem.CHEST_POSITION
		)
		var collision: Rect2 = InteriorVisualSystem.collision_rect(
			"home_chest", StorageSystem.CHEST_POSITION
		)
		if probe == Vector2.INF or bounds.has_point(probe):
			add(
				result,
				"prop:home_chest",
				"ХРАНИЛИЩЕ",
				LocaleSystem.entity("home_chest"),
				StorageSystem.CHEST_POSITION,
				bounds,
				80,
				rect_description(collision),
				"установлен",
				["предметов %d" % stored_total]
			)


## Возвращает визуальный прямоугольник персонажа с общей точкой опоры у ног.
static func actor_bounds(position: Vector2, size: Vector2) -> Rect2:
	return Rect2(position - Vector2(size.x * 0.5, size.y * 0.68), size)


## Возвращает визуальный прямоугольник объекта, центрированного по мировой позиции.
static func centered_bounds(position: Vector2, size: Vector2) -> Rect2:
	return Entry.centered_bounds(position, size)


## Возвращает фактическую область дерева или куста из атласа с безопасным размером для отдельных
## иконок.
static func forage_bounds(game: Node, node: Dictionary) -> Rect2:
	var kind: String = node.kind
	var position: Vector2 = node.position
	if OrchardSystem.handles(kind):
		var data: Dictionary = ForageSystem.TYPES[kind]
		return OrchardSystem.destination_rect(
			position, OrchardSystem.visual_stage(game, node, data)
		)
	var layout: Dictionary = game.call("forage_sprite_layout", kind, position)
	if not layout.is_empty():
		return layout.destination
	return ForageSystem.destination_rect(node)


## Форматирует прямоугольную коллизию без потери координат и размеров.
static func rect_description(rect: Rect2) -> String:
	return Entry.rect_description(rect)


## Форматирует небольшой словарь добычи или содержимого в одну техническую строку.
static func dictionary_text(value: Dictionary) -> String:
	if value.is_empty():
		return "пусто"
	var parts: Array[String] = []
	for key: Variant in value:
		parts.append("%s×%s" % [key, value[key]])
	return ", ".join(parts)
