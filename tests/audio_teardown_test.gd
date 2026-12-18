extends SceneTree

const GameScript = preload("res://scripts/game.gd")
const MAIN_SCENE := preload("res://main.tscn")

var _failure := false


class ReentrantGame:
	extends "res://scripts/game.gd"
	var visited: Array[NodePath] = []
	var reentries := 0

	## Повторяет запрос окна изнутри первого stop, не меняя штатную обработку остальных голосов.
	func _stop_audio_voice(path: NodePath) -> void:
		visited.append(path)
		if visited.size() == 1:
			reentries += 1
			get_tree().root.close_requested.emit()
		super._stop_audio_voice(path)


## Ожидает входа корневого окна, прежде чем загружать штатную сцену.
func _initialize() -> void:
	_run.call_deferred()


## Выполняет один настоящий выход из активной главной сцены в отдельном процессе.
func _run() -> void:
	var args := OS.get_cmdline_user_args()
	var route := args[0] if args.size() == 1 else ""
	if route not in ["menu", "menu-unhandled", "wm"]:
		expect(false, "audio teardown selects menu, menu-unhandled or wm")
		quit(1)
		return
	var scene_node := MAIN_SCENE.instantiate()
	if scene_node == null:
		expect(false, "instantiate the stock main scene")
		quit(1)
		return
	if route == "wm":
		scene_node.set_script(ReentrantGame)
	var game := scene_node as GameScript
	if game == null:
		scene_node.free()
		expect(false, "audio teardown requires the actual Game scene")
		quit(1)
		return
	game.MenuSystem.request_exit(game)
	expect(
		not game.is_inside_tree() and game.menu_state.quit_requested and not game._audio_finalized,
		"off-tree exit only records its request"
	)
	if change_scene_to_node(game) != OK:
		game.free()
		expect(false, "install the same Game as the current scene")
		quit(1)
		return
	await scene_changed
	expect(current_scene == game, "the exact detached Game becomes the current scene")
	expect(not auto_accept_quit, "live main Game owns the window close request")
	expect(
		game.menu_state.quit_requested and not game._audio_finalized,
		"the detached request survives initialization without stopping audio"
	)
	var save_path: String = game.SaveSystem.SAVE_PATH
	if FileAccess.file_exists(save_path) or FileAccess.file_exists(save_path + ".bak"):
		expect(false, "audio teardown requires a fresh save profile")
		quit(1)
		return
	game.settings_state.pause_on_focus_loss = false
	game.title_screen = false
	game.language_screen = false
	game.AudioSystem.switch_track(game, "menu", true)
	game.AudioSystem.switch_track(game, "village", true)
	var door_voice := _check_live_audio(game)
	if route == "wm":
		_drive_wm(game as ReentrantGame)
	else:
		_drive_menu(game, route == "menu-unhandled", door_voice)
	_check_stopped_audio(game)
	expect(
		not FileAccess.file_exists(save_path) and not FileAccess.file_exists(save_path + ".bak"),
		"exit does not write a save"
	)
	if _failure:
		quit(1)
	else:
		print("AUDIO TEARDOWN PASS ", route)


## Проверяет обычную музыку и эффект двери после полного оборота пула.
func _check_live_audio(game: GameScript) -> AudioStreamPlayer:
	var active_music := game.AudioSystem.music_player(game, game.audio_music_slot)
	var inactive_music := game.AudioSystem.music_player(game, 1 - game.audio_music_slot)
	expect(active_music.playing, "ordinary music plays in the tree")
	game.AudioSystem.set_enabled(game, false)
	expect(not active_music.playing and not inactive_music.playing, "mute stops both music voices")
	expect(not game.play_sfx("pickup"), "mute still rejects ordinary effects")
	game.AudioSystem.set_enabled(game, true)
	expect(
		(
			active_music.playing
			and not inactive_music.playing
			and inactive_music.stream is AudioStreamWAV
		),
		"unmute resumes only active music and keeps the inactive WAV assigned"
	)
	expect(game.BuildingSystem.enter(game, "cottage"), "enter the stock cottage")
	var slot := game.audio_sfx_slot
	var name := NodePath("AudioSfx%d" % slot)
	var voice := game.get_node(name) as AudioStreamPlayer
	expect(game.play_sfx("pickup") and voice.playing, "ordinary SFX uses a live pool voice")
	for _index: int in range(1, game.AudioSystem.SFX_POOL_SIZE):
		game.play_sfx("pickup")
	expect(game.audio_sfx_slot == slot, "ordinary effects wrap the six-voice pool")
	expect(game.BuildingSystem.leave(game), "leave the stock cottage")
	expect(
		game.get_node(name) == voice and _door_active(game, voice),
		"door_close is active in the reused voice"
	)
	return voice


## Использует конкретный WAV фактически активного голоса двери.
func _door_active(game: GameScript, voice: AudioStreamPlayer) -> bool:
	return (
		voice.playing
		and voice.stream != null
		and voice.stream.resource_path == game.AudioSystem.SFX_PATH % "door_close"
	)


