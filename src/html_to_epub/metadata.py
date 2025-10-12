"""Infer metadata for inclusion in output files.

- *If* you use a pyproject.toml file and
- *If* your pyproject.toml file is PEP 621 and
- *If* you bump your version on your harddrive (not in ci) ..j

Then this module will ...

Create and cache a Metadata object.

- instance.created: The date `load_metadata` was first called (ISO 8601 format, UTC)
- instance.modified: The date the project was last modified (ISO 8601 format, UTC)
- instance.project: The name of the project from pyproject.toml
- instance.version: The version number from pyproject.toml when the modified date
  last changed

Trigger updates by changing the version number in pyproject.toml. Reapeatedly
creating the same files will not change the modified date. The modified date only
changes when the version number changes.

- The created date is set once and cached in project_root / ".metadata.json".
- The modified date is cached until the version number in pyproject.toml changes.
- The project attribute is read once from pyproject.toml and cached.
- The version number is cached to identify changes later.

When you make a published copy, you'll need to take extra steps to keep your
pyroject.toml file in sync with instance.version. This can be accomplished multiple
ways.

Example workflow 1:

- Update the pyproject.toml file manually.
- Call `load_metadata` while creating a new published copy.

Example workflow 2:

- Use a tool like `bump2version` or `commitizen` to update the version number. This
  also creates a commit.
- Call `load_metadata` while creating a new published copy.
- Amend the commit to include the updated metadata.json file.

You should only ever have to call `load_metadata`. The caching and updating is
handled in the background. But some of the helper function are exposed in case you
want to use a different workflow.

:author: Shay Hill
:created: 2025-10-11
"""

from typing import Any
import dataclasses
import inspect
import json
import tomllib
import warnings
from contextlib import suppress
from datetime import datetime, timezone
from pathlib import Path


@dataclasses.dataclass
class Metadata:
    """Metadata for project."""

    created: str
    modified: str
    project: str
    version: str


def _get_module_dir() -> Path:
    """Get the directory of inspect.stack()[0]'s module.

    :return: The directory of the module containing this function.
    :raises RuntimeError: if the module or its file cannot be determined. This is for
        type narrowing, so such exceptions would indicate a bug.
    """
    frame_info = inspect.stack()[0]
    module_type = inspect.getmodule(frame_info.frame)  # ModuleType | None
    if not module_type:
        msg = "Unexpected error: unable to determine the calling module."
        raise RuntimeError(msg)
    module_type_file = module_type.__file__  # str | None
    if not module_type_file:
        msg = "Unexpected error: unable to determine the calling module's frame."
        raise RuntimeError(msg)
    return Path(module_type_file).parent


def _is_project_root(path: Path) -> bool:
    """Return True if the path is a project root."""
    return (path / "pyproject.toml").exists()


def find_project_root() -> Path:
    """Find the project root by looking for pyproject.toml in current and parent dirs.

    :return: The path to the project root directory.
    :raises ValueError: if no project root can be found.
    """
    current_dir = _get_module_dir()
    project_roots = filter(_is_project_root, (current_dir, *current_dir.parents))
    try:
        return next(project_roots)
    except StopIteration as e:
        msg = f"Failed to find project root from {current_dir}."
        raise ValueError(msg) from e


project_root = find_project_root()
pyproject_toml = project_root / "pyproject.toml"
metadata_cache = project_root / ".metadata.json"


def _read_pyproject_toml() -> dict[str, Any] | None:
    """Read and parse a pyproject.toml file.

    :param pyproject_toml: path to the pyproject.toml file
    :return: a dictionary representing the parsed toml file.
    :raises FileNotFoundError: if the file does not exist.
    :raises tomllib.TOMLDecodeError: if the file cannot be parsed.
    """
    if not pyproject_toml.exists():
        msg = (
            f"pyproject.toml file not found at {pyproject_toml}."
            + " Cannot update version or timestamps."
            + " Cannot identify project."
        )
        warnings.warn(msg, stacklevel=2)
        return None
    with pyproject_toml.open("rb") as f:
        return tomllib.load(f)


def get_timestamp() -> str:
    """Get the current date and time in ISO 8601 format in UTC timezone."""
    now = datetime.now(timezone.utc)
    return now.strftime("%Y-%m-%dT%H:%M:%SZ")


def get_version() -> str:
    """Read the version value from a pyproject.toml file for common tools.

    This will only work for a PEP 621 compliant pyproject.toml file.

    :param pyproject_toml: path to the pyproject.toml file
    :return: a string representing the version.
        Warn user and return 'unknown' if this operation fails.
    """
    data = _read_pyproject_toml()
    if data is None:
        return "unknown"
    with suppress(KeyError):
        return data["project"]["version"]
    msg = (
        "Found pyproject.toml, but failed to find version in [project] table."
        + " Cannot update version or timestamps."
    )
    warnings.warn(msg, stacklevel=2)
    return "unknown"


def get_project_name() -> str:
    """Read the project name from a pyproject.toml file for common tools.

    This will only work for a PEP 621 compliant pyproject.toml file.

    :param pyproject_toml: path to the pyproject.toml file
    :return: a string representing the project name.
        Warn user and return 'unknown' if this operation fails.
    """
    data = _read_pyproject_toml()
    if data is None:
        return "unknown"
    with suppress(KeyError):
        return data["project"]["name"]
    msg = (
        "Found pyproject.toml, but failed to find name in [project] table."
        + " Cannot identify project."
    )
    warnings.warn(msg, stacklevel=2)
    return "unknown"


def dump_metadata(metadata: Metadata) -> None:
    """Write metadata to file.

    :param created: File created date. Should never change
    :param modified: File modified date. Should change when version changes
    :param version: version number from pyproject.toml when modified date last changed
    """
    with metadata_cache.open("w") as json_file:
        json.dump(dataclasses.asdict(metadata), json_file, indent=4)


def load_metadata() -> Metadata:
    """Load metadata from file.

    :return: A dataclass instance with attributes
        'created', 'modified', 'project', and 'version'.
    """
    version = get_version()
    if not metadata_cache.exists():
        timestamp = get_timestamp()
        project = get_project_name()
        metadata = Metadata(timestamp, timestamp, project, version)
        dump_metadata(metadata)
        return metadata

    with metadata_cache.open("r") as json_file:
        metadata_dict = json.load(json_file)
    metadata = Metadata(**metadata_dict)
    if version != metadata.version:
        metadata.modified = get_timestamp()
        metadata.version = version
        dump_metadata(metadata)
    return metadata
