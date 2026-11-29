"""Check storage resource operations and corresponding native pixel samples."""

import hashlib
import re
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops

from tools.qa.performance.hot_path.storage.read_trace import (
    FRAME_COUNT,
    PREVIEW_ROOT,
    SIZE,
    require,
    tick,
)

Record = dict[str, Any]

LABELS = ("open-cold", "next-cold", "back-warm", "burst-a", "reopen-warm")
SAMPLES = tuple(range(FRAME_COUNT, FRAME_COUNT * len(LABELS) + 1, FRAME_COUNT))
PNG_FILES = tuple(f"frame-{number}.png" for number in SAMPLES)
ICON = [446, 262, 120, 104]
CARD = [394, 208, 224, 48]
CARD_DETAILS = [394, 374, 224, 94]
SELECTED_EDGE = (63, 81, 46)
SELECTED_FILL = (211, 194, 154)
PHASES = {"slot-draw", "detail-draw", "detail-update"}
LOADS = {"preview_load", "atlas_page_load", "source_load"}
ALLOCATIONS = {"canvas_texture": "CanvasTexture", "atlas_region": "AtlasTexture"}


def digest(path: Path) -> str:
    require(path.is_file() and not path.is_symlink(), f"missing or redirected sample: {path.name}")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def validate_call(call: Record, frame: Record, selection: Record, previous: int) -> int:
    operation = call["operation"]
    require(
        call["phase"] in PHASES
        and call["action_seq"] == selection["seq"] == frame["action_seq"]
        and call["window"] == selection["window"]
        and call["frame_serial"] == frame["serial"]
        and call["kind"]
        and (call["phase"] == "slot-draw" or call["kind"] == selection["item"]),
        "resource observation belongs to another action, frame or item",
    )
    require(
        tick(call["us"]) and max(previous, selection["selected_us"]) <= call["us"] <= frame["us"],
        "resource observation outside the action frame",
    )
    require(
        re.fullmatch(r"-?[1-9]\d*", call["texture_id"]) and call["path"].startswith("res://"),
        "resource observation does not identify the resulting texture",
    )
    if operation == "preview_load":
        require(
            call["path"] == PREVIEW_ROOT + call["kind"] + ".png"
            and call["resource_type"] == "CompressedTexture2D",
            "preview load did not return the imported texture of the observed item",
        )
    if operation in LOADS:
        require(
            type(call["loader_cached"]) is bool and call["resource_type"].endswith("Texture2D"),
            "resource load returned no Texture2D or lacked engine cache state",
        )
    else:
        require(
            operation in ALLOCATIONS
            and call["resource_type"] == ALLOCATIONS[operation]
            and call["loader_cached"] is None,
            "resource operation does not identify a supported allocation",
        )
    return int(call["us"])


def slot_box(rect: list[int]) -> list[int]:
    require(len(rect) == 4 and all(tick(value) for value in rect), "invalid slot crop")
    x, y, w, h = rect
    valid_x = x in range(52, 52 + 5 * 60, 60) or x in range(670, 670 + 7 * 62, 62)
    require(
        valid_x and y in range(227, 227 + 5 * 64, 64) and (w, h) == (40, 40),
        "slot crop is outside the accepted storage grid",
    )
    return rect


def focus_box(rect: list[int]) -> list[int]:
    x, y, _, _ = rect
    return [x - 8, y + 10, 2, 12]


def read_image(folder: Path, frame: Record, selection: Record) -> Record:
    name = f"frame-{frame['serial']}.png"
    require(digest(folder / name) == frame["pixel_sha256"], "captured pixels differ from raw trace")
    # The trace reader has already validated the complete submissions in this frame.
    packets = {packet["surface"]: packet for packet in frame["packets"]}
    require(
        set(packets) == {"slot", "detail"}
        and packets["slot"]["role"] == "thumbnail"
        and packets["detail"]["role"] == "preview"
        and packets["detail"]["sample_rect"] == ICON
        and all(
            selection["last_confirmed"][surface]["frame_serial"] == frame["serial"]
            and selection["last_confirmed"][surface]["draw_us"] == packet["us"]
            for surface, packet in packets.items()
        ),
        "pixel sample is missing stable selected slot or preview draw",
    )
    slot = slot_box(packets["slot"]["sample_rect"])
    boxes = {
        "slot": slot,
        "slot-focus": focus_box(slot),
        "card-title": CARD,
        "card-details": CARD_DETAILS,
        "large-preview": ICON,
    }
    with Image.open(folder / name) as image:
        require(image.format == "PNG" and list(image.size) == SIZE, "wrong diagnostic framebuffer")
        rgb = image.convert("RGB")
        require(
            crop(rgb, boxes["slot-focus"]).tobytes()
            == bytes((*SELECTED_EDGE, *SELECTED_FILL)) * 12,
            "captured pixels do not highlight the selected slot",
        )
        for box in boxes.values():
            extrema = (channel.getextrema() for channel in crop(rgb, box).split())
            require(
                any(
                    isinstance(low, int) and isinstance(high, int) and low < high
                    for low, high in extrema
                ),
                "empty diagnostic crop",
            )
    return {
        "frame": frame["serial"],
        "item": selection["item"],
        "operation": selection["seq"],
        "window": selection["window"],
        "file": name,
        "boxes": boxes,
    }


