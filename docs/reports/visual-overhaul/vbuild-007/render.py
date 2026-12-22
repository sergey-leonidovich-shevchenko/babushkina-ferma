"""Compose the editable VBUILD-007 art review. No game process is used."""

import argparse
import hashlib
import io
import json
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
SOURCES = ROOT / "sources"
DATA = json.loads((ROOT / "layout.json").read_text())
FRAME = tuple(DATA["viewport"])
CAMERA = DATA["camera"]
ZOOM = DATA["zoom"]
FONT = Path("/System/Library/Fonts/Supplemental")
THEMES = {
    "light": ((224, 232, 213), (192, 207, 184), "#25342a", (54, 83, 54, 45)),
    "dark": ((38, 55, 58), (28, 40, 45), "#f2f5e4", (194, 227, 217, 39)),
}
TEAL = "#007c75"
BLUE = "#087aca"
AMBER = "#cf924d"
VARIANTS = ("Эталон v3 · F04", "Гильдия на main", "Новый фасад")
ANGLES = ("Влево", "Вправо", "Вниз")


def load(name):
    with Image.open(SOURCES / name) as img:
        return img.convert("RGBA")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def font(size, bold=False):
    return ImageFont.truetype(str(FONT / ("Arial Bold.ttf" if bold else "Arial.ttf")), size)


def point(world):
    return tuple(
        round((value - offset) * ZOOM) for value, offset in zip(world, CAMERA, strict=True)
    )


def box(rect):
    x, y, w, h = rect
    return (*point((x, y)), *point((x + w, y + h)))


def note(draw, at, label, fg, size=19, bold=False):
    draw.text(at, label, font=font(size, bold), fill=fg)


def layer():
    return Image.new("RGBA", FRAME)


def placed(image, world, pivot, scale):
    projection = scale * ZOOM
    screen = tuple((at - offset) * ZOOM for at, offset in zip(world, CAMERA, strict=True))
    top_left = tuple(at - projection * anchor for at, anchor in zip(screen, pivot, strict=True))
    return image.transform(
        FRAME,
        Image.Transform.AFFINE,
        (
            1 / projection,
            0,
            -top_left[0] / projection,
            0,
            1 / projection,
            -top_left[1] / projection,
        ),
        resample=Image.Resampling.BICUBIC,
    )


def flat(images):
    canvas = images[0].copy()
    for img in images[1:]:
        canvas.alpha_composite(img)
    return canvas


def background(theme):
    top, bottom, _, _ = THEMES[theme]
    img = Image.new("RGBA", FRAME)
    draw = ImageDraw.Draw(img)
    for y in range(FRAME[1]):
        ratio = y / (FRAME[1] - 1)
        color = tuple(round(a * (1 - ratio) + b * ratio) for a, b in zip(top, bottom, strict=True))
        draw.line((0, y, FRAME[0], y), fill=color)
    return img


def grid(theme):
    img = layer()
    draw = ImageDraw.Draw(img)
    stride = DATA["cell"]
    for world_x in range(CAMERA[0], CAMERA[0] + 960 + stride, stride):
        x, _ = point((world_x, 0))
        draw.line((x, 0, x, FRAME[1]), fill=THEMES[theme][3])
    for world_y in range(CAMERA[1], CAMERA[1] + 540 + stride, stride):
        _, y = point((0, world_y))
        draw.line((0, y, FRAME[0], y), fill=THEMES[theme][3])
    return img


def dashed(draw, at_x, y0, y1, color, size=3):
    for y in range(y0, y1, 10):
        draw.line((at_x, y, at_x, min(y + 5, y1)), fill=color, width=size)


