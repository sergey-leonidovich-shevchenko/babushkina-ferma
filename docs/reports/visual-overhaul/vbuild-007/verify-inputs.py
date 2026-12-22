"""Verify the published main inputs and the layered visual review."""

import argparse
import hashlib
import json
import re
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from PIL import Image, ImageChops
from render import checks

ROOT = Path(__file__).resolve().parent
BASE = "5595d8c98e9ddc005ad7d15acc932bc80e8caae5"
TREE = "d19496e5af69ef1627dba4b13b6204060ca657d1"
V3 = "docs/concepts/overworld-full-2026-11-29/v3/concept.png"
BUILDINGS = "scripts/systems/building_system.gd"
VISUAL = "scripts/systems/building_visual_system.gd"
MAP = "scripts/systems/village_map_data.gd"
INVENTORY = "docs/epics/visual-overhaul-2026-10/inventory.json"
HIVE = "assets/game/apiary/hive_1.tres"
HERO = "scripts/systems/hero_visual_system.gd"
SOURCE_TILES = {
    "stock-guild.png": "assets/game/buildings/exteriors/guild_hall.png",
    "stock-hero.png": "assets/game/characters/hero_v3/walk_master.png",
    "stock-hive-atlas.png": "assets/game/apiary/apiary_atlas_a.png",
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(repo, name):
    return (repo / name).read_text()


def verify(repo):
    head, tree = subprocess.check_output(
        ["git", "-C", repo, "rev-parse", "HEAD", "HEAD^{tree}"], text=True
    ).splitlines()
    assert (head, tree) == (BASE, TREE)
    layout = json.loads((ROOT / "layout.json").read_text())
    assert sha(repo / V3) == "f2b5e9f821882fcbffc05e84e06135d20834ff92f52d81402c6ca673ae6a5b27"
    with Image.open(repo / V3) as v3, Image.open(ROOT / "sources/v3-f04.png") as crop:
        exact = v3.crop(layout["reference"]["box"]).convert("RGB")
        assert (
            exact.size == crop.size
            and ImageChops.difference(exact, crop.convert("RGB")).getbbox() is None
        )
    for name, source in SOURCE_TILES.items():
        assert sha(ROOT / "sources" / name) == sha(repo / source)
    assert sha(repo / SOURCE_TILES["stock-guild.png"]) == (
        "16e91786f12c072ff5b5e2fb0a6d80f67acf8e8c2bd937b73495e7aa61fd63be"
    )
    v, m, b = (read(repo, p) for p in (VISUAL, MAP, BUILDINGS))
    assert '"guild_hall":{"visual_size":Vector2(408,408),"foundation_size":Vector2(360,144)}' in v
    assert "const BASE_CELL := 24" in v and "const DOOR_SIZE := Vector2(48,24)" in v
    assert re.search(r"GUILD_DOOR := Vector2\(1776,\s*480\)", m)
    assert '"door":VillageMapData.GUILD_DOOR,"interior":"guild_interior"' in b
    assert "Rect2(65, 130, 330, 352)" in read(repo, HIVE)
    assert "DRAW_SCALE := 0.32" in read(repo, HERO)
    entries = json.loads(read(repo, INVENTORY))["entries"]
    guild = next(v for v in entries if v["category"] == "buildings" and v["id"] == "guild_hall")
    assert [v["id"] for v in guild["relations"]] == ["overworld", "guild_interior"]
    assert not guild["ingredients"] and not guild["yields"]
    linked = [
        [v["category"], v["id"]]
        for v in entries
        if v["category"] in ("craft", "items")
        if any(
            p["id"] == "guild_hall" and p["category"] == "buildings" for p in v.get("relations", [])
        )
    ]
    plates = ROOT / "plates"
    assert json.loads((plates / "checks.json").read_text()) == json.loads(json.dumps(checks()))
    names = ("angles", "comparison-light", "comparison-dark", "overlap", "hive")
    sizes = {}
    for name in names:
        with Image.open(plates / f"{name}.png") as image:
            image.load()
            sizes[name] = image.size
    with zipfile.ZipFile(plates / "editable.ora") as archive:
        assert archive.namelist()[0] == "mimetype" and archive.testzip() is None
        assert archive.read("mimetype") == b"image/openraster"
        root = ET.fromstring(archive.read("stack.xml"))
        assert (root.get("w"), root.get("h")) == ("1152", "648")
        layers = root.findall("./stack/layer")
        assert len(layers) == 12 and all(x.get("src") in archive.namelist() for x in layers)
        assert len([x for x in layers if x.get("name", "").startswith("Фасад")]) == 3
    assets = (V3, MAP, VISUAL, BUILDINGS, INVENTORY, HIVE, HERO, *SOURCE_TILES.values())
    return {
        "head": head,
        "tree": tree,
        "inputs_sha256": {path: sha(repo / path) for path in assets},
        "inventory": {"id": guild["id"], "direct_items_and_craft": linked},
        "f04_exact_decoded_pixels": True,
        "output_sizes": sizes,
        "openraster_layers": len(layers),
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stock_checkout", type=Path)
    print(json.dumps(verify(cli.parse_args().stock_checkout), ensure_ascii=False, indent=2))
