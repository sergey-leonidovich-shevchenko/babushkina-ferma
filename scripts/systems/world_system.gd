# Система использует игровой фасад Node без циклической зависимости от GameContext.
@warning_ignore_start(
	"untyped_declaration",
	"unsafe_call_argument",
	"unsafe_cast",
	"unsafe_method_access",
	"unsafe_property_access",
	"unsafe_void_return"
)
extends RefCounted

const LocaleSystem := preload("res://scripts/systems/locale_system.gd")
const Recovery := preload("res://scripts/systems/recovery_system.gd")

const LOCATIONS := [
	"overworld", "forest", "rocky", "ruins", "cave", "cursed", "glassworks", "pirate_ship"
]
const NAMES := {
	"overworld": "Деревня и гильдия",
	"forest": "Обычный лес",
	"rocky": "Каменистая область",
	"ruins": "Орочьи руины",
	"cave": "Кристальные пещеры",
	"cursed": "Проклятая земля",
	"glassworks": "Мастерская стеклодува",
	"pirate_ship": "Корабль «Чёрная сельдь»",
	"moon_glade": "Лунная поляна",
	"village_market": "Торговая слобода",
	"village_garden": "Сад травницы",
	"village_river": "Речная переправа",
	"village_workyard": "Ремесленный двор",
	"village_orchard": "Яблоневый сад"
}


## Выполняет операцию «следующего локации» и возвращает результат согласно контракту метода.
static func next_location(current: String) -> String:
	if preload("res://scripts/systems/cave_room_data.gd").is_cave(current):
		return "cursed"
	return LOCATIONS[(LOCATIONS.find(current) + 1) % LOCATIONS.size()]


## Выполняет изолированную операцию своей подсистемы и возвращает результат согласно контракту.
static func name(kind: String) -> String:
	return LocaleSystem.location(kind)


## Выполняет общий переход; деревня требует свободной опоры до публикации нового визита.
static func travel(game: Node) -> bool:
	if not preload("res://scripts/systems/cave_boss_arena_system.gd").can_exit(game):
		return false
	var origin: String = game.current_location
	var early_return: String = game.FirstChapterSystem.early_return_location(game)
	game.current_location = early_return if not early_return.is_empty() else next_location(origin)
	var arrival := Vector2(220, 430)
	if game.current_location == "cave":
		arrival = preload("res://scripts/systems/cave_map_data.gd").START
	elif (
		game.current_location == "overworld"
		and not game.NavigationSystem.is_walkable(game, arrival)
	):
		arrival = Recovery.find_safe_spawn(game, true)
		if not arrival.is_finite():
			game.current_location = origin
			return false
	game.player = arrival
	game.sync_background_location()
	game.update_camera()
	game.play_sfx("travel")
	game.message = name(game.current_location)
	game.notify_tutorial("locations")
	game.FirstChapterSystem.on_location_changed(game)
	if game.current_location == "pirate_ship":
		game.notify_tutorial("pirate_ship")
	game.DiscoverySystem.show_location(game, game.current_location)
	return true
