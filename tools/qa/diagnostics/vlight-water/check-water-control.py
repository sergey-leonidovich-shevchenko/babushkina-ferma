"""Replay a native diagnostic against the exact known main and historical baseline."""

import argparse
import hashlib
import json
import re
from collections.abc import Callable
from io import BytesIO
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

from PIL import Image
from water_contract import JsonObject, planned_rows

PINS: JsonObject = json.loads(Path(__file__).with_name("pins.json").read_text())


def require(condition: object, message: str) -> None:
    if not condition:
        raise ValueError(message)


def capture_state(row: JsonObject, historic_calendar: bool = False) -> JsonObject:
    skipped = {"owner", "legacy"} if historic_calendar else {"owner"}
    return {
        phase: {name: value for name, value in row[phase].items() if name not in skipped}
        for phase in ("before", "after")
    } | {"stretch": row["stretch"]}


def check_flags(row: JsonObject, mode: str) -> None:
    wet = dict.fromkeys(("bottom", "surface"), mode == "native") | {"visible": True}
    ordinary = dict.fromkeys(("bottom", "surface", "visible"), True)
    hud = wet | {"visible": False}
    actual = row.get("water_deck_control", {})
    hidden = row.get("hidden", {})
    require(
        actual
        == {
            "mode": mode,
            "original": ordinary,
            "before": wet,
            "after": wet,
            "hud": {"before": hud, "after": hud},
            "hidden": {key: {"before": wet, "after": wet} for key in hidden},
            "restored": ordinary,
        },
        "water pass readback differs",
    )


def png(raw: bytes) -> tuple[tuple[int, int], bytes]:
    with Image.open(BytesIO(raw)) as image:
        require(image.format == "PNG", "not a PNG")
        return image.size, image.convert("RGBA").tobytes()


def same_rgba(left: bytes, right: bytes) -> bool:
    return png(left) == png(right)


def files(row: JsonObject) -> dict[str, str]:
    hidden: dict[str, str] = row.get("hidden", {})
    return {"frame": row["file"], "hud": row["hud"]} | hidden


def safe(name: str) -> str:
    require(Path(name).name == name and name.endswith(".png"), "unsafe PNG path")
    return name


def compare(
    reference_files: dict[str, str],
    measured_files: dict[str, str],
    read_reference: Callable[[str], bytes],
    read_measured: Callable[[str], bytes],
) -> list[str]:
    require(reference_files.keys() == measured_files.keys(), "PNG roles differ")
    return [
        key
        for key in reference_files
        if not same_rgba(
            read_reference(safe(reference_files[key])),
            read_measured(safe(measured_files[key])),
        )
    ]


def read_reference(root: Path, suite: str) -> ZipFile:
    path = root / f"{suite}.zip"
    expected = PINS["reference"][suite]
    with path.open("rb") as stream:
        require(
            path.stat().st_size == expected["bytes"]
            and hashlib.file_digest(stream, "sha256").hexdigest() == expected["sha256"],
            "original GitHub reference differs",
        )
    return ZipFile(path)


class CaseEvidence:
    """Read the exact logged bytes of one diagnostic case."""

    def __init__(self, root: Path, hashes: dict[str, str]) -> None:
        self.root = root
        self.hashes = hashes

    def read(self, name: str) -> bytes:
        part = PurePosixPath(name)
        target = self.root / name
        require(
            not part.is_absolute()
            and ".." not in part.parts
            and target.is_file()
            and not target.is_symlink()
            and target.resolve() == target,
            "missing or unsafe primary evidence: " + name,
        )
        raw = target.read_bytes()
        require(
            hashlib.sha256(raw).hexdigest() == self.hashes.get(name),
            "raw diagnostic SHA differs: " + name,
        )
        return raw

    def document(self, name: str) -> JsonObject:
        result: JsonObject = json.loads(self.read(name))
        return result


def verify_input_blobs(root: Path, plan: list[JsonObject]) -> None:
    expected = {sha for row in plan for sha in row["input_hashes"].values()}
    inputs = root / "inputs"
    require(inputs.is_dir() and not inputs.is_symlink(), "missing exact Git input bytes")
    require(
        {path.name for path in inputs.iterdir()} == expected,
        "input byte inventory differs",
    )
    for key in sorted(expected):
        path = inputs / key
        require(
            path.is_file()
            and not path.is_symlink()
            and hashlib.sha256(path.read_bytes()).hexdigest() == key,
            "pinned Git input SHA differs: " + key,
        )


