"""Repeat the fresh D2-04 CLI with synthetic observations. Never runs Godot."""

import argparse
import io
import json
import os
import shlex
import subprocess
import sys
import tempfile
from copy import deepcopy
from pathlib import Path

from PIL import Image, ImageDraw

from tools.qa.compatibility.cold_continue import fresh as f
from tools.qa.compatibility.cold_continue import projection as p
from tools.qa.compatibility.cold_continue import runner
from tools.qa.compatibility.cold_continue.semantics import STARTER_FEED, raw_name

BACKUP, URI, SETTINGS = f.BACKUP, "user://" + f.SLOT, f.sem.SETTINGS
ROLES = p.ROLES
FRAME_TEXT = {
    "language": "Choose language",
    "title": "Continue / New Game",
    "world-41": "HP 90 / 100 • 41 Grandma's cottage",
    "world-71": "HP 90 / 100 • 71 Grandma's cottage",
}
FRAME_RED = dict(zip(FRAME_TEXT, (40, 80, 120, 160), strict=True))


def frame_png(label: str) -> bytes:
    canvas = Image.new("RGB", (640, 360), (FRAME_RED[label], 10, 10))
    ImageDraw.Draw(canvas).text((10, 10), FRAME_TEXT[label], fill="white")
    output = io.BytesIO()
    canvas.save(output, format="PNG")
    return output.getvalue()


def model_ocr(root: Path) -> Path:
    path = root / "model-bin"
    path.mkdir()
    # The model recognizer reads real decodeable input from stdin. No production reader
    # switch can substitute an OCR transcript or admit a model as native.
    labels = {FRAME_RED[key]: value for key, value in FRAME_TEXT.items()}
    script = (
        "from PIL import Image\nimport sys\n"
        "from io import BytesIO\n"
        "assert sys.argv[1:] == ['stdin', 'stdout', '-l', 'rus+eng', '--psm', '11']\n"
        "image = Image.open(BytesIO(sys.stdin.buffer.read())).convert('RGB')\n"
        f"print({labels!r}[image.getpixel((0, 0))[0]])\n"
    )
    binary = path / "tesseract"
    binary.write_text(
        "#!/bin/sh\nexec " + shlex.join([sys.executable, "-B", "-c", script]) + ' "$@"\n'
    )
    binary.chmod(0o700)
    return path


BASELINE = {
    "title": True,
    "language_screen": False,
    "focus": True,
    "slot": 1,
    "coins": 10,
    "location": "overworld",
    "player": [400, 300],
    "day": 1,
    "hp": 100,
    "energy": 10,
    "counts": {"wood": 1, "apple": 0, "axe": 1, "animal_feed": 4},
    "slots": ["wood", "apple", "axe", "animal_feed"],
    "hotbar": ["hoe", "water", "hand", "", "", "", "", "", "", ""],
    "equipment": {"head": "", "body": "", "legs": "", "hands": "", "offhand": "", "ring": ""},
    "storage": {},
    "qualities": {},
    "contracts": {
        "day": 0,
        "completed": 0,
        "statuses": {"farmer": "available", "hunter": "available", "miner": "available"},
    },
}


def synthesize(
    role: str, source: dict[str, bytes], expected: p.JsonObject
) -> tuple[dict[str, bytes], list[p.JsonObject]]:
    profile_id = ROLES.index(role) + 1
    nonce = f"{profile_id:032x}"
    backup = BACKUP in source
    files = source.copy()
    rows: list[p.JsonObject] = []
    state: p.JsonObject = deepcopy(BASELINE)

    def event(phase: str, detail: p.JsonObject) -> None:
        sequence = len(rows) + 1
        rows.append(
            {
                "seq": sequence,
                "us": 10_000 + 10 * sequence,
                "phase": phase,
                "owner": "33554433",
                "viewport": "50331650",
                "id": "-9223372036821221375" if phase != "origin" else "",
                "state": deepcopy(state),
                "detail": detail,
            }
        )

    event(
        "origin",
        {
            "capture": "model",
            "role": role,
            "pid": 2100 + profile_id,
            "profile": f"Codex-D2-433-{role}-{nonce}",
            "nonce": nonce,
            "backup_present": backup,
            "settings_sha256": SETTINGS,
        },
    )
    event("title-key", {"key": "Enter", "pressed": True, "echo": False})
    event("continue-request", {"path": URI, "backup_present": backup, "settings_sha256": SETTINGS})
    for number, attempt in enumerate(expected["attempts"], 1):
        path = attempt["path"]
        kind = "primary" if number == 1 else "fallback"
        data = source[path.removeprefix("user://")]
        name = raw_name(number)
        files[name] = data
        raw = {"name": name, "size": len(data), "sha256": p.sha(data)}
        event(f"{kind}-attempt", {"path": path})
        event("read", {"path": path, "opened": True, "parsed": True, "raw": raw})
        apply = {"path": path, "source": kind}
        event("apply-start", apply)
        accepted = attempt["apply_accepted"]
        if accepted:
            loaded = json.loads(data)
            state.update(expected["snapshot_projection"])
            state["counts"] = state["counts"] | {"animal_feed": STARTER_FEED}
            state.update(
                {
                    key: loaded[key]
                    for key in ("location", "player", "day", "hp", "energy", "hotbar")
                }
            )
            state["slots"] = loaded["slots"] + ["animal_feed", "axe"]
            state["equipment"] = BASELINE["equipment"] | loaded["equipment"]
        event("apply-end", apply | {"accepted": accepted})
    state["title"] = False
    event("continue-end", {"path": URI, "accepted": True, "chosen": apply | {"raw": raw}})
    return files, rows


