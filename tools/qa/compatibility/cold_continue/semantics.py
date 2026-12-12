"""D2-433 semantic checks with independently supplied fresh role inputs."""

import json
import math
import re
from pathlib import Path
from typing import Any

from tools.qa.compatibility.cold_continue import projection as p
from tools.qa.compatibility.cold_continue.projection import need, sha

SLOT = "farm-save.json"
BACKUP = SLOT + ".bak"
TRACE = "d2-433-events.jsonl"
SETTINGS = "240cb111c98bc58062b9c5adb070bef036707aa07e3f1cf079375ee61dd7aa80"


def pairs(entries: list[tuple[str, Any]]) -> p.JsonObject:
    obj = dict(entries)
    need(len(obj) == len(entries), "duplicate JSON key")
    return obj


def parse(raw: str | bytes) -> Any:
    return json.loads(raw, object_pairs_hook=pairs)


def encode(doc: object) -> bytes:
    return (json.dumps(doc, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n").encode()


def read(root: Path, name: str) -> bytes:
    path = root / name
    need(
        root.is_dir() and not root.is_symlink() and path.is_file() and not path.is_symlink(),
        f"missing or redirected {name}",
    )
    with path.open("rb") as stream:
        raw = stream.read(4_000_001)
    need(len(raw) <= 4_000_000, f"oversized {name}")
    return raw


def valid_object_id(value: object, *, ref_counted: bool) -> bool:
    if not isinstance(value, str):
        return False
    if ref_counted:
        return (
            re.fullmatch(r"-[1-9][0-9]{0,18}", value) is not None
            and -(1 << 63) + (1 << 24) <= int(value) < 0
        )
    return re.fullmatch(r"[1-9][0-9]{0,18}", value) is not None and int(value) < 1 << 63


URI = "user://" + SLOT
FLOW = ("read", "apply-start", "apply-end")
STARTER_FEED = 4
STATES = {
    "title",
    "language_screen",
    "focus",
    "slot",
    "coins",
    "location",
    "player",
    "day",
    "hp",
    "energy",
    "counts",
    "slots",
    "hotbar",
    "equipment",
    "storage",
    "qualities",
    "contracts",
}


def raw_name(index: int) -> str:
    return f"d2-433-read-{index:02d}.json"


def check_states(rows: list[p.JsonObject], api: p.JsonObject) -> None:
    first = rows[0]
    owner, viewport = first["owner"], first["viewport"]
    valid = api["valid_object_id"]
    need(
        owner != viewport
        and valid(owner, ref_counted=False)
        and valid(viewport, ref_counted=False),
        "foreign owner or Viewport ID",
    )
    event = rows[1]["id"]
    need(first["id"] == "" and valid(event, ref_counted=True), "invalid signed Enter ID")
    prior = 0
    for index, row in enumerate(rows, 1):
        state = row["state"]
        need(
            type(row["seq"]) is int
            and row["seq"] == index
            and type(row["us"]) is int
            and row["us"] >= prior
            and (row["owner"], row["viewport"]) == (owner, viewport)
            and row["id"] == (event if index > 1 else ""),
            "foreign event ID, sequence or owner",
        )
        need(
            set(state) == STATES
            and state["focus"] is True
            and state["language_screen"] is False
            and state["title"] is (index != len(rows))
            and (state["slot"] is None or type(state["slot"]) is int)
            and all(type(state[key]) is int for key in ("coins", "day", "hp", "energy"))
            and isinstance(state["location"], str)
            and isinstance(state["player"], list)
            and len(state["player"]) == 2
            and all(
                type(value) in (int, float) and math.isfinite(value) for value in state["player"]
            )
            and all(
                isinstance(state[key], dict)
                for key in ("counts", "equipment", "storage", "qualities", "contracts")
            )
            and all(type(count) is int and count >= 0 for count in state["counts"].values())
            and all(
                isinstance(state[key], list) and all(isinstance(v, str) for v in state[key])
                for key in ("slots", "hotbar")
            )
            and len(state["hotbar"]) == 10
            and set(state["contracts"]) == {"day", "completed", "statuses"},
            "foreign state projection or title context",
        )
        prior = row["us"]


def check_applied(state: p.JsonObject, expected: p.JsonObject, document: p.JsonObject) -> None:
    positive_counts = {key: amount for key, amount in state["counts"].items() if amount > 0}
    need(
        state["slot"] == 1
        and state["coins"] == expected["coins"]
        and positive_counts == expected["counts"] | {"animal_feed": STARTER_FEED}
        and encode(state["contracts"]) == encode(expected["contracts"])
        and state["slots"][: len(document["slots"])] == document["slots"]
        and state["hotbar"] == document["hotbar"]
        and state["storage"] == {}
        and state["qualities"] == {}
        and all(
            state[key] == document[key] for key in ("location", "day", "hp", "energy", "player")
        ),
        "post-Apply slot or balances differ",
    )


def verify_attempt(
    group: list[p.JsonObject],
    archive: Path,
    api: p.JsonObject,
    initial: dict[str, bytes],
    expected: p.JsonObject,
    number: int,
    before: p.JsonObject,
) -> p.JsonObject:
    start, read, entering, leaving = group
    path = expected["path"]
    source = "primary" if number == 1 else "fallback"
    relative = path.removeprefix("user://")
    data = api["read"](archive, raw_name(number))
    expected_raw = {"name": raw_name(number), "size": len(data), "sha256": sha(data)}
    need(
        start["detail"] == {"path": path} and read["detail"]["path"] == path,
        "foreign attempt or read path",
    )
    need(
        read["detail"] == {"path": path, "opened": True, "parsed": True, "raw": expected_raw}
        and data == initial[relative]
        and sha(data) == expected["sha256"],
        "foreign Continue bytes or recorded read metadata",
    )
    apply = {"path": path, "source": source}
    need(
        entering["detail"] == apply
        and leaving["detail"] == apply | {"accepted": expected["apply_accepted"]}
        and leaving["detail"]["accepted"] is expected["apply_accepted"],
        "JSON parse and Apply verdict differ",
    )
    need(
        all(encode(row["state"]) == encode(before) for row in group[:3]),
        "state changed before Apply",
    )
    if not expected["apply_accepted"]:
        need(encode(entering["state"]) == encode(leaving["state"]), "rejected Apply changed state")
    return {
        "path": path,
        "source": source,
        "raw": expected_raw,
        "parsed": True,
        "apply_entered": True,
        "apply_accepted": expected["apply_accepted"],
    }


def check(
    archive: Path,
    role: str,
    digest: str,
    capture: str,
    initial: dict[str, bytes],
    expected: p.JsonObject,
) -> p.JsonObject:
    api: p.JsonObject = {"read": read, "parse": parse, "valid_object_id": valid_object_id}
    attempts = expected["attempts"]
    trace_bytes = api["read"](archive, TRACE)
    need(sha(trace_bytes) == digest, "external trace SHA differs")
    rows = [api["parse"](line) for line in trace_bytes.splitlines()]
    need(
        not any(row["phase"] == "read" and row["detail"].get("short_read") is True for row in rows),
        "short Continue read",
    )
    phases = ["origin", "title-key", "continue-request", "primary-attempt", *FLOW]
    if len(attempts) == 2:
        phases.extend(("fallback-attempt", *FLOW))
    phases.append("continue-end")
    need([row["phase"] for row in rows] == phases, "wrong Continue/Apply/fallback sequence")
    names = {raw_name(idx) for idx in range(1, len(attempts) + 1)}
    need(
        {p.name for p in archive.iterdir()} == set(initial) | names | {TRACE},
        "unexpected archived slot or read files",
    )
    for name, raw in initial.items():
        need(api["read"](archive, name) == raw, f"foreign archived role bytes: {name}")
    check_states(rows, api)
    origin, key, request = (row["detail"] for row in rows[:3])
    nonce = origin["nonce"]
    need(
        isinstance(nonce, str)
        and re.fullmatch(r"[0-9a-f]{32}", nonce)
        and type(origin["pid"]) is int
        and origin["pid"] > 0
        and origin
        == {
            "capture": capture,
            "role": role,
            "pid": origin["pid"],
            "profile": f"Codex-D2-433-{role}-{nonce}",
            "nonce": nonce,
            "backup_present": BACKUP in initial,
            "settings_sha256": SETTINGS,
        }
        and origin["backup_present"] is (BACKUP in initial),
        "foreign role, profile or capture scope",
    )
    need(
        key == {"key": "Enter", "pressed": True, "echo": False}
        and key["pressed"] is True
        and key["echo"] is False
        and request
        == {"path": URI, "backup_present": BACKUP in initial, "settings_sha256": SETTINGS}
        and request["backup_present"] is (BACKUP in initial),
        "Continue outside the delivered Enter or source profile",
    )
    before = rows[2]["state"]
    need(
        all(encode(row["state"]) == encode(before) for row in rows[:2]),
        "state changed before Continue",
    )
    observed = [
        verify_attempt(
            rows[3 + index * 4 : 7 + index * 4], archive, api, initial, item, index + 1, before
        )
        for index, item in enumerate(attempts)
    ]
    chosen = {name: observed[-1][name] for name in ("path", "source", "raw")}
    final = rows[-1]
    need(
        final["detail"] == {"path": URI, "accepted": True, "chosen": chosen}
        and final["detail"]["accepted"] is True
        and chosen["path"] == expected["chosen_path"]
        and chosen["raw"]["sha256"] == expected["chosen_sha256"],
        "Continue chose an unproven slot or buffer",
    )
    document = api["parse"](initial[chosen["path"].removeprefix("user://")])
    for row in (rows[-2], final):
        check_applied(row["state"], expected["snapshot_projection"], document)
    need(
        encode(rows[-2]["state"] | {"title": False}) == encode(final["state"]),
        "state drift after successful Apply",
    )
    return {
        "task": "D2-433",
        "role": role,
        "native": False,
        "capture": capture,
        "events": len(rows),
        "trace_sha256": digest,
        "attempts": observed,
        "chosen": chosen,
        "slot": final["state"]["slot"],
        "post_apply": expected["snapshot_projection"]
        | {"counts": expected["snapshot_projection"]["counts"] | {"animal_feed": STARTER_FEED}},
        "primary_rejection_unchanged": len(attempts) == 2,
    }
