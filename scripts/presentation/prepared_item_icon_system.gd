extends RefCounted

const Padded := preload("res://scripts/presentation/padded_atlas_system.gd")
const Catalog := preload("res://assets/game/items/ui/catalog.gd")
const Sampling := preload("res://scripts/presentation/visual_sampling_system.gd")
const SMALL_SIZE := int(Catalog.DATA.small)
const PREVIEW_SIZE := int(Catalog.DATA.large)
const PREVIEW_LIMIT := 16
# Сохраняет ленивое свойство ATLAS для существующих проверок атласа.
# gdlint: disable=class-variable-name
static var ATLAS: Texture2D:
	get:
		return Padded.raw_base()
# gdlint: enable=class-variable-name
static var generation := 0
static var _catalog: Dictionary = Catalog.DATA
static var _small: Dictionary = {}
static var _large: Dictionary = {}
static var _recent: Array[String] = []
static var _loads := 0
static var _hits := 0
static var _evictions := 0


## Освобождает экранные пакеты после смены каталога, сохраняя один общий маленький атлас.
static func clear() -> void:
	generation += 1
	_small.clear()
	_large.clear()
	_recent.clear()
	_loads = 0
	_hits = 0
	_evictions = 0
	Padded.clear()


## Определяет экранную роль по размеру без создания текстуры.
static func role(pixels: float) -> String:
	if not is_finite(pixels) or pixels <= 0:
		return ""
	return "preview" if pixels > SMALL_SIZE else "thumbnail"


## Сохраняет исходный пакет для нестандартной замены.
static func packet(kind: String, source: Dictionary, pixels: float) -> Dictionary:
	var entries: Dictionary = _catalog.entries
	var entry: Dictionary = entries.get(kind, {})
	var texture: Texture2D = source.get("texture")
	var tint: Color = source.tint
	if (
		role(pixels).is_empty()
		or texture == null
		or entry.is_empty()
		or entry.provider != source.provider
		or entry.path != texture.resource_path
		or entry.tint != tint.to_html(false)
	):
		return source
	return _prepared_packet(kind, source, pixels)


## Сверяет приоритеты и окраску по описанию ресурса.
static func from_descriptor(
	kind: String, descriptor: Dictionary, pixels: float, cached_only: bool = false
) -> Dictionary:
	var entries: Dictionary = _catalog.entries
	var entry: Dictionary = entries.get(kind, {})
	var size_role := role(pixels)
	var tint: Color = descriptor.tint
	if (
		size_role.is_empty()
		or entry.is_empty()
		or entry.provider != descriptor.provider
		or entry.path != descriptor.path
		or entry.tint != tint.to_html(false)
	):
		return {}
	if cached_only:
		var available := (
			_large.has(kind)
			if size_role == "preview"
			else _small.has(kind + "/" + str(Padded.level_for(pixels)))
		)
		if not available:
			return {}
	return _prepared_packet(
		kind,
		{"texture": null, "provider": descriptor.provider, "tint": tint, "square": true},
		pixels
	)


## Возвращает пакет из общего атласа или ограниченного кеша превью.
static func _prepared_packet(kind: String, source: Dictionary, pixels: float) -> Dictionary:
	if role(pixels).is_empty():
		return source
	var preview := role(pixels) == "preview"
	if preview:
		if not _large.has(kind):
			_large[kind] = Sampling.create(
				load("res://assets/game/items/ui/preview/" + kind + ".png") as Texture2D,
				"painted_ui"
			)
			_loads += 1
		else:
			_hits += 1
		_recent.erase(kind)
		_recent.append(kind)
		while _recent.size() > PREVIEW_LIMIT:
			_large.erase(_recent.pop_front())
			_evictions += 1
	else:
		var key := kind + "/" + str(Padded.level_for(pixels))
		if not _small.has(key):
			_small[key] = Padded.frame(kind, pixels)
	var result := source.duplicate()
	result.texture = _large[kind] if preview else _small[kind + "/" + str(Padded.level_for(pixels))]
	result.square = true
	result.prepared_role = "preview" if preview else "thumbnail"
	var texture: Texture2D = result.texture
	result.prepared_size = PREVIEW_SIZE if preview else texture.get_width()
	result.texture_intent = "color_srgb"
	return result


## Даёт проверкам точные размеры и число сохранённых превью без доступа к содержимому игры.
static func cache_info() -> Dictionary:
	var pixels: Array = Padded.DATA.data.levels[0].pixels
	var width: float = pixels[0]
	var height: float = pixels[1]
	return {
		"small": _small.size(),
		"large": _large.size(),
		"limit": PREVIEW_LIMIT,
		"atlas": Vector2(width, height),
		"preview_load_requests": _loads,
		"preview_hits": _hits,
		"preview_evictions": _evictions,
		"preview_ids": _recent.duplicate()
	}
