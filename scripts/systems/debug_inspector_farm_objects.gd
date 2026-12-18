extends RefCounted

const LivestockVisual := preload("res://scripts/systems/livestock_visual_system.gd")
const LivestockData := preload("res://scripts/systems/livestock_data.gd")
const Entry := preload("res://scripts/systems/debug_inspector_entry.gd")
const BuildingSystem := preload("res://scripts/systems/building_system.gd")
const FarmLifeSystem := preload("res://scripts/systems/farm_life_system.gd")
const FarmLifeVisualSystem := preload("res://scripts/systems/farm_life_visual_system.gd")
const FarmVisualSystem := preload("res://scripts/systems/farm_visual_system.gd")
const FenceSystem := preload("res://scripts/systems/fence_system.gd")
const GameState := preload("res://scripts/state/game_state.gd")
const VillageMapData := preload("res://scripts/systems/village_map_data.gd")
const WorldFarmingSystem := preload("res://scripts/systems/world_farming_system.gd")
const WorldVisualProfileSystem := preload("res://scripts/systems/world_visual_profile_system.gd")


## Добавляет животных, кормушку, музей, тайники и установленную мебель из общего визуального
## профиля.
static func append_farm_life(
	game: Node, result: Array[Dictionary], probe: Vector2 = Vector2.INF
) -> void:
	var location: String = game.get("current_location")
	var life := FarmLifeSystem.state(game)
	if location == "overworld":
		var animals: Dictionary = life.animals
		for animal: Dictionary in FarmLifeSystem.ANIMALS:
			var pose: Dictionary = FarmLifeSystem.Livestock.pose(game, animal)
			var position: Vector2 = pose.position
			var memory: Dictionary = animals.get(animal.id, {})
			var kind: String = animal.kind
			var frame: int = pose.frame
			var bounds := LivestockVisual.destination_rect(kind, frame, position)
			if probe == Vector2.INF or bounds.has_point(probe):
				var animal_name: String = animal.name
				var bond: int = memory.get("bond", 0)
				Entry.add(
					result,
					"farm_animal:%s" % animal.id,
					"ФЕРМА",
					animal_name,
					position,
					bounds,
					86,
					Entry.rect_description(LivestockData.animal_base(animal, position)),
					FarmLifeSystem.Livestock.status(game, memory),
					[
						"продукт %s" % animal.product,
						"привязанность %d" % bond,
						"кадр %s" % str(bounds.size)
					]
				)
		for index in LivestockData.PROPS.size():
			var prop: Dictionary = LivestockData.PROPS[index]
			var kind: String = prop.kind
			var position: Vector2 = prop.position
			var bounds := LivestockVisual.destination_rect(kind, 0, position)
			if probe != Vector2.INF and not bounds.has_point(probe):
				continue
			var names := {
				"coop": "Курятник",
				"barn": "Укрытие",
				"trough": "Кормушка",
				"water_tub": "Поилка",
				"hay": "Сено",
				"compost": "Компост"
			}
			var prop_name: String = names[kind]
			Entry.add(
				result,
				"farm:trough" if kind == "trough" else "farm_prop:%s:%d" % [kind, index],
				"ФЕРМА",
				prop_name,
				position,
				bounds,
				76,
				Entry.rect_description(LivestockData.prop_base(prop)),
				"стоит",
				["кадр %s" % str(bounds.size)]
			)
	if location == "cottage_interior":
		var furniture_items: Array = life.furniture
		for index: int in furniture_items.size():
			var furniture: Dictionary = furniture_items[index]
			var kind: String = furniture.kind
			var position: Vector2 = furniture.position
			var direction: int = furniture.get("direction", 0)
			var bounds := FarmLifeVisualSystem.visual_rect(kind, position, direction)
			if probe == Vector2.INF or bounds.has_point(probe):
				var item_name: String = game.call("inventory_item_name", kind)
				var collision := FarmLifeVisualSystem.collision_rect(kind, position, direction)
				var profile := FarmLifeVisualSystem.profile(kind, direction)
				Entry.add(
					result,
					"furniture:%d:%s" % [index, kind],
					"МЕБЕЛЬ",
					item_name,
					position,
					bounds,
					74,
					Entry.rect_description(collision),
					"установлена",
					["item id %s" % kind, "профиль %s" % str(profile.visual)]
				)
	if location == "guild_interior":
		var museum := Vector2(780, 270)
		var exhibits: Array = life.museum
		if (
			probe == Vector2.INF
			or FarmLifeVisualSystem.visual_rect("museum", museum).has_point(probe)
		):
			Entry.add(
				result,
				"farm:museum",
				"МУЗЕЙ",
				"Витрина музея",
				museum,
				FarmLifeVisualSystem.visual_rect("museum", museum),
				73,
				Entry.rect_description(FarmLifeVisualSystem.collision_rect("museum", museum)),
				"доступна",
				["экспонатов %d/%d" % [exhibits.size(), FarmLifeSystem.MUSEUM_ITEMS.size()]]
			)
	if FarmLifeSystem.SECRETS.has(location):
		var secret: Dictionary = FarmLifeSystem.SECRETS[location]
		var position: Vector2 = secret.position
		if (
			probe == Vector2.INF
			or (FarmLifeVisualSystem.visual_rect("secret", position)).has_point(probe)
		):
			var secrets: Dictionary = life.secrets
			var revealed: bool = secrets.get(location, false)
			Entry.add(
				result,
				"farm:secret:%s" % location,
				"ТАЙНА",
				"Скрытый механизм",
				position,
				FarmLifeVisualSystem.visual_rect("secret", position),
				72,
				Entry.rect_description(FarmLifeVisualSystem.collision_rect("secret", position)),
				"разгадан" if revealed else "не разгадан",
				["награда %s" % secret.reward]
			)