def model(run: Path, stock: Path, role: str) -> dict[str, bytes]:
    evidence = run / "evidence"
    raw, expected = f.inputs(stock, role)
    intent = {
        "scope": f.SCOPE,
        "source": f.SOURCE,
        "role": role,
        "mode": "model",
        "nonce": f"{ROLES.index(role) + 1:032x}",
        "boot": "12345678-1234-1234-1234-123456789012",
        "display": ":99",
        "ppid": 21,
        "engine": str(run / "engine-not-invoked"),
        "runtime": str(run / "runtime-not-materialized"),
        "evidence": str(evidence),
    }
    p.write(run / "authority/intent.json", intent)
    profile, specs = f.layout(intent)
    files, rows = synthesize(role, raw, expected)
    rows[0]["detail"]["pid"] = 23
    for name, data in raw.items():
        f.put(evidence / "seed" / name, data)
    for name, data in files.items():
        f.put(evidence / "raw" / name, data)
    trace = b"".join(f.encode(row).replace(b"\n", b"") + b"\n" for row in rows)
    f.put(evidence / "raw" / f.TRACE, trace)
    for stage, pid, begin, end in (("probe", 22, 100, 200), ("window", 23, 300, 600)):
        spec = specs[stage]
        proc = {
            "origin": "model-proc",
            "pid": pid,
            "ppid": 21,
            "ticks": pid,
            "argv": spec["argv"],
            "cwd": spec["cwd"],
            "elf": intent["engine"],
            "sha256": p.ELF,
            "env": spec["env"],
        }
        place = evidence / stage
        p.write(
            place / "invocation.json",
            {
                "pid": pid,
                "spec": spec,
                "proc": proc,
                "exit": 0,
                "issue": None,
                "boot": intent["boot"],
                "begin_ns": begin,
                "end_ns": end,
            },
        )
        f.put(place / "engine.log", f.BANNER + b"\n")
        f.put(place / "stdout.log", (str(profile) + "\n").encode() if stage == "probe" else b"")
        f.put(place / "stderr.log", b"")
    p.write(evidence / "seed/installed.json", {"pid": 22, "profile": str(profile), "ns": 250})
    p.write(evidence / "post.json", {"pid": 23, "profile": str(profile), "ns": 650})
    for stage, stamp in zip((*f.MARKS, f.POST_SCREEN), (310, 350, 400, 480), strict=True):
        frame = stage + "-01"
        folder = evidence / "x11"
        label = "world" if stage == f.POST_SCREEN else f.SCREENS[stage]
        picture = f"world-{expected['snapshot_projection']['coins']}" if label == "world" else label
        png = frame_png(picture)
        f.put(folder / (frame + ".png"), png)
        f.put(folder / (frame + ".txt"), (FRAME_TEXT[picture] + "\n").encode())
        boundary = {}
        if stage == f.POST_SCREEN:
            boundary = {"continue_seen_ns": 465, "continue_sha256": p.sha(trace.splitlines()[-1])}
        p.write(
            folder / (stage + ".json"),
            {
                "pid": 23,
                "xid": "4242",
                "label": label,
                "capture_ns": stamp - 1,
                "monotonic_ns": stamp,
                "png": frame + ".png",
                "png_sha256": p.sha(png),
                "size": [640, 360],
            }
            | boundary,
        )
        if stage == f.POST_SCREEN:
            continue
        f.put(evidence / "marks" / (stage + ".cfg"), f.SETTINGS)
        p.write(evidence / "marks" / (stage + ".json"), {"pid": 23, "monotonic_ns": stamp + 1})
    for key, stamp in (("1", 330), ("Return", 450)):
        p.write(
            evidence / "x11" / ("key-" + key + ".json"),
            {
                "pid": 23,
                "xid": "4242",
                "monotonic_ns": stamp,
                "argv": ["xdotool", "key", "--clearmodifiers", key],
            },
        )
    p.write(
        evidence / "x11/close.json",
        {"pid": 23, "xid": "4242", "monotonic_ns": 500, "argv": ["wmctrl", "-i", "-c", hex(4242)]},
    )
    return raw


