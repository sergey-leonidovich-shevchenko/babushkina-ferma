"""Два точных сравнения воды для штатных Calendar и Low lighting X11."""

from __future__ import annotations

import base64
import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Protocol

from PIL import Image

from tools.common.git import git_environment
from tools.qa.world.lighting import contract as shared

PREFIX = "tools/qa/world/lighting/water_gate/"
BACKGROUND = "scripts/world_background.gd"
SHARED_GD = "tools/qa/world/lighting/inventory_cases.gd"
SUITES = {
    "daycycle": ("street-dawn", "street-day", "street-dusk", "street-night", "eclipse-night"),
    "quality": ("street-day", "street-dusk", "street-night"),
}
PATCH = PREFIX + "full-water.patch.b64"
REFERENCE = PREFIX + "native-reference.json"
INPUTS = (PREFIX + "__init__.py", PREFIX + "controls.py", PATCH, REFERENCE)
REF_HEAD = "9c61324a6c822cb7708ffed41619a5de5f30fc0a"
REF_TREE = "be93042d2738b6980874031426dde084fd0547f9"
CAPTURE_KEYS = ("size", "display", "engine", "renderer", "adapter")
FULL_ARG = "--full-water"


class Evidence(Protocol):
    def document(self, name: str) -> Any: ...

    def image(self, name: str, size: list[int]) -> Image.Image: ...


def need(condition: object, message: str) -> None:
    if not condition:
        raise ValueError(message)


def labels(full: bool) -> tuple[str, ...]:
    return ("baseline", "candidate", "full") if full else ("baseline", "candidate")


def overlay(head: str, suite: str, patch: bytes) -> dict[str, bytes]:
    """Применяет накладку только в новом внешнем каталоге на настоящие Git-входы."""
    need(suite in SUITES, "unknown water control suite")
    sources = (
        BACKGROUND,
        SHARED_GD,
        *("tools/qa/world/lighting/" + name + "/capture.gd" for name in SUITES),
    )
    original = {name: shared.git("show", head + ":" + name) for name in sources}
    with tempfile.TemporaryDirectory(prefix="vlight-full-water-") as temporary:
        root = Path(temporary)
        for name, raw in original.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        subprocess.run(
            ["git", "apply", "--whitespace=error", "-"],
            input=base64.b64decode(b"".join(patch.split()), validate=True),
            cwd=root,
            env=git_environment(),
            check=True,
        )
        files = {path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file()}
        need(files == set(sources), "Full water overlay changes its input inventory")
        changed = {name: (root / name).read_bytes() for name in sources}
    need(all(changed[name] != original[name] for name in sources), "incomplete Full water overlay")
    return {
        name: changed[name]
        for name in (BACKGROUND, SHARED_GD, "tools/qa/world/lighting/" + suite + "/capture.gd")
    }


def overlay_manifest(inputs: dict[str, bytes]) -> dict[str, str]:
    return {name: shared.digest(raw) for name, raw in inputs.items()}


def effective_blobs(stock: dict[str, str], overlay_inputs: dict[str, bytes]) -> dict[str, str]:
    """Сохраняет всю штатную проверку runtime и заменяет только один Git blob копии Full."""
    raw = overlay_inputs[BACKGROUND]
    oid = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
    need(BACKGROUND in stock, "missing stock Full water producer")
    return stock | {BACKGROUND: oid}


def cleanup_project(folder: Path) -> None:
    project = folder / "project"
    need(not project.is_symlink() and project.is_dir(), "expected owned disposable project")
    shutil.rmtree(project)


def reference(store: Evidence, suite: str) -> dict[str, Any]:
    data = store.document("inputs/" + REFERENCE)
    need(
        data["schema"] == 1
        and data["head"] == REF_HEAD
        and data["tree"] == REF_TREE
        and set(data["suites"]) == set(SUITES),
        "wrong pinned Native water reference",
    )
    need(
        shared.git("rev-parse", REF_HEAD + "^{tree}").decode().strip() == REF_TREE,
        "Native reference Git tree differs",
    )
    rows: dict[str, Any] = data["suites"][suite]["widths"]
    need(set(rows) == {str(width) for width in shared.WIDTHS}, "Native reference widths differ")
    for window in rows.values():
        need(set(window["frames"]) == set(SUITES[suite]), "Native reference frame matrix differs")
    return rows