def read_runtime(root: Path, expected: JsonObject) -> tuple[JsonObject, CaseEvidence]:
    case_name = expected["name"]
    receipt = json.loads((root / f"{case_name}.json").read_text())
    require(
        all(receipt.get(key) == value for key, value in expected.items() if key != "source"),
        "receipt differs from the pinned case plan: " + case_name,
    )
    require(
        receipt["source"] == "complete native X11 diagnostic"
        and receipt["captures"]["commit"] == expected["runtime_commit"]
        and receipt["captures"]["tree"] == expected["runtime_tree"]
        and set(receipt["captures"]["runs"]) == {"1152", "1280"}
        and receipt["disk"]["owned_export_removed"] is True,
        "exact complete diagnostic receipt differs",
    )
    return receipt, CaseEvidence(root / case_name, receipt["raw_sha256"])


def launch(store: CaseEvidence, label: str) -> tuple[JsonObject, str]:
    observed = store.document(label + ".launch.json")
    require(
        observed["complete"] is True
        and type(observed["exit_code"]) is int
        and observed["exit_code"] == 0,
        "primary launch incomplete or failed: " + label,
    )
    text = store.read(label + ".txt").decode("utf-8")
    banner = "Godot Engine v4.7.1.stable.official.a13da4feb - https://godotengine.org"
    require(
        text.count(banner) == 1
        and not any(
            mark in text for mark in ("SCRIPT ERROR", "ERROR:", "Parse Error", "Compile Error")
        ),
        "primary engine log differs: " + label,
    )
    return observed, text


def launch_project(record: JsonObject) -> Path:
    command = record["command"]
    require(
        isinstance(command, list)
        and len(command) >= 3
        and command[1] == "--path"
        and command.count("--path") == 1,
        "primary launch requires one --path",
    )
    path = command[2]
    require(
        record.get("project", path) == path,
        "explicit launch project differs from --path",
    )
    return Path(path)


def verify_launches(
    store: CaseEvidence,
    expected: JsonObject,
    receipt: JsonObject,
    width: int,
    capture: JsonObject,
) -> str:
    key = str(width)
    run = receipt["captures"]["runs"][key]
    native, native_log = launch(store, key)
    probe, probe_log = launch(store, key + "-profile")
    project = launch_project(native)
    require(launch_project(probe) == project, "profile launch belongs to another project")
    command = native["command"]
    engine = Path(command[0])
    family = "daycycle" if expected["suite"] == "calendar" else "quality"
    directory = "res://tools/qa/world/lighting/" + family + "/"
    profile: str = run["profile"]
    profile_pattern = "Codex-VLIGHT-003-native-" if family == "daycycle" else "Codex-VLIGHT-010-"
    require(
        engine.is_absolute()
        and engine.name == "Godot_v4.7.1-stable_linux.x86_64"
        and project.is_absolute()
        and project.name == "project"
        and project.parent.name == expected["name"]
        and re.fullmatch(profile_pattern + "[0-9a-f]{32}", profile),
        "primary launch engine, case or profile owner differs",
    )
    user = ["--output=" + str(project.parent / key), "--profile=" + profile]
    if width == 1280:
        user.append("--wide")
    tail = [
        "--windowed",
        "--resolution",
        f"{width}x{width * 9 // 16}",
        "--rendering-method",
        "gl_compatibility",
        "--audio-driver",
        "Dummy",
        "--script",
        directory + "capture.gd",
        "--",
        *user,
    ]
    prefix = [str(engine), "--path", str(project)]
    require(
        command == prefix + tail
        and run["arguments"] == tail
        and probe["command"]
        == prefix + ["--headless", "--script", directory + "profile.gd", "--", profile],
        "primary launch argv differs",
    )
    require(
        capture["profile"] == profile
        and capture["arguments"] == user
        and Path(capture["user_dir"]).is_absolute()
        and Path(capture["user_dir"]).name == profile,
        "capture launch or effective profile differs",
    )
    profile_marker = "DAYCYCLE PROFILE: " if family == "daycycle" else "LIGHT QUALITY PROFILE: "
    native_marker = "DAYCYCLE NATIVE: " if family == "daycycle" else "LIGHT QUALITY NATIVE: "
    selected = [line for line in probe_log.splitlines() if line.startswith(profile_marker)]
    require(
        selected == [profile_marker + capture["user_dir"]],
        "native profile probe differs",
    )
    final = [line for line in native_log.splitlines() if line.startswith(native_marker)]
    require(len(final) == 1 and final[0].endswith("[]"), "primary native completion differs")
    return profile


