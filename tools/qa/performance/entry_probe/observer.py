"""Attach passive observers to unique statements in a disposable Git export."""

from pathlib import Path

ANCHORS = {
    "scripts/game_core.gd": (
        (
            'extends "res://scripts/game_renderer.gd"\n'
            "\n"
            'const GameLoop := preload("res://scripts/core/game_loop.gd")\n'
            'const GamePreviewController := preload("res://scripts/core/game_preview_controller.gd")\n'
            'const GameInputRouter := preload("res://scripts/core/game_input_router.gd")\n'
            'const GameUnhandledInputRouter := preload("res://scripts/core/game_unhandled_input_router.gd")\n',
            'extends "res://scripts/game_renderer.gd"\n'
            "\n"
            'const GameLoop := preload("res://scripts/core/game_loop.gd")\n'
            'const EntryTrace := preload("res://tools/qa/performance/entry_probe/probe/trace.gd")\n'
            'const GamePreviewController := preload("res://scripts/core/game_preview_controller.gd")\n'
            'const GameInputRouter := preload("res://scripts/core/game_input_router.gd")\n'
            'const GameUnhandledInputRouter := preload("res://scripts/core/game_unhandled_input_router.gd")\n',
        ),
        (
            "\n"
            "## Выполняет изолированную операцию своей подсистемы и возвращает результат согласно контракту.\n"
            "func _input(event: InputEvent) -> void:\n"
            "\tGameInputRouter.route(self, event)\n"
            "\n"
            "\n",
            "\n"
            "## Выполняет изолированную операцию своей подсистемы и возвращает результат согласно контракту.\n"
            "func _input(event: InputEvent) -> void:\n"
            "\tif EntryTrace.active() and event is InputEventKey and not event.echo:\n"
            '\t\tEntryTrace.record("key", {"key": event.keycode, "pressed": event.pressed})\n'
            "\tGameInputRouter.route(self, event)\n"
            "\n"
            "\n",
        ),
    ),
    "scripts/systems/menu_system.gd": (
        (
            "extends RefCounted\n"
            "\n"
            'const TITLE_ITEMS := ["continue_game", "new_game", "settings", "exit_game"]\n'
            'const PAUSE_ITEMS := ["resume", "save_game", "load_game", "settings", "return_main_menu", "exit_game"]\n',
            "extends RefCounted\n"
            "\n"
            'const EntryTrace := preload("res://tools/qa/performance/entry_probe/probe/trace.gd")\n'
            "\n"
            'const TITLE_ITEMS := ["continue_game", "new_game", "settings", "exit_game"]\n'
            'const PAUSE_ITEMS := ["resume", "save_game", "load_game", "settings", "return_main_menu", "exit_game"]\n',
        ),
        (
            "\t\t\t\treturn false\n"
            "\t\t\tgame.title_screen = false\n"
            '\t\t\tgame.menu_state.notice = game.LocaleSystem.text("loaded")\n'
            '\t\t"new_game": start_new_game(game)\n'
            '\t\t"settings": open_settings(game, true)\n'
            '\t\t"exit_game": request_confirmation(game, "exit_game")\n',
            "\t\t\t\treturn false\n"
            "\t\t\tgame.title_screen = false\n"
            '\t\t\tgame.menu_state.notice = game.LocaleSystem.text("loaded")\n'
            "\t\t\tif EntryTrace.active():\n"
            '\t\t\t\tEntryTrace.record("transition", {"via": "continue_game", "to": game.current_location})\n'
            '\t\t"new_game": start_new_game(game)\n'
            '\t\t"settings": open_settings(game, true)\n'
            '\t\t"exit_game": request_confirmation(game, "exit_game")\n',
        ),
    ),
    "scripts/systems/save_system.gd": (
        (
            "extends RefCounted\n"
            "\n"
            'const SAVE_PATH := "user://farm-save.json"\n'
            "const VERSION := 2\n",
            "extends RefCounted\n"
            "\n"
            'const EntryTrace := preload("res://tools/qa/performance/entry_probe/probe/trace.gd")\n'
            "\n"
            'const SAVE_PATH := "user://farm-save.json"\n'
            "const VERSION := 2\n",
        ),
        (
            "static func load_at(game: Node, path: String) -> bool:\n"
            "\tvar data := JsonStore.read(path)\n"
            "\tif not data.is_empty() and apply(game, data):\n"
            "\t\treturn true\n"
            '\tvar backup := JsonStore.read(path + ".bak")\n'
            "\treturn not backup.is_empty() and apply(game, backup)\n",
            "static func load_at(game: Node, path: String) -> bool:\n"
            "\tvar data := JsonStore.read(path)\n"
            "\tif not data.is_empty() and apply(game, data):\n"
            '\t\tif EntryTrace.active(): EntryTrace.record("primary", {"path": path})\n'
            "\t\treturn true\n"
            '\tvar backup := JsonStore.read(path + ".bak")\n'
            "\treturn not backup.is_empty() and apply(game, backup)\n",
        ),
    ),
    "scripts/systems/building_system.gd": (
        (
            "extends RefCounted\n"
            "\n"
            'const LocaleSystem := preload("res://scripts/systems/locale_system.gd")\n'
            'const BuildingVisualSystem := preload("res://scripts/systems/building_visual_system.gd")\n',
            "extends RefCounted\n"
            "\n"
            'const EntryTrace := preload("res://tools/qa/performance/entry_probe/probe/trace.gd")\n'
            "\n"
            'const LocaleSystem := preload("res://scripts/systems/locale_system.gd")\n'
            'const BuildingVisualSystem := preload("res://scripts/systems/building_visual_system.gd")\n',
        ),
        (
            "\tgame.message = game.LocaleSystem.location(target)\n"
            '\tgame.play_sfx("door_open")\n'
            '\tgame.notify_tutorial("building_enter"); game.notify_tutorial("interior_furniture")\n'
            "\treturn true\n"
            "\n"
            "\n",
            "\tgame.message = game.LocaleSystem.location(target)\n"
            '\tgame.play_sfx("door_open")\n'
            '\tgame.notify_tutorial("building_enter"); game.notify_tutorial("interior_furniture")\n'
            "\tif EntryTrace.active():\n"
            '\t\tEntryTrace.record("transition", {"via": "building:" + building_id, "to": game.current_location})\n'
            "\treturn true\n"
            "\n"
            "\n",
        ),
        (
            "\tgame.update_camera()\n"
            "\tgame.message = game.LocaleSystem.location(game.current_location)\n"
            '\tgame.play_sfx("door_close")\n'
            "\treturn true\n"
            "\n"
            "\n",
            "\tgame.update_camera()\n"
            "\tgame.message = game.LocaleSystem.location(game.current_location)\n"
            '\tgame.play_sfx("door_close")\n'
            "\tif EntryTrace.active():\n"
            '\t\tEntryTrace.record("transition", {"via": "interior_exit", "to": game.current_location})\n'
            "\treturn true\n"
            "\n"
            "\n",
        ),
    ),
    "scripts/systems/dev_cabinet_system.gd": (
        (
            "extends RefCounted\n"
            "\n"
            'const META := "dev_supply_cabinet"\n'
            'const SETTING := "development/supply_cabinet_enabled"\n',
            "extends RefCounted\n"
            "\n"
            'const EntryTrace := preload("res://tools/qa/performance/entry_probe/probe/trace.gd")\n'
            "\n"
            'const META := "dev_supply_cabinet"\n'
            'const SETTING := "development/supply_cabinet_enabled"\n',
        ),
        (
            "\t\tfor kind in value.stock.keys():\n"
            "\t\t\tif not game.InventorySystem.ITEM_DATA.has(kind): value.stock.erase(kind)\n"
            "\t\tvalue.cache.clear()\n"
            "\treturn value\n"
            "\n"
            "## Разделяет категории без потерь: семена и алхимия определяются прежде общих инструментов и расходников.\n",
            "\t\tfor kind in value.stock.keys():\n"
            "\t\t\tif not game.InventorySystem.ITEM_DATA.has(kind): value.stock.erase(kind)\n"
            "\t\tvalue.cache.clear()\n"
            '\t\tif EntryTrace.active(): EntryTrace.record("work", {"target": "cabinet", "site": "stock-build"})\n'
            "\treturn value\n"
            "\n"
            "## Разделяет категории без потерь: семена и алхимия определяются прежде общих инструментов и расходников.\n",
        ),
        (
            '\t\tSorting.arrange(game,result,Sorting.mode(game,"container"),func(kind): return category(game,kind),func(kind): return int(value.stock[kind]))\n'
            "\t\tif value.cache.size() >= QUERY_CACHE_LIMIT: value.cache.erase(value.cache.keys()[0])\n"
            "\t\tvalue.cache[key]=result\n"
            "\treturn value.cache[key]\n"
            "\n"
            "## Открывает шкаф только обычным подходом, очищая удержанные действия до остановки мира.\n",
            '\t\tSorting.arrange(game,result,Sorting.mode(game,"container"),func(kind): return category(game,kind),func(kind): return int(value.stock[kind]))\n'
            "\t\tif value.cache.size() >= QUERY_CACHE_LIMIT: value.cache.erase(value.cache.keys()[0])\n"
            "\t\tvalue.cache[key]=result\n"
            '\t\tif EntryTrace.active(): EntryTrace.record("work", {"target": "cabinet", "site": "catalog-build"})\n'
            "\treturn value.cache[key]\n"
            "\n"
            "## Открывает шкаф только обычным подходом, очищая удержанные действия до остановки мира.\n",
        ),
        (
            "\tif not at_cabinet(game) or game.inventory_open or game.crafting_open or game.storage_open or game.shop_open: return false\n"
            '\tif game.has_meta("storage_grid_cabinet"): game.remove_meta("storage_grid_cabinet")\n'
            '\tstate(game).open=true; state(game).notice=""; game.clear_movement_keys(); game.action_held=false; game.attack_held=false; game.state.player.blocking=false\n'
            '\tgame.notify_tutorial("dev_cabinet"); game.queue_redraw(); return true\n'
            "\n"
            "## Закрывает временную панель, оставляя её запас в текущем сеансе и не сохраняя его в игровом слоте.\n"
            "static func close(game: Node) -> void:\n"
            "\tif game.has_meta(META): game.get_meta(META).open=false; game.get_meta(META).searching=false\n"
            "\tgame.clear_movement_keys(); game.action_held=false; game.attack_held=false; game.queue_redraw()\n"
            "\n"
            "## Сбрасывает временный склад при загрузке, не затрагивая уже полученные предметы рюкзака.\n"
            "static func reset(game: Node) -> void:\n",
            "\tif not at_cabinet(game) or game.inventory_open or game.crafting_open or game.storage_open or game.shop_open: return false\n"
            '\tif game.has_meta("storage_grid_cabinet"): game.remove_meta("storage_grid_cabinet")\n'
            '\tstate(game).open=true; state(game).notice=""; game.clear_movement_keys(); game.action_held=false; game.attack_held=false; game.state.player.blocking=false\n'
            '\tgame.notify_tutorial("dev_cabinet"); game.queue_redraw()\n'
            "\tif EntryTrace.active():\n"
            '\t\tEntryTrace.record("transition", {\n'
            '\t\t\t"via": "interior_service:dev_cabinet", "to": game.current_location, "cabinet_open": true,\n'
            "\t\t})\n"
            "\treturn true\n"
            "\n"
            "## Закрывает временную панель, оставляя её запас в текущем сеансе и не сохраняя его в игровом слоте.\n"
            "static func close(game: Node) -> void:\n"
            "\tif game.has_meta(META): game.get_meta(META).open=false; game.get_meta(META).searching=false\n"
            "\tgame.clear_movement_keys(); game.action_held=false; game.attack_held=false; game.queue_redraw()\n"
            "\tif EntryTrace.active():\n"
            '\t\tEntryTrace.record("transition", {"via": "cabinet_open", "to": game.current_location, "cabinet_open": false})\n'
            "\n"
            "## Сбрасывает временный склад при загрузке, не затрагивая уже полученные предметы рюкзака.\n"
            "static func reset(game: Node) -> void:\n",
        ),
    ),
    "scripts/systems/render_system.gd": (
        (
            '\t"unsafe_void_return"\n'
            ")\n"
            "extends RefCounted\n"
            "\n"
            'const FishingRenderer := preload("res://scripts/systems/fishing_renderer.gd")\n'
            'const VillagePropRenderer := preload("res://scripts/systems/village_prop_renderer.gd")\n',
            '\t"unsafe_void_return"\n'
            ")\n"
            "extends RefCounted\n"
            "\n"
            'const EntryTrace := preload("res://tools/qa/performance/entry_probe/probe/trace.gd")\n'
            "\n"
            'const FishingRenderer := preload("res://scripts/systems/fishing_renderer.gd")\n'
            'const VillagePropRenderer := preload("res://scripts/systems/village_prop_renderer.gd")\n',
        ),
        (
            "\t\treturn\n"
            "\tif game.language_screen:\n"
            "\t\tgame.draw_language_screen()\n"
            "\t\tgame.UiFeedbackRenderer.draw(game)\n"
            "\t\treturn\n"
            "\tif game.title_screen:\n"
            "\t\tgame.draw_title_screen()\n"
            "\t\tgame.UiFeedbackRenderer.draw(game)\n"
            "\t\treturn\n"
            "\tif opaque_storage(game):\n",
            "\t\treturn\n"
            "\tif game.language_screen:\n"
            "\t\tgame.draw_language_screen()\n"
            '\t\tif EntryTrace.active(): EntryTrace.record("surface", {"surface": "language"})\n'
            "\t\tgame.UiFeedbackRenderer.draw(game)\n"
            "\t\treturn\n"
            "\tif game.title_screen:\n"
            "\t\tgame.draw_title_screen()\n"
            '\t\tif EntryTrace.active(): EntryTrace.record("surface", {"surface": "title"})\n'
            "\t\tgame.UiFeedbackRenderer.draw(game)\n"
            "\t\treturn\n"
            "\tif opaque_storage(game):\n",
        ),
        (
            "\tgame.AtmosphereRenderer.draw(game)\n"
            '\tvar clean_level_capture := game.has_meta("capture_first_level_clean")\n'
            "\tdraw_screen(game, clean_level_capture)\n"
            "\n"
            "\n"
            "## Отсекает только мир за полностью непрозрачным хранилищем.\n",
            "\tgame.AtmosphereRenderer.draw(game)\n"
            '\tvar clean_level_capture := game.has_meta("capture_first_level_clean")\n'
            "\tdraw_screen(game, clean_level_capture)\n"
            "\tif EntryTrace.active() and not game.GameLoop.modal_active(game) and not game.GameLoop.gameplay_window_open(game):\n"
            '\t\tvar expansion: Dictionary = game.state.world.estate.get("expansion", {})\n'
            '\t\tif String(expansion.get("cutscene", "")).is_empty():\n'
            '\t\t\tvar info := {"camera": game.camera_offset, "player": Pose.ground(game), "zoom": WorldProjection.zoom(game)}\n'
            '\t\t\tif game.current_location == "overworld":\n'
            '\t\t\t\tinfo["surface"] = "village-world"\n'
            '\t\t\t\tEntryTrace.record("surface", info)\n'
            '\t\t\telif game.current_location == "cottage_interior":\n'
            '\t\t\t\tinfo["surface"] = "cottage-world"\n'
            '\t\t\t\tEntryTrace.record("surface", info)\n'
            "\n"
            "\n"
            "## Отсекает только мир за полностью непрозрачным хранилищем.\n",
        ),
    ),
    "scripts/systems/interface_renderer.gd": (
        (
            "extends RefCounted\n"
            "\n"
            "const VIEWPORT := Rect2(0, 0, 1152, 648)\n"
            'const INVENTORY_SKIN := preload("res://assets/game/ui/inventory_grandmother_skin.png")\n',
            "extends RefCounted\n"
            "\n"
            'const EntryTrace := preload("res://tools/qa/performance/entry_probe/probe/trace.gd")\n'
            "\n"
            "const VIEWPORT := Rect2(0, 0, 1152, 648)\n"
            'const INVENTORY_SKIN := preload("res://assets/game/ui/inventory_grandmother_skin.png")\n',
        ),
        (
            "## Отрисовывает HUD по текущему состоянию игры.\n"
            "static func draw_hud(game: Node) -> void:\n"
            "\tHudRenderer.draw(game, game.InterfaceRenderer)\n"
            "\n"
            "\n"
            "## Собирает компактные независимые карточки с общим древесным стилем и неизменным размером резных углов.\n",
            "## Отрисовывает HUD по текущему состоянию игры.\n"
            "static func draw_hud(game: Node) -> void:\n"
            "\tHudRenderer.draw(game, game.InterfaceRenderer)\n"
            '\tif EntryTrace.active(): EntryTrace.record("hud")\n'
            "\n"
            "\n"
            "## Собирает компактные независимые карточки с общим древесным стилем и неизменным размером резных углов.\n",
        ),
    ),
    "scripts/systems/village_map_preview_system.gd": (
        (
            "extends RefCounted\n"
            "\n"
            'const Layout:=preload("res://scripts/systems/village_layout_system.gd")\n'
            'const BuildingSystem:=preload("res://scripts/systems/building_system.gd")\n',
            "extends RefCounted\n"
            "\n"
            'const EntryTrace := preload("res://tools/qa/performance/entry_probe/probe/trace.gd")\n'
            "\n"
            'const Layout:=preload("res://scripts/systems/village_layout_system.gd")\n'
            'const BuildingSystem:=preload("res://scripts/systems/building_system.gd")\n',
        ),
        (
            "## Создаёт мини-карту из действующего чертежа, поэтому мосты и дома совпадают с игровым миром после редизайна.\n"
            "static func texture()->Texture2D:\n"
            "\tif _texture!=null: return _texture\n"
            "\tvar dimensions:=Vector2i(Layout.MapData.WORLD_SIZE/12)\n"
            "\tvar image:=Image.create(dimensions.x,dimensions.y,false,Image.FORMAT_RGBA8)\n"
            "\tfor y in dimensions.y:\n",
            "## Создаёт мини-карту из действующего чертежа, поэтому мосты и дома совпадают с игровым миром после редизайна.\n"
            "static func texture()->Texture2D:\n"
            "\tif _texture!=null: return _texture\n"
            '\tif EntryTrace.active(): EntryTrace.record("work", {"target": "overworld", "site": "minimap-build"})\n'
            "\tvar dimensions:=Vector2i(Layout.MapData.WORLD_SIZE/12)\n"
            "\tvar image:=Image.create(dimensions.x,dimensions.y,false,Image.FORMAT_RGBA8)\n"
            "\tfor y in dimensions.y:\n",
        ),
    ),
    "scripts/presentation/storage_grid_renderer.gd": (
        (
            "extends RefCounted\n"
            "\n"
            'const Grid := preload("res://scripts/systems/storage_grid_system.gd")\n'
            'const Layout := preload("res://scripts/presentation/storage_grid_layout.gd")\n',
            "extends RefCounted\n"
            "\n"
            'const EntryTrace := preload("res://tools/qa/performance/entry_probe/probe/trace.gd")\n'
            "\n"
            'const Grid := preload("res://scripts/systems/storage_grid_system.gd")\n'
            'const Layout := preload("res://scripts/presentation/storage_grid_layout.gd")\n',
        ),
        (
            "\tfor visible in Layout.columns(side)*Layout.ROWS:\n"
            "\t\tvar index:=first+visible; var rect:=Layout.slot(side,visible)\n"
            "\t\tStyle.slot(game,rect,int(value.side)==side and index==int(value.selected[side]) and index<choices.size())\n"
            "\tfor visible in visible_items: game.draw_item_icon(choices[first+visible],Layout.icon(side,visible))\n"
            "\tfor visible in visible_items:\n"
            "\t\tvar kind:String=choices[first+visible]\n"
            '\t\tStyle.text(game,Layout.count(side,visible),"×"+str(data.counts[side].get(kind,0)),11,Style.ACCENT,HORIZONTAL_ALIGNMENT_CENTER)\n',
            "\tfor visible in Layout.columns(side)*Layout.ROWS:\n"
            "\t\tvar index:=first+visible; var rect:=Layout.slot(side,visible)\n"
            "\t\tStyle.slot(game,rect,int(value.side)==side and index==int(value.selected[side]) and index<choices.size())\n"
            "\tfor visible in visible_items:\n"
            "\t\tvar item: String = choices[first + visible]\n"
            "\t\tvar packet: Dictionary = game.draw_item_icon(item, Layout.icon(side, visible))\n"
            "\t\tif cabinet and EntryTrace.active() and int(value.side) == side and first + visible == int(value.selected[side]):\n"
            '\t\t\tEntryTrace.record("slot", {"kind": item, "role": packet.get("prepared_role", "") if packet.texture != null else ""})\n'
            "\tfor visible in visible_items:\n"
            "\t\tvar kind:String=choices[first+visible]\n"
            '\t\tStyle.text(game,Layout.count(side,visible),"×"+str(data.counts[side].get(kind,0)),11,Style.ACCENT,HORIZONTAL_ALIGNMENT_CENTER)\n',
        ),
        (
            "\tvar name:String=game.inventory_item_name(kind)\n"
            "\tvar fitted:int=title_size(game,name)\n"
            "\tgame.draw_multiline_string(game.UI_FONT,Layout.TITLE.position+Vector2(0,game.UI_FONT.get_ascent(fitted)),name,HORIZONTAL_ALIGNMENT_CENTER,Layout.TITLE.size.x,fitted,-1,Style.TEXT)\n"
            "\tgame.draw_item_icon(kind,Rect2(446,262,120,104))\n"
            '\tStyle.text(game,Rect2(394,374,224,22),Locale.text(game,"bag",[data.counts[0].get(kind,0)]),12,Style.MUTED,HORIZONTAL_ALIGNMENT_CENTER)\n'
            '\tStyle.text(game,Rect2(394,400,224,22),(Locale.text(game,"stock",[data.counts[1].get(kind,0)]) if cabinet else game.LocaleSystem.ui("chest_column")+": "+str(data.counts[1].get(kind,0))),12,Style.ACCENT,HORIZONTAL_ALIGNMENT_CENTER)\n'
            "\tvar detail:=description(game,kind); var size:int=game.UiScaleSystem.fitted_multiline_font_size(game,game.UI_FONT,detail,224,42,11)\n",
            "\tvar name:String=game.inventory_item_name(kind)\n"
            "\tvar fitted:int=title_size(game,name)\n"
            "\tgame.draw_multiline_string(game.UI_FONT,Layout.TITLE.position+Vector2(0,game.UI_FONT.get_ascent(fitted)),name,HORIZONTAL_ALIGNMENT_CENTER,Layout.TITLE.size.x,fitted,-1,Style.TEXT)\n"
            "\tvar packet: Dictionary = game.draw_item_icon(kind, Rect2(446,262,120,104))\n"
            "\tif cabinet and EntryTrace.active():\n"
            '\t\tEntryTrace.record("detail", {"kind": kind, "role": packet.get("prepared_role", "") if packet.texture != null else ""})\n'
            '\t\tEntryTrace.record("surface", {"surface": "cabinet-content"})\n'
            '\tStyle.text(game,Rect2(394,374,224,22),Locale.text(game,"bag",[data.counts[0].get(kind,0)]),12,Style.MUTED,HORIZONTAL_ALIGNMENT_CENTER)\n'
            '\tStyle.text(game,Rect2(394,400,224,22),(Locale.text(game,"stock",[data.counts[1].get(kind,0)]) if cabinet else game.LocaleSystem.ui("chest_column")+": "+str(data.counts[1].get(kind,0))),12,Style.ACCENT,HORIZONTAL_ALIGNMENT_CENTER)\n'
            "\tvar detail:=description(game,kind); var size:int=game.UiScaleSystem.fitted_multiline_font_size(game,game.UI_FONT,detail,224,42,11)\n",
        ),
    ),
    "scripts/presentation/prepared_item_icon_system.gd": (
        (
            "extends RefCounted\n"
            "\n"
            'const Padded := preload("res://scripts/presentation/padded_atlas_system.gd")\n'
            "static var ATLAS: Texture2D:\n",
            "extends RefCounted\n"
            "\n"
            'const EntryTrace := preload("res://tools/qa/performance/entry_probe/probe/trace.gd")\n'
            "\n"
            'const Padded := preload("res://scripts/presentation/padded_atlas_system.gd")\n'
            "static var ATLAS: Texture2D:\n",
        ),
        (
            "\t\tif not _large.has(kind):\n"
            '\t\t\t_large[kind]=Sampling.create(load("res://assets/game/items/ui/preview/"+kind+".png"),"painted_ui")\n'
            "\t\t\t_loads+=1\n"
            "\t\telse: _hits+=1\n"
            "\t\t_recent.erase(kind); _recent.append(kind)\n"
            "\t\twhile _recent.size()>PREVIEW_LIMIT: _large.erase(_recent.pop_front()); _evictions+=1\n",
            "\t\tif not _large.has(kind):\n"
            '\t\t\t_large[kind]=Sampling.create(load("res://assets/game/items/ui/preview/"+kind+".png"),"painted_ui")\n'
            "\t\t\t_loads+=1\n"
            '\t\t\tif EntryTrace.active(): EntryTrace.record("work", {"target": "cabinet", "site": "large-preview-load", "item": kind})\n'
            "\t\telse: _hits+=1\n"
            "\t\t_recent.erase(kind); _recent.append(kind)\n"
            "\t\twhile _recent.size()>PREVIEW_LIMIT: _large.erase(_recent.pop_front()); _evictions+=1\n",
        ),
    ),
    "scripts/world_background.gd": (
        (
            '\t"unsafe_void_return"\n'
            ")\n"
            "extends Node2D\n"
            "\n"
            'const UI_FONT := preload("res://assets/game/fonts/ui_font.tres")\n'
            "\n",
            '\t"unsafe_void_return"\n'
            ")\n"
            "extends Node2D\n"
            "\n"
            'const EntryTrace := preload("res://tools/qa/performance/entry_probe/probe/trace.gd")\n'
            "\n"
            'const UI_FONT := preload("res://assets/game/fonts/ui_font.tres")\n'
            "\n",
        ),
        (
            "\t\t_use_direct_terrain()\n"
            "\t\treturn\n"
            "\tterrain_requests += 1\n"
            "\tterrain_revision.begin_full()\n"
            "\tterrain_ready = false\n"
            "\t_sync_ground_layers()\n",
            "\t\t_use_direct_terrain()\n"
            "\t\treturn\n"
            "\tterrain_requests += 1\n"
            '\tif EntryTrace.active() and location == "overworld":\n'
            '\t\tEntryTrace.record("work", {"target": "overworld", "site": "terrain-request"})\n'
            "\tterrain_revision.begin_full()\n"
            "\tterrain_ready = false\n"
            "\t_sync_ground_layers()\n",
        ),
        (
            "## Отрисовывает соответствующий элемент по текущим данным активной сцены.\n"
            "func draw_overworld() -> void:\n"
            "\tvar modern := VisualVersion.enabled(self)\n"
            '\tif terrain_ready and not (get_meta("terrain_direct", false) == true):\n'
            "\t\tdraw_texture_rect(\n"
            "\t\t\tterrain_viewport.get_texture(),\n"
            "\t\t\tRect2(Vector2.ZERO, VillageLayoutSystem.MapData.WORLD_SIZE),\n",
            "## Отрисовывает соответствующий элемент по текущим данным активной сцены.\n"
            "func draw_overworld() -> void:\n"
            "\tvar modern := VisualVersion.enabled(self)\n"
            '\tvar retained: bool = terrain_ready and not (get_meta("terrain_direct", false) == true)\n'
            "\tif retained:\n"
            "\t\tdraw_texture_rect(\n"
            "\t\t\tterrain_viewport.get_texture(),\n"
            "\t\t\tRect2(Vector2.ZERO, VillageLayoutSystem.MapData.WORLD_SIZE),\n",
        ),
        (
            "\t\t\trectangular_roads and modern,\n"
            "\t\t\tjoined_roads and modern\n"
            "\t\t)\n"
            "\n"
            "\n"
            "## Рисует новую карту деревни из её собственного графического кеша или того же модульного чертежа.\n",
            "\t\t\trectangular_roads and modern,\n"
            "\t\t\tjoined_roads and modern\n"
            "\t\t)\n"
            "\n"
            '\tif EntryTrace.active(): EntryTrace.record("ground", {"mode": "cached" if retained else "direct"})\n'
            "\n"
            "\n"
            "## Рисует новую карту деревни из её собственного графического кеша или того же модульного чертежа.\n",
        ),
    ),
    "scripts/game_renderer.gd": (
        (
            '\treturn short_name.left(2).to_upper() if not short_name.is_empty() else "?"\n'
            "\n"
            "## Рисует общий пакет иконки в предметных окнах, сохраняя запасной знак для отсутствующего рисунка.\n"
            "func draw_item_icon(kind: String, rect: Rect2) -> void:\n"
            "\tvar visual:Dictionary=VisualAssetSystem.item_draw_visual(kind,minf(rect.size.x,rect.size.y))\n"
            "\tvar texture:Texture2D=visual.texture\n"
            "\tvar destination:Rect2=VisualAssetSystem.fitted_icon_rect(rect) if visual.square else rect\n",
            '\treturn short_name.left(2).to_upper() if not short_name.is_empty() else "?"\n'
            "\n"
            "## Рисует общий пакет иконки в предметных окнах, сохраняя запасной знак для отсутствующего рисунка.\n"
            "func draw_item_icon(kind: String, rect: Rect2) -> Dictionary:\n"
            "\tvar visual:Dictionary=VisualAssetSystem.item_draw_visual(kind,minf(rect.size.x,rect.size.y))\n"
            "\tvar texture:Texture2D=visual.texture\n"
            "\tvar destination:Rect2=VisualAssetSystem.fitted_icon_rect(rect) if visual.square else rect\n",
        ),
        (
            "\t\tvar center := rect.get_center(); var radius := minf(rect.size.x, rect.size.y) * 0.38\n"
            "\t\tdraw_circle(center, radius, inventory_item_color(kind)); draw_circle(center, radius, Color(0.95, 0.9, 0.72, 0.88), false, 2.0)\n"
            '\t\tdraw_string(UI_FONT, center + Vector2(-rect.size.x * 0.32, 4), fallback_item_glyph(kind), HORIZONTAL_ALIGNMENT_CENTER, rect.size.x * 0.64, maxi(8, int(rect.size.y * 0.24)), Color("172b26"))\n'
            "\n"
            "## Выполняет изолированную операцию своей подсистемы и возвращает результат согласно контракту.\n"
            "func interaction_position(interaction: String) -> Vector2:\n",
            "\t\tvar center := rect.get_center(); var radius := minf(rect.size.x, rect.size.y) * 0.38\n"
            "\t\tdraw_circle(center, radius, inventory_item_color(kind)); draw_circle(center, radius, Color(0.95, 0.9, 0.72, 0.88), false, 2.0)\n"
            '\t\tdraw_string(UI_FONT, center + Vector2(-rect.size.x * 0.32, 4), fallback_item_glyph(kind), HORIZONTAL_ALIGNMENT_CENTER, rect.size.x * 0.64, maxi(8, int(rect.size.y * 0.24)), Color("172b26"))\n'
            "\treturn visual\n"
            "\n"
            "## Выполняет изолированную операцию своей подсистемы и возвращает результат согласно контракту.\n"
            "func interaction_position(interaction: String) -> Vector2:\n",
        ),
    ),
}


