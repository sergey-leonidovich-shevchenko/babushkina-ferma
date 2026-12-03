#!/bin/zsh
set -e

repo_root="$(python3 "${0:A:h:h}/run.py" --root)"
cd "$repo_root"

## Считает только исполняемые строки, чтобы русская документация не расходовала архитектурный лимит.
check_limit() {
	local file_path="$1"
	local limit="$2"
	local lines
	lines="$(awk 'NF && $0 !~ /^[[:space:]]*#/ { count += 1 } END { print count + 0 }' "$file_path")"
	if (( lines > limit )); then
		print -u2 -- "Architecture limit exceeded: $file_path has $lines lines (max $limit)"
		exit 1
	fi
}

check_limit scripts/game.gd 1100
check_limit scripts/game_core.gd 750
check_limit scripts/game_renderer.gd 450
check_limit scripts/game_context.gd 350
check_limit scripts/systems/level_editor_system.gd 420
check_limit scripts/editor/level_editor_document_store.gd 180
for module in scripts/core/**/*.gd; do
	check_limit "$module" 260
done
for module in scripts/presentation/**/*.gd; do
	check_limit "$module" 180
done
for suite in tests/suites/**/*_suite.gd; do
	check_limit "$suite" 350
done

python3 tools/run.py planning.bump_version --check
python3 tools/run.py quality.tool_layout
python3 tools/run.py quality.test_tool_layout
python3 tools/run.py quality.test_quality
python3 tools/run.py quality.test_index
python3 tools/run.py common.test_infrastructure
python3 tools/run.py common.test_history
python3 tools/run.py qa.art.test_current_paths
python3 tools/run.py assets.migration.test_scanner_history
python3 tools/run.py assets.migration.test_migration_fixture
python3 tools/run.py assets.alpha.test_processing_history
python3 tools/run.py assets.alpha.test_street_consumer
python3 tools/run.py qa.compatibility.test_compatibility_cli
python3 tools/run.py qa.performance.test_performance_context
python3 tools/run.py qa.performance.test_performance_layout
python3 tools/run.py qa.performance.test_surface_producers
python3 tools/run.py qa.camera.test_camera_context
python3 tools/run.py qa.camera.test_camera_layout
python3 tools/run.py qa.world.test_world_context
python3 tools/run.py qa.ground.test_ground_context
python3 tools/run.py qa.ground.test_ground_layout
python3 tools/run.py qa.ground.test_compiled_sources
python3 tools/run.py qa.ground.test_color_patch_sync
python3 tools/run.py qa.foliage.test_foliage_context
python3 tools/run.py qa.foliage.test_relocation_provenance
python3 tools/run.py qa.foliage.test_foliage_producers
python3 tools/run.py qa.world.test_source_inputs
python3 tools/run.py qa.world.test_world_source_history
python3 tools/run.py qa.world.test_world_producers
python3 tools/run.py assets.contracts.test_source_paths
python3 tools/run.py planning.test_task_batch

if rg -n '^func draw_' scripts/game.gd >/dev/null; then
	print -u2 -- "Rendering leaked back into scripts/game.gd"
	exit 1
fi

