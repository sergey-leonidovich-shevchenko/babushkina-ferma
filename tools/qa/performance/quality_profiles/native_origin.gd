extends RefCounted

const PREFIX := "VPERF010_ORIGIN "


static func read(script_path: String, variant: String, seconds: int) -> Dictionary:
	var parsed: Variant = JSON.parse_string(OS.get_environment("FARM_VPERF010_ORIGIN"))
	if parsed is not Dictionary:
		return {}
	var context: Dictionary = parsed
	if (
		context.get("task") != "VPERF-010"
		or context.get("variant") != variant
		or context.get("seconds") != str(seconds)
		or context.get("script_sha256") != FileAccess.get_sha256(script_path)
	):
		return {}
	return context


static func record(
	context: Dictionary, userdata: String, output: String, files: Array
) -> Dictionary:
	var hashes := {}
	for name: String in files:
		hashes[name] = FileAccess.get_sha256(output.path_join(name))
	var report := {
		"origin": context, "pid": OS.get_process_id(), "userdata": userdata, "files": hashes
	}
	print(PREFIX + JSON.stringify(report))
	return report
