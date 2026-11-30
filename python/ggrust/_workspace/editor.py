"""The console's code editor: Python highlighting, auto-indent, history, completion.

``CodeEditor`` is a Textual ``TextArea`` with Python syntax highlighting (tree-sitter,
when installed) and bracket matching. Enter runs the block when it is complete,
as in the REPL (see ``wants_run``), otherwise it adds a line indented like the one
before (one level more after ``:``). Up on the first line and Down on the last walk
the history; Ctrl-R searches it (``HistorySearch``). Tab completes keyword
arguments and names (``CompletionMenu``); Tab in a line's indentation indents.
A pasted block is inserted as text and runs as one block. This module does not
run code: it posts ``CodeEditor.Submitted``.
"""

from __future__ import annotations

import ast
import codeop
import re
import warnings
from dataclasses import dataclass, field
from typing import ClassVar, Literal

from rich.style import Style
from rich.text import Text
from textual import events
from textual.binding import Binding, BindingType
from textual.message import Message
from textual.widgets import Input, OptionList, TextArea
from textual.widgets.option_list import Option
from textual.widgets.text_area import TextAreaTheme

from ggrust._workspace.classic.pane_repl import dedent_block
from ggrust._workspace.completion import Candidate, candidates, code_before, fragment

INDENT = "    "


def _ansi_syntax() -> TextAreaTheme:
    """Python highlighting in the terminal's own colors (readable on dark and light).

    The same colors as the console's echo (Rich's ``ansi_dark`` / ``ansi_light``
    Syntax): keywords magenta, strings yellow, numbers blue, comments dim.
    """
    keyword = Style(color="magenta")
    name = Style(color="green")
    number = Style(color="blue")
    names = ("function", "function.call", "method", "method.call", "class", "constructor")
    types = ("type", "type.builtin", "type.class")
    keywords = (
        "keyword",
        "keyword.function",
        "keyword.return",
        "keyword.operator",
        "conditional",
        "repeat",
        "exception",
        "include",
    )
    styles: dict[str, Style] = {
        "comment": Style(color="bright_black", italic=True),
        "string": Style(color="yellow"),
        "string.documentation": Style(color="yellow"),
        "number": number,
        "float": number,
        "boolean": number,
        "constant.builtin": number,
        **dict.fromkeys(keywords, keyword),
        **dict.fromkeys(names + types, name),
    }
    return TextAreaTheme("ggrust-ansi", syntax_styles=styles)


ANSI_SYNTAX = _ansi_syntax()


def use_ansi_syntax(area: TextArea) -> None:
    """Highlight ``area`` with ``ANSI_SYNTAX``.

    Parameters
    ----------
    area : TextArea
        The editor (the console's or the script's).
    """
    area.register_theme(ANSI_SYNTAX)
    area.theme = ANSI_SYNTAX.name


_DEDENT_AFTER = re.compile(r"^\s*(return|pass|break|continue|raise)\b")
Completeness = Literal["complete", "incomplete", "invalid"]


def completeness(source: str) -> Completeness:
    """Say whether ``source`` is a complete block, needs more lines, or cannot compile.

    The block's shared indent is removed first, as when it runs.

    Parameters
    ----------
    source : str
        The editor's text.

    Returns
    -------
    {"complete", "incomplete", "invalid"}
        ``"invalid"`` for a syntax error more lines cannot fix.
    """
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # invalid escapes and the like warn here
            compiled = codeop.compile_command(dedent_block(source), "<console>", "exec")
    except (SyntaxError, ValueError, OverflowError):
        return "invalid"
    return "incomplete" if compiled is None else "complete"


def wants_run(source: str, cursor_row: int) -> bool:
    """Whether Enter runs ``source`` (else it adds a line).

    Enter runs a block that compiles (or cannot be fixed by more lines) when the
    cursor is on its last line, unless the block ends in a compound statement
    (``for``, ``if``, ``def``, ``with``, ...) of more than one line whose last line is
    not empty: then an empty line ends it, as in the REPL. A bracket or a backslash
    continuation is no such block. Blank text never runs.

    Parameters
    ----------
    source : str
        The editor's text.
    cursor_row : int
        The cursor's line.

    Returns
    -------
    bool
        True to run.
    """
    if not source.strip():
        return False
    lines = source.split("\n")
    if cursor_row < len(lines) - 1 and any(line.strip() for line in lines[cursor_row + 1 :]):
        return False
    state = completeness(source)
    if state == "incomplete":
        return False
    last = lines[min(cursor_row, len(lines) - 1)]
    return not (last.strip() and _ends_in_open_compound(source))


