"""Check the release version against the manifest, project and lockfile."""

import re
import tomllib
from pathlib import Path


def release_version(root: Path) -> str:
    manifest = (root / "plugin.yaml").read_text(encoding="utf-8")
    versions = re.findall(
        r"""(?m)^version:[ \t]*(["']?)((?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2})\1[ \t]*(?:#[^\r\n]*)?$""",
        manifest,
    )
    if len(versions) != 1:
        raise ValueError("В plugin.yaml должна быть одна версия в формате X.Y.Z")
    version = versions[0][1]
    with (root / "pyproject.toml").open("rb") as file:
        project = tomllib.load(file)["project"]
    with (root / "uv.lock").open("rb") as file:
        lock = tomllib.load(file)
    locked = next(
        (
            package["version"]
            for package in lock["package"]
            if package["name"] == project["name"] and package["source"].get("virtual") == "."
        ),
        None,
    )
    if version != project["version"] or version != locked:
        raise ValueError(
            f"Версии расходятся. plugin.yaml={version}, pyproject.toml={project['version']}, uv.lock={locked}"
        )
    return version


if __name__ == "__main__":
    try:
        print(release_version(Path(__file__).resolve().parents[2]))
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
