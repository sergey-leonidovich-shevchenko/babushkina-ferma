extends "res://tests/suites/suite_base.gd"

const Visual := preload("res://scripts/systems/hero_visual_system.gd")
const Actions := preload("res://scripts/systems/hero_action_system.gd")
const Matte := preload("res://scripts/systems/sprite_matte_system.gd")
const Inspector := preload("res://scripts/systems/debug_object_inspector_system.gd")
const Points := preload("res://tools/qa/camera/visual_camera_points.gd")
const PresentationPose := preload("res://scripts/systems/presentation_pose_system.gd")
const WorldProjection := preload("res://scripts/systems/world_projection_system.gd")


## Запускает проверки настоящего production-арта и общей опоры героя в мире и диагностике.
func run() -> void:
	test_cardinal_sources_and_constant_scale()
	test_feet_pivot_is_not_tool_bounding_box()
	test_alpha_and_safe_frame_padding()
	test_current_pose_and_attack_direction()
	test_inspector_follows_presented_ground()


## Сценарий: герой идёт в четырёх направлениях и по диагоналям, затем копает во всех фазах.
## Исходное состояние: подключены реальные новые PNG с измеренными источниками, старые
## восьминаправленные hero-листы не используются.
## Ожидаемый результат: диагонали выбирают устойчивую сторону, источники целочисленны и масштаб
## каждого пикселя одинаков во всех позах.
func test_cardinal_sources_and_constant_scale() -> void:
	expect(Visual.profiles_are_valid(), "new hero production sources are inside both RGBA masters")
	for pair: Array in [
		[Vector2(1, 1), 2],
		[Vector2(1, -1), 2],
		[Vector2(-1, 1), 1],
		[Vector2(-1, -1), 1],
		[Vector2.UP, 3],
		[Vector2.DOWN, 0]
	]:
		var direction: Vector2 = pair[0]
		var expected_row: int = pair[1]
		expect(
			Visual.direction_row(direction) == expected_row,
			"four-direction hero has a deterministic diagonal view: %s" % pair[0]
		)
	for direction: Vector2 in [Vector2.DOWN, Vector2.LEFT, Vector2.RIGHT, Vector2.UP]:
		for index: int in 4:
			var progress: float = [0.05, 0.3, 0.55, 0.9][index]
			var walking := Visual.walk_pose(direction, index / 8.0, true)
			var action := Visual.hoe_pose(direction, progress)
			var keeps_pixel_density: bool = (
				walking.scale == Visual.DRAW_SCALE and action.scale == Visual.DRAW_SCALE
			)
			expect(keeps_pixel_density, "walk and tool poses preserve one pixel density")
			for pose: Dictionary in [walking, action]:
				var source: Rect2 = pose.source
				expect(
					(
						source.position == source.position.round()
						and source.size == source.size.round()
					),
					"hero source never samples fractional neighboring pixels"
				)


## Сценарий: герой стоит в далёкой мировой точке, а мотыга поднимается и опускается вокруг него.
## Исходное состояние: кадры имеют разный bounding box из-за инструмента, но известна отдельная
## точка между ботинками.
## Ожидаемый результат: во всех кадрах точка стоп точно совпадает с физической позицией, без
## лишнего +24px или нормализации высоты.
func test_feet_pivot_is_not_tool_bounding_box() -> void:
	var ground := Vector2(1536, 816)
	for direction: Vector2 in [Vector2.DOWN, Vector2.LEFT, Vector2.RIGHT, Vector2.UP]:
		for progress_value: float in [0.0, 0.3, 0.55, 1.0]:
			var pose := Visual.hoe_pose(direction, progress_value)
			var rect := Visual.destination(ground, pose)
			var source: Rect2 = pose.source
			var pivot: Vector2 = pose.pivot
			var amount: float = pose.scale
			expect(
				(rect.position + pivot * amount).is_equal_approx(ground),
				"hoe ground pivot stays exactly in physical position"
			)
			expect(
				is_equal_approx(rect.size.x / source.size.x, rect.size.y / source.size.y),
				"hoe frame is never stretched or squashed"
			)


## Сценарий: каждый кадр обоих листов проверяется после реальной опциональной обработки matte.
## Исходное состояние: импортированные PNG содержат прозрачность, crop учитывает вынос рук и
## инструмента.
## Ожидаемый результат: содержимое видно, а наружные края источника не содержат непрозрачных
## частей соседней фигуры.
func test_alpha_and_safe_frame_padding() -> void:
	for direction: Vector2 in [Vector2.DOWN, Vector2.LEFT, Vector2.RIGHT, Vector2.UP]:
		for index: int in 4:
			var progress: float = [0.05, 0.3, 0.55, 0.9][index]
			var frames: Array[Dictionary] = [
				Visual.walk_pose(direction, index / 8.0, true), Visual.hoe_pose(direction, progress)
			]
			for pose: Dictionary in frames:
				var texture: Texture2D = pose.texture
				var source: Rect2 = pose.source
				var image := Matte.clean_texture(texture).get_image().get_region(Rect2i(source))
				expect(
					image.get_format() == Image.FORMAT_RGBA8 and not image.is_invisible(),
					"hero frame has real alpha and visible art"
				)
				var safe := true
				for x: int in range(0, image.get_width(), 3):
					safe = (
						safe
						and image.get_pixel(x, 0).a < 0.1
						and image.get_pixel(x, image.get_height() - 1).a < 0.1
					)
				for y: int in range(0, image.get_height(), 3):
					safe = (
						safe
						and image.get_pixel(0, y).a < 0.1
						and image.get_pixel(image.get_width() - 1, y).a < 0.1
					)
				expect(
					safe, "hero crop has no visible neighbor on its outer edge: %s" % pose.source
				)


