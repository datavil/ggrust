"""The terminal workspace's boundary with ggrust (``notes/plans/workspace-split.md``).

Everything under ``python/ggrust/_workspace/`` is due to move to its own package, so
it may use ggrust only through public names (``ggrust``, ``ggrust.data``,
``ggrust.plot.*``, ``ggrust.export``, ...) plus the two private names in
``ALLOWED``. An AST scan of every import fails on any other private ``ggrust._*``
module or ``_name`` outside ``ggrust._workspace``, naming the file, line and name.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

WORKSPACE = Path(__file__).resolve().parents[1] / "python" / "ggrust" / "_workspace"

# (module, name) pairs the workspace may import although they are private.
ALLOWED: frozenset[tuple[str, str]] = frozenset(
    {
        ("ggrust._ggrust", "render_png_with_tooltips"),
        ("ggrust._render", "_engine_input"),
    }
)


def _is_private(part: str) -> bool:
    """Whether a module segment or imported name is private (``_x``, not ``__x__``)."""
    return part.startswith("_") and not (part.startswith("__") and part.endswith("__"))


def _private_part(dotted: str) -> str | None:
    """Return the first private segment of a ggrust module path outside the workspace.

    Parameters
    ----------
    dotted : str
        An absolute module path such as ``ggrust._render`` or ``ggrust.plot.core``.

    Returns
    -------
    str or None
        The private path (``ggrust._render``), or None when the path is public, inside
        ``ggrust._workspace`` or not ggrust at all.
    """
    parts = dotted.split(".")
    if parts[0] != "ggrust" or parts[:2] == ["ggrust", "_workspace"]:
        return None
    for index, part in enumerate(parts[1:], start=1):
        if _is_private(part):
            return ".".join(parts[: index + 1])
    return None


def _package_of(path: Path, root: Path) -> list[str]:
    """Return the package a file under ``root`` (``.../ggrust/_workspace``) lives in."""
    parts = list(path.relative_to(root.parent.parent).with_suffix("").parts)
    return parts[:-1]  # an ``__init__`` lives in its own package, a module in its parent's


def boundary_violations(source: str, path: Path, package: list[str]) -> list[str]:
    """Return one message per private ggrust import in ``source``.

    Parameters
    ----------
    source : str
        Python source of one workspace file.
    path : Path
        The file, for the messages.
    package : list of str
        The package the file lives in (for relative imports), e.g.
        ``["ggrust", "_workspace", "classic"]``.

    Returns
    -------
    list of str
        ``"<path>:<line>: imports private <name>"`` per violation, in source order.
    """
    found: list[tuple[int, str]] = []
    for node in ast.walk(ast.parse(source, filename=str(path))):
        if isinstance(node, ast.Import):
            for alias in node.names:
                private = _private_part(alias.name)
                if private is not None:
                    found.append((node.lineno, private))
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package[: len(package) - node.level + 1]
                module = ".".join([*base, *([node.module] if node.module else [])])
            else:
                module = node.module or ""
            for alias in node.names:
                if (module, alias.name) in ALLOWED:
                    continue
                if not (module == "ggrust" or module.startswith("ggrust.")):
                    continue
                private = _private_part(module)
                if private is None and _private_part(f"{module}.{alias.name}") is not None:
                    private = f"{module}.{alias.name}"
                if private is not None:
                    name = f"{module}.{alias.name}" if private == module else private
                    found.append((node.lineno, name))
    return [f"{path}:{line}: imports private {name}" for line, name in sorted(found)]


def test_workspace_imports_only_public_ggrust_names() -> None:
    files = sorted(WORKSPACE.rglob("*.py"))
    assert files, f"no workspace files under {WORKSPACE}"
    found = [
        message
        for path in files
        for message in boundary_violations(
            path.read_text(encoding="utf-8"),
            path.relative_to(WORKSPACE.parents[2]),
            _package_of(path, WORKSPACE),
        )
    ]
    assert not found, (
        "the workspace imports private ggrust names; use a public name (from ggrust, "
        "ggrust.data, ggrust.plot.*, ggrust.export, ...) or move the code under "
        "ggrust._workspace:\n" + "\n".join(found)
    )


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("from ggrust._display import show\n", ["x.py:1: imports private ggrust._display.show"]),
        ("import ggrust._render\n", ["x.py:1: imports private ggrust._render"]),
        ("from ggrust import _ggrust\n", ["x.py:1: imports private ggrust._ggrust"]),
        (
            "from ggrust.plot.core import _helper\n",
            ["x.py:1: imports private ggrust.plot.core._helper"],
        ),
        ("\n\nfrom ..._render import _x\n", ["x.py:3: imports private ggrust._render._x"]),
        ("from ggrust._render import _engine_input\n", []),
        ("from ggrust._ggrust import render_png_with_tooltips\n", []),
        ("from ggrust._workspace.classic.viewer import _title\n", []),
        ("from ..pane_pages import _dtype_name\n", []),
        ("from ggrust import __version__, ggsave\nimport ggrust.plot.core\n", []),
        ("from polars import _private\n", []),
    ],
)
def test_boundary_scan_flags_private_names_with_file_and_line(
    source: str, expected: list[str]
) -> None:
    package = ["ggrust", "_workspace", "classic"]
    assert boundary_violations(source, Path("x.py"), package) == expected