def board(panels, columns, heading, line):
    margin, gap, mast = 34, 18, 104
    rows = (len(panels) + columns - 1) // columns
    size = (
        2 * margin + columns * FRAME[0] + (columns - 1) * gap,
        margin + mast + rows * FRAME[1] + (rows - 1) * gap,
    )
    img = Image.new("RGBA", size, "#222a26")
    draw = ImageDraw.Draw(img)
    note(draw, (margin, 24), heading, "#f0f1dc", 39, True)
    note(draw, (margin, 73), line, "#b8c6b1", 20)
    for i, frame in enumerate(panels):
        origin = (
            margin + divmod(i, columns)[1] * (FRAME[0] + gap),
            mast + divmod(i, columns)[0] * (FRAME[1] + gap),
        )
        img.alpha_composite(frame, origin)
    return img.convert("RGB")


def png_bytes(img):
    stream = io.BytesIO()
    img.save(stream, format="PNG")
    return stream.getvalue()


def dot(draw, where, color, radius=5):
    x, y = point(where)
    draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=color, outline="#f3f0d8")


def hero(feet):
    spec = DATA["hero"]
    return placed(load("stock-hero.png").crop(spec["pose"]), feet, spec["pivot"], spec["scale"])


def facade(variant, angle=2):
    if variant == 0:
        cfg = DATA["reference"]
        pivot = (cfg["p07"][0] - cfg["box"][0], cfg["p07"][1] - cfg["box"][1])
        return placed(
            load("v3-f04.png"), DATA["drawing"]["threshold"], pivot, cfg["world_per_pixel"]
        )
    if variant == 1:
        stock = load("stock-guild.png")
        return placed(stock, DATA["visual_frame"][:2], (0, 0), 1.0)
    cfg = DATA["drawing"]
    left, top, right, bottom = cfg["crop"]
    offset = angle * cfg["source_cell_width"]
    art = load("guild-master.png").crop((left + offset, top, right + offset, bottom))
    return placed(art, cfg["threshold"], cfg["pivots"][angle], cfg["world_scale"])


def guides(variant, angle, theme):
    img = layer()
    draw = ImageDraw.Draw(img)
    draw.rectangle(box(DATA["visual_frame"]), outline=AMBER, width=2)
    if angle != 2:
        return img
    for rect in DATA["foundation_halves"]:
        draw.rectangle(box(rect), outline="#a67d72", width=2)
    draw.rectangle(box(DATA["door_zone"]), outline=TEAL, width=3)
    x, y = point(DATA["door"])
    _, end = point(DATA["hero"]["comparison_feet"])
    dashed(draw, x, y + 8, end - 6, TEAL)
    dot(draw, DATA["door"], TEAL)
    dot(draw, DATA["frame_bottom_center"], AMBER)
    threshold = DATA["stock_upper_step"] if variant == 1 else DATA["drawing"]["threshold"]
    color = "#b96739" if variant == 1 else BLUE
    dot(draw, threshold, color, 5)
    tx, ty = point(threshold)
    draw.line([(tx + 6, ty), (697, 429), (728, 429)], fill=color, width=2)
    return img


def backdrop(theme):
    card = layer()
    bg = (237, 241, 229, 245) if theme == "light" else (27, 43, 45, 245)
    ImageDraw.Draw(card).rounded_rectangle((731, 22, 1125, 573), 12, fill=bg)
    return card


def labels(heading, theme, variant=2, angle=2, order=None):
    img = layer()
    draw = ImageDraw.Draw(img)
    ink = THEMES[theme][2]
    note(draw, (750, 43), heading, ink, 31, True)
    note(draw, (750, 91), "Камера (1416, 48) · 1152×648 · 120%", ink, 17)
    note(draw, (750, 118), "Сетка 24 · офлайн", ink, 17)
    note(draw, (750, 153), "Визуальная рамка 408×408", ink, 18)
    note(draw, (750, 182), "Основание 360×144", ink, 18)
    if angle != 2:
        note(draw, (750, 254), "Прямая боковая проекция", ink, 20, True)
        if order is not None:
            note(draw, (750, 287), "Герой перед стеной" if order else "Герой за стеной", ink, 18)
        return img
    heading_inside = (
        "P07 · нижняя кромка двойной двери" if variant == 0 else "Вход ведёт в guild_interior"
    )
    note(draw, (750, 236), heading_inside, ink, 19, True)
    note(draw, (750, 337), "Опора двери (1776,480)", ink, 18)
    note(draw, (750, 365), "Зона двери 48×24", ink, 18)
    note(draw, (750, 393), "Нижний центр рамки (1776,504)", ink, 18)
    if variant == 1:
        note(draw, (750, 419), "Верхняя ступень ≈ (1776,444)", ink, 18, True)
    elif variant == 0:
        note(draw, (750, 419), "P07 · исходный пиксель (1136,218)", ink, 18, True)
    else:
        note(draw, (750, 419), "Видимый порог эскиза (1776,460)", ink, 18, True)
    note(draw, (750, 489), "Единственный проход по x = 1776", ink, 18)
    return img


