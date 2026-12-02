"""Собирает Git-манифест Native из двух проверенных исходных ZIP без перекодирования."""

from __future__ import annotations

import argparse
import hashlib
import json
from io import BytesIO
from pathlib import Path
from typing import Any
from zipfile import ZipFile

from PIL import Image

from tools.qa.world.lighting import contract as shared
from tools.qa.world.lighting.water_gate import controls

ARCHIVES = {
    "daycycle": (
        15500896425,
        135207727,
        "b51678f7346edce6f1de3f941cc1d9b89873acedadaf2c84a2018924d1ab3bb7",
    ),
    "quality": (
        15499282820,
        173939579,
        "9bfa8b4dfe5c4ffccd8965d7c7064589fe0b25be7c450e85ac9cd7488e677561",
    ),
}


def freeze(suite: str, path: Path) -> dict[str, Any]:
    artifact, size, digest = ARCHIVES[suite]
    with path.open("rb") as source:
        controls.need(
            path.stat().st_size == size
            and hashlib.file_digest(source, "sha256").hexdigest() == digest,
            "original Native artifact differs",
        )
        source.seek(0)
        with ZipFile(source) as archive:
            manifest = json.loads(archive.read("evidence/source.json"))
            variant = manifest["variants"]["candidate"]
            controls.need(
                manifest["head"] == variant["commit"] == controls.REF_HEAD
                and variant["tree"] == controls.REF_TREE
                and manifest["complete"],
                "original Native Git source differs",
            )

            def read(name: str) -> bytes:
                raw = archive.read("evidence/" + name)
                controls.need(
                    shared.digest(raw) == manifest["artifacts"][name],
                    "original Native member differs: " + name,
                )
                return raw

            widths = {}
            mode = "legacy" if suite == "daycycle" else "standard"
            for width in shared.WIDTHS:
                prefix = f"candidate/{width}/"
                capture = json.loads(read(prefix + "capture.json"))
                info = controls.capture_identity(capture)
                rows = {}
                for name in controls.SUITES[suite]:
                    row = capture["frames"][name + "-" + mode]
                    controls.need(
                        row["before"]["geometry"]["location"] == "overworld",
                        "pinned Native row is not overworld",
                    )
                    rgba = {}
                    for role, filename in controls.roles(row).items():
                        with Image.open(BytesIO(read(prefix + filename))) as image:
                            controls.need(
                                image.format == "PNG" and list(image.size) == info["size"],
                                "pinned Native PNG format or size differs",
                            )
                            rgba[role] = controls.rgba_digest(image.convert("RGBA"))
                    rows[name] = {"state": controls.state_digest(row), "rgba": rgba}
                widths[str(width)] = {"capture": info, "frames": rows}
    return {"artifact": artifact, "size": size, "sha256": digest, "widths": widths}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("calendar", type=Path)
    parser.add_argument("quality", type=Path)
    options = parser.parse_args()
    print(
        json.dumps(
            {
                "schema": 1,
                "head": controls.REF_HEAD,
                "tree": controls.REF_TREE,
                "suites": {
                    "daycycle": freeze("daycycle", options.calendar),
                    "quality": freeze("quality", options.quality),
                },
            },
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
