"""Bind diagnostics to the actual draw and resource calls in disposable Git exports."""

from pathlib import Path

from tools.qa.performance.hot_path.overlay import replace
from tools.qa.performance.hot_path.storage.read_trace import require

RENDERER = "scripts/presentation/storage_grid_renderer.gd"
GAME_RENDERER = "scripts/game_renderer.gd"
PREPARED = "scripts/presentation/prepared_item_icon_system.gd"
SAMPLING = "scripts/presentation/visual_sampling_system.gd"
ATLAS = "scripts/presentation/padded_atlas_system.gd"
ASSETS = "scripts/systems/visual_asset_system.gd"
VIEW = "scripts/presentation/storage_view_cache.gd"
DETAIL = "scripts/presentation/storage_detail_renderer.gd"
COMMON = (PREPARED, SAMPLING, ATLAS, ASSETS, RENDERER)
PROBE_DIR = "tools/qa/performance/hot_path/storage/probe"
IO = f'const PreviewIO := preload("res://{PROBE_DIR}/io_trace.gd")'
TRACE = f'const PreviewTrace := preload("res://{PROBE_DIR}/trace.gd")'


def source_files(mode: str) -> tuple[str, ...]:
    return (
        (*COMMON, GAME_RENDERER, VIEW, DETAIL) if mode == "candidate" else (*COMMON, GAME_RENDERER)
    )


def with_io(source: str, relative: str, mode: str) -> str:
    source = replace(source, "extends RefCounted\n", f"extends RefCounted\n\n{IO}\n")
    if relative == PREPARED:
        before = (
            '\t\t\t_large[kind]=Sampling.create(load("res://assets/game/items/ui/preview/"+kind+".png"),"painted_ui")'
            if mode == "baseline"
            else '\t\t\t_large[kind] = Sampling.create(\n\t\t\t\tload("res://assets/game/items/ui/preview/" + kind + ".png") as Texture2D,\n\t\t\t\t"painted_ui"\n\t\t\t)'
        )
        return replace(
            source,
            before,
            '\t\t\tvar path := "res://assets/game/items/ui/preview/" + kind + ".png"\n'
            '\t\t\tvar texture := PreviewIO.load_texture(path, "preview_load")\n'
            '\t\t\t_large[kind] = Sampling.create(texture, "painted_ui")',
        )
    if relative == SAMPLING:
        return replace(
            source,
            "var result := CanvasTexture.new()",
            'var result := CanvasTexture.new()\n\tPreviewIO.created("canvas_texture", result, texture.resource_path)',
        )
    if relative == ATLAS:
        source = replace(
            source,
            "var raw: Texture2D = load(DATA.data.levels[level].file)",
            'var raw := PreviewIO.load_texture(String(DATA.data.levels[level].file), "atlas_page_load")',
        )
        source = replace(
            source,
            "var result := AtlasTexture.new(); result.atlas=_pages[level]",
            'var result := AtlasTexture.new(); result.atlas=_pages[level]\n\tPreviewIO.created("atlas_region", result, String(DATA.data.levels[level].file))',
        )
        return replace(
            source,
            "return load(DATA.data.levels[0].file)",
            'return PreviewIO.load_texture(String(DATA.data.levels[0].file), "atlas_page_load")',
        )
    if relative == ASSETS:
        if mode == "baseline":
            source = replace(
                source,
                "if not item_icon_cache.has(kind) and _item_source_paths.has(kind): item_icon_cache[kind]=load(_item_source_paths[kind])",
                "if not item_icon_cache.has(kind) and _item_source_paths.has(kind):\n\t\tvar path: String = _item_source_paths[kind]\n\t\titem_icon_cache[kind] = load(path)",
            )
        return replace(
            source,
            "item_icon_cache[kind] = load(path)",
            'item_icon_cache[kind] = PreviewIO.load_texture(path, "source_load")',
        )
    if relative == VIEW:
        before = "var packet: Dictionary = Assets.item_draw_visual(kind, DETAIL_ICON.size.y)"
        return replace(
            source,
            before,
            'PreviewIO.begin("detail-update", kind)\n\t' + before + "\n\tPreviewIO.end()",
        )
    return instrument_grid(source, mode)