TRACE = 'const EntryTrace := preload("res://tools/qa/performance/entry_probe/probe/trace.gd")'
STORAGE_GRID_RENDERER = "scripts/presentation/storage_grid_renderer.gd"
STORAGE_DETAIL_RENDERER = "scripts/presentation/storage_detail_renderer.gd"
PREPARED_ICONS = "scripts/presentation/prepared_item_icon_system.gd"

SPLIT_STORAGE_ANCHORS = {
    STORAGE_GRID_RENDERER: (
        ANCHORS[STORAGE_GRID_RENDERER][0],
        (
            "\tfor visible in visible_items:\n"
            '\t\tgame.call("draw_item_icon", choices[first + visible], Layout.icon(side, visible))\n'
            "\tfor visible in visible_items:\n"
            "\t\tvar kind: String = choices[first + visible]\n",
            "\tfor visible in visible_items:\n"
            "\t\tvar item: String = choices[first + visible]\n"
            '\t\tvar packet: Dictionary = game.call("draw_item_icon", item, Layout.icon(side, visible))\n'
            "\t\tif cabinet and EntryTrace.active() and focused_side == side and first + visible == selected_index:\n"
            '\t\t\tEntryTrace.record("slot", {"kind": item, "role": packet.get("prepared_role", "") if packet.texture != null else ""})\n'
            "\tfor visible in visible_items:\n"
            "\t\tvar kind: String = choices[first + visible]\n",
        ),
        (
            "\tif not kind.is_empty():\n"
            "\t\tDetail.draw(game, cabinet, kind, data, preview)\n"
            "\telse:\n",
            "\tif not kind.is_empty():\n"
            "\t\tDetail.draw(game, cabinet, kind, data, preview)\n"
            "\t\tif cabinet and EntryTrace.active():\n"
            '\t\t\tEntryTrace.record("surface", {"surface": "cabinet-content"})\n'
            "\telse:\n",
        ),
    ),
    STORAGE_DETAIL_RENDERER: (
        (
            "extends RefCounted\n\n"
            'const Grid := preload("res://scripts/systems/storage_grid_system.gd")\n',
            "extends RefCounted\n\n"
            f"{TRACE}\n\n"
            'const Grid := preload("res://scripts/systems/storage_grid_system.gd")\n',
        ),
        (
            "\t_draw_preview(game, kind, preview)\n\tStyle.text(\n"
            "\t\tgame,\n\t\tRect2(394, 374, 224, 22),\n",
            "\tvar drawn_role := _draw_preview(game, kind, preview)\n"
            "\tif cabinet and EntryTrace.active():\n"
            '\t\tEntryTrace.record("detail", {"kind": kind, "role": drawn_role})\n'
            "\tStyle.text(\n\t\tgame,\n\t\tRect2(394, 374, 224, 22),\n",
        ),
        (
            "static func _draw_preview(game: Node2D, kind: String, visual: Dictionary) -> void:\n",
            "static func _draw_preview(game: Node2D, kind: String, visual: Dictionary) -> String:\n",
        ),
        (
            "\t\tgame.draw_texture_rect(texture, destination, false, tint)\n\t\treturn\n",
            "\t\tgame.draw_texture_rect(texture, destination, false, tint)\n"
            '\t\treturn str(visual.get("prepared_role", ""))\n',
        ),
        (
            '\t\tmaxi(8, int(rect.size.y * 0.24)),\n\t\tColor("172b26")\n\t)\n',
            '\t\tmaxi(8, int(rect.size.y * 0.24)),\n\t\tColor("172b26")\n\t)\n\treturn ""\n',
        ),
    ),
    PREPARED_ICONS: (
        (
            "extends RefCounted\n\n"
            'const Padded := preload("res://scripts/presentation/padded_atlas_system.gd")\n'
            'const Catalog := preload("res://assets/game/items/ui/catalog.gd")\n',
            "extends RefCounted\n\n"
            f"{TRACE}\n\n"
            'const Padded := preload("res://scripts/presentation/padded_atlas_system.gd")\n'
            'const Catalog := preload("res://assets/game/items/ui/catalog.gd")\n',
        ),
        (
            "\t\tif not _large.has(kind):\n"
            "\t\t\t_large[kind] = Sampling.create(\n"
            '\t\t\t\tload("res://assets/game/items/ui/preview/" + kind + ".png") as Texture2D,\n'
            '\t\t\t\t"painted_ui"\n\t\t\t)\n'
            "\t\t\t_loads += 1\n\t\telse:\n",
            "\t\tif not _large.has(kind):\n"
            "\t\t\t_large[kind] = Sampling.create(\n"
            '\t\t\t\tload("res://assets/game/items/ui/preview/" + kind + ".png") as Texture2D,\n'
            '\t\t\t\t"painted_ui"\n\t\t\t)\n'
            "\t\t\t_loads += 1\n"
            '\t\t\tif EntryTrace.active(): EntryTrace.record("work", {"target": "cabinet", "site": "large-preview-load", "item": kind})\n'
            "\t\telse:\n",
        ),
    ),
}


def anchors_for(split_storage: bool) -> dict[str, tuple[tuple[str, str], ...]]:
    return ANCHORS | SPLIT_STORAGE_ANCHORS if split_storage else ANCHORS


def apply(project: Path) -> None:
    split_storage = (project / STORAGE_DETAIL_RENDERER).is_file()
    for relative, anchors in anchors_for(split_storage).items():
        source = project / relative
        code = source.read_text()
        for index, (before, after) in enumerate(anchors, 1):
            if code.count(before) != 1:
                raise ValueError(f"{relative} observation anchor {index} must match exactly once")
            code = code.replace(before, after)
        source.write_text(code)
