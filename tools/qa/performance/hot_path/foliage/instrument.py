"""Count the real foliage allocation and read sites in a disposable export."""

import sys
from pathlib import Path

from tools.qa.performance.hot_path.overlay import replace

SOURCE = "scripts/presentation/foliage_wind_batch.gd"


def instrument(path: Path) -> None:
    state = "static var _coverage_cache: Dictionary[Rect2i, Rect2i] = {}"
    source = replace(
        path.read_text(),
        state,
        state
        + """
static var _qa_counts: Dictionary[String, int] = {}


static func set_qa_observation(enabled: bool) -> void:
	_qa_counts.clear()
	if enabled:
		_qa_counts.assign({"builds": 0, "atlas_reads": 0, "materials": 0})


static func qa_observation() -> Dictionary[String, int]:
	return _qa_counts.duplicate()""",
    )
    for operation, indent, call in (
        ("builds", "\t", "var viewport := SubViewport.new()"),
        ("atlas_reads", "\t" * 5, "atlas_image = atlas.get_image()"),
        ("materials", "\t" * 2, "var material := ShaderMaterial.new()"),
    ):
        anchor = "\n" + indent + call
        source = replace(
            source,
            anchor,
            f'\n{indent}if not _qa_counts.is_empty():\n{indent}\t_qa_counts["{operation}"] += 1'
            + anchor,
        )
    path.write_text(source)


if __name__ == "__main__":
    instrument(Path(sys.argv[1]) / SOURCE)
