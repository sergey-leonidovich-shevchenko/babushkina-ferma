#!/usr/bin/env bash
set -euo pipefail
export PACKAGE
PACKAGE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
: "${BASE:?full SHA of the accepted reference}" "${CANDIDATE:?full SHA of the candidate}" \
  "${FARM_GODOT_BIN:?absolute path to verified Godot}" "${RUNNER_TEMP:?runner temporary directory}" \
  "${VPERF007_OUTPUT:?external evidence directory}"
[[ "${GITHUB_ACTIONS:-}" == true && "$(uname -s)" == Linux ]]
export REPO="$PWD" BASE CANDIDATE FARM_GODOT_BIN
export PYTHONPATH="$REPO" PYTHONDONTWRITEBYTECODE=1
export LIBGL_ALWAYS_SOFTWARE=1
export ENGINE_SHA256=32f8d7596c4b41185512b1c49d69f2da3be018fd784a53e349fa92a98a97bcde
printf '%s  %s\n' "$ENGINE_SHA256" "$FARM_GODOT_BIN" | sha256sum -c -
export ENGINE_VERSION
ENGINE_VERSION="$("$FARM_GODOT_BIN" --version)"
[[ "$(git rev-parse HEAD)" == "$CANDIDATE" ]]
[[ -z "$(git status --porcelain --untracked-files=all)" ]]
git merge-base --is-ancestor "$BASE" "$CANDIDATE"
[[ "$BASE" != "$CANDIDATE" ]]
export EVIDENCE="$VPERF007_OUTPUT"
[[ "$EVIDENCE" == "$RUNNER_TEMP/"* ]]
mkdir "$EVIDENCE"
printf 'VPERF-007 evidence %s\n' "$EVIDENCE"
{
  printf 'base=%s tree=%s\n' "$BASE" "$(git rev-parse "$BASE^{tree}")"
  printf 'candidate=%s tree=%s\n' "$CANDIDATE" "$(git rev-parse "$CANDIDATE^{tree}")"
  printf 'runner=%s attempt=%s\n' "$GITHUB_RUN_ID" "$GITHUB_RUN_ATTEMPT"
  printf 'engine=%s sha256=%s\n' "$ENGINE_VERSION" "$ENGINE_SHA256"
  dpkg-query -W xvfb openbox libgl1-mesa-dri libglx-mesa0
  git ls-tree -r "$CANDIDATE" -- "${PACKAGE#"$REPO/"}"
} > "$EVIDENCE/runner.txt"
preview=tools.qa.performance.hot_path.storage.packet
route=tools.qa.performance.hot_path.route_commands
python -m "$preview" preflight \
  --repo "$REPO" --baseline "$BASE" --candidate "$CANDIDATE" \
  > "$EVIDENCE/preview-preflight.json"

x11() {
  local name="$1"
  shift
  WM_LOG="$EVIDENCE/$name-wm.log" xvfb-run -a -s '-screen 0 1280x720x24' \
    bash -euo pipefail -c '
      openbox --sm-disable > "$WM_LOG" 2>&1 &
      wm=$!
      trap "kill $wm 2>/dev/null || true" EXIT
      "$@"
    ' _ "$@"
}
x11 preview python -m "$preview" collect \
  --repo "$REPO" --baseline "$BASE" --candidate "$CANDIDATE" \
  --output "$EVIDENCE/preview" --engine "$FARM_GODOT_BIN" \
  --engine-sha256 "$ENGINE_SHA256" --engine-version "$ENGINE_VERSION" \
  > "$EVIDENCE/preview-summary.json"
foliage="$PACKAGE/foliage"
scratch="$(mktemp -d "$RUNNER_TEMP/vperf-007-foliage.XXXXXX")"
project="$scratch/project"
target="$EVIDENCE/foliage"
profile="Codex-VPERF-007-foliage-$(basename "$scratch")"
mkdir -p "$target" "$scratch/import-data" "$scratch/run-data" \
  "$scratch/config" "$scratch/cache"
python -m tools.qa.performance.hot_path.project_export "$REPO" "$CANDIDATE" "$project"
python -m tools.qa.performance.hot_path.foliage.instrument "$project"
fixture="$project/tools/qa/foliage_hot_path"
mkdir -p "$fixture"
cp "$foliage/probe/capture.gd.in" "$fixture/capture.gd"
atlas="$project/assets/game/environment/village_ambient_atlas_v1.png"
cp "$atlas" "$fixture/atlas_copy.png"
{
  printf 'head=%s tree=%s profile=%s window=1152x648\n' \
    "$CANDIDATE" "$(git rev-parse "$CANDIDATE^{tree}")" "$profile"
  printf 'engine=%s sha256=%s runner=%s attempt=%s\n' \
    "$ENGINE_VERSION" "$ENGINE_SHA256" "$GITHUB_RUN_ID" "$GITHUB_RUN_ATTEMPT"
  sha256sum "$foliage/instrument.py" "$fixture/capture.gd" \
    "$project/scripts/presentation/foliage_wind_batch.gd" "$atlas" "$fixture/atlas_copy.png"
} > "$target/inputs.txt"
printf '[application]\nconfig/use_custom_user_dir=true\nconfig/custom_user_dir_name="%s"\n' \
  "$profile-import" > "$project/override.cfg"
env XDG_DATA_HOME="$scratch/import-data" XDG_CONFIG_HOME="$scratch/config" \
  XDG_CACHE_HOME="$scratch/cache" "$FARM_GODOT_BIN" \
  --headless --path "$project" --editor --import > "$target/import.log" 2>&1
printf '[application]\nconfig/use_custom_user_dir=true\nconfig/custom_user_dir_name="%s"\n' \
  "$profile" > "$project/override.cfg"
command=(env "XDG_DATA_HOME=$scratch/run-data" "XDG_CONFIG_HOME=$scratch/config" \
  "XDG_CACHE_HOME=$scratch/cache" timeout 60s "$FARM_GODOT_BIN" --path "$project" \
  --display-driver x11 --rendering-method gl_compatibility \
  --script res://tools/qa/foliage_hot_path/capture.gd -- \
  "--source=$CANDIDATE" "--profile=$profile" "--output=$target/raw")
printf '%q ' "${command[@]}" > "$target/command.txt"
printf '\n' >> "$target/command.txt"
x11 foliage "${command[@]}" > "$target/launch.log" 2>&1
python -m tools.qa.performance.hot_path.foliage.read_trace "$target/raw/foliage-counters.json" \
  --expected-head "$CANDIDATE" > "$target/summary.json"
sha256sum "$target/raw/foliage-counters.json" "$target/"*.txt "$target/"*.log \
  "$target/summary.json" "$EVIDENCE/foliage-wm.log" > "$target/files.sha256"

x11 route python -m "$route" collect "$EVIDENCE/route" \
  | tee "$EVIDENCE/route-collection.log"
python -m "$route" verify "$EVIDENCE/route"
