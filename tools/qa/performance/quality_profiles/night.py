"""One separately captured, exact-source night witness for the VPERF-010 route."""

from __future__ import annotations

import hashlib
import math
import re
import struct
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageDraw

from tools.qa.performance.pass_cost import contract as stock
from tools.qa.performance.quality_profiles import origin

LAMP = "scripts/presentation/village_lamp_visual.gd"
ATMOSPHERE = "scripts/systems/atmosphere_renderer.gd"
CAPTURE = "tools/qa/performance/quality_profiles/night_capture.gd"
TEMPLATE = CAPTURE + ".in"


def unique(text: str, old: str, new: str) -> str:
    stock.require(text.count(old) == 1, f"night witness anchor differs: {old}")
    return text.replace(old, new)


WIDTH, HEIGHT = 1152, 648
ZOOM = 1.2
PLAYER = (768, 614)


def float32(value: float) -> float:
    return float(struct.unpack("!f", struct.pack("!f", value))[0])


def camera_coordinate(player: int, extent: int) -> float:
    # The fixed scene is unclamped. Its viewport division and camera offset use
    # single-precision Vector2, and the night writer uses Godot's default JSON precision.
    field = float32(extent / float32(ZOOM))
    return float(format(float32(player - field * 0.5), ".15g"))


CAMERA = [camera_coordinate(PLAYER[0], WIDTH), camera_coordinate(PLAYER[1], HEIGHT)]
SCENE = {
    "id": "west-lamp-1320",
    "location": "overworld",
    "player": list(PLAYER),
    "camera": CAMERA,
    "facing": [0, 1],
    "day": 2,
    "minutes": 1320,
    "seed": 20261015,
    "weather": "clear",
    "physics_processing": False,
}
# label, requested, logical profile, submitted geometry, actual vertex count
STEPS = (
    ("standard", "standard", "standard", "standard", 576),
    ("high", "high", "high", "high", 1152),
    ("standard-return", "standard", "standard", "standard", 576),
    ("high-return", "high", "high", "high", 1152),
    ("high-fallback", "high", "high", "standard", 576),
    ("high-restored", "high", "high", "high", 1152),
    ("high-rollback", "high", "standard", "legacy", 0),
)

LAMP_CONTROLS = """

## In the sealed QA experiment only.
static func qa_hold_empty_high() -> ArrayMesh:
	var held: ArrayMesh = _glows.get(HIGH_GLOW_SEGMENTS)
	_glows[HIGH_GLOW_SEGMENTS] = ArrayMesh.new()
	return held


static func qa_restore_high(held: ArrayMesh) -> void:
	assert(held != null and held.get_surface_count() > 0)
	_glows[HIGH_GLOW_SEGMENTS] = held


static func qa_build_count() -> int:
	return _night_qa_builds
"""


def overlay_lamp(text: str) -> str:
    text = unique(
        text,
        "extends RefCounted\n",
        'extends RefCounted\n\nconst NightQA := preload("res://tools/qa/performance/quality_profiles/night_trace.gd")\nstatic var _night_qa_builds := 0\n',
    )
    text = unique(
        text,
        "static func _build_glow_mesh(data: Dictionary, segments: int) -> ArrayMesh:\n",
        "static func _build_glow_mesh(data: Dictionary, segments: int) -> ArrayMesh:\n\t_night_qa_builds += 1\n",
    )
    text = unique(
        text,
        "\t\tcanvas.draw_circle(legacy_center, 5.0 * zoom, Color(1.0, 0.88, 0.56, darkness * 0.58))\n\t\treturn",
        "\t\tcanvas.draw_circle(legacy_center, 5.0 * zoom, Color(1.0, 0.88, 0.56, darkness * 0.58))\n"
        "\t\tNightQA.record(canvas, null, legacy_center, zoom, darkness, high, 5)\n\t\treturn",
    )
    text = unique(
        text,
        "\tcanvas.draw_mesh(\n\t\tglow_mesh(direction, high),",
        "\tvar submitted := glow_mesh(direction, high)\n\tcanvas.draw_mesh(\n\t\tsubmitted,",
    )
    text = unique(
        text,
        "\t\tColor(1, 1, 1, strength)\n\t)\n",
        "\t\tColor(1, 1, 1, strength)\n\t)\n\tNightQA.record(canvas, submitted, center, zoom, strength, high, 0)\n",
    )
    return text + LAMP_CONTROLS


