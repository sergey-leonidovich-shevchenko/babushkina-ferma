"""Shared immutable controls for the water-only diagnostic."""

import hashlib
import json
from pathlib import Path
from typing import Any, TypeAlias

JsonObject: TypeAlias = dict[str, Any]

HERE = Path(__file__).resolve().parent


def require(condition: object, message: str) -> None:
    if not condition:
        raise ValueError(message)


def planned_rows(pins: JsonObject) -> list[JsonObject]:
    raw = HERE.joinpath("expected-plan.json").read_bytes()
    require(
        hashlib.sha256(raw).hexdigest() == pins["expected_plan_sha256"],
        "pinned plan SHA differs",
    )
    result: list[JsonObject] = json.loads(raw)
    names = {
        f"{label}-{suite}-{mode}"
        for label in pins["runtime"]
        for suite in pins["reference"]
        for mode in ("native", "full")
    }
    require(
        len(result) == len(names) and {row["name"] for row in result} == names,
        "pinned plan cases differ",
    )
    return result