## Открывает, отменяет и заново подтверждает выход через обычный вход выбранного роутера.
func _drive_menu(game: GameScript, unhandled: bool, door_voice: AudioStreamPlayer) -> void:
	expect(game.MenuSystem.open_pause(game), "open the stock pause menu")
	game.menu_state.pause_selected = game.MenuSystem.PAUSE_ITEMS.find("exit_game")
	_send_menu_input(game, _press_key(KEY_ENTER), unhandled)
	expect(game.menu_state.confirmation == "exit_game", "stock Exit opens confirmation")
	_send_menu_input(game, _press_key(KEY_ESCAPE), unhandled)
	expect(
		(
			game.menu_state.confirmation.is_empty()
			and game.menu_state.quit_requested
			and not game._audio_finalized
			and _door_active(game, door_voice)
		),
		"stock cancellation retains the old request and leaves the door voice active"
	)
	_send_menu_input(game, _press_key(KEY_ENTER), unhandled)
	expect(game.menu_state.confirmation == "exit_game", "stock Exit opens confirmation again")
	expect(
		not game._audio_finalized and _door_active(game, door_voice),
		"audio is active before entering the actual accept branch"
	)
	if unhandled:
		var click := InputEventMouseButton.new()
		click.pressed = true
		click.button_index = MOUSE_BUTTON_LEFT
		click.position = game.MenuRenderer.CONFIRM_ACCEPT.get_center()
		_send_menu_input(game, click, true)
	else:
		_send_menu_input(game, _press_key(KEY_LEFT), false)
		expect(game.menu_state.confirm_selected == 0, "stock navigation selects accept")
		var accept := InputEventJoypadButton.new()
		accept.pressed = true
		accept.button_index = JOY_BUTTON_A
		_send_menu_input(game, accept, false)
	expect(game.menu_state.confirmation.is_empty(), "stock acceptance clears the modal")


## Воспроизводит порядок события окна и проверяет реентрантность первого stop.
func _drive_wm(game: ReentrantGame) -> void:
	expect(game.AudioSystem.switch_track(game, "forest"), "start an ordinary crossfade")
	expect(game.audio_music_fade > 0.0, "crossfade is active before closing the window")
	root.propagate_notification(Node.NOTIFICATION_WM_CLOSE_REQUEST)
	root.close_requested.emit()
	root.close_requested.emit()
	expect(game.reentries == 1, "the first stopped voice sent a nested window close")
	var expected: Array[NodePath] = []
	for index: int in game.AudioSystem.SFX_POOL_SIZE:
		expected.append(NodePath("AudioSfx%d" % index))
	expected.append(^"AudioMusicA")
	expected.append(^"AudioMusicB")
	expect(game.visited == expected, "repeated and nested close visit each voice exactly once")


## Проверяет, что игровые callbacks и поздний finished не возвращают звук после выхода.
func _check_stopped_audio(game: GameScript) -> void:
	expect(
		game.menu_state.quit_requested and game._audio_finalized and game.audio_music_fade == 0.0,
		"both exit routes record the request and stop audio"
	)
	var sfx_count := game.audio_sfx_count
	var audio_enabled := game.audio_enabled
	var last_track := game.audio_current_music
	game.menu_state.pause_open = false
	game._input(_press_key(KEY_F6))
	game._unhandled_input(_press_key(KEY_F6))
	game.title_screen = true
	game._process(0.1)
	game._physics_process(0.1)
	game.title_screen = false
	game.current_location = "rocky"
	game.sync_background_location()
	expect(
		game.audio_enabled == audio_enabled and game.audio_current_music == last_track,
		"late game callbacks cannot re-enable sound or switch tracks"
	)
	expect(
		not game.play_sfx("pickup") and game.audio_sfx_count == sfx_count,
		"late game SFX cannot refill the pool"
	)
	for index: int in game.AudioSystem.SFX_POOL_SIZE:
		var voice := game.get_node(NodePath("AudioSfx%d" % index)) as AudioStreamPlayer
		voice.finished.emit()
		expect(not voice.playing and voice.stream == null, "exit releases each SFX stream")
	for slot: int in 2:
		var voice := game.AudioSystem.music_player(game, slot)
		voice.finished.emit()
		expect(not voice.playing and voice.stream == null, "exit releases both music streams")


## Подаёт событие в выбранный production callback.
func _send_menu_input(game: GameScript, event: InputEvent, unhandled: bool) -> void:
	if unhandled:
		game._unhandled_input(event)
	else:
		game._input(event)


## Создаёт одиночное нажатие без автоповтора.
func _press_key(keycode: Key) -> InputEventKey:
	var event := InputEventKey.new()
	event.pressed = true
	event.keycode = keycode
	return event


## Сохраняет отказ как ненулевой итог тестового процесса.
func expect(condition: bool, label: String) -> void:
	if not condition:
		_failure = true
		push_error("AUDIO TEARDOWN FAIL: " + label)