def mutate(run: Path, name: str) -> None:
    evidence = run / "evidence"
    window = evidence / "window/invocation.json"
    doc = f.sem.parse(window.read_bytes())
    if name == "foreign_pid":
        doc["proc"]["pid"] += 1
    elif name == "foreign_nonce":
        doc["proc"]["env"]["D2_433_NONCE"] = "7" * 32
    elif name == "foreign_argv":
        doc["proc"]["argv"].append("--headless")
    elif name == "model_relabelled_native":
        intent = run / "authority/intent.json"
        source = f.sem.parse(intent.read_bytes())
        intent.write_bytes(f.encode(source | {"mode": "native"}))
    elif name == "foreign_return":
        key = evidence / "x11/key-Return.json"
        key.write_bytes(key.read_bytes().replace(b'"Return"', b'"F8"'))
    elif name in (
        "truncated_png",
        "broken_idat",
        "tiny_png",
        "title_instead_of_world",
        "foreign_ocr",
        "old_gameplay_frame",
    ):
        folder = evidence / "x11"
        record = folder / "after-continue.json"
        hit = f.sem.parse(record.read_bytes())
        file = folder / hit["png"]
        png = file.read_bytes()
        if name == "truncated_png":
            png = png[:-1]
        elif name == "broken_idat":
            # Preserve a valid-looking IEND so the decoder must validate the body.
            pos = png.index(b"IDAT") + 5
            png = png[:pos] + bytes([png[pos] ^ 1]) + png[pos + 1 :]
        elif name == "tiny_png":
            tiny = io.BytesIO()
            Image.new("RGB", (1, 1)).save(tiny, format="PNG")
            png = tiny.getvalue()
            hit["size"] = [1, 1]
        else:
            picture = "world-41" if name == "old_gameplay_frame" else "title"
            png = frame_png(picture)
            if name != "foreign_ocr":
                file.with_suffix(".txt").write_text(FRAME_TEXT[picture] + "\n")
        file.write_bytes(png)
        hit["png_sha256"] = p.sha(png)
        record.write_bytes(f.encode(hit))
    elif name in ("foreign_post_xid", "early_frame", "foreign_continue_end"):
        record = evidence / "x11/after-continue.json"
        hit = f.sem.parse(record.read_bytes())
        if name == "foreign_post_xid":
            hit["xid"] = "4243"
        elif name == "early_frame":
            hit["capture_ns"] = 464
        else:
            hit["continue_sha256"] = "0" * 64
        record.write_bytes(f.encode(hit))
    elif name in ("foreign_primary", "foreign_backup"):
        leaf = f.SLOT if name.endswith("primary") else f.BACKUP
        (evidence / "raw" / leaf).write_bytes(b'{"coins":42}\n')
    elif name == "foreign_file":
        f.put(evidence / "raw/foreign.txt", b"unlisted model data")
    elif name == "wrong_choice":
        trace = evidence / "raw" / f.TRACE
        rows = [json.loads(line) for line in trace.read_bytes().splitlines()]
        rows[-1]["detail"]["chosen"]["path"] = f.sem.URI
        encoded = [json.dumps(row).encode() for row in rows]
        trace.write_bytes(b"\n".join(encoded) + b"\n")
        record = evidence / "x11/after-continue.json"
        hit = f.sem.parse(record.read_bytes())
        hit["continue_sha256"] = p.sha(encoded[-1])
        record.write_bytes(f.encode(hit))
    window.write_bytes(f.encode(doc))


def cli(
    run: Path, stock: Path, role: str, mode: str, intent: str, seal: str, ocr: Path
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-B",
            "-m",
            "tools.qa.compatibility.cold_continue.fresh",
            "--run",
            str(run),
            "--stock",
            str(stock),
            "--role",
            role,
            "--mode",
            mode,
            "--intent-sha",
            intent,
            "--seal-sha",
            seal,
        ],
        check=False,
        capture_output=True,
        text=True,
        cwd=p.HERE.parents[3],
        env=os.environ | {"PATH": f"{ocr}{os.pathsep}{os.environ.get('PATH', os.defpath)}"},
    )


