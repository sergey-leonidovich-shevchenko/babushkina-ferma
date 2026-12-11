"""Exact source and bounded materialization for the fresh D2-04 launch."""

import base64
import hashlib
import json
import os
import shutil
import stat
import subprocess
import tarfile
from pathlib import Path
from typing import Any

JsonObject = dict[str, Any]
Inventory = dict[Path, tuple[int, str, int]]

HERE = Path(__file__).resolve().parent
HEAD = "4b6ce2a66a7df08c136748b17408c5675783409d"
BASE = "7f58b5e11f87ddc793e8677765c3ce8826431fda"
TREE = "6808d19b75eb9865ad9ccc667e39dd2d8d4cdfad"
PLAN = "08b2a4584071269ccbf7b456854f7a6c89633cc934ab84dc43fcd3744449bd85"
PATCH = "418467108d3009a7fb4f7a053c84bad9a865c587f0f64386076b3bc1856a907b"
PATCH_FILE = HERE / "observer.patch.b64"
ELF = "32f8d7596c4b41185512b1c49d69f2da3be018fd784a53e349fa92a98a97bcde"
ROLES = ("legacy_core", "invalid_primary_with_backup")
SPACE = 10_717_134_848


def need(ok: object, reason: str) -> None:
    if not ok:
        raise ValueError(reason)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write(path: Path, data: object) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with path.open("x") as stream:
        json.dump(data, stream, indent=2, sort_keys=True, ensure_ascii=False)
        stream.write("\n")


def reference() -> JsonObject:
    path = HERE / "plan.json"
    raw = path.read_bytes()
    data: object = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("invalid plan object")
    need(
        sha(raw) == PLAN
        and (data["head"], data["base_tree"], data["tree"], data["elf_sha256"])
        == (HEAD, BASE, TREE, ELF)
        and data["space"]["estimated_free_before_runtime"] == SPACE,
        "foreign accepted D2-434 plan",
    )
    return data


def git(repo: Path, *args: str, data: bytes | None = None) -> bytes:
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_NO_LAZY_FETCH="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    return subprocess.check_output(
        ["git", "--no-replace-objects", "-C", str(repo), *args], env=env, input=data
    )


def inventory(objects: Path) -> Inventory:
    raw = git(objects, "ls-tree", "-rlz", "--full-tree", TREE)
    spec = reference()["git_inventory"]
    need(
        sha(raw) == spec["sha256"] and raw.count(b"\0") == spec["listed_paths"],
        "foreign overlay inventory",
    )
    entries = {}
    for line in raw[:-1].split(b"\0"):
        record, token = line.split(b"\t", 1)
        mode, kind, oid, size = record.split()
        rel = Path(os.fsdecode(token))
        need(
            kind == b"blob"
            and mode in {b"100644", b"100755"}
            and not rel.is_absolute()
            and not any(part in ("..", ".git", ".godot") for part in rel.parts),
            "foreign archive path or mode",
        )
        entries[rel] = (int(mode, 8) & 0o777, oid.decode(), int(size))
    return entries


def observer_patch() -> bytes:
    raw = base64.b64decode(b"".join(PATCH_FILE.read_bytes().splitlines()), validate=True)
    need(sha(raw) == PATCH, "foreign accepted observer patch")
    return raw


def exact_index(stock: Path, objects: Path) -> Inventory:
    need(
        git(stock, "rev-parse", f"{HEAD}^{{tree}}").decode().strip() == BASE,
        "foreign upstream head/tree",
    )
    patch = observer_patch()
    objects.mkdir(mode=0o700)
    git(objects, "init", "--bare", "--template=", "-q")
    (objects / "objects/info/alternates").write_bytes(
        git(stock, "rev-parse", "--path-format=absolute", "--git-path", "objects")
    )
    git(objects, "read-tree", BASE)
    git(objects, "apply", "--cached", "--check", "-", data=patch)
    git(objects, "apply", "--cached", "-", data=patch)
    need(git(objects, "write-tree").decode().strip() == TREE, "patch did not rebuild exact QA tree")
    return inventory(objects)


def gate(volume: Path, evidence: Path, stage: str, minimum: int) -> None:
    v = os.statvfs(volume)
    free = v.f_bavail * v.f_frsize
    write(
        evidence / f"{stage}.space.json",
        {"free_bytes": free, "minimum": minimum, "free_inodes": v.f_favail},
    )
    need(free >= minimum, f"{stage} needs {minimum} bytes, observed {free}")


def stream(objects: Path, destination: Path, entries: Inventory) -> None:
    destination.mkdir(mode=0o700)
    with subprocess.Popen(
        [
            "git",
            "--no-replace-objects",
            "-C",
            str(objects),
            "-c",
            "tar.umask=0022",
            "archive",
            "--format=tar",
            TREE,
        ],
        stdout=subprocess.PIPE,
        env={key: value for key, value in os.environ.items() if not key.startswith("GIT_")},
    ) as child:
        try:
            with tarfile.open(fileobj=child.stdout, mode="r|") as archive:
                seen = set()
                for item in archive:
                    rel = Path(item.name)
                    need(not rel.is_absolute() and ".." not in rel.parts, "unsafe archive path")
                    path = destination / rel
                    if item.isdir():
                        path.mkdir(mode=0o755, parents=True, exist_ok=True)
                        continue
                    need(
                        item.isfile() and rel in entries and rel not in seen,
                        "foreign archive member",
                    )
                    mode, oid, size = entries[rel]
                    need(
                        size == item.size and mode == item.mode & 0o777, "archive metadata differs"
                    )
                    path.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
                    blob = hashlib.sha1(f"blob {size}\0".encode(), usedforsecurity=False)
                    extracted = archive.extractfile(item)
                    if extracted is None:
                        raise ValueError("missing Git archive member stream")
                    with path.open("xb") as output, extracted as source:
                        for chunk in iter(lambda: source.read(1024 * 1024), b""):
                            output.write(chunk)
                            blob.update(chunk)
                    path.chmod(mode)
                    need(
                        blob.hexdigest() == oid and stat.S_IMODE(path.stat().st_mode) == mode,
                        "runtime bytes or mode differ",
                    )
                    seen.add(rel)
                need(seen == set(entries), "incomplete runtime")
            need(child.wait(timeout=30) == 0, "Git archive failed")
        finally:
            if child.poll() is None:
                child.terminate()
                child.wait(timeout=20)


def cleanup(path: Path, owner: Path) -> None:
    st = path.lstat()
    need(
        path.parent == owner
        and path == path.resolve()
        and stat.S_ISDIR(st.st_mode)
        and st.st_uid == os.getuid(),
        "foreign runtime refused for cleanup",
    )
    shutil.rmtree(path)