def state_digest(row: dict[str, Any], historical_calendar: bool = False) -> str:
    """Исключает identity процесса и явный смысл legacy только в старой серии Calendar."""
    excluded = {"owner", "legacy"} if historical_calendar else {"owner"}
    state = {
        phase: {name: value for name, value in row[phase].items() if name not in excluded}
        for phase in ("before", "after")
    }
    payload = json.dumps(state | {"stretch": row["stretch"]}, sort_keys=True, separators=(",", ":"))
    return shared.digest(payload.encode())


def roles(row: dict[str, Any]) -> dict[str, str]:
    hidden = row.get("hidden", {})
    need(
        isinstance(hidden, dict) and not {"frame", "hud"}.intersection(hidden),
        "hidden role overlaps frame or HUD",
    )
    files = {"frame": row["file"], "hud": row["hud"], **hidden}
    need(len(set(files.values())) == len(files), "water PNG path is shared by multiple roles")
    return files


def rgba_digest(image: Image.Image) -> str:
    return shared.digest(image.tobytes())


def capture_identity(data: dict[str, Any]) -> dict[str, Any]:
    return {key: data[key] for key in CAPTURE_KEYS}


def check_window(
    native: dict[str, Any], full: dict[str, Any], old: dict[str, Any], pinned: dict[str, Any]
) -> None:
    need(
        capture_identity(native) == capture_identity(full) == capture_identity(old) == pinned,
        "water comparison window or renderer differs",
    )


def check_flags(row: dict[str, Any]) -> None:
    visible = {"bottom": False, "surface": False, "visible": True}
    native = {"bottom": True, "surface": True, "visible": True}
    hud = visible | {"visible": False}
    actual = row.get("water_deck_control", {})
    expected = {
        "mode": "full",
        "original": native,
        "before": visible,
        "after": visible,
        "hud": {"before": hud, "after": hud},
        "hidden": {key: {"before": visible, "after": visible} for key in row.get("hidden", {})},
        "restored": native,
    }
    need(
        json.dumps(actual, sort_keys=True) == json.dumps(expected, sort_keys=True),
        "Full water pass readback or restoration differs",
    )


def check_frame(
    store: Evidence,
    suite: str,
    width: int,
    case: str,
    native: dict[str, Any],
    full: dict[str, Any],
    old: dict[str, Any],
    pinned: dict[str, Any],
) -> None:
    """Сравнивает каждый полный RGBA байт и все роли по двум независимым эталонам."""
    need("water_deck_control" not in native, "overlay in the stock Native lane")
    check_flags(full)
    need(
        state_digest(native) == state_digest(full) == pinned["state"],
        "Native/Full camera or state differs: " + case,
    )
    calendar = suite == "daycycle"
    need(
        state_digest(full, calendar) == state_digest(old, calendar),
        "Full/historical camera or state differs: " + case,
    )
    files = {"candidate": roles(native), "full": roles(full), "baseline": roles(old)}
    need(
        files["candidate"].keys()
        == files["full"].keys()
        == files["baseline"].keys()
        == pinned["rgba"].keys(),
        "water PNG roles differ: " + case,
    )
    size = [width, width * 9 // 16]
    for role, filename in files["candidate"].items():
        current = store.image(f"candidate/{width}/{filename}", size)
        need(
            rgba_digest(current) == pinned["rgba"][role],
            "Native differs from pinned same-camera RGBA: " + case + "/" + role,
        )
        controlled = store.image(f"full/{width}/{files['full'][role]}", size)
        historical = store.image(f"baseline/{width}/{files['baseline'][role]}", size)
        need(
            controlled.tobytes() == historical.tobytes(),
            "Full differs from historical same-camera RGBA: " + case + "/" + role,
        )


def summary(cases: tuple[str, ...], pinned: dict[str, Any]) -> dict[str, Any]:
    pairs = sum(
        len(pinned[str(width)]["frames"][case]["rgba"]) for width in shared.WIDTHS for case in cases
    )
    return {
        "native_reference_head": REF_HEAD,
        "native_reference_tree": REF_TREE,
        "native_rgba": pairs,
        "full_historical_rgba": pairs,
        "independent_visible_water_mask": False,
    }