CONTROLS = {
    "old_host_seal": "foreign fresh seal or changed raw",
    "foreign_pid": "foreign process PID, nonce, argv, cwd or ELF",
    "foreign_nonce": "foreign process PID, nonce, argv, cwd or ELF",
    "foreign_argv": "foreign process PID, nonce, argv, cwd or ELF",
    "foreign_role": "foreign intent or model offered as native",
    "foreign_primary": "foreign installed or post-wait farm-save.json",
    "foreign_backup": "foreign installed or post-wait farm-save.json.bak",
    "model_as_native": "foreign intent or model offered as native",
    "model_relabelled_native": "foreign process PID, nonce, argv, cwd or ELF",
    "foreign_file": "foreign evidence file",
    "foreign_return": "foreign key delivery",
    "truncated_png": "truncated or oversized X11 PNG",
    "broken_idat": "invalid X11 PNG",
    "tiny_png": "foreign X11 PNG dimensions",
    "title_instead_of_world": "foreign world screen content",
    "old_gameplay_frame": "foreign world screen content",
    "foreign_ocr": "foreign frame dimensions or OCR transcript",
    "foreign_post_xid": "foreign screenshot or window PID",
    "early_frame": "foreign input order",
    "foreign_continue_end": "foreign post-Continue trace or window dimensions",
    "wrong_choice": "Continue chose an unproven slot or buffer",
    "changed_raw": "foreign fresh seal or changed raw",
}


def strict_refusal(root: Path) -> p.JsonObject:
    work = root / "strict-model"
    work.mkdir()
    log = work / "engine.log"
    writer = (
        "from pathlib import Path; import sys; "
        "Path(sys.argv[2]).write_text('SCRIPT ERROR: synthetic strict refusal')"
    )
    argv = [sys.executable, "-B", "-c", writer, "--log-file", str(log)]
    env = runner.isolated_env(work / "profile")
    output = work / "output"
    result = runner.command_logs(argv, work, env, 5, output)
    row = json.loads((output / "invocation.json").read_bytes())
    p.need(
        result == 1
        and row["exit"] == 0
        and not row["accepted"]
        and (output / "engine.log").read_bytes().startswith(b"SCRIPT ERROR:"),
        "strict error in engine.log was admitted",
    )
    return {"direct_exit": 0, "accepted": False}


def run_models(root: Path, stock: Path, legacy: bytes | None = None) -> p.JsonObject:
    ocr = model_ocr(root)
    verdicts = {}
    for role in ROLES:
        run = root / role
        raw = model(run, stock, role)
        pins = f.seal_run(run, raw)
        result = cli(run, stock, role, "model", *pins, ocr)
        p.need(result.returncode == 0 and not result.stderr, result.stderr)
        moved = run.rename(root / ("downloaded-" + role))
        repeat = cli(moved, stock, role, "model", *pins, ocr)
        p.need(
            (repeat.returncode, repeat.stdout, repeat.stderr) == (0, result.stdout, ""),
            "external archive relocation changed the verdict",
        )
        doc = json.loads(result.stdout)
        verdicts[role] = {
            "native": doc["native"],
            "events": doc["result"]["events"],
            "chosen": doc["result"]["chosen"]["source"],
        }
    refusals = {}
    for name, reason in CONTROLS.items():
        run = root / name
        role = ROLES[1]
        raw = model(run, stock, role)
        if name != "changed_raw":
            mutate(run, name)
        if name == "foreign_file":
            authority = run / "authority"
            intent = p.digest(authority / "intent.json")
            evidence = run / "evidence"
            members = {
                file.relative_to(evidence).as_posix(): p.digest(file)
                for file in evidence.rglob("*")
                if file.is_file()
            }
            p.write(
                authority / "seal.json",
                {"scope": f.SEAL_SCOPE, "intent": intent, "files": members},
            )
            seal = p.digest(authority / "seal.json")
        else:
            intent, seal = f.seal_run(run, raw)
        if name == "old_host_seal":
            path = run / "authority/seal.json"
            path.write_bytes(
                legacy if legacy else f.encode({"lane": role + "/first", "early": "0" * 64})
            )
            seal = p.digest(path)
        if name == "changed_raw":
            (run / "evidence/window/stdout.log").write_bytes(b"late raw change")
        asked = ROLES[0] if name == "foreign_role" else role
        result = cli(
            run,
            stock,
            asked,
            "native" if name in ("model_as_native", "model_relabelled_native") else "model",
            intent,
            seal,
            ocr,
        )
        p.need(
            result.returncode == 2
            and not result.stdout
            and result.stderr == f"D2-04 fresh: {reason}\n",
            f"{name}: {result.stderr}",
        )
        refusals[name] = result.returncode
    return {
        "model": True,
        "roles": verdicts,
        "refusals": refusals,
        "old_seal_supplied": legacy is not None,
        "relocated_readbacks_match": True,
        "strict_engine_log_only": strict_refusal(root),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stock", type=Path, required=True)
    parser.add_argument("--legacy-seal", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="d204 fresh generated model ") as folder:
        result = run_models(
            Path(folder).resolve(),
            args.stock.resolve(strict=True),
            args.legacy_seal.read_bytes() if args.legacy_seal else None,
        )
    print(f.encode(result).decode(), end="")


if __name__ == "__main__":
    main()
