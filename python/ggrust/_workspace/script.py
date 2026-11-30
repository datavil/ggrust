"""The Script editor: a ``.py`` file above the console, sent to it a statement at a time.

``ScriptEditor`` is a Textual ``TextArea`` (Python highlighting, line numbers) that
holds one file. Ctrl-Enter (F9 where the terminal cannot tell Ctrl-Enter from Enter)
posts ``ScriptEditor.RunAsked`` with the selection, or else the whole top-level
statement under the cursor (``statement_at``: a ``for`` line sends its block, as
RStudio does), and moves the cursor to the next statement. Ctrl-S writes the file
(``save``). This module reads and writes only the file it was given; the app runs
the code.
"""

from __future__ import annotations

import ast
import contextlib
import os
import tempfile
import warnings
from pathlib import Path
from typing import ClassVar

from textual.binding import Binding, BindingType
from textual.message import Message
from textual.widgets import TextArea

from ggrust._workspace.editor import INDENT, _has_python_highlighting, use_ansi_syntax
from ggrust._workspace.errors import ScriptError

MAX_SCRIPT_BYTES = 5 << 20  # a larger file is refused (the editor holds it all)


def statement_at(source: str, row: int) -> tuple[int, int]:
    """Return the rows of the top-level statement that holds ``row`` (both ends included).

    A row in a blank line or a comment between statements, or a file that does not
    parse, gives the row alone. Decorators belong to their function or class.

    Parameters
    ----------
    source : str
        The whole file.
    row : int
        The cursor's row (0-based).

    Returns
    -------
    tuple of (int, int)
        The first and last row (0-based) to send.
    """
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # invalid escapes and the like warn here
            tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return row, row
    line = row + 1
    for statement in tree.body:
        decorators = getattr(statement, "decorator_list", [])
        first = min([statement.lineno, *(d.lineno for d in decorators)])
        last = statement.end_lineno or statement.lineno
        if first <= line <= last:
            return first - 1, last - 1
    return row, row


def next_statement_row(source: str, after: int) -> int:
    """Return the first row after ``after`` that holds code (not blank, not a comment).

    Parameters
    ----------
    source : str
        The whole file.
    after : int
        The last row sent (0-based).

    Returns
    -------
    int
        That row, or the row after ``after`` (clamped to the last row) when only blank
        lines and comments follow.
    """
    lines = source.split("\n")
    for number in range(after + 1, len(lines)):
        stripped = lines[number].strip()
        if stripped and not stripped.startswith("#"):
            return number
    return min(after + 1, max(len(lines) - 1, 0))


def read_script(path: Path) -> str:
    r"""Return the text of the script at ``path``; an empty text when it does not exist yet.

    Parameters
    ----------
    path : Path
        The file.

    Returns
    -------
    str
        Its text, line endings as in the file.

    Raises
    ------
    ScriptError
        When the path is a folder, the file is larger than ``MAX_SCRIPT_BYTES``, not
        UTF-8, or cannot be read.
    """
    if path.is_dir():
        raise ScriptError(f"cannot edit {str(path)!r}: it is a folder; give the path of a file")
    try:
        size = path.stat().st_size
    except FileNotFoundError:
        return ""  # a new file, written on the first save
    except OSError as error:
        raise ScriptError(f"cannot read {str(path)!r}: {error.strerror}") from error
    if size > MAX_SCRIPT_BYTES:
        raise ScriptError(
            f"cannot edit {str(path)!r}: it has {size:,} bytes; the editor takes files up "
            f"to {MAX_SCRIPT_BYTES:,} bytes"
        )
    try:
        return path.read_bytes().decode("utf-8")  # newlines as they are (see ``newline_of``)
    except UnicodeDecodeError as error:
        raise ScriptError(
            f"cannot edit {str(path)!r}: it is not UTF-8 text ({error.reason} at byte "
            f"{error.start})"
        ) from error
    except OSError as error:
        raise ScriptError(f"cannot read {str(path)!r}: {error.strerror}") from error


def newline_of(text: str) -> str:
    r"""Return the file's line ending: ``"\r\n"`` when its first line ends so, else ``"\n"``.

    Parameters
    ----------
    text : str
        The file as read (``read_script``).

    Returns
    -------
    str
        The line ending to write it back with.
    """
    end = text.find("\n")
    return "\r\n" if end > 0 and text[end - 1] == "\r" else "\n"