_COMPOUND = (
    ast.If, ast.For, ast.AsyncFor, ast.While, ast.With, ast.AsyncWith, ast.Try,
    ast.TryStar, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Match,
)  # fmt: skip


def _ends_in_open_compound(source: str) -> bool:
    """Whether the block's last statement is a compound one spanning several lines."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            body = ast.parse(dedent_block(source)).body
    except (SyntaxError, ValueError):
        return False
    if not body:
        return False
    last = body[-1]
    return isinstance(last, _COMPOUND) and (last.end_lineno or last.lineno) > last.lineno


def next_indent(line_before_cursor: str) -> str:
    """Return the indent for a new line after ``line_before_cursor``.

    Parameters
    ----------
    line_before_cursor : str
        The current line up to the cursor.

    Returns
    -------
    str
        The same indent, one level more after a ``:``, one less after ``return``,
        ``pass``, ``break``, ``continue`` or ``raise``.
    """
    indent = line_before_cursor[: len(line_before_cursor) - len(line_before_cursor.lstrip())]
    cleaned = code_before(line_before_cursor + "\n")  # ``#`` inside a string is no comment
    code = (cleaned if cleaned is not None else line_before_cursor).rstrip()
    if code.endswith(":"):
        return indent + INDENT
    if _DEDENT_AFTER.match(code):
        return indent[: max(len(indent) - len(INDENT), 0)]
    return indent


@dataclass
class History:
    """Blocks run in this session, oldest first, and a walk through them.

    Attributes
    ----------
    entries : list of str
        The blocks; a block equal to the one before is kept once.
    """

    entries: list[str] = field(default_factory=list)
    _position: int = 0
    _draft: str = ""

    def add(self, source: str) -> None:
        """Add a block that ran and end any walk.

        Parameters
        ----------
        source : str
            The block.
        """
        source = source.rstrip("\n")
        if source.strip() and (not self.entries or self.entries[-1] != source):
            self.entries.append(source)
        self._position = len(self.entries)
        self._draft = ""

    def load(self, entries: list[str]) -> None:
        """Replace the blocks (a history kept from an earlier session) and end any walk.

        Parameters
        ----------
        entries : list of str
            The blocks, oldest first.
        """
        self.entries = [entry for entry in entries if entry.strip()]
        self._position = len(self.entries)
        self._draft = ""

    def previous(self, current: str) -> str | None:
        """Step back; the text being typed is kept as the draft to come back to.

        Parameters
        ----------
        current : str
            The editor's text now.

        Returns
        -------
        str or None
            The older block, or None at the oldest.
        """
        if self._position == len(self.entries):
            self._draft = current
        if self._position == 0:
            return None
        self._position -= 1
        return self.entries[self._position]

    def next(self) -> str | None:
        """Step forward; past the newest block comes the draft.

        Returns
        -------
        str or None
            The newer block or the draft, or None when not walking.
        """
        if self._position >= len(self.entries):
            return None
        self._position += 1
        return self._draft if self._position == len(self.entries) else self.entries[self._position]

    def search(self, query: str, before: int | None = None) -> int | None:
        """Return the newest entry containing ``query`` older than index ``before``.

        Parameters
        ----------
        query : str
            Text to find.
        before : int or None, default=None
            Search older than this index; from the newest when None.

        Returns
        -------
        int or None
            The entry's index, or None when nothing matches.
        """
        start = len(self.entries) if before is None else before
        for index in range(min(start, len(self.entries)) - 1, -1, -1):
            if query in self.entries[index]:
                return index
        return None


def _has_python_highlighting() -> bool:
    """Whether tree-sitter's Python grammar is installed (else the editor is plain text)."""
    try:
        import tree_sitter_python  # noqa: F401
    except ImportError:
        return False
    return True


