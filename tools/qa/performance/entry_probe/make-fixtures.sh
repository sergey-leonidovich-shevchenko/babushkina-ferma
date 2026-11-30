#!/usr/bin/env bash
set -euo pipefail
[[ "$(uname -s)" == Linux && "${GITHUB_ACTIONS:-}" == true ]]
: "${BASE:?full Git SHA for the frozen QA saves}" "${FARM_GODOT_BIN:?verified absolute Godot binary}"
: "${FIXTURES:?new absolute output directory}"
export REPO
REPO="$PWD"
[[ "$FIXTURES" = /* && "$FIXTURES" != "$REPO" && "$FIXTURES" != "$REPO/"* ]]
printf '%s  %s\n' 32f8d7596c4b41185512b1c49d69f2da3be018fd784a53e349fa92a98a97bcde "$FARM_GODOT_BIN" | sha256sum -c -
mkdir "$FIXTURES"
scratch="$(mktemp -d)"
trap 'rm -rf -- "$scratch"' EXIT
export QA_PROJECT="$scratch/project"
revision_tree="$(git --no-replace-objects rev-parse "$BASE^{tree}")"
PYTHONPATH="$REPO" PYTHONDONTWRITEBYTECODE=1 python - "$BASE" <<'PY'
import os
import sys
from pathlib import Path

from tools.qa.performance.entry_probe.run_case import extract
extract(Path(os.environ["REPO"]), sys.argv[1], Path(os.environ["QA_PROJECT"]))
PY

mkdir "$scratch/import-data" "$scratch/import-config" "$scratch/import-cache"
env XDG_DATA_HOME="$scratch/import-data" XDG_CONFIG_HOME="$scratch/import-config" \
  XDG_CACHE_HOME="$scratch/import-cache" timeout 600s "$FARM_GODOT_BIN" \
  --headless --editor --import --path "$QA_PROJECT" > "$FIXTURES/import.log" 2>&1
if grep -m 1 'SCRIPT ERROR:' "$FIXTURES/import.log" >&2; then
  exit 1
fi

for fixture_case in village cabinet; do
  identifier="$(python -c 'import uuid; print(uuid.uuid4().hex)')"
  profile="Codex-VPERF-008-save-$identifier"
  target="$FIXTURES/$fixture_case"
  stage="$scratch/$fixture_case"
  mkdir -p "$target" "$stage/data" "$stage/config" "$stage/cache"
  printf '[application]\nconfig/use_custom_user_dir=true\nconfig/custom_user_dir_name="%s"\n' \
    "$profile" > "$QA_PROJECT/override.cfg"
  env XDG_DATA_HOME="$stage/data" XDG_CONFIG_HOME="$stage/config" XDG_CACHE_HOME="$stage/cache" \
    timeout 60s "$FARM_GODOT_BIN" --headless --path "$QA_PROJECT" \
    --audio-driver Dummy --log-file "$target/engine.log" \
    --script res://tools/qa/performance/entry_probe/probe/make_save.gd -- \
    "--case=$fixture_case" "--fixture=$identifier" "--revision=$BASE" "--tree=$revision_tree" \
    > "$target/fixture.log" 2>&1
  if grep -m 1 'SCRIPT ERROR:' "$target/fixture.log" >&2; then
    exit 1
  fi
  cp "$stage/data/$profile/farm-save.json" "$stage/data/$profile/farm-settings.cfg" "$target/"
  python - "$target" <<'PY'
import hashlib
import json
import sys
from pathlib import Path

target = Path(sys.argv[1])
rows = [json.loads(line) for line in (target / "fixture.log").read_text().splitlines()
        if line.startswith("{")]
drafts = [row for row in rows if row.get("kind") == "qa-save-draft"]
assert len(drafts) == 1
save = drafts[0]
for name, digest in (("farm-save.json", "save_sha256"), ("farm-settings.cfg", "settings_sha256")):
    assert hashlib.sha256((target / name).read_bytes()).hexdigest() == save[digest]
(target / "fixture.json").write_text(json.dumps(save, ensure_ascii=False, indent=2) + "\n")
PY
done