def write_script(path: Path, text: str, newline: str = "\n") -> None:
    r"""Write ``text`` to ``path`` atomically (a temporary file beside it, then a rename).

    A symbolic link is followed (the file it points to is written). An existing file
    keeps its permission bits; a new one gets the usual ones (``0o666`` less the
    umask).

    Parameters
    ----------
    path : Path
        The file.
    text : str
        Its new text, lines ending in ``\n``.
    newline : str, default="\n"
        The line ending to write (``"\r\n"`` keeps a Windows file as it was).

    Raises
    ------
    ScriptError
        When the folder is missing or the file cannot be written.
    """
    path = path.resolve()  # a link stays a link: its target is written
    folder = path.parent
    if not folder.is_dir():
        raise ScriptError(f"cannot save {str(path)!r}: the folder {str(folder)!r} does not exist")
    try:
        mode = path.stat().st_mode & 0o7777
    except OSError:
        umask = os.umask(0)
        os.umask(umask)
        mode = 0o666 & ~umask
    if newline != "\n":
        text = text.replace("\n", newline)
    try:
        handle, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=folder)
        try:
            with os.fdopen(handle, "w", encoding="utf-8", newline="") as file:
                file.write(text)
            os.chmod(temporary, mode)
            os.replace(temporary, path)
        except BaseException:
            _remove_quietly(Path(temporary))
            raise
    except OSError as error:
        raise ScriptError(f"cannot save {str(path)!r}: {error.strerror}") from error


def _remove_quietly(path: Path) -> None:
    """Delete ``path``, ignoring a file that is already gone or cannot be deleted."""
    with contextlib.suppress(OSError):
        path.unlink()


class ScriptEditor(TextArea):
    """The Script editor: one file; Ctrl-Enter sends code to the console, Ctrl-S saves.

    Attributes
    ----------
    path : Path or None
        The file shown, or None when no script is open.
    saved_text : str
        The text as last read or saved, to tell unsaved changes.
    """

    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("ctrl+enter", "run_code", "Run line", priority=True),
        Binding("f9", "run_code", "Run line", show=False, priority=True),
        Binding("ctrl+w", "close_script", "Close script", priority=True),
    ]

    class CloseAsked(Message):
        """Ctrl-W: the user wants the script closed (the app checks for unsaved changes)."""

    class RunAsked(Message):
        """Code of the script to run in the console.

        Parameters
        ----------
        source : str
            The selection, or the statement under the cursor.
        """

        def __init__(self, source: str) -> None:
            super().__init__()
            self.source = source

    def __init__(self, *, id: str | None = None, classes: str | None = None) -> None:
        super().__init__(
            "",
            language="python" if _has_python_highlighting() else None,
            id=id,
            classes=classes,
            show_line_numbers=True,
            tab_behavior="indent",
        )
        self.indent_width = len(INDENT)
        self.indent_type = "spaces"
        self.match_cursor_bracket = True
        self.path: Path | None = None
        self.saved_text = ""
        self.newline = "\n"  # the file's line ending, written back on save
        use_ansi_syntax(self)

    @property
    def modified(self) -> bool:
        """Whether the text differs from the file as last read or saved."""
        return self.path is not None and self.text != self.saved_text

    def open(self, path: Path) -> None:
        """Show the file at ``path`` (empty when it does not exist yet).

        Parameters
        ----------
        path : Path
            The file.

        Raises
        ------
        ScriptError
            As ``read_script``.
        """
        text = read_script(path)
        self.newline = newline_of(text)
        self.path = path
        self.load_text(text.replace("\r\n", "\n"))
        self.saved_text = self.text
        self.move_cursor((0, 0))
        self.update_title()

    def close(self) -> None:
        """Forget the file (changes not saved are dropped)."""
        self.path = None
        self.load_text("")
        self.saved_text = ""
        self.update_title()

    def save(self) -> Path:
        """Write the text to the file.

        Returns
        -------
        Path
            The file written.

        Raises
        ------
        ScriptError
            When no script is open, or as ``write_script``.
        """
        if self.path is None:
            raise ScriptError("no script is open; edit('analysis.py') opens one")
        text = self.text
        write_script(self.path, text, self.newline)
        self.saved_text = text
        self.update_title()
        return self.path

    def update_title(self) -> None:
        """Show the file name, a ``●`` for unsaved changes, and the keys."""
        if self.path is None:
            self.border_title = "script"
            self.border_subtitle = ""
            return
        mark = " ●" if self.modified else ""
        self.border_title = f"{self.path.name}{mark}"
        self.border_subtitle = "Ctrl-Enter (F9) runs · Ctrl-S saves · F8 console · Ctrl-W closes"

    def on_text_area_changed(self, event: TextArea.Changed) -> None:
        """Keep the unsaved mark up to date."""
        self.update_title()

    def code_to_run(self) -> tuple[str, int]:
        """Return the code Ctrl-Enter sends and the last row it covers.

        Returns
        -------
        tuple of (str, int)
            The selection (or the statement under the cursor), and its last row.
        """
        selection = self.selection
        if not selection.is_empty:
            end_row = max(selection.start[0], selection.end[0])
            return self.selected_text, end_row
        row = self.cursor_location[0]
        first, last = statement_at(self.text, row)
        lines = self.text.split("\n")
        return "\n".join(lines[first : last + 1]), last

    def action_run_code(self) -> None:
        """Ctrl-Enter: post the selection or the statement under the cursor; go to the next."""
        if self.path is None:
            return
        source, last = self.code_to_run()
        if self.selection.is_empty:
            self.move_cursor((next_statement_row(self.text, last), 0))
        if source.strip():
            self.post_message(self.RunAsked(source))

    def action_close_script(self) -> None:
        """Ctrl-W: ask the app to close the script."""
        self.post_message(self.CloseAsked())
