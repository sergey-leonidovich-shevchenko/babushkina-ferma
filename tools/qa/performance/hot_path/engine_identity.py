"""Compare the Godot runtime display version and build to the pinned launcher."""

CLI_VERSION = "4.7.1.stable.official.a13da4feb"
RUNTIME_VERSION = "4.7.1-stable (official)"
BUILD_PREFIX = CLI_VERSION.rsplit(".", 1)[1]


def observed(version: object, build: object) -> bool:
    return version == RUNTIME_VERSION and isinstance(build, str) and build.startswith(BUILD_PREFIX)
