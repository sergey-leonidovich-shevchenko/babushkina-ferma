extends "res://scripts/game_core.gd"

var _owns_window_close := false
var _previous_auto_accept_quit := true
var _audio_finalized := false


## Временно принимает закрытие корневого окна только для главной игровой сцены.
func _ready() -> void:
	super._ready()
	if not is_inside_tree():
		return
	var tree := get_tree()
	if tree.current_scene != self:
		return
	_previous_auto_accept_quit = tree.auto_accept_quit
	tree.auto_accept_quit = false
	tree.root.close_requested.connect(_on_main_window_close_requested)
	_owns_window_close = true


## Снимает обработчик окна и возвращает прежний автоматический выход.
func _exit_tree() -> void:
	if _owns_window_close:
		var tree := get_tree()
		tree.root.close_requested.disconnect(_on_main_window_close_requested)
		tree.auto_accept_quit = _previous_auto_accept_quit
		_owns_window_close = false


## Сохраняет обычную диспетчеризацию обработанного ввода.
func _input(event: InputEvent) -> void:
	_dispatch_input(event, false)


## Сохраняет обычную диспетчеризацию необработанного ввода.
func _unhandled_input(event: InputEvent) -> void:
	_dispatch_input(event, true)


## Отличает свежий выход из меню от отметки, оставленной узлом вне дерева.
func _dispatch_input(event: InputEvent, unhandled: bool) -> void:
	if _audio_finalized:
		return
	var watch_exit := (
		_owns_window_close
		and get_tree().current_scene == self
		and menu_state.confirmation == "exit_game"
	)
	var previous_request := watch_exit and menu_state.quit_requested
	if watch_exit:
		menu_state.quit_requested = false
	if unhandled:
		super._unhandled_input(event)
	else:
		super._input(event)
	if watch_exit:
		var fresh_request := menu_state.quit_requested
		menu_state.quit_requested = previous_request or fresh_request
		if fresh_request:
			_finalize_audio()


## Завершает звук перед штатным выходом по запросу диспетчера окон.
func _on_main_window_close_requested() -> void:
	if not _owns_window_close:
		return
	var tree := get_tree()
	if tree.current_scene != self or tree.auto_accept_quit:
		return
	if _finalize_audio():
		menu_state.quit_requested = true
		tree.quit()


## Закрывает игровое воспроизведение перед разбором дерева.
func _finalize_audio() -> bool:
	if _audio_finalized:
		return false
	_audio_finalized = true
	audio_music_fade = 0.0
	for index: int in AudioSystem.SFX_POOL_SIZE:
		_stop_audio_voice(NodePath("AudioSfx%d" % index))
	_stop_audio_voice(^"AudioMusicA")
	_stop_audio_voice(^"AudioMusicB")
	return true


## Снимает поток в том числе у остановленного проигрывателя.
func _stop_audio_voice(path: NodePath) -> void:
	var voice := get_node_or_null(path) as AudioStreamPlayer
	if voice != null:
		voice.stop()
		voice.stream = null


## Оставляет служебное обновление только активной сцене.
func _process(delta: float) -> void:
	if not _audio_finalized:
		super._process(delta)


## Прекращает игровой кадр и обновление музыки после остановки звука.
func _physics_process(delta: float) -> void:
	if not _audio_finalized:
		super._physics_process(delta)


## Прекращает новые игровые звуковые эффекты после остановки пула.
func play_sfx(sound_id: String) -> bool:
	return not _audio_finalized and super.play_sfx(sound_id)


## Прекращает смену музыкальной темы после остановки пула.
func sync_background_location() -> void:
	if not _audio_finalized:
		super.sync_background_location()