class CompletionMenu(OptionList):
    """The completion popup over the editor: each candidate with its documentation line."""

    DEFAULT_CSS = """
    CompletionMenu { display: none; height: auto; max-height: 10; border: round $accent; }
    """

    def __init__(self, *, id: str | None = None) -> None:
        super().__init__(id=id)
        self.can_focus = False
        self.found: list[Candidate] = []

    def show(self, found: list[Candidate]) -> None:
        """Show ``found`` (hides the menu when empty).

        Parameters
        ----------
        found : list of Candidate
            The completions.
        """
        self.found = found
        self.clear_options()
        for candidate in found:
            label = Text(candidate.text, style="bold")
            if candidate.detail:
                label.append("  " + candidate.detail, style="dim")
            self.add_option(Option(label))
        self.display = bool(found)
        if found:
            self.highlighted = 0

    def hide(self) -> None:
        """Hide the menu."""
        self.found = []
        self.display = False

    @property
    def chosen(self) -> Candidate | None:
        """The highlighted candidate, or None."""
        index = self.highlighted
        if not self.display or index is None or not 0 <= index < len(self.found):
            return None
        return self.found[index]


class HistorySearch(Input):
    """Ctrl-R's search box: shows the newest block that contains what is typed."""

    DEFAULT_CSS = "HistorySearch { display: none; border: round $warning; }"
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("ctrl+r", "older", "Older match", show=False),
        Binding("escape", "cancel", "Cancel", show=False),
    ]

    class Done(Message):
        """The search ended: ``accepted`` is False when it was cancelled."""

        def __init__(self, accepted: bool) -> None:
            super().__init__()
            self.accepted = accepted

    def __init__(self, *, id: str | None = None) -> None:
        super().__init__(placeholder="search history (Ctrl-R older, Enter take, Esc cancel)", id=id)
        self.found: int | None = None
        self._older = False

    def action_older(self) -> None:
        """Find an older match (posts ``Input.Changed`` to show it)."""
        self._older = True
        self.post_message(Input.Changed(self, self.value))

    def action_cancel(self) -> None:
        """End the search, keeping the text from before it."""
        self.post_message(self.Done(accepted=False))

    async def action_submit(self) -> None:
        """Take the match shown."""
        self.post_message(self.Done(accepted=True))

    def take_older(self) -> bool:
        """Return and reset whether the last change asked for an older match."""
        older, self._older = self._older, False
        return older


