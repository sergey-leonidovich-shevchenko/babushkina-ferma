"""Validate a single VPERF-007 X11 trace before reporting presentation latency."""

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

Record = dict[str, Any]

SIZE = [1152, 648]
FRAME_COUNT = 5
ROUTE = (
    "open-cold",
    "next-cold",
    "back-warm",
    "burst-b",
    "burst-a",
    "close",
    "reopen-warm",
)
NO_FRAMES = {"burst-b", "close"}
PRESENTED_SURFACES = {"slot", "detail"}
PREVIEW_ROOT = "res://assets/game/items/ui/preview/"
KEYS = dict(zip(ROUTE, ("E", "Right", "Left", "Right", "Left", "Escape", "E"), strict=True))


def require(condition: object, message: str) -> None:
    if not condition:
        raise ValueError(message)


def tick(value: object) -> bool:
    return type(value) is int and value >= 0


def prepared_between_draws(
    fallback: Record, changed_slot: Record, preview: Record, frame: Record
) -> bool:
    """Bind a changed card to the measured preparation between two complete submissions."""
    visual_fields = ("role", "path", "region", "visual_texture_id", "us")
    if (
        fallback["role"] != "thumbnail"
        or preview["role"] != "preview"
        or preview != (fallback | {key: preview[key] for key in visual_fields})
        or any(
            fallback[key] != changed_slot[key] for key in ("path", "region", "visual_texture_id")
        )
        or not isinstance(frame.get("io"), list)
    ):
        return False
    calls = [
        call
        for call in frame["io"]
        if isinstance(call, dict) and call.get("phase") == "detail-update"
    ]
    if len(calls) != 2:
        return False
    load, canvas = calls
    loaded_texture = load.get("texture_id")
    preview_texture = preview["visual_texture_id"]
    binding = {
        "action_seq": preview["action_seq"],
        "window": preview["window"],
        "frame_serial": frame["serial"],
        "kind": preview["kind"],
        "path": preview["path"],
    }
    return (
        all(all(call.get(key) == value for key, value in binding.items()) for call in calls)
        and load.get("operation") == "preview_load"
        and load.get("resource_type") == "CompressedTexture2D"
        and load.get("loader_cached") is False
        and canvas.get("operation") == "canvas_texture"
        and canvas.get("resource_type") == "CanvasTexture"
        and "loader_cached" in canvas
        and canvas["loader_cached"] is None
        and all(
            isinstance(value, str) and re.fullmatch(r"-?[1-9]\d*", value)
            for value in (loaded_texture, preview_texture)
        )
        and canvas.get("texture_id") == preview_texture != loaded_texture
        and all(tick(call.get("us")) for call in calls)
        and fallback["us"] <= load["us"] <= canvas["us"] <= changed_slot["us"]
    )