python3 tools/run.py quality.check_documentation
python3 tools/run.py quality.test_documentation
python3 tools/run.py assets.contracts.test_world_sprite_manifest
python3 tools/run.py assets.contracts.check_world_sprite_manifest
python3 tools/run.py qa.performance.test_optimization_audit
python3 tools/run.py qa.performance.test_storage_perf
python3 tools/run.py assets.contracts.test_sprite_cleanup
python3 tools/run.py assets.contracts.check_sprite_cleanup
python3 tools/run.py planning.project_backlog
python3 tools/run.py planning.test_project_backlog
python3 tools/run.py qa.world.test_water_audit
python3 tools/run.py planning.visual_backlog
python3 tools/run.py planning.test_visual_backlog
python3 tools/run.py qa.camera.test_visual_baseline
python3 tools/run.py qa.camera.visual_hardware verify >/dev/null
python3 tools/run.py qa.camera.test_visual_hardware
python3 tools/run.py qa.camera.visual_motion verify >/dev/null
python3 tools/run.py qa.camera.visual_motion verify-controls >/dev/null
python3 tools/run.py qa.camera.test_visual_motion
python3 tools/run.py qa.camera.visual_camera check
python3 tools/run.py qa.camera.test_visual_camera
python3 tools/run.py qa.camera.test_visual_static
python3 tools/run.py qa.camera.visual_coordinates verify
python3 tools/run.py qa.camera.test_visual_coordinates
python3 tools/run.py qa.camera.camera_quantization verify >/dev/null
python3 tools/run.py qa.camera.test_camera_quantization
python3 tools/run.py qa.camera.presentation_pose verify >/dev/null
python3 tools/run.py qa.camera.test_presentation_pose
python3 tools/run.py qa.camera.reference_zoom verify >/dev/null
python3 tools/run.py qa.camera.reference_zoom_perf verify >/dev/null
python3 tools/run.py qa.camera.test_reference_zoom
python3 tools/run.py qa.performance.test_perf_contract
python3 tools/run.py qa.performance.pass_cost.test_verify
python3 tools/run.py qa.performance.quality_profiles.test_verify
python3 tools/run.py qa.performance.quality_profiles.test_origin
python3 tools/run.py qa.performance.quality_profiles.test_admit
python3 tools/run.py qa.performance.quality_profiles.test_night
python3 tools/run.py qa.performance.texture_budget.test_evidence
python3 tools/run.py qa.performance.overdraw.test_verify
python3 tools/run.py qa.performance.decor_batching.test_verify
python3 tools/run.py qa.performance.decor_batching.test_native_verify
python3 tools/run.py qa.performance.decor_batching.test_archive
python3 tools/run.py qa.performance.hot_path.test_project_export
python3 tools/run.py qa.performance.hot_path.storage.test_read_trace
python3 tools/run.py qa.performance.hot_path.storage.test_diagnostics
python3 tools/run.py qa.performance.hot_path.foliage.test_trace
python3 tools/run.py qa.performance.entry_probe.test_entry_reader
python3 tools/run.py qa.performance.entry_probe.test_receipt
python3 tools/run.py qa.performance.entry_probe.test_matrix
python3 tools/run.py qa.performance.entry_probe.test_export
python3 tools/run.py qa.performance.entry_probe.test_standard_route
python3 tools/run.py qa.performance.perf_contract >/dev/null
python3 tools/run.py qa.performance.perf_contract --controls --output docs/reports/visual-overhaul/vperf-001/controls >/dev/null
python3 tools/run.py qa.world.render_order >/dev/null
python3 tools/run.py qa.world.test_render_order
python3 tools/run.py qa.foliage.grass_methods all >/dev/null
python3 tools/run.py qa.foliage.test_grass_methods
python3 tools/run.py qa.ground.ground_layers verify >/dev/null
python3 tools/run.py qa.ground.test_ground_layers
python3 tools/run.py qa.ground.meadow_verify >/dev/null
python3 tools/run.py qa.ground.test_meadow_ground
python3 tools/run.py qa.ground.ground_edge_verify >/dev/null
python3 tools/run.py qa.ground.test_ground_edge
python3 tools/run.py qa.ground.axial_road_verify >/dev/null
python3 tools/run.py qa.ground.test_axial_road
python3 tools/run.py qa.ground.road_network_verify >/dev/null
python3 tools/run.py qa.ground.test_road_network
python3 tools/run.py qa.ground.plaza_verify >/dev/null
python3 tools/run.py qa.ground.test_plaza_ground
python3 tools/run.py qa.ground.garden_verify >/dev/null
python3 tools/run.py qa.ground.test_garden_soil
python3 tools/run.py qa.ground.decoration_verify >/dev/null
python3 tools/run.py qa.ground.test_decoration_rules
python3 tools/run.py qa.ground.terrain_revision_verify >/dev/null
python3 tools/run.py qa.ground.test_terrain_revision
python3 tools/run.py qa.ground.ground_seasons_verify >/dev/null
python3 tools/run.py qa.ground.test_ground_seasons
python3 tools/run.py qa.world.object_command_verify >/dev/null
python3 tools/run.py qa.world.test_object_command
python3 tools/run.py qa.world.benches.village_bench_verify >/dev/null
python3 tools/run.py qa.world.benches.test_village_bench
python3 tools/run.py qa.world.street.village_street_verify >/dev/null
python3 tools/run.py qa.world.street.test_village_street
python3 tools/run.py qa.world.village_board_verify >/dev/null
python3 tools/run.py qa.world.test_village_board
python3 tools/run.py qa.world.village_trade_verify >/dev/null
python3 tools/run.py qa.world.test_village_trade
python3 tools/run.py qa.world.pilot_static_audit >/dev/null
python3 tools/run.py qa.world.pilot_static_verify >/dev/null
python3 tools/run.py qa.world.test_pilot_static
python3 tools/run.py qa.world.pilot_pass_verify >/dev/null
python3 tools/run.py qa.world.test_pilot_pass
python3 tools/run.py qa.world.post_motion_verify >/dev/null
python3 tools/run.py qa.world.test_post_motion
python3 tools/run.py qa.world.viewport.viewport_isolation_verify >/dev/null
python3 tools/run.py qa.world.viewport.test_viewport_isolation
python3 tools/run.py qa.foliage.plant_depth_verify >/dev/null
python3 tools/run.py qa.foliage.test_plant_depth
python3 tools/run.py qa.world.transient_save_verify >/dev/null
python3 tools/run.py qa.world.test_transient_save
python3 tools/run.py qa.foliage.foliage_root_verify >/dev/null
python3 tools/run.py qa.foliage.test_foliage_root
python3 tools/run.py qa.foliage.foliage_uv_verify >/dev/null
python3 tools/run.py qa.foliage.test_foliage_uv
python3 tools/run.py qa.foliage.foliage_wind_verify >/dev/null
python3 tools/run.py qa.foliage.test_foliage_wind
python3 tools/run.py qa.foliage.foliage_contact_verify >/dev/null
python3 tools/run.py qa.foliage.test_foliage_contact
python3 tools/run.py qa.foliage.foliage_speed_verify >/dev/null
python3 tools/run.py qa.foliage.test_foliage_speed
python3 tools/run.py qa.foliage.foliage_recovery_verify >/dev/null
python3 tools/run.py qa.foliage.test_foliage_recovery
python3 tools/run.py qa.world.shadow_inventory_verify >/dev/null
python3 tools/run.py qa.world.test_shadow_inventory
python3 tools/run.py qa.world.shadows.verify >/dev/null
python3 tools/run.py qa.world.shadows.test_contract
python3 tools/run.py qa.world.shadows.test_hook_context
python3 tools/run.py qa.world.shadows.test_readability
python3 tools/run.py qa.world.lighting.verify >/dev/null
python3 tools/run.py qa.world.lighting.test_contract
python3 tools/run.py qa.world.lighting.test_reader
python3 tools/run.py qa.world.lighting.comparison.verify >/dev/null
python3 tools/run.py qa.world.lighting.comparison.test_contract
python3 tools/run.py qa.world.lighting.comparison.test_reader
python3 tools/run.py qa.world.lighting.daycycle.test_contract
python3 tools/run.py qa.world.lighting.daycycle.test_reader
python3 tools/run.py qa.world.lighting.quality.test_contract
python3 tools/run.py qa.world.lighting.quality.test_reader
python3 tools/run.py qa.world.lighting.water_gate.test_controls
python3 tools/run.py qa.world.weather.test_contract
python3 tools/run.py qa.world.weather.test_reader
python3 tools/run.py qa.world.rollback.test_contract
python3 tools/run.py qa.world.rollback.test_reader
python3 tools/run.py qa.world.rollback.test_archive
python3 tools/run.py qa.world.village_fence_verify >/dev/null
python3 tools/run.py qa.world.test_village_fence
python3 tools/run.py qa.world.village_lamp_verify >/dev/null
python3 tools/run.py qa.world.test_village_lamp
python3 tools/run.py qa.art.visual_scale verify
python3 tools/run.py qa.art.test_visual_scale
python3 tools/run.py qa.art.visual_palette
python3 tools/run.py qa.art.test_visual_palette
python3 tools/run.py qa.art.visual_perspective
python3 tools/run.py qa.art.test_visual_perspective
python3 tools/run.py qa.art.visual_edges
python3 tools/run.py qa.art.test_visual_edges
python3 tools/run.py qa.art.visual_density
python3 tools/run.py qa.art.test_visual_density
python3 tools/run.py qa.art.visual_light
python3 tools/run.py qa.art.test_visual_light
python3 tools/run.py qa.art.visual_modules
python3 tools/run.py qa.art.test_visual_modules
python3 tools/run.py qa.art.visual_reuse
python3 tools/run.py qa.art.test_visual_reuse
python3 tools/run.py assets.contracts.visual_icons
python3 tools/run.py assets.contracts.test_visual_icons
python3 tools/run.py assets.contracts.visual_pipeline
python3 tools/run.py assets.contracts.test_visual_pipeline
python3 tools/run.py assets.contracts.visual_resources
python3 tools/run.py assets.contracts.test_visual_resources
python3 tools/run.py assets.contracts.visual_sampling
python3 tools/run.py assets.contracts.test_visual_sampling
python3 tools/run.py assets.contracts.padded_atlases
python3 tools/run.py assets.contracts.test_padded_atlases
python3 tools/run.py assets.contracts.texture_intents
python3 tools/run.py assets.contracts.test_texture_intents
python3 tools/run.py assets.contracts.item_sizes
python3 tools/run.py assets.contracts.test_item_sizes
python3 tools/run.py assets.contracts.preview_portability
python3 tools/run.py assets.contracts.test_preview_portability
python3 tools/run.py assets.contracts.item_export_contract
python3 tools/run.py assets.contracts.test_item_export_contract
python3 tools/run.py qa.performance.test_performance_gate
python3 docs/reports/visual-overhaul/vfoliage-006/causal-investigation/instrumentation/test_causal.py
python3 docs/reports/visual-overhaul/vfoliage-006/redraw-scheduling/instrumentation/test_redraw_observer.py
python3 tools/run.py qa.performance.test_redraw_output
python3 tools/run.py qa.foliage.test_foliage_pause
python3 tools/run.py qa.foliage.foliage_pause_verify
python3 tools/run.py qa.foliage.foliage_visibility_verify
python3 tools/run.py qa.foliage.test_foliage_visibility
python3 tools/run.py assets.alpha.alpha_audit
python3 tools/run.py assets.alpha.test_alpha_audit
python3 tools/run.py assets.alpha.test_alpha_proof
python3 tools/run.py assets.slicing.slice_audit
python3 tools/run.py assets.slicing.test_slice_audit
python3 tools/run.py assets.slicing.test_slice_proof
python3 tools/run.py assets.migration.asset_migration
python3 tools/run.py assets.migration.test_asset_migration
python3 tools/run.py assets.migration.test_migration_proof
python3 tools/run.py build.test_asset_report_history
python3 tools/run.py assets.contracts.asset_report
python3 tools/run.py assets.contracts.test_asset_report
python3 tools/run.py build.test_asset_pack_proof
python3 tools/run.py planning.pilot_rollout
python3 tools/run.py planning.test_pilot_rollout
python3 tools/run.py build.artist_packet
python3 tools/run.py build.test_artist_packet
python3 tools/run.py qa.world.shore_kit
python3 tools/run.py qa.world.test_shore_kit
python3 tools/run.py qa.world.underwater_bottom
python3 tools/run.py qa.world.test_underwater_bottom
python3 tools/run.py qa.world.water_topology_mask
python3 tools/run.py qa.world.test_water_topology_mask
python3 tools/run.py qa.world.water_chunk_seam
python3 tools/run.py qa.world.test_water_chunk_seam
python3 tools/run.py qa.world.test_river_flow
python3 tools/run.py qa.camera.analyze_visual_baseline docs/reports/visual-overhaul/vbase-001/native >/dev/null
git diff --check
print -- "ARCHITECTURE: boundaries and whitespace are valid"
