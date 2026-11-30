@warning_ignore_start(
	"untyped_declaration",
	"unsafe_call_argument",
	"unsafe_cast",
	"unsafe_method_access",
	"unsafe_property_access"
)
extends SceneTree

const Scene := preload("res://main.tscn")
const Save := preload("res://scripts/systems/save_system.gd")
const Settings := preload("res://scripts/systems/settings_system.gd")
const PROFILE := "^Codex-VPERF-009-[a-f0-9]{32}$"
const SEED := 20261015
# The 45-minute slot crosses ordinary market, festival and traveler days.
const START_DAY := 5
const START_MINUTES := 720.0
const HOME := Vector2(576, 500)
const STARTING_ITEMS := {"wood": 84, "stone": 63, "healing_potion": 20}


func _initialize() -> void:
	_generate.call_deferred()


func _generate() -> void:
	var args := OS.get_cmdline_user_args()
	var profile := OS.get_user_data_dir().get_file()
	if (
		args != PackedStringArray([profile])
		or RegEx.create_from_string(PROFILE).search(profile) == null
		or not OS.has_environment("XDG_DATA_HOME")
		or FileAccess.file_exists(Save.SAVE_PATH)
		or FileAccess.file_exists(Settings.SETTINGS_PATH)
	):
		_fail("isolated unused QA profile required")
		return
	seed(SEED)
	var game := Scene.instantiate()
	game.set_meta("capture_windowed", true)
	game.world_loot_seed = SEED
	root.add_child(game)
	game.set_physics_process(false)
	game.set_process(false)
	game.current_location = "cottage_interior"
	game.player = HOME
	game.facing = Vector2.DOWN
	game.day = START_DAY
	game.game_minutes = START_MINUTES
	game.player_hp = game.player_max_hp
	game.energy = game.SkillSystem.max_stamina(game)
	game.state.player.profile.created = true
	var farm: Dictionary = game.FarmLifeSystem.state(game)
	farm.first_day = START_DAY
	farm.cutscene = ""
	farm.cutscene_timer = 0.0
	var chapter: Dictionary = game.FirstChapterSystem.state(game)
	chapter.completed = true
	chapter.bridge_repaired = true
	game.active_companions.clear()
	for kind: String in STARTING_ITEMS:
		game.change_inventory_count(
			kind, int(STARTING_ITEMS[kind]) - game.inventory_item_count(kind)
		)
		if game.inventory_item_count(kind) != STARTING_ITEMS[kind]:
			_fail("starting stack refused by inventory: " + kind)
			return
	game.hotbar_slots[0] = "healing_potion"
	game.LocaleSystem.set_locale("ru", false)
	game.audio_enabled = false
	game.settings_state.fullscreen_enabled = false
	game.settings_state.reduced_motion = false
	game.settings_state.vsync_enabled = true
	game.settings_state.pause_on_focus_loss = true
	game.settings_state.control_preset = "standard"
	if not Save.save_at(game, Save.SAVE_PATH) or not Settings.save(game):
		_fail("stock save or settings writer rejected fixture")
		return
	print(
		"VPERF-009 FIXTURE ",
		(
			JSON
			. stringify(
				{
					"profile": profile,
					"directory": OS.get_user_data_dir(),
					"save_sha256": FileAccess.get_sha256(Save.SAVE_PATH),
					"settings_sha256": FileAccess.get_sha256(Settings.SETTINGS_PATH),
				}
			)
		)
	)
	quit()


func _fail(reason: String) -> void:
	push_error(reason)
	quit(1)
