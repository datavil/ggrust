"""What survives a restart of the workspace: the input history and the plot list.

``SessionStore`` keeps, under a per-user data folder (``data_folder``):

- ``history.json``: the last ``MAX_HISTORY`` blocks run (each at most
  ``MAX_BLOCK_CHARACTERS`` long);
- ``plots/index.json`` and, per plot, its PNG and (when the kernel could pickle it)
  its spec, so a new kernel can re-render it at the pane's size; at most
  ``MAX_PLOTS`` plots and ``MAX_PLOT_BYTES`` bytes, the oldest dropped first.

Files are written whole and renamed into place, so a crash never leaves half a file;
a file that cannot be read is treated as empty. Two workspaces open at once share
the folder: the last one to write the index wins (files only the other one knew of
are deleted after a day). The folder is private to the user (mode 0700). This
module has no UI and starts no kernel.
"""

from __future__ import annotations

import contextlib
import json
import os
import sys
import tempfile
import time
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

MAX_HISTORY = 1000  # blocks kept in the history file
MAX_BLOCK_CHARACTERS = 20_000  # a longer block is not kept
MAX_PLOTS = 50  # plots kept between sessions
MAX_PLOT_BYTES = 200 << 20  # PNGs and specs kept between sessions, in bytes
_ORPHAN_AGE = 24 * 3600  # seconds before a file no index names is deleted


def data_folder() -> Path:
    """Return the workspace's per-user data folder (not created here).

    ``GGRUST_WORKSPACE_DATA`` wins; else ``~/Library/Application Support/ggrust/workspace``
    on macOS and ``$XDG_DATA_HOME/ggrust/workspace`` (``~/.local/share`` by default)
    elsewhere.

    Returns
    -------
    Path
        The folder.
    """
    forced = os.environ.get("GGRUST_WORKSPACE_DATA")
    if forced:
        return Path(forced).expanduser()
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "ggrust" / "workspace"
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "ggrust" / "workspace"


@dataclass
class StoredPlot:
    """A plot kept between sessions.

    Attributes
    ----------
    number : int
        Its number in the app.
    png : str
        Its PNG's file name in the plots folder.
    width, height : int
        The PNG's size in device pixels.
    style : {"dark", "light", "none"}
        The look it was rendered in.
    spec : str or None
        Its pickled spec's file name in the plots folder, or None when it cannot be
        re-rendered (too large, or not picklable).
    """

    number: int
    png: str
    width: int
    height: int
    style: Literal["dark", "light", "none"]
    spec: str | None = None