def panel(variant, theme="light", angle=2, order=None):
    house = facade(variant, angle)
    feet = DATA["hero"]["comparison_feet"] if order is None else DATA["hero"]["side_feet"][angle]
    actor = hero(feet)
    content = [actor, house] if order is False else [house, actor]
    name = VARIANTS[variant] if angle == 2 else ANGLES[angle]
    return flat(
        [
            background(theme),
            grid(theme),
            *content,
            backdrop(theme),
            guides(variant, angle, theme),
            labels(name, theme, variant, angle, order),
        ]
    )


def hive_context():
    img = layer()
    draw = ImageDraw.Draw(img)
    note(draw, (48, 44), "Улей · самостоятельный объект", "#273b33", 42, True)
    note(draw, (48, 103), "Штатный hive_1 и герой при 120%", "#273b33", 24)
    art = load("stock-hive-atlas.png").crop(DATA["hive"]["region"])
    scale = min(limit / size for limit, size in zip(DATA["hive"]["limits"], art.size, strict=True))
    hive = placed(art, (1776, 350), (art.width / 2, art.height - 24 / scale), scale)
    actor = hero((1960, 378))
    note(draw, (366, 429), "Улей", "#273b33", 22, True)
    note(draw, (633, 429), "Герой для масштаба", "#273b33", 22, True)
    note(draw, (48, 547), "Витринная позиция для сравнения масштаба.", "#273b33", 19)
    return flat([background("light"), grid("light"), hive, actor, img])


def save_ora(path):
    stack_layers = [
        ("Подписи", labels(VARIANTS[2], "light"), True),
        ("Игровая дверь, основание и опоры", guides(2, 2, "light"), True),
        ("Подложка легенды", backdrop("light"), True),
        ("Герой", hero(DATA["hero"]["comparison_feet"]), True),
        ("Фасад вниз", facade(2, 2), True),
        ("Фасад вправо", facade(2, 1), False),
        ("Фасад влево", facade(2, 0), False),
        ("Штатный спрайт", facade(1), False),
        ("Эталон F04", facade(0), False),
        ("Сетка 24", grid("light"), True),
        ("Светлый фон", background("light"), True),
        ("Тёмный фон", background("dark"), False),
    ]
    root = ET.Element("image", {"w": str(FRAME[0]), "h": str(FRAME[1]), "name": "VBUILD-007"})
    stack = ET.SubElement(root, "stack")
    with zipfile.ZipFile(path, "w") as z:

        def entry(name, payload, compression=zipfile.ZIP_DEFLATED):
            z.writestr(zipfile.ZipInfo(name), payload, compress_type=compression)

        entry("mimetype", "image/openraster", zipfile.ZIP_STORED)
        for i, (name, img, visible) in enumerate(stack_layers):
            src = f"data/layer{i}.png"
            ET.SubElement(
                stack,
                "layer",
                name=name,
                src=src,
                visibility="visible" if visible else "hidden",
                opacity="1.0",
                x="0",
                y="0",
                attrib={"composite-op": "svg:src-over"},
            )
            entry(src, png_bytes(img))
        entry("stack.xml", ET.tostring(root, encoding="utf-8"))
        entry(
            "mergedimage.png",
            png_bytes(flat([img for _, img, visible in reversed(stack_layers) if visible])),
        )