def overlay_atmosphere(text: str) -> str:
    text = unique(
        text,
        "extends RefCounted\n",
        'extends RefCounted\n\nconst NightQA := preload("res://tools/qa/performance/quality_profiles/night_trace.gd")\n',
    )
    return unique(
        text,
        "\tvar high := LightQuality.profile(game) == LightQuality.HIGH",
        "\tNightQA.begin(game)\n\tvar high := LightQuality.profile(game) == LightQuality.HIGH",
    )


def verify_view(folder: Path) -> dict[str, Any]:
    journal = stock.read(stock.ordinary_file(folder, "night.json"))
    stock.require(
        journal["kind"] == "godot-x11-night-halo"
        and journal["rendering_method"] == "gl_compatibility"
        and journal["display"] == "X11"
        and "llvmpipe" in journal["renderer"].lower()
        and re.fullmatch(r"Codex-VPERF-010-[0-9a-f]{32}", journal["profile"])
        and journal["zoom"] == ZOOM
        and journal["reduced_motion"] is True
        and all(journal["scene"][key] == value for key, value in SCENE.items()),
        "source, renderer or fixed night camera differs",
    )
    rows = journal["journal"]
    stock.require(len(rows) == len(STEPS), "incomplete High experiment")
    cache: dict[int, str] = {}
    standard_strengths: list[float] | None = None
    save_sha, previous_draw, previous_dispatch = rows[0]["save_sha256"], 0, 0
    base_builds = rows[0]["frames"][0]["builds"]
    images = {}
    for index, (entry, expected) in enumerate(zip(rows, STEPS, strict=True)):
        label, requested, policy, effective, count = expected
        stock.require(
            (
                entry["label"],
                entry["requested"],
                entry["policy_profile"],
                entry["effective"],
            )
            == (label, requested, policy, effective)
            and entry["visual_overhaul"] is (effective != "legacy")
            and entry["save_sha256"] == save_sha
            and re.fullmatch(r"[a-f0-9]{64}", save_sha),
            "requested or effective High label, rollback or save differs",
        )
        first, last = entry["frames"]
        stock.require(
            previous_draw
            <= first["previous_draw"]
            < first["draw"]
            <= last["previous_draw"]
            < last["draw"]
            and previous_dispatch
            <= first["previous_dispatch"]
            < first["dispatch"]
            <= last["previous_dispatch"]
            < last["dispatch"]
            and first["rows"] == last["rows"]
            and first["builds"] == last["builds"] == base_builds + int(index > 0)
            and base_builds >= 1,
            "unsettled lamp draw or warm mesh cache differs",
        )
        stock.require(
            all(
                frame["zoom"] == ZOOM
                and all(frame["scene"][key] == value for key, value in SCENE.items())
                for frame in (first, last)
            ),
            "night sample changed camera, weather or fixed simulation",
        )
        previous_draw, previous_dispatch = last["draw"], last["dispatch"]
        lights = last["rows"]
        stock.require(len(lights) == 2, "expected one submitted glow per village lamp")
        camera_x, camera_y = CAMERA
        for light, ground in zip(lights, ((768, 576), (1728, 696)), strict=True):
            x = (ground[0] - camera_x) * ZOOM
            y = (
                ground[1]
                - camera_y
                - (62.0 if count == 0 else (484.3860369609856 - 214.32443531827516) * 0.25)
            ) * ZOOM
            stock.require(
                light["vertices"] == count
                and light["backend"] == ("legacy" if count == 0 else "mesh")
                and light["circles"] == (5 if count == 0 else 0)
                and light["requested_mesh_high"] is (policy == "high")
                and math.dist(light["center"], [x, y]) <= 0.002
                and light["zoom"] == ZOOM
                and type(light["strength"]) in (int, float)
                and 0 < light["strength"] <= 1,
                f"{label}: actual submitted mesh or legacy path differs",
            )
            if count:
                stock.require(
                    re.fullmatch(r"-?[1-9]\d*", light["mesh"])
                    and cache.setdefault(count, light["mesh"]) == light["mesh"],
                    "warm cached mesh identity changed",
                )
            else:
                stock.require(light["mesh"] == "0", "legacy fallback submitted a mesh")
        if count:
            observed_strengths = [float(light["strength"]) for light in lights]
            if standard_strengths is None:
                standard_strengths = observed_strengths
            stock.require(
                observed_strengths == standard_strengths,
                f"{label}: submitted lamp strength differs from Standard",
            )
        stock.require(
            len(set(cache.values())) == len(cache),
            "Standard and High share one cached mesh",
        )
        path = stock.ordinary_file(folder, label + ".png")
        stock.require(
            entry["png"] == path.name and stock.digest(path) == entry["sha256"],
            "night frame bytes differ",
        )
        with Image.open(path) as png:
            stock.require(
                png.format == "PNG" and png.size == (WIDTH, HEIGHT),
                "wrong night framebuffer",
            )
            rgba = png.convert("RGBA")
            stock.require(
                entry["png_observation"]
                == {
                    "draw": last["draw"],
                    "dispatch": last["dispatch"],
                    "rgba_sha256": hashlib.sha256(rgba.tobytes()).hexdigest(),
                },
                "night PNG is not tied to the observed completed dispatch",
            )
            images[label] = rgba.convert("RGB")
    compare = ImageChops.difference(images["standard"], images["high"])
    changed = ImageChops.lighter(
        ImageChops.lighter(*compare.split()[:2]), compare.getchannel("B")
    ).point([0, *([255] * 255)])
    mask = Image.new("L", (WIDTH, HEIGHT))
    center_x, center_y = rows[0]["frames"][-1]["rows"][0]["center"]
    radius = 32 * journal["zoom"]
    ImageDraw.Draw(mask).ellipse(
        (
            math.floor(center_x - radius),
            math.floor(center_y - radius),
            math.ceil(center_x + radius),
            math.ceil(center_y + radius),
        ),
        fill=255,
    )
    both = ImageChops.multiply(changed, mask).histogram()[-1]
    return {
        "captured_stages": len(rows),
        "changed_pixels_inside_west_halo": both,
        "changed_pixels_outside_west_halo": changed.histogram()[-1] - both,
        "gpu_time_ms": None,
    }