def presented_packets(frame: Record, *, after: int, allow_preparation: bool) -> list[Record]:
    """Use the last complete submission and check any earlier submission in that frame."""
    packets = frame["packets"]
    require(isinstance(packets, list), "malformed presentation packets")
    latest: dict[str, Record] = {}
    order: list[str] = []
    replacement: tuple[Record, Record, Record] | None = None
    previous = after
    for packet in packets:
        require(isinstance(packet, dict), "malformed packet")
        drawn = packet["us"]
        require(
            tick(drawn) and previous <= drawn <= frame["us"],
            "packet drawn before selection or outside frame order",
        )
        previous = drawn
        surface = packet["surface"]
        require(surface in PRESENTED_SURFACES, "invalid presentation surface")
        previous_packet = latest.get(surface)
        if previous_packet is not None and packet != (previous_packet | {"us": drawn}):
            require(
                allow_preparation
                and surface == "detail"
                and replacement is None
                and order[-1] == "slot",
                f"conflicting repeated {surface} for one presented frame",
            )
            replacement = previous_packet, latest["slot"], packet
        latest[surface] = packet
        order.append(surface)
    require(
        latest.keys() == PRESENTED_SURFACES,
        "presented frame is missing slot or detail",
    )
    if len(order) > len(latest):
        require(
            order == list(latest) * (len(order) // len(latest)),
            "incomplete or reordered repeated presentation",
        )
    if replacement is not None:
        require(
            prepared_between_draws(*replacement, frame),
            "conflicting repeated detail for one presented frame: unmatched preparation",
        )
    return list(latest.values())


@dataclass
class Selection:
    label: str
    item: str
    window: int
    seq: int
    key: str
    run_id: str
    cached_before: list[str]
    started: int
    selected: int
    first: dict[str, int] = field(default_factory=dict)
    frames: int = 0
    last: dict[str, dict] = field(default_factory=dict)

    def result(self) -> dict[str, Any]:
        input_binding = {
            "run_id": self.run_id,
            "seq": self.seq,
            "label": self.label,
            "key": self.key,
            "item": self.item,
            "window": self.window,
            "cached_before": self.cached_before,
            "input_us": self.started,
            "selected_us": self.selected,
        }
        if self.label == "burst-b":
            require(self.frames == 0, "superseded B must have no presented frame")
            return {**input_binding, "status": "superseded"}
        if self.label == "close":
            require(self.frames == 0, "close/reopen route must run before the next frame")
            return {**input_binding, "status": "closed"}
        require(self.frames == FRAME_COUNT, f"{self.label}: incomplete frame sequence")
        require("detail_preview" in self.first, f"{self.label}: missing large preview")
        require(
            "slot_thumbnail" in self.first,
            f"{self.label}: missing selected slot thumbnail",
        )
        require(
            self.last["detail"]["role"] == "preview",
            f"{self.label}: preview regressed before the last confirmed frame",
        )
        return {
            **input_binding,
            "status": "measured",
            "cache": "warm" if self.item in self.cached_before else "cold",
            "present_us": self.first,
            "last_confirmed": self.last,
            "from_input_us": {
                name: observed - self.started for name, observed in self.first.items()
            },
            "from_selection_us": {
                name: observed - self.selected for name, observed in self.first.items()
            },
        }


def check_packet(
    packet: Record, frame: Record, selection: Selection, atlas: Record, seen: set[str]
) -> None:
    present_us = frame["us"]
    require(isinstance(packet, dict), "malformed packet")
    require(
        packet["window"] == selection.window,
        "packet belongs to an old or unbound window",
    )
    require(packet["kind"] == selection.item, "packet belongs to a different selected item")
    require(packet["action_seq"] == selection.seq, "packet belongs to another operation")
    drawn = packet["us"]
    require(
        tick(drawn) and selection.selected <= drawn <= present_us,
        "packet was drawn before selection or after present",
    )
    surface = packet["surface"]
    role = packet["role"]
    require(
        surface in PRESENTED_SURFACES and surface not in seen,
        "duplicate or invalid surface",
    )
    seen.add(surface)
    if role == "thumbnail":
        require(
            selection.item in atlas["entries"]
            and packet["path"] == atlas["file"]
            and packet["region"] == atlas["entries"][selection.item],
            "thumbnail resource identifies a foreign region",
        )
    elif surface == "detail" and role == "preview":
        expected = PREVIEW_ROOT + selection.item + ".png"
        require(
            packet["path"] == expected and packet["region"] == [],
            "large texture identifies a foreign item",
        )
        require(
            selection.item in frame["preview_ids"],
            "presented preview is missing from the observed cache",
        )
    elif surface == "detail" and role == "glyph":
        require(packet["path"] == "" and packet["region"] == [], "glyph contains a texture")
    else:
        raise ValueError(f"unexpected presentation role: {surface}/{role}")
    selection.first.setdefault(f"{surface}_{role}", present_us)
    selection.last[surface] = {
        "run_id": selection.run_id,
        "seq": packet["action_seq"],
        "window": packet["window"],
        "item": packet["kind"],
        "frame_serial": frame["serial"],
        "present_us": present_us,
        "draw_us": drawn,
        "role": role,
        "path": packet["path"],
        "region": packet["region"],
        "cached_at_frame": selection.item in frame["preview_ids"],
    }


def valid_cache(cache: object) -> bool:
    return (
        isinstance(cache, list)
        and len(cache) <= 16
        and all(isinstance(key, str) for key in cache)
        and len(set(cache)) == len(cache)
    )


def validate(
    data: Record,
    atlas: Record,
    *,
    mode: str,
    storage: str,
    revision: str,
    tree: str,
    profile: str,
    run_id: str,
    launch_sha256: str,
    origin: str = "godot-x11-probe",
) -> Record:
    require(
        data["schema"] == 2 and data["status"] == "complete" and data["origin"] == origin,
        "trace is incomplete or has the wrong origin",
    )
    identity = {
        "mode": mode,
        "storage": storage,
        "revision": revision,
        "tree": tree,
        "profile": profile,
        "run_id": run_id,
        "launch_sha256": launch_sha256,
    }
    for name, expected in identity.items():
        require(data[name] == expected, f"{name} does not match the expected run")
    require(
        re.fullmatch(r"[0-9a-f]{40}", revision) is not None
        and re.fullmatch(r"[0-9a-f]{40}", tree) is not None
        and re.fullmatch(r"[0-9a-f]{32}", run_id) is not None
        and re.fullmatch(r"[0-9a-f]{64}", launch_sha256) is not None
        and profile == f"Codex-VPERF-007-{run_id}",
        "invalid commit/tree identity",
    )
    require(
        data["window_size"] == SIZE
        and data["seed"] == 20261014
        and data["engine"]
        and data["renderer"]
        and data["adapter"],
        "missing capture configuration",
    )
    require(atlas["frame_size"] == 64, "wrong atlas level")
    selection = None
    results = []
    serial = 0
    last_us = -1
    input_count = 0
    first_item = second_item = None

    for event in data["events"]:
        require(isinstance(event, dict), "malformed event")
        if event["type"] == "input":
            if selection is not None:
                results.append(selection.result())
            label = event["label"]
            require(
                input_count < len(ROUTE) and label == ROUTE[input_count],
                "unexpected selection sequence",
            )
            input_count += 1
            key = event["key"]
            require(
                event["seq"] == input_count and key == KEYS[label],
                "unexpected operation ID or input key",
            )
            started, selected = event["input_us"], event["selected_us"]
            require(
                tick(started) and tick(selected) and last_us <= started <= selected,
                "selection timestamps are out of order",
            )
            last_us = selected
            item, window = event["kind"], event["window"]
            require(
                type(window) is int and window == (2 if label == "reopen-warm" else 1),
                "unexpected window identity",
            )
            cached = event["cached_before"]
            require(valid_cache(cached), "invalid pre-input cache inventory")
            if label == "close":
                require(item == "", "closed window still has a selection")
            else:
                require(
                    item in atlas["entries"],
                    "selected item has no trusted atlas identity",
                )
                require(
                    (item in cached) == (not label.endswith("-cold")),
                    "cache temperature is unproven",
                )
                if label == "open-cold":
                    first_item = item
                elif label == "next-cold":
                    second_item = item
                    require(second_item != first_item, "B did not change the selected item")
                elif label == "burst-b":
                    require(item == second_item, "burst did not select B")
                else:
                    require(item == first_item, "selection did not return to A")
            selection = Selection(
                label, item, window, input_count, key, run_id, cached, started, selected
            )
            continue

        if event["type"] != "frame" or selection is None:
            raise ValueError("frame precedes selection input")
        require(
            selection.label not in NO_FRAMES,
            f"{selection.label}: unexpected frame before next input",
        )
        serial += 1
        require(
            type(event["serial"]) is int and event["serial"] == serial,
            "non-contiguous frame serial",
        )
        require(
            event["focused"] is True
            and event["window_size"] == SIZE
            and event["framebuffer"] == SIZE,
            "window lost focus or changed size",
        )
        present = event["us"]
        require(
            tick(present) and last_us < present,
            "present timestamp precedes selection or a previous frame",
        )
        require(
            event["action_seq"] == selection.seq,
            "frame refers to a different operation",
        )
        require(valid_cache(event["preview_ids"]), "invalid observed cache inventory")
        packets = presented_packets(
            event,
            after=last_us,
            allow_preparation=(
                mode == "candidate"
                and selection.label.endswith("-cold")
                and "detail_preview" not in selection.first
            ),
        )
        last_us = present
        selection.frames += 1
        seen: set[str] = set()
        for packet in packets:
            check_packet(packet, event, selection, atlas, seen)

    if input_count != len(ROUTE) or selection is None:
        raise ValueError("truncated input sequence")
    results.append(selection.result())
    return {
        **identity,
        "origin": origin,
        "captured_frames": serial,
        "results": results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw", type=Path)
    parser.add_argument("--atlas", type=Path, required=True)
    parser.add_argument("--mode", choices=["baseline", "candidate"], required=True)
    parser.add_argument("--storage", choices=["cabinet", "chest"], required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--tree", required=True)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--launch-sha256", required=True)
    args = parser.parse_args()
    try:
        atlas = json.loads(args.atlas.read_text())["levels"][0]
        data = json.loads(args.raw.read_text())
        summary = validate(
            data,
            atlas,
            mode=args.mode,
            storage=args.storage,
            revision=args.revision,
            tree=args.tree,
            profile=args.profile,
            run_id=args.run_id,
            launch_sha256=args.launch_sha256,
        )
    except (OSError, ValueError, TypeError, KeyError, IndexError) as error:
        print(f"VPERF-007 REJECTED: {error}", file=sys.stderr)
        return 2
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