def instrument_grid(source: str, mode: str) -> str:
    if mode == "candidate":
        source = replace(source, IO, f"{IO}\n{TRACE}")
        source = replace(
            source,
            'game.call("draw_item_icon", choices[first + visible], Layout.icon(side, visible))',
            "var item: String = choices[first + visible]\n\t\tvar target := Layout.icon(side, visible)\n"
            '\t\tPreviewIO.begin("slot-draw", item)\n\t\tvar packet: Dictionary = game.call("draw_item_icon", item, target)\n\t\tPreviewIO.end()\n'
            "\t\tif focused_side == side and first + visible == clampi(selected_index, 0, maxi(0, choices.size() - 1)):\n"
            '\t\t\tPreviewTrace.record(game, value, item, "slot", packet, target)',
        )
        source = replace(
            source,
            "var preview := View.preview(game, kind, value)",
            'PreviewIO.begin("detail-draw", kind)\n\tvar preview := View.preview(game, kind, value)\n\tPreviewIO.end()',
        )
        return replace(
            source,
            "Detail.draw(game, cabinet, kind, data, preview)",
            'Detail.draw(game, cabinet, kind, data, preview)\n\t\tPreviewTrace.record(game, value, kind, "detail", preview, View.DETAIL_ICON)',
        )
    source = replace(
        source,
        IO,
        f"{IO}\n{TRACE}",
    )
    source = replace(
        source,
        "draw_detail(game,cabinet,kind,data)",
        "draw_detail(game,cabinet,kind,data,value)",
    )
    source = replace(
        source,
        "for visible in visible_items: game.draw_item_icon(choices[first+visible],Layout.icon(side,visible))",
        "var selection := clampi(int(value.selected[side]), 0, maxi(0, choices.size() - 1))\n"
        "\tfor visible in visible_items:\n"
        "\t\tvar item: String = choices[first + visible]\n"
        "\t\tvar target := Layout.icon(side, visible)\n"
        '\t\tPreviewIO.begin("slot-draw", item)\n'
        "\t\tvar packet: Dictionary = game.draw_item_icon(item, target)\n"
        "\t\tPreviewIO.end()\n"
        "\t\tif int(value.side) == side and first + visible == selection:\n"
        '\t\t\tPreviewTrace.record(game, value, item, "slot", packet, target)',
    )
    source = replace(
        source,
        "static func draw_detail(game: Node2D, cabinet: bool, kind: String, data: Dictionary) -> void:",
        "static func draw_detail(game: Node2D, cabinet: bool, kind: String, data: Dictionary, grid: Dictionary) -> void:",
    )
    return replace(
        source,
        "game.draw_item_icon(kind,Rect2(446,262,120,104))",
        'var target := Rect2(446, 262, 120, 104)\n\tPreviewIO.begin("detail-draw", kind)\n'
        "\tvar packet: Dictionary = game.draw_item_icon(kind, target)\n\tPreviewIO.end()\n"
        '\tPreviewTrace.record(game, grid, kind, "detail", packet, target)',
    )


def apply(project: Path, mode: str) -> None:
    for relative in source_files(mode):
        path = project / relative
        source = path.read_text()
        if relative == DETAIL:
            require(
                "game.draw_texture_rect(texture, destination, false, tint)" in source,
                "candidate detail renderer no longer draws the prepared texture",
            )
        elif relative == GAME_RENDERER:
            source = replace(
                source,
                "func draw_item_icon(kind: String, rect: Rect2) -> void:",
                "func draw_item_icon(kind: String, rect: Rect2) -> Dictionary:",
            )
            before = "\n## Выполняет изолированную операцию своей подсистемы и возвращает результат согласно контракту.\nfunc interaction_position"
            path.write_text(replace(source, before, "\treturn visual\n" + before))
        else:
            path.write_text(with_io(source, relative, mode))
