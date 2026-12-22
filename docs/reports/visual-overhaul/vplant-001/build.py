"""Rebuild the editable VPLANT-001 proof on macOS, without the game engine."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import platform
import re
import subprocess
import tempfile
from collections.abc import Sequence
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, __version__

PACK = Path(__file__).resolve().parent
PROJECT = PACK.parents[3]
PIVOT = (32, 53.5)
CELL_SRC, CELL_WORLD, SEGMENT = 64, 48, 5
BED_TOP = 19
ALPHA_THRESHOLD = 26
ZOOM = (1.0, 1.2)
SOIL_TONES = ((1.10, 1.04, 0.94), (0.57, 0.64, 0.65))
REF_SCALE = 16 / 9
REF_RECT = (105, 594, 193, 631)
ATLAS = "assets/game/farming/crops/atlases/annual_a.png"
LOAM = "assets/game/locations/overworld/modular/garden_loam_v1.png"
V3 = "docs/concepts/overworld-full-2026-11-29/v3/concept.png"
ATLAS_RECT = (256, 0, 320, 64)
STAGE_3_RECT = (192, 0, 256, 64)
FRAME = (1152, 740)
PAPER, INK, MUTED, RULE = "#f5edde", "#293931", "#566158", "#d2c3a9"
FONT = Path("/System/Library/Fonts/Supplemental")
RESULTS = (
    "carrot.png",
    "comparison.png",
    "passport.png",
    "v3-reference-crop.png",
    "facts.json",
)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def font(size, title=False, bold=False):
    name = "Georgia.ttf" if title else ("Arial Bold.ttf" if bold else "Arial.ttf")
    return ImageFont.truetype(FONT / name, size)


def mask(image):
    return image.getchannel("A").point(
        [0] * ALPHA_THRESHOLD + [255] * (256 - ALPHA_THRESHOLD)
    )


def svg_inputs(source):
    text = source.read_text()
    if text.count('id="buried-root"') != 1 or re.search(
        r"(?:href\s*=|<script|<image)", text
    ):
        raise ValueError("expected a single self-contained layered source")
    pattern = r'  <g id="buried-root"[^>]*>.*?\n  </g>'
    above, count = re.subn(pattern, "", text, count=1, flags=re.DOTALL)
    if count != 1:
        raise ValueError("could not safely exclude the underground layer")
    cut = text.replace('viewBox="0 0 64 64"', 'viewBox="-8 0 80 80"')
    cut = cut.replace(
        'id="buried-root" style="display:none" opacity="0"', 'id="buried-root"'
    )
    cut = cut.replace('id="soil-base" opacity="1"', 'id="soil-base" opacity=".24"')
    cut = cut.replace('id="soil-front" opacity="1"', 'id="soil-front" opacity=".40"')
    if 'style="display:none"' in cut:
        raise ValueError("buried-root cutaway did not reveal its layer")
    return above, cut


def artworks(source, renderer):
    above, cut = svg_inputs(source)
    images = []
    with tempfile.TemporaryDirectory(prefix="vplant-001-art-") as scratch:
        work = Path(scratch)
        for name, svg in [("canopy", above), ("section", cut)]:
            svg_path, png_path = work / f"{name}.svg", work / f"{name}.png"
            svg_path.write_text(svg)
            subprocess.run([renderer, svg_path, png_path, "512"], check=True)
            with Image.open(png_path) as png:
                images.append(png.convert("RGBA"))
    canopy, cutaway = images
    if not canopy.getextrema()[3] == (0, 255) or mask(cutaway).getbbox()[3] < 460:
        raise ValueError("transparent canopy or underground tip missing")
    return canopy, cutaway


def make_soil(soil, zoom, tint, size):
    # A common fixed sample of current garden_loam with the stock DRY/WET coefficients.
    amount = zoom * SEGMENT
    patch = soil.crop((108, 194, 252, 286)).convert("RGB")
    patch = patch.resize(size, Image.Resampling.BILINEAR)
    lut = [
        min(255, max(0, round(channel * gain)))
        for gain in tint
        for channel in range(256)
    ]
    patch = patch.point(lut)
    # Two shallow furrows per plot. This CPU approximation shares phase between the pairs.
    stripe = Image.new("RGB", size, "#271c1b")
    darken = Image.new("L", (1, size[1]))
    darken.putdata(
        [
            round(
                40
                * math.exp(
                    -(min(abs((y / amount) % 48 - i) for i in (16, 32)) ** 2) / 4
                )
            )
            for y in range(size[1])
        ]
    )
    return Image.composite(stripe, patch, darken.resize(size)).convert("RGBA")


def bed(soil, sprite, zoom, tint):
    amount = zoom * SEGMENT
    patch = make_soil(soil, zoom, tint, (round(144 * amount), round(92 * amount)))
    if sprite is not None:
        size = round(CELL_WORLD * amount)
        tile = sprite.resize((size, size), Image.Resampling.BILINEAR)
        for index in range(3):
            patch.alpha_composite(tile, (index * size, round(BED_TOP * amount)))
    return patch.resize(
        (round(144 * zoom), round(92 * zoom)), Image.Resampling.LANCZOS
    ).convert("RGB")


def stage_3_pair(atlas, mature, soil):
    """Take the middle planting cells at 100%, leaving both with their actual pixels."""
    middle_cell = (CELL_WORLD, BED_TOP, 2 * CELL_WORLD, BED_TOP + CELL_WORLD)
    pair = Image.new("RGB", (2 * CELL_WORLD, CELL_WORLD))
    for column, sprite in enumerate((atlas.crop(STAGE_3_RECT), mature)):
        cell = bed(soil, sprite, 1.0, SOIL_TONES[0]).crop(middle_cell)
        pair.paste(cell, (column * CELL_WORLD, 0))
    return pair


def shoulder_pixels(image, ground, zoom):
    # Central planting cell, fixed ROI in the source grid. Foreground colour is read
    # from the finished plate against the corresponding empty ground pixel.
    x1, x2 = sorted(
        (math.floor((48 + 22 * 0.75) * zoom), math.ceil((48 + 42 * 0.75) * zoom))
    )
    y1, y2 = sorted(
        (math.floor((19 + 46 * 0.75) * zoom), math.ceil((19 + 56 * 0.75) * zoom))
    )
    count = 0
    for y in range(y1, y2):
        for x in range(x1, x2):
            r, g, b = image.getpixel((x, y))
            soil_r, _, soil_b = ground.getpixel((x, y))
            if (
                r >= 175
                and r - g >= 30
                and r - b >= 75
                and r - soil_r >= 26
                and (r - b) - (soil_r - soil_b) >= 21
            ):
                count += 1
    return count


def comparison(stock, first, new, soil, ref):
    sheet = Image.new("RGB", FRAME, PAPER)
    draw = ImageDraw.Draw(sheet)
    draw.text((38, 26), "Зрелая морковь на грядке", font=font(33, title=True), fill=INK)
    draw.text(
        (40, 77),
        "Штатная ячейка и два рисунка · общая рамка 48×48 · офлайн-композит",
        font=font(16),
        fill=MUTED,
    )
    columns = (40, 223, 406, 591, 774, 957)
    groups = ("Штатная", "Первая", "Доработка")
    contrast = {}
    for zoom, y in zip(ZOOM, (109, 332), strict=True):
        percent = round(zoom * 100)
        draw.text((40, y), f"{percent}%", font=font(21, bold=True), fill=INK)
        draw.line((40, y + 32, 1131, y + 32), fill=RULE)
        comparison_row = {}
        for soil_index, (soil_id, tone, title) in enumerate(
            zip(
                ("light", "dark"),
                SOIL_TONES,
                ("Светлая грядка", "Тёмная грядка"),
                strict=True,
            )
        ):
            x = columns[soil_index * 3]
            draw.text((x, y + 43), title, font=font(17, bold=True), fill=INK)
            background = bed(soil, None, zoom, tone)
            counts = {}
            for variant, sprite in enumerate((stock, first, new)):
                x = columns[soil_index * 3 + variant]
                draw.text((x, y + 71), groups[variant], font=font(15), fill=MUTED)
                tile = bed(soil, sprite, zoom, tone)
                sheet.paste(tile, (x, y + 96))
                counts[("stock", "first", "revised")[variant]] = shoulder_pixels(
                    tile, background, zoom
                )
            comparison_row[soil_id] = counts
        contrast[str(percent)] = comparison_row
    draw.line((40, 566, 1131, 566), fill=RULE)
    draw.text((40, 591), "Эталон v3", font=font(19, bold=True), fill=INK)
    draw.text((40, 619), "Свет и масштаб", font=font(15), fill=MUTED)
    draw.text(
        (40, 646), "ID культуры в рисунке не подтверждён.", font=font(14), fill=MUTED
    )
    for zoom, x in zip(ZOOM, (340, 588), strict=True):
        percent = round(zoom * 100)
        draw.text((x, 590), f"{percent}%", font=font(15, bold=True), fill=INK)
        size = tuple(round(length * REF_SCALE * zoom) for length in ref.size)
        sheet.paste(ref.resize(size, Image.Resampling.LANCZOS), (x, 615))
        bar = round(48 * zoom)
        draw.line((x, 708, x + bar, 708), fill=INK, width=2)
        draw.line((x, 704, x, 712), fill=INK)
        draw.line((x + bar, 704, x + bar, 712), fill=INK)
        draw.text((x + bar + 10, 701), "48 мировых ед.", font=font(13), fill=MUTED)
    return sheet, contrast


def passport(above, cutaway, bounds):
    board = Image.new("RGB", (1040, 570), PAPER)
    draw = ImageDraw.Draw(board)
    draw.text((46, 31), "Паспорт формы", font=font(35, title=True), fill=INK)
    draw.text(
        (48, 82),
        "Спелая морковь · одна посадка · локальные координаты рисунка",
        font=font(17),
        fill=MUTED,
    )

    left, top, k = 58, 166, 4
    right, cut_top = 570, 142
    left_panel = Image.new("RGBA", (64 * k, 64 * k), "#877052")
    left_panel.alpha_composite(above.resize(left_panel.size, Image.Resampling.LANCZOS))
    board.paste(left_panel.convert("RGB"), (left, top))
    under_panel = Image.new("RGBA", (80 * k, 80 * k), "#b29a78")
    under_panel.alpha_composite(
        cutaway.resize(under_panel.size, Image.Resampling.LANCZOS)
    )
    board.paste(under_panel.convert("RGB"), (right, cut_top))

    draw.text((58, 129), "Вид на грядке", font=font(20, bold=True), fill=INK)
    draw.text((570, 107), "Разрез того же растения", font=font(20, bold=True), fill=INK)
    outline = mask(above.resize((64 * k, 64 * k), Image.Resampling.LANCZOS))
    outline = ImageChops.subtract(outline.filter(ImageFilter.MaxFilter(3)), outline)
    board.paste(Image.new("RGB", outline.size, "#e5d5a8"), (left, top), outline)
    draw.rectangle((left, top, left + 64 * k, top + 64 * k), outline="#ad9878")
    draw.rectangle(
        (
            left + bounds[0] * k,
            top + bounds[1] * k,
            left + bounds[2] * k,
            top + bounds[3] * k,
        ),
        outline="#d9c292",
    )

    x, y = (round(value * k) for value in PIVOT)
    for ox, oy, inset, contour_width in [
        (left, top, 0, 64 * k),
        (right, cut_top, 8 * k, 80 * k),
    ]:
        px, py = ox + x + inset, oy + y
        for step in range(0, contour_width, 12):
            draw.line(
                (ox + step, py, ox + min(step + 6, contour_width), py),
                fill="#f5db94",
                width=1,
            )
        draw.ellipse(
            (px - 4, py - 4, px + 4, py + 4), fill="#f4d58c", outline="#4b3724"
        )
    draw.line([(192, 378), (335, 378), (352, 350)], fill=INK)
    draw.text((357, 337), "Точка укоренения", font=font(17, bold=True), fill=INK)
    draw.text((357, 360), "(32; 53,5) в 64×64", font=font(15), fill=MUTED)
    draw.line([(731, 429), (910, 429), (925, 412)], fill=INK)
    draw.text((924, 390), "Корень", font=font(16, bold=True), fill=INK)
    draw.text((924, 417), "под землёй", font=font(14), fill=MUTED)
    draw.text(
        (58, 477),
        "Светлая линия — граница альфы ≥26. Пунктир — местная линия почвы.",
        font=font(16),
        fill=INK,
    )
    draw.text(
        (58, 512),
        "Над почвой читаются веер рассечённых листьев и небольшое тёплое плечико корнеплода.",
        font=font(16),
        fill=MUTED,
    )
    return board


def pinned_inputs(root):
    pins = json.loads((PACK / "inputs.json").read_text())
    for path, expected in pins["sha256"].items():
        if sha(root / path) != expected:
            raise ValueError(f"stock input differs from the pinned base: {path}")
    return pins


def build(root, output, renderer):
    pins = pinned_inputs(root)
    atlas = Image.open(root / ATLAS).convert("RGBA")
    if atlas.size != (320, 256):
        raise ValueError("annual_a layout changed")
    stock = atlas.crop(ATLAS_RECT)
    first_pin = pins["first_candidate"]
    first_sprite = PACK / first_pin["sprite"]
    if sha(first_sprite) != first_pin["sprite_sha256"]:
        raise ValueError("first candidate differs from its pinned export")
    first = Image.open(first_sprite).convert("RGBA")
    if first.size != (CELL_SRC, CELL_SRC):
        raise ValueError("first candidate has a different frame")
    loam = Image.open(root / LOAM).convert("RGBA")
    current_v3 = Image.open(root / V3).convert("RGB")
    if current_v3.size != (1620, 971):
        raise ValueError("unexpected v3 image geometry")
    ref = current_v3.crop(REF_RECT)
    above, cut = artworks(PACK / "source/carrot.svg", renderer)
    export = above.resize((CELL_SRC, CELL_SRC), Image.Resampling.LANCZOS)
    bbox = mask(export).getbbox()
    if bbox is None or min(bbox[0], bbox[1], 64 - bbox[2], 64 - bbox[3]) < 2:
        raise ValueError("visible art hits the crop isolation margin")
    if export.getpixel((32, 53))[3] < 200 or mask(export).getpixel((32, 63)):
        raise ValueError(
            "rooting point is transparent or buried root leaked into final sprite"
        )

    output.mkdir(parents=True, exist_ok=True)
    export.save(output / "carrot.png")
    plate, contrasts = comparison(stock, first, export, loam, ref)
    for row in contrasts.values():
        for scores in row.values():
            if scores["revised"] <= scores["first"]:
                raise ValueError(
                    "revised shoulder did not gain warm pixels over the same soil"
                )
    plate.save(output / "comparison.png")
    stage_3_pair(atlas, export, loam).save(output / "stage-3-vs-mature-100.png")
    passport(above, cut, bbox).save(output / "passport.png")
    ref.save(output / "v3-reference-crop.png")
    scale_cases = [
        {
            "zoom": zoom,
            "sprite_logical_extent_px": [48 * zoom, 48 * zoom],
            "root_px_from_cell_top_left": [
                round(axis * 0.75 * zoom, 5) for axis in PIVOT
            ],
            "v3_reference_px_per_input_px": round(REF_SCALE * zoom, 12),
        }
        for zoom in ZOOM
    ]
    facts = {
        "base": pins["base"],
        "mode": "offline orthographic composition with Pillow and Apple SVG renderer",
        "tools": {
            "machine": platform.machine(),
            "python": platform.python_version(),
            "pillow": __version__,
        },
        "source_svg_sha256": sha(PACK / "source/carrot.svg"),
        "first_candidate": first_pin,
        "shoulder_contrast": {
            "roi_source_xyxy": [22, 46, 42, 56],
            "metric": "warm pixels in the middle plant compared to the matching empty ground",
            "threshold": "R>=175, R-G>=30, R-B>=75, R-groundR>=26, (R-B)-(groundR-groundB)>=21",
            "counts": contrasts,
        },
        "stock": {
            "resource": ATLAS,
            "row": 0,
            "stage": 4,
            "source_ltrb": ATLAS_RECT,
            "source_rgba_sha256": hashlib.sha256(stock.tobytes()).hexdigest(),
            "row_stage_ltrb_at_alpha26": [
                mask(atlas.crop((n * 64, 0, (n + 1) * 64, 64))).getbbox()
                for n in range(5)
            ],
        },
        "catalog": {
            "crop": "carrot",
            "seed": "seeds",
            "harvest": "carrot",
            "growth_seconds_base": 20.0,
            "growth_stages": 5,
            "stage_step_growth_seconds": 5,
            "base_yield": 1,
            "base_xp": 3,
            "replant_after_harvest": True,
            "growth_seasons": ["spring", "summer", "autumn"],
            "separate_seasonal_art": False,
        },
        "candidate": {
            "world_cell": [48, 48],
            "canvas_source_px": [64, 64],
            "alpha_threshold": 26,
            "visible_ltrb": bbox,
            "rooting_point_source_px": PIVOT,
            "root_below_soil_layer_in_sprite": False,
            "scales": scale_cases,
        },
        "reference": {
            "source_png": V3,
            "source_image": [1620, 971],
            "comparison_canvas_with_one_padding_row": [1620, 972],
            "target_world": [2880, 1728],
            "reference_crop_ltrb": REF_RECT,
            "scale_only_not_a_mapped_game_location": True,
        },
        "rgba8_pixels_sha256": hashlib.sha256(export.tobytes()).hexdigest(),
        "plate_sha256": {
            name: sha(output / name) for name in RESULTS if name != "facts.json"
        },
    }
    (output / "facts.json").write_text(
        json.dumps(facts, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    )
    print(f"48×48 world cell, alpha26 bounds {bbox}, two soil tones and two scales")


def main(argv: Sequence[str] | None = None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=PROJECT)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--renderer", type=Path)
    args = parser.parse_args(argv)
    if args.renderer:
        build(args.root, args.output, args.renderer.resolve(strict=True))
        return
    with tempfile.TemporaryDirectory(prefix="vplant-001-svg-") as scratch:
        work = Path(scratch)
        renderer = work / "render-svg"
        env = {**os.environ, "CLANG_MODULE_CACHE_PATH": str(work / "modules")}
        subprocess.run(
            ["/usr/bin/swiftc", PACK / "source/render-svg.swift", "-o", renderer],
            check=True,
            env=env,
        )
        build(args.root, args.output, renderer)


if __name__ == "__main__":
    main()