FRAME_FILES = ("night.json",) + tuple(label + ".png" for label, *_ in STEPS)
RUN_FILES = FRAME_FILES + (
    "overlay.json",
    "native-origin.json",
    "launch.json",
    "stdout.txt",
    "engine.log",
    "cpu-rss.json",
)


def overlay(head: str) -> tuple[dict[str, bytes], dict[str, Any]]:
    initial = {name: stock.git("show", f"{head}:{name}") for name in (LAMP, ATMOSPHERE, TEMPLATE)}
    patched = {
        LAMP: overlay_lamp(initial[LAMP].decode()).encode(),
        ATMOSPHERE: overlay_atmosphere(initial[ATMOSPHERE].decode()).encode(),
        CAPTURE: initial[TEMPLATE],
    }
    receipt = {
        "head": head,
        "tree": stock.tree(head),
        "inputs": {name: hashlib.sha256(data).hexdigest() for name, data in initial.items()},
        "outputs": {name: hashlib.sha256(data).hexdigest() for name, data in patched.items()},
    }
    return patched, receipt


def prepare(project: Path, head: str) -> dict[str, Any]:
    patched, receipt = overlay(head)
    for name, expected in receipt["inputs"].items():
        stock.require(stock.digest(project / name) == expected, f"night source differs: {name}")
    stock.require(not (project / CAPTURE).exists(), "unexpected materialized night script")
    for name, data in patched.items():
        (project / name).write_bytes(data)
    return receipt


def verify(folder: Path, source: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    _, receipt = overlay(source["head"])
    stock.require(
        stock.read(folder / "overlay.json") == receipt, "night overlay differs from Git source"
    )
    native = stock.read(folder / "native-origin.json")
    token = native.get("origin", {}).get("token", "")
    expected = origin.case_origin(source, "night", "night", 0, receipt["outputs"][CAPTURE], token)
    journal = stock.read(folder / "night.json")
    launch = origin.prove_case(folder, native, expected, FRAME_FILES, journal)
    command = launch["command"]
    index = command.index("--")
    stock.require(
        command.count("--") == 1
        and command[:index].count("--script") == 1
        and command[command.index("--script") + 1] == "res://" + CAPTURE
        and command[index + 2 :]
        == ["--profile=" + launch["profile"], "--pass=night", "--seconds=0"],
        "night launch argument mismatch",
    )
    return {"token": token, **launch}, verify_view(folder)