class CodeEditor(TextArea):
    """The console's input: Enter runs a complete block, else adds an indented line."""

    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("ctrl+r", "search_history", "History search"),
    ]

    class Submitted(Message):
        """A block to run."""

        def __init__(self, source: str) -> None:
            super().__init__()
            self.source = source

    def __init__(self, *, id: str | None = None, classes: str | None = None) -> None:
        super().__init__(
            "",
            language="python" if _has_python_highlighting() else None,
            id=id,
            classes=classes,
            show_line_numbers=False,
            tab_behavior="indent",
            soft_wrap=True,
        )
        self.indent_width = len(INDENT)
        self.indent_type = "spaces"
        self.match_cursor_bracket = True
        use_ansi_syntax(self)
        self.run_history = History()
        self._search_saved = ""
        self.completion_namespace: dict[str, object] | None = None  # ggrust's names when None

    # --- helpers ---------------------------------------------------------------

    @property
    def text_before_cursor(self) -> str:
        """The text from the start up to the cursor."""
        row, column = self.cursor_location
        lines = self.text.split("\n")
        return "\n".join([*lines[:row], lines[row][:column]]) if row < len(lines) else self.text

    def _menu(self) -> CompletionMenu | None:
        menus = self.screen.query(CompletionMenu)
        return menus.first() if menus else None

    def set_text(self, text: str) -> None:
        """Replace the text and put the cursor at its end.

        Parameters
        ----------
        text : str
            The new text.
        """
        self.text = text
        self.move_cursor(self.document.end)

    def submit(self) -> None:
        """Post the text as a block to run, add it to the history and empty the editor."""
        source = self.text
        self.run_history.add(source)
        self.text = ""
        menu = self._menu()
        if menu is not None:
            menu.hide()
        self.post_message(self.Submitted(source))

    # --- keys ------------------------------------------------------------------

    async def _on_key(self, event: events.Key) -> None:
        menu = self._menu()
        if menu is not None and menu.display and await self._menu_key(event, menu):
            return
        row, column = self.cursor_location
        last_row = self.document.line_count - 1
        if event.key == "enter":
            event.prevent_default()
            event.stop()
            if wants_run(self.text, row):
                self.submit()
            else:
                line = self.document.get_line(row)[:column]
                self.insert("\n" + next_indent(line))
            return
        if event.key == "tab":
            line = self.document.get_line(row)[:column]
            if line.strip():
                event.prevent_default()
                event.stop()
                self.complete()
                return
        if event.key == "backspace" and self.selection.is_empty:
            line = self.document.get_line(row)[:column]
            if line and not line.strip():
                event.prevent_default()
                event.stop()
                width = (len(line) - 1) % len(INDENT) + 1
                self.delete((row, column - width), (row, column))
                return
        if event.key == "up" and row == 0 and self.selection.is_empty:
            older = self.run_history.previous(self.text)
            if older is not None:
                event.prevent_default()
                event.stop()
                self.set_text(older)
                return
        if event.key == "down" and row == last_row and self.selection.is_empty:
            newer = self.run_history.next()
            if newer is not None:
                event.prevent_default()
                event.stop()
                self.set_text(newer)
                return
        await super()._on_key(event)
        if menu is not None and menu.display and (event.is_printable or event.key == "backspace"):
            self.complete(open_only=True)

    async def _menu_key(self, event: events.Key, menu: CompletionMenu) -> bool:
        """Handle a key while the completion menu is open; True when it was used."""
        if event.key in ("up", "down"):
            event.prevent_default()
            event.stop()
            if event.key == "up":
                menu.action_cursor_up()
            else:
                menu.action_cursor_down()
            return True
        if event.key in ("tab", "enter"):
            chosen = menu.chosen
            menu.hide()
            if chosen is not None:
                event.prevent_default()
                event.stop()
                self.accept(chosen)
                return True
            return False
        if event.key == "escape":
            event.prevent_default()
            event.stop()
            menu.hide()
            return True
        if not event.is_printable and event.key != "backspace":
            menu.hide()
        return False

    def complete(self, *, open_only: bool = False) -> None:
        """Complete at the cursor: one candidate is inserted, several open the menu.

        Parameters
        ----------
        open_only : bool, default=False
            Only refresh an open menu (while typing); never insert.
        """
        menu = self._menu()
        found = candidates(self.text_before_cursor, self.completion_namespace)
        if not open_only and len(found) == 1:
            self.accept(found[0])
            return
        if menu is not None:
            if found:
                menu.show(found)
            else:
                menu.hide()

    def accept(self, candidate: Candidate) -> None:
        """Replace the name being typed with ``candidate``.

        Parameters
        ----------
        candidate : Candidate
            The completion to insert.
        """
        typed = fragment(code_before(self.text_before_cursor) or "")
        row, column = self.cursor_location
        line = self.document.get_line(row)
        rest = re.match(r"\w*", line[column:])
        end = column + (len(rest.group(0)) if rest else 0)  # the rest of the word goes too
        text = candidate.text
        if text[-1:] in "(=" and line[end : end + 1] == text[-1]:
            text = text[:-1]  # the bracket or ``=`` is there already
        self.replace(text, (row, column - len(typed)), (row, end))

    # --- history search ----------------------------------------------------------

    def action_search_history(self) -> None:
        """Open the history search box (Ctrl-R)."""
        boxes = self.screen.query(HistorySearch)
        if not boxes:
            return
        box = boxes.first()
        self._search_saved = self.text
        box.found = None
        box.value = ""
        box.display = True
        box.focus()

    def show_match(self, box: HistorySearch) -> None:
        """Show the history entry matching the search box's text.

        Parameters
        ----------
        box : HistorySearch
            The search box.
        """
        before = box.found if box.take_older() else None
        found = self.run_history.search(box.value, before) if box.value else None
        if found is None and before is not None:
            return  # no older match: keep the one shown
        box.found = found
        self.set_text(self.run_history.entries[found] if found is not None else self._search_saved)

    def end_search(self, box: HistorySearch, accepted: bool) -> None:
        """Close the search box, keeping the match or the text from before.

        Parameters
        ----------
        box : HistorySearch
            The search box.
        accepted : bool
            Keep the match shown.
        """
        box.display = False
        if not accepted:
            self.set_text(self._search_saved)
        self.focus()