class SessionStore:
    """The history and the plots kept in ``folder``.

    Parameters
    ----------
    folder : Path
        Where to keep them; created (mode 0700) when missing.

    Raises
    ------
    OSError
        When the folder cannot be created, or belongs to another user (its pickled
        plots are loaded by the kernel, so they must be the user's own).
    """

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.plots_folder = folder / "plots"
        self.plots_folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        for path in (folder, self.plots_folder):
            if path.stat().st_uid != os.getuid():
                raise PermissionError(f"{path} belongs to another user")
        with contextlib.suppress(OSError):
            folder.chmod(0o700)
        self.plots: list[StoredPlot] = []

    # --- history -----------------------------------------------------------------

    def load_history(self) -> list[str]:
        """Return the kept blocks, oldest first (empty when there is no readable file).

        Returns
        -------
        list of str
            The blocks.
        """
        data = _read_json(self.folder / "history.json")
        if not isinstance(data, list):
            return []
        return [entry for entry in data if isinstance(entry, str)][-MAX_HISTORY:]

    def save_history(self, entries: list[str]) -> None:
        """Keep the last ``MAX_HISTORY`` blocks of ``entries`` (too long ones are left out).

        Parameters
        ----------
        entries : list of str
            The blocks, oldest first.
        """
        kept = [entry for entry in entries if len(entry) <= MAX_BLOCK_CHARACTERS]
        _write_json(self.folder / "history.json", kept[-MAX_HISTORY:])

    # --- plots -------------------------------------------------------------------

    def load_plots(self) -> list[StoredPlot]:
        """Read the plot index; plots whose PNG is gone are left out.

        Also deletes files of the plots folder that no index names, once a day old.

        Returns
        -------
        list of StoredPlot
            The kept plots, oldest first (also in ``plots``).
        """
        data = _read_json(self.plots_folder / "index.json")
        plots: list[StoredPlot] = []
        for entry in data if isinstance(data, list) else []:
            plot = _stored_plot(entry)
            if plot is None or not (self.plots_folder / plot.png).is_file():
                continue
            if plot.spec is not None and not (self.plots_folder / plot.spec).is_file():
                plot.spec = None
            plots.append(plot)
        self.plots = plots[-MAX_PLOTS:]
        self._delete_orphans()
        return list(self.plots)

    def png(self, plot: StoredPlot) -> bytes | None:
        """Return a kept plot's PNG, or None when it cannot be read.

        Parameters
        ----------
        plot : StoredPlot
            The plot.

        Returns
        -------
        bytes or None
            The PNG.
        """
        try:
            return (self.plots_folder / plot.png).read_bytes()
        except OSError:
            return None

    def spec_path(self, plot: StoredPlot) -> str | None:
        """Return the path of a kept plot's pickled spec, or None when it has none.

        Parameters
        ----------
        plot : StoredPlot
            The plot.

        Returns
        -------
        str or None
            The path, for the kernel's ``adopt`` request.
        """
        return None if plot.spec is None else str(self.plots_folder / plot.spec)

    def add_plot(
        self,
        number: int,
        png: bytes,
        width: int,
        height: int,
        style: Literal["dark", "light", "none"],
        spec_file: str | None,
    ) -> StoredPlot | None:
        """Keep a new plot: write its PNG, take its spec, update the index, drop the oldest.

        Parameters
        ----------
        number : int
            Its number in the app.
        png : bytes
            Its PNG.
        width, height : int
            The PNG's size in device pixels.
        style : {"dark", "light", "none"}
            The look it was rendered in.
        spec_file : str or None
            The pickle the kernel wrote into the plots folder, or None.

        Returns
        -------
        StoredPlot or None
            The kept plot; None when the PNG could not be written.
        """
        name = f"{int(time.time())}-{uuid.uuid4().hex[:12]}.png"
        try:
            _write_bytes(self.plots_folder / name, png)
        except OSError:
            return None
        spec = None
        if spec_file is not None:
            path = Path(spec_file)
            if path.parent == self.plots_folder and path.is_file():
                spec = path.name
        plot = StoredPlot(number, name, width, height, style, spec)
        self.plots.append(plot)
        self._bound()
        self._write_index()
        return plot

    def remove(self, plots: list[StoredPlot]) -> None:
        """Forget ``plots`` and delete their files.

        Parameters
        ----------
        plots : list of StoredPlot
            Plots of ``plots``.
        """
        doomed = {id(plot) for plot in plots}
        for plot in plots:
            self._delete_files(plot)
        self.plots = [plot for plot in self.plots if id(plot) not in doomed]
        self._write_index()

    def clear(self) -> None:
        """Forget every plot and delete their files."""
        self.remove(list(self.plots))

    def _bound(self) -> None:
        """Drop the oldest plots past ``MAX_PLOTS`` or ``MAX_PLOT_BYTES``."""
        sizes = [self._size(plot) for plot in self.plots]
        while self.plots and (len(self.plots) > MAX_PLOTS or sum(sizes) > MAX_PLOT_BYTES):
            if len(self.plots) == 1:
                break  # the newest plot always stays
            self._delete_files(self.plots.pop(0))
            sizes.pop(0)

    def _size(self, plot: StoredPlot) -> int:
        total = 0
        for name in (plot.png, plot.spec):
            if name is not None:
                with contextlib.suppress(OSError):
                    total += (self.plots_folder / name).stat().st_size
        return total

    def _delete_files(self, plot: StoredPlot) -> None:
        for name in (plot.png, plot.spec):
            if name is not None and _is_plain_name(name):
                with contextlib.suppress(OSError):
                    (self.plots_folder / name).unlink()

    def _write_index(self) -> None:
        with contextlib.suppress(OSError):
            _write_json(self.plots_folder / "index.json", [asdict(plot) for plot in self.plots])

    def _delete_orphans(self) -> None:
        named = {"index.json"} | {
            name for plot in self.plots for name in (plot.png, plot.spec) if name is not None
        }
        now = time.time()
        with contextlib.suppress(OSError):
            for path in self.plots_folder.iterdir():
                if path.name in named or not path.is_file():
                    continue
                with contextlib.suppress(OSError):
                    if now - path.stat().st_mtime > _ORPHAN_AGE:
                        path.unlink()


def _is_plain_name(name: object) -> bool:
    """Whether ``name`` is a bare file name (an index entry never points elsewhere)."""
    return (
        isinstance(name, str)
        and bool(name)
        and name == os.path.basename(name)
        and name not in (".", "..", "index.json")
    )


def _stored_plot(entry: object) -> StoredPlot | None:
    """Return the plot an index entry describes, or None when any field is off."""
    if not isinstance(entry, dict):
        return None
    number, png, spec = entry.get("number"), entry.get("png"), entry.get("spec")
    width, height, style = entry.get("width"), entry.get("height"), entry.get("style")
    numbers_ok = all(
        isinstance(value, int) and not isinstance(value, bool) and value > 0
        for value in (number, width, height)
    )
    if not numbers_ok or style not in ("dark", "light", "none") or not _is_plain_name(png):
        return None
    if spec is not None and (not _is_plain_name(spec) or spec == png):
        spec = None
    return StoredPlot(number, png, width, height, style, spec)  # ty: ignore[invalid-argument-type]


def _read_json(path: Path) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write_json(path: Path, data: object) -> None:
    _write_bytes(path, json.dumps(data).encode())


def _write_bytes(path: Path, data: bytes) -> None:
    """Write ``data`` to a temporary file beside ``path``, then rename it into place."""
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(data)
        os.replace(temporary, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(temporary)
        raise