def checks():
    x, y = DATA["door"]
    assert FRAME == (1152, 648) and DATA["cell"] == 24 and ZOOM == 1.2
    assert DATA["visual_frame"] == [x - 204, y - 384, 408, 408]
    assert DATA["foundation"] == [x - 180, y - 168, 360, 144]
    assert DATA["door_zone"] == [x - 24, y - 24, 48, 24]
    assert DATA["foundation_halves"] == [[x - 180, y - 168, 156, 144], [x + 24, y - 168, 156, 144]]
    assert DATA["frame_bottom_center"] == [x, y + 24]
    assert DATA["stock_upper_step"] == [x, DATA["visual_frame"][1] + 348]
    assert DATA["drawing"]["threshold"][0] == x and y - 24 <= DATA["drawing"]["threshold"][1] < y
    img = load("v3-f04.png")
    assert (
        sha(SOURCES / "v3-f04.png")
        == "af2d52a15f4bd9be199732798d1c87ec64cf481b3c01bb04f530d0688b41765c"
    )
    assert hashlib.sha256(img.crop((517, 190, 526, 199)).convert("RGB").tobytes()).hexdigest() == (
        "91f4cd5b0f4a304dd42d2430581f37b95e594ea1247a59428f61a779e98a2dd1"
    )
    assert load("stock-guild.png").size == (408, 408)
    bounds = {}
    overlap_results = []
    x0, y0, x1, y1 = box(DATA["visual_frame"])
    for i, name in enumerate(ANGLES):
        alpha = facade(2, i).getchannel("A")
        left, top, right, bottom = alpha.point(lambda v: 255 if v >= 40 else 0).getbbox()
        assert x0 <= left < right <= x1 and y0 <= top < bottom <= y1, (
            name,
            left,
            top,
            right,
            bottom,
        )
        bounds[name] = [left, top, right, bottom]
        if i == 2:
            continue
        mask = alpha.point(lambda v: 255 if v >= 160 else 0)
        feet = DATA["hero"]["side_feet"][i]
        actor = hero(feet).getchannel("A").point(lambda v: 255 if v >= 160 else 0)
        area = ImageChops.multiply(mask, actor).histogram()[255]
        total = actor.histogram()[255]
        assert 0 < area < total, (name, area, total)
        overlap_results.append(
            {"angle": name, "feet": feet, "overlap_pixels": area, "hero_pixels": total}
        )
    return {
        "base": DATA["base"],
        "camera": CAMERA,
        "viewport": FRAME,
        "zoom": ZOOM,
        "frame_screen": box(DATA["visual_frame"]),
        "new_alpha_bounds": bounds,
        "door_screen": point(DATA["door"]),
        "door_zone_screen": box(DATA["door_zone"]),
        "frame_bottom_center_screen": point(DATA["frame_bottom_center"]),
        "old_upper_step_screen": point(DATA["stock_upper_step"]),
        "visible_threshold_screen": point(DATA["drawing"]["threshold"]),
        "overlap": overlap_results,
        "f04_p07_pixel_hash": True,
        "native": False,
    }


def render(output):
    receipt = checks()
    output.mkdir(exist_ok=False, parents=True)
    for theme, name in (("light", "Светлый фон"), ("dark", "Тёмный фон")):
        board(
            [panel(i, theme) for i in range(3)],
            3,
            f"Гильдия  /  {name}",
            "Правая постройка F04, действующий спрайт и новый фасад на одной сетке",
        ).save(output / f"comparison-{theme}.png")
    board(
        [panel(2, theme, angle) for theme in ("light", "dark") for angle in range(3)],
        3,
        "Три вида гильдии",
        "Светлый и тёмный фон в одной проекции",
    ).save(output / "angles.png")
    board(
        [panel(2, "light", i, order=order) for i in (0, 1) for order in (False, True)],
        2,
        "Герой у боковой стены",
        "Позиция героя в каждой паре совпадает, меняется порядок слоёв",
    ).save(output / "overlap.png")
    hive_context().convert("RGB").save(output / "hive.png")
    save_ora(output / "editable.ora")
    (output / "checks.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    render(cli.parse_args().output)