## Сценарий: во время копания и удара герой меняет направление, затем открывается технический
## инспектор.
## Исходное состояние: активная поза сохраняет свой ракурс, физическая позиция героя известна.
## Ожидаемый результат: ракурс замаха не меняется, инспектор использует тот же прямоугольник, и
## визуальный код не толкает героя.
func test_current_pose_and_attack_direction() -> void:
	var game := make_game() as GameScript
	game.player = Vector2(700, 700)
	game.facing = Vector2.LEFT
	Actions.begin(game, "hoe", Vector2(652, 700))
	Actions.update(game, 0.24)
	game.facing = Vector2.RIGHT
	var pose := Visual.current_pose(game, game.facing, false)
	var expected_tool_source: Rect2 = Visual.hoe_pose(Vector2.LEFT, 0.5).source
	var keeps_tool_direction: bool = pose.source == expected_tool_source
	expect(keeps_tool_direction, "tool body keeps the direction captured at action start")
	var objects: Array[Dictionary] = []
	game.DebugObjectInspectorSystem.append_player(game, objects)
	var outline_matches_pose: bool = objects[0].bounds == Visual.destination(game.player, pose)
	expect(outline_matches_pose, "debug outline matches the current drawn hero pose")
	game.facing = Vector2.UP
	game.WeaponSystem.begin_attack(game, true)
	game.facing = Vector2.DOWN
	var attack_keeps_direction_and_position: bool = (
		game.get_meta("attack_visual_direction") == Vector2.UP and game.player == Vector2(700, 700)
	)
	expect(
		attack_keeps_direction_and_position,
		"attack snapshot preserves direction without visual position teleport"
	)
	game.free()


## Проверяет наведение F10 на краю рамки при дробной опоре, остановке и смене карты.
func test_inspector_follows_presented_ground() -> void:
	var game := make_game() as GameScript
	var points: Array = Points.registry().points
	var overworld: Dictionary = points[0]
	Points.configure(game, overworld)
	expect(WorldProjection.set_reference_zoom(game, 1.2), "F10 fixture uses the 120% view")
	var previous := Vector2(1345, 744)
	var physical := Vector2(1338, 744)
	var displayed := Vector2(1341.5, 744)
	game.player = previous
	game.facing = Vector2.LEFT
	PresentationPose.reset(game)
	PresentationPose.begin_tick(game)
	game.player = physical
	game.move_left_held = true
	game.PlayerSystem.record_motion(game, physical - previous)
	PresentationPose.end_tick(game, 1.0 / 60.0)
	PresentationPose.present(game, 0.0)
	var walk := Visual.walk_pose(Vector2.LEFT, 0.0, true)
	var prior_rect := Visual.destination(previous, walk)
	var edge := Vector2(prior_rect.end.x - 1.0, prior_rect.get_center().y)
	var pointer := WorldProjection.world_to_screen(game, edge)
	var before := Inspector.hovered_object(game, pointer)
	var initial_hover_matches: bool = (
		before.get("id") == "player" and before.get("bounds") == prior_rect
	)
	expect(initial_hover_matches, "F10 caches the initial hero at the screen pointer")

	PresentationPose.present(game, 0.5)
	var drawn_ground := game.AnimationRenderer.player_ground(game)
	expect(
		drawn_ground == displayed and PresentationPose.ground(game) == displayed,
		"body and contact share the fractional ground observed on VANIM-001 tick 62"
	)
	var drawn_rect := Visual.destination(drawn_ground, walk)
	var physical_rect := Visual.destination(physical, walk)
	var probe := WorldProjection.screen_to_world(game, pointer)
	expect(
		drawn_rect.has_point(probe) and not physical_rect.has_point(probe),
		"screen pointer hits only the displayed side of the hero bounds"
	)
	var picked := Inspector.hovered_object(game, pointer)
	var fractional_hover_matches: bool = (
		picked.get("id") == "player" and picked.get("bounds") == drawn_rect
	)
	expect(
		fractional_hover_matches,
		"F10 refreshes the cached bounds under the same pointer during a fractional step"
	)
	var physical_info_matches: bool = (
		picked.get("position") == physical
		and game.player == physical
		and picked.get("collision") == "круг r%.0f · твёрдый" % game.PLAYER_RADIUS
	)
	expect(physical_info_matches, "F10 keeps physical X/Y and the collision radius")
	var old_edge := Vector2(physical_rect.position.x + 1.0, physical_rect.get_center().y)
	var miss := Inspector.hovered_object(game, WorldProjection.world_to_screen(game, old_edge))
	var misses_physical_edge: bool = miss.get("id") != "player"
	expect(misses_physical_edge, "F10 rejects the edge belonging only to the physical rect")

	PresentationPose.begin_tick(game)
	game.clear_movement_keys()
	PresentationPose.end_tick(game, 1.0 / 60.0)
	PresentationPose.present(game, 0.5)
	var stopped := Inspector.hovered_object(game, pointer)
	var stopped_ground_matches: bool = (
		game.AnimationRenderer.player_ground(game) == physical
		and PresentationPose.ground(game) == physical
		and stopped.get("bounds") == physical_rect
	)
	expect(
		stopped_ground_matches,
		"body, contact and F10 grounds converge on the stopped physical position"
	)

	game.current_location = "cottage_interior"
	game.player = Vector2(576, 470)
	var interior: Array[Dictionary] = []
	Inspector.append_player(game, interior)
	var interior_ground_matches: bool = (
		game.AnimationRenderer.player_ground(game) == game.player
		and interior[0].bounds == Visual.destination(game.player, walk)
	)
	expect(
		interior_ground_matches,
		"body and F10 discard a stale ground immediately on a location change"
	)
	game.free()