def verify(root: Path, reference_root: Path) -> JsonObject:
    root = root.resolve(strict=True)
    require(
        json.loads((root / "diagnostic-source.json").read_text()) == PINS,
        "diagnostic or source pins differ",
    )
    plan = planned_rows(PINS)
    verify_input_blobs(root, plan)
    rows = {row["name"]: row for row in plan}
    used_profiles = set()
    comparisons = 0
    cases = 0
    mismatches: list[dict[str, str | int]] = []
    for suite in PINS["reference"]:
        historic_calendar = suite == "calendar"
        with read_reference(reference_root, suite) as original:

            def read_png(name: str) -> bytes:
                require(
                    original.namelist().count(name) == 1,
                    "missing or duplicate ZIP member",
                )
                return original.read(name)

            pinned = json.loads(read_png("evidence/source.json"))
            require(
                pinned["head"] == PINS["runtime"]["main"]["commit"]
                and pinned["variants"]["candidate"]["tree"] == PINS["runtime"]["main"]["tree"],
                "reference runtime differs",
            )
            for label in PINS["runtime"]:
                for mode in ("native", "full"):
                    case_name = f"{label}-{suite}-{mode}"
                    expected = rows[case_name]
                    receipt, raw = read_runtime(root, expected)
                    ref_role = "candidate" if mode == "native" else "baseline"
                    for width in (1152, 1280):
                        current = raw.document(f"{width}/capture.json")
                        profile = verify_launches(raw, expected, receipt, width, current)
                        require(
                            profile not in used_profiles,
                            "native userdata profile reused",
                        )
                        used_profiles.add(profile)
                        ref_prefix = f"evidence/{ref_role}/{width}/"

                        def read_historical(file: str, prefix: str = ref_prefix) -> bytes:
                            return read_png(prefix + file)

                        def read_current(
                            file: str, size: int = width, evidence: CaseEvidence = raw
                        ) -> bytes:
                            return evidence.read(f"{size}/{file}")

                        historical = json.loads(read_png(ref_prefix + "capture.json"))
                        require(
                            all(
                                current[key] == historical[key]
                                for key in (
                                    "size",
                                    "display",
                                    "renderer",
                                    "engine",
                                    "adapter",
                                )
                            )
                            and not current["failures"]
                            and current["profile"]
                            == receipt["captures"]["runs"][str(width)]["profile"],
                            "capture setup differs",
                        )
                        selected = [
                            (key, value)
                            for key, value in historical["frames"].items()
                            if value["before"]["geometry"]["location"] == "overworld"
                            and key.endswith(
                                "-palette"
                                if historic_calendar and mode == "full"
                                else "-legacy"
                                if historic_calendar
                                else "-standard"
                            )
                        ]
                        require(bool(selected), "missing outdoor controls")
                        for key, before in selected:
                            display_key = (
                                key.removesuffix("-palette") + "-legacy"
                                if historic_calendar and mode == "full"
                                else key
                            )
                            after = current["frames"][display_key]
                            check_flags(after, mode)
                            require(
                                capture_state(before, historic_calendar and mode == "full")
                                == capture_state(after, historic_calendar and mode == "full"),
                                f"{case_name}/{width}/{display_key}: camera or state differs",
                            )
                            wanted = files(before)
                            actual = files(after)
                            mismatches.extend(
                                {
                                    "case": case_name,
                                    "width": width,
                                    "frame": display_key,
                                    "role": role,
                                }
                                for role in compare(
                                    wanted,
                                    {name: actual[name] for name in wanted},
                                    read_historical,
                                    read_current,
                                )
                            )
                            comparisons += len(wanted)
                            cases += 1
    return {
        "kind": PINS["kind"],
        "acceptance": False,
        "captured_cases": cases,
        "exact_rgba_checks": comparisons,
        "mismatches": mismatches,
        "diagnostic_hypothesis_supported": not mismatches,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--references", type=Path, required=True)
    args = parser.parse_args()
    report = verify(args.input, args.references)
    print(json.dumps(report, indent=2))
    if report["mismatches"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