def crop(image: Image.Image, box: Sequence[int]) -> Image.Image:
    x, y, width, height = box
    return image.crop((x, y, x + width, y + height))


def verify_pixel_selection(folder: Path, pixels: dict[str, Record]) -> None:
    """Check that both card surfaces change to B and return to A in each independent run."""
    surfaces = ("card-title", "large-preview")
    seen: dict[str, dict[str, bytes]] = {}
    for label, sample in pixels.items():
        with Image.open(folder / sample["file"]) as png:
            image = png.convert("RGB")
            seen[label] = {name: crop(image, sample["boxes"][name]).tobytes() for name in surfaces}
    first, second = seen["open-cold"], seen["next-cold"]
    require(
        pixels["open-cold"]["boxes"]["slot"] != pixels["next-cold"]["boxes"]["slot"],
        "native A and B selected the same visible slot",
    )
    for name in surfaces:
        require(first[name] != second[name], f"next-cold/{name}: captured B displays A")
        for label in LABELS[2:]:
            require(seen[label][name] == first[name], f"{label}/{name}: captured A did not return")


def validate(raw: Record, latency: Record, folder: Path) -> Record:
    require(raw.get("diagnostic") == "storage-io-and-pixels-v1", "diagnostic receipt required")
    mode = raw["mode"]
    selections = {step["seq"]: step for step in latency["results"] if step["status"] == "measured"}
    frames = [event for event in raw["events"] if event["type"] == "frame"]
    calls: dict[int, list[Record]] = {seq: [] for seq in selections}
    pixels = {}
    shown: dict[int, list[str]] = {seq: [] for seq in selections}
    previous = 0
    for frame in frames:
        ratio = frame.get("transition_ratio")
        require(
            frame.get("reduced_motion") is True and type(ratio) in (float, int) and ratio == 0.0,
            f"frame {frame['serial']}: storage motion readback differs from launch",
        )
        selected = selections[frame["action_seq"]]
        require(isinstance(frame["io"], list), "missing resource observations")
        for call in frame["io"]:
            previous = validate_call(call, frame, selected, previous)
            calls[frame["action_seq"]].append(call)
        previous = frame["us"]
        shown[frame["action_seq"]].extend(
            packet["visual_texture_id"]
            for packet in frame["packets"]
            if packet["role"] == "preview"
        )
        if frame["serial"] in SAMPLES:
            pixels[selected["label"]] = read_image(folder, frame, selected)
        else:
            require(frame["pixel_sha256"] == "", "unexpected pixel capture inside a stage")
    require(tuple(pixels) == LABELS, "incomplete pixel witness route")
    verify_pixel_selection(folder, pixels)

    phases = {}
    prepared = {}
    for seq, selected in selections.items():
        label = selected["label"]
        events = calls[seq]
        detail = [call for call in events if call["phase"].startswith("detail-")]
        if selected["cache"] == "warm":
            require(not events, f"{label}: warm frame performed a tracked resource operation")
        else:
            path = PREVIEW_ROOT + selected["item"] + ".png"
            expected_phase = "detail-draw" if mode == "baseline" else "detail-update"
            require(
                all(call["phase"] == expected_phase for call in detail),
                f"{label}: resource operation in the wrong phase",
            )
            preview = [call for call in detail if call["path"] == path]
            require(
                [call["operation"] for call in preview] == ["preview_load", "canvas_texture"]
                and preview[0]["loader_cached"] is False
                and preview[0]["texture_id"] != preview[1]["texture_id"],
                f"{label}: missing cold resource load or CanvasTexture positive control",
            )
            prepared[selected["item"]] = preview[1]["texture_id"]
        require(
            set(shown[seq]) == {prepared.get(selected["item"])},
            f"{label}: rendered large texture does not match the observed allocation",
        )
        if mode == "candidate":
            require(
                all(call["phase"] != "detail-draw" for call in events),
                f"{label}: resource preparation in candidate preview draw",
            )
        phases[label] = {
            "cache": selected["cache"],
            "calls": dict(
                sorted(Counter(call["phase"] + "/" + call["operation"] for call in events).items())
            ),
            "events": len(events),
        }
    return {
        "phases": phases,
        "pixels": pixels,
        "codec_internal_calls": None,
        "presentation": {
            "reduced_motion": frames[0]["reduced_motion"],
            "transition_ratio": frames[0]["transition_ratio"],
            "verified_frames": len(frames),
        },
    }


def compare(
    reference_dir: Path, candidate_dir: Path, reference: Record, candidate: Record
) -> dict[str, list[str]]:
    require(
        tuple(reference["pixels"]) == tuple(candidate["pixels"]) == LABELS,
        "missing corresponding pixel samples",
    )
    checked = {}
    for label in LABELS:
        left, right = reference["pixels"][label], candidate["pixels"][label]
        require(left == right, f"{label}: frame, item or crop geometry differs")
        with (
            Image.open(reference_dir / left["file"]) as original,
            Image.open(candidate_dir / right["file"]) as modified,
        ):
            original, modified = original.convert("RGB"), modified.convert("RGB")
            for name, box in left["boxes"].items():
                difference = ImageChops.difference(crop(original, box), crop(modified, box))
                require(
                    difference.getbbox() is None,
                    f"{label}/{name}: corresponding diagnostic pixels differ",
                )
        checked[label] = list(left["boxes"])
    return checked