## Добавляет построенные игроком секции и калитки с материалом, клетками и фактической коллизией.
static func append_fences(
	game: Node, result: Array[Dictionary], probe: Vector2 = Vector2.INF
) -> void:
	var location: String = game.get("current_location")
	if location == "overworld":
		var static_rects: Array[Rect2] = BuildingSystem.farm_fence_rects()
		for index in static_rects.size():
			var rect := static_rects[index]
			if probe == Vector2.INF or rect.has_point(probe):
				Entry.add(
					result,
					"farm_fence:%d" % index,
					"ОГРАДА",
					"Фермерский забор",
					rect.get_center(),
					rect,
					57,
					"сетка 24×24 · твёрдая",
					"постоянная",
					[
						"span %s" % str(BuildingSystem.FARM_FENCE_SPANS[index]),
						"профиль старой усадьбы"
					]
				)
		var gates: Array[Rect2] = BuildingSystem.farm_gate_rects()
		for index in gates.size():
			var rect := gates[index]
			if probe == Vector2.INF or rect.has_point(probe):
				Entry.add(
					result,
					"farm_gate:%d" % index,
					"ОГРАДА",
					"Открытая калитка фермы",
					rect.get_center(),
					rect,
					56,
					"нет · проход",
					"открыта",
					[
						"span %s" % str(BuildingSystem.FARM_GATE_SPANS[index]),
						"верхняя" if index == 0 else "рядом с бабушкой"
					]
				)
	var values: Array = FenceSystem.structures(game)
	for index in values.size():
		var structure: Dictionary = values[index]
		var structure_location: String = structure.get("location", "")
		if structure_location != location:
			continue
		var center: Vector2 = FenceSystem.structure_center(structure)
		var size: Vector2 = WorldVisualProfileSystem.visual_size(
			"fence_gate" if structure.kind == "gate" else "fence_section"
		)
		var cells: Array[Vector2i] = FenceSystem.occupied_cells(structure)
		if probe == Vector2.INF or Entry.centered_bounds(center, size).has_point(probe):
			var style: int = structure.style
			var orientation: int = structure.orientation
			(
				Entry
				. add(
					result,
					"player_fence:%d" % index,
					"ОГРАДА",
					"Калитка" if structure.kind == "gate" else "Секция забора",
					center,
					Entry.centered_bounds(center, size),
					58,
					(
						"нет · открыта"
						if structure.kind == "gate" and structure.open
						else "клетки 24×24 · твёрдая"
					),
					"открыта" if structure.get("open", false) else "закрыта",
					[
						"материал %s · style %d" % [FenceSystem.style_name(game, style), style],
						"клетки %s · ориентация %d" % [str(cells), orientation],
						"соединение mask %d" % FenceSystem.connection_mask(game, structure),
					]
				)
			)


## Добавляет домашние и совместимые старые грядки с культурой, влагой и стадией роста.
static func append_world_plots(
	game: Node, result: Array[Dictionary], probe: Vector2 = Vector2.INF
) -> void:
	var location: String = game.get("current_location")
	if location == "overworld":
		var plots: Dictionary = game.get("plots")
		for cell: Vector2i in plots:
			var home: Dictionary = plots[cell]
			if not FarmVisualSystem.is_plot_visible(home):
				continue
			var bounds: Rect2 = FarmVisualSystem.plot_rect(
				Vector2(VillageMapData.FARM_ORIGIN), cell
			)
			if probe != Vector2.INF and not bounds.has_point(probe):
				continue
			(
				Entry
				. add(
					result,
					"home_plot:%d:%d" % [cell.x, cell.y],
					"ГРЯДКА",
					"Домашний участок",
					bounds.get_center(),
					bounds,
					12,
					"тайл 48×48 · проходимый",
					"посажено" if home.planted else "вспахано",
					[
						(
							"клетка %d/%d · культура %s"
							% [cell.x, cell.y, home.get("crop_kind", "carrot")]
						),
						(
							"рост %.1f · стадия %d/4 · полив %s"
							% [home.growth, home.stage, str(home.watered)]
						),
					]
				)
			)
	var game_state: GameState = game.get("state")
	for key: String in game_state.world.world_plots:
		var plot: Dictionary = game_state.world.world_plots[key]
		var plot_location: String = plot.location
		if plot_location != location:
			continue
		var cell: Vector2i = plot.cell
		var rect := WorldFarmingSystem.cell_rect(cell)
		if probe == Vector2.INF or rect.has_point(probe):
			var growth_duration: float = Entry.game_constant(game, "GROWTH_DURATION")
			(
				Entry
				. add(
					result,
					"world_plot:%s" % key,
					"ГРЯДКА",
					"Свободный участок",
					rect.get_center(),
					rect,
					12,
					"тайл 48×48 · проходимый",
					"посажено" if plot.planted else "вспахано",
					[
						"локация %s · клетка %d/%d" % [plot_location, cell.x, cell.y],
						"культура %s · стадия %d/4" % [plot.crop_kind, plot.stage],
						(
							"рост %.1f/%.1f · полив %s"
							% [plot.growth, growth_duration, str(plot.watered)]
						),
					]
				)
			)
