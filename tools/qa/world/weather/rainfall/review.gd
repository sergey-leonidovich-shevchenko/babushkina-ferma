extends SceneTree

var passed := 0
var failed := 0


func _initialize() -> void:
	var args := OS.get_cmdline_user_args()
	if (
		args.size() != 1
		or not args[0].begins_with("Codex-VWEATHER-002-")
		or OS.get_user_data_dir().get_file() != args[0]
	):
		quit(2)
		return
	_run.call_deferred()


func _run() -> void:
	preload("res://tests/suites/rain_streaks_suite.gd").run(self)
	print("RAIN STREAKS: ", passed, " passed, ", failed, " failed")
	quit(0 if failed == 0 else 1)


func expect(condition: bool, label: String) -> void:
	if condition:
		passed += 1
	else:
		failed += 1
		print("FAIL: ", label)
