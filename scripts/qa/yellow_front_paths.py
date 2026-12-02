"""Path rules for Yellow front rig relocation.

Production After Effects projects must not keep footage under a temporary
directory. A relocation test can use temporary files only when both the
project copy and the footage stay inside an isolated test root.
"""

from __future__ import annotations

from pathlib import Path


_TEMP_ROOTS = (
    "/tmp",
    "/private/tmp",
    "/var/tmp",
    "/private/var/tmp",
    "/var/folders",
    "/private/var/folders",
)


def resolved_path(path):
    return Path(path).expanduser().resolve()


def temporary_reason(path):
    """Return a short reason if `path` or its symlink target is disposable."""
    texts = [str(path)]
    try:
        texts.append(str(resolved_path(path)))
    except OSError:
        pass
    for text in texts:
        reason = _reason_text(text)
        if reason:
            return reason
    return None


def _reason_text(text):
    raw = str(text).replace("\\", "/")
    if not raw.startswith("/"):
        raw = "/" + raw
    trimmed = raw.rstrip("/") or "/"
    lowered = trimmed.lower()
    for root in _TEMP_ROOTS:
        if lowered == root or lowered.startswith(root + "/"):
            return "temporary directory"
    parts = [part for part in trimmed.split("/") if part]
    for part in parts:
        name = part.lower()
        if name in ("trash", ".trash"):
            return "trash"
        if name == "staging" or name.endswith(".staging"):
            return "staging"
    return None


def _inside(path, root):
    child = resolved_path(path)
    parent = resolved_path(root)
    if child == parent:
        return True
    try:
        child.relative_to(parent)
    except ValueError:
        return False
    return True


def validate_relink_spec(spec):
    """Raise ValueError when a relink would write temporary production footage.

    Required keys: input_project, output_project, footage_dir.
    Optional: relocation_test, isolated_test_root, protected_outputs, production_roots.
    """
    for key in ("input_project", "output_project", "footage_dir"):
        if not spec.get(key):
            raise ValueError("missing %s" % key)
    input_path = resolved_path(spec["input_project"])
    output_path = resolved_path(spec["output_project"])
    footage = resolved_path(spec["footage_dir"])
    if input_path == output_path:
        raise ValueError("input and output AEP paths must differ")
    if not input_path.is_file():
        raise ValueError("input project is missing: %s" % input_path)
    if not footage.is_dir():
        raise ValueError("footage directory is missing: %s" % footage)
    protected = [resolved_path(path) for path in (spec.get("protected_outputs") or [])]
    if output_path in protected:
        raise ValueError("refusing to overwrite a protected project")
    relocation = bool(spec.get("relocation_test"))
    production_roots = [resolved_path(path) for path in (spec.get("production_roots") or [])]
    output_is_production = any(_inside(output_path, root) for root in production_roots)
    footage_is_temporary = _footage_is_temporary(footage)
    output_is_temporary = temporary_reason(output_path) is not None
    isolated = spec.get("isolated_test_root")
    if footage_is_temporary or output_is_temporary:
        if not relocation:
            raise ValueError("temporary footage or output is not allowed for a production relink")
        if not isolated:
            raise ValueError("relocation test requires isolated_test_root")
        if not _inside(output_path, isolated):
            raise ValueError("relocation test output must stay inside the isolated root")
        if output_is_production or any(_inside(isolated, root) for root in production_roots):
            raise ValueError("relocation test must not write into a production directory")
    elif relocation:
        if not isolated or not _inside(output_path, isolated):
            raise ValueError("relocation test output must stay inside the isolated root")
        if output_is_production:
            raise ValueError("relocation test must not write into a production directory")
    return {
        "input_project": str(input_path),
        "output_project": str(output_path),
        "footage_dir": str(footage),
        "temporary_footage": footage_is_temporary,
        "relocation_test": relocation,
    }


def _footage_is_temporary(footage):
    if temporary_reason(footage):
        return True
    for child in footage.iterdir():
        if child.suffix.lower() != ".png":
            continue
        if temporary_reason(child):
            return True
    return False
