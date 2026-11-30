"""Completion and help lookups for the console editor, over ggrust's own names.

Completes keyword arguments of the call being typed (``geom_point(si`` gives
``size=``) and names (``geom_po`` gives ``geom_point(``), each with one line of
documentation: the parameter's line from the NumPy docstring, or the object's
summary. Reuses the classic REPL's completer (``ggrust._workspace.classic.pane_repl._Completer``).
Runs in the app, so it never waits for the kernel: over a namespace of
``from ggrust import *`` and ``from ggrust.data import *``, plus the names the user
made in the kernel (``kernel_namespace``, from the kernel's ``variables``), which
stand in as ``KernelName`` objects: their summary is their documentation line, and
their attributes are those of their type when the app has the type's module loaded
(``mpg.fil`` completes ``filter(``). Modules the app has loaded too are themselves.
This module has no UI.
"""

from __future__ import annotations

import inspect
import keyword
import re
import sys
import types
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cache

from ggrust._workspace.classic.pane_repl import _call_at_end, _Completer, _typed_keywords
from ggrust._workspace.variables import Variable

_FRAGMENT = re.compile(r"[^\W\d][\w.]*$|$")
_WORD_CHARACTER = re.compile(r"[\w.]")
_FIELD = re.compile(r"^(\*{0,2}[A-Za-z_][\w, *]*?)\s*:\s*\S|^(\*{0,2}[A-Za-z_]\w*)\s*$")
_SECTION_RULE = re.compile(r"^-{3,}$")
# Aesthetics offered inside ``aes(``, ``geom_*(`` and ``stat_*(``, which take them as
# ``**kwargs`` (so the signature does not list them).
AESTHETICS = (
    "color", "fill", "alpha", "size", "shape", "linetype", "linewidth", "stroke",
    "group", "label", "weight",
)  # fmt: skip


@dataclass(frozen=True)
class Candidate:
    """One completion: the text that replaces the fragment, and a line about it.

    Attributes
    ----------
    text : str
        What replaces the fragment, such as ``size=`` or ``geom_point(``.
    detail : str
        One line of documentation, possibly empty.
    """

    text: str
    detail: str


@cache
def ggrust_namespace() -> dict[str, object]:
    """Return the names the kernel starts with: ``from ggrust import *`` and the datasets.

    Returns
    -------
    dict of str to object
        A namespace shared by every lookup (built once).
    """
    namespace: dict[str, object] = {"__name__": "__ggrust_completion__"}
    exec("from ggrust import *\nfrom ggrust.data import *", namespace)
    return namespace


class KernelName:
    """A name made in the kernel, standing in for its value in the app's completion.

    Parameters
    ----------
    detail : str
        Its documentation line (type and summary).
    value_type : type or None
        Its value's type when the app has it (its attributes complete), else None.
    """

    def __init__(self, detail: str, value_type: type | None) -> None:
        self.__doc__ = detail
        self.value_type = value_type

    def __dir__(self) -> list[str]:
        return dir(self.value_type) if self.value_type is not None else []

    def __getattr__(self, name: str) -> object:
        value_type = self.__dict__.get("value_type")
        if value_type is None or name.startswith("__"):
            raise AttributeError(name)
        found = inspect.getattr_static(value_type, name, None)
        if found is None:
            raise AttributeError(name)
        if isinstance(found, classmethod | staticmethod):
            return found.__func__  # callable, so completion adds ``(``
        return found

    def __repr__(self) -> str:
        return f"<kernel name: {self.__doc__}>"


class KernelFunction(KernelName):
    """A kernel name that is callable (a function or class): completion adds ``(``."""

    def __call__(self, *arguments: object, **keywords: object) -> None:
        raise TypeError("a stand-in for a name of the kernel cannot be called")


def kernel_namespace(items: Iterable[Variable]) -> dict[str, object]:
    """Return ggrust's namespace plus the kernel's names ``items`` (which win).

    Parameters
    ----------
    items : iterable of Variable
        The kernel's ``variables``.

    Returns
    -------
    dict of str to object
        A new namespace for ``candidates`` and ``lookup``.
    """
    namespace = dict(ggrust_namespace())
    for item in items:
        name = item.get("name")
        if not isinstance(name, str) or not name.isidentifier():
            continue
        module = item.get("module")
        if item.get("kind") == "module" and isinstance(module, str) and module in sys.modules:
            namespace[name] = sys.modules[module]  # loaded in the app too: complete it
            continue
        detail = f"{item.get('type', '')} · {item.get('summary', '')}".strip(" ·")
        if item.get("callable"):
            namespace[name] = KernelFunction(detail, None)
        else:
            namespace[name] = KernelName(
                detail, _loaded_type(item.get("type_module"), item.get("type_name"))
            )
    return namespace


def _loaded_type(module: object, qualname: object) -> type | None:
    """Return the type ``module.qualname`` when the app has its module loaded (not ``__main__``)."""
    if not isinstance(module, str) or not isinstance(qualname, str) or module == "__main__":
        return None
    found: object = sys.modules.get(module)
    try:
        for part in qualname.split("."):
            found = getattr(found, part, None) if found is not None else None
    except Exception:  # a module whose ``__getattr__`` raises something else
        return None
    return found if isinstance(found, type) else None


class _NamespaceCompleter(_Completer):
    """The classic completer, with ``KernelName`` attributes looked up on their type."""

    def lookup(self, dotted: str) -> object | None:
        head, _, rest = dotted.partition(".")
        stand_in = self.namespace_.get(head)
        if not rest or not isinstance(stand_in, KernelName):
            return super().lookup(dotted)
        if stand_in.value_type is None:
            return None
        first, _, deeper = rest.partition(".")
        target = inspect.getattr_static(stand_in.value_type, first, None)
        if deeper or target is None:
            return None  # one level: the value's own attributes
        if isinstance(target, staticmethod):
            return target.__func__
        if isinstance(target, classmethod):
            return types.MethodType(target.__func__, stand_in.value_type)
        if isinstance(target, types.FunctionType):
            return types.MethodType(target, stand_in)  # so ``self`` is not offered
        return target


def code_before(text: str) -> str | None:
    """Return ``text`` (code up to the cursor) with comments and string contents blanked.

    Strings may span lines (triple quotes); comments become spaces, so a call opened
    on an earlier line is still found and brackets in strings or comments never count.

    Parameters
    ----------
    text : str
        The editor's text up to the cursor.

    Returns
    -------
    str or None
        The cleaned text, line breaks kept; None when ``text`` ends inside a string
        or a comment (nothing to complete there).
    """
    out: list[str] = []
    index, quote = 0, ""
    while index < len(text):
        character = text[index]
        if quote:
            if character == "\\":
                following = text[index + 1 : index + 2]
                out.append(" " + ("\n" if following == "\n" else " " * len(following)))
                index += 2
                continue
            if text.startswith(quote, index):
                out.append(quote)
                index += len(quote)
                quote = ""
                continue
            if character == "\n" and len(quote) == 1:
                quote = ""  # an unclosed one-line string ends with its line
            out.append("\n" if character == "\n" else " ")
        elif character == "#":
            end = text.find("\n", index)
            if end == -1:
                return None
            out.append(" " * (end - index))
            index = end
            continue
        elif character in "'\"":
            quote = character * 3 if text.startswith(character * 3, index) else character
            out.append(quote)
            index += len(quote)
            continue
        else:
            out.append(character)
        index += 1
    return None if quote else "".join(out)


def fragment(text: str) -> str:
    """Return the dotted name being typed at the end of ``text`` (may be empty).

    Parameters
    ----------
    text : str
        The editor's text up to the cursor.

    Returns
    -------
    str
        Such as ``geom_po`` or ``pl.col``.
    """
    match = _FRAGMENT.search(text)
    return match.group(0) if match else ""


def word_at(line: str, column: int) -> str:
    """Return the dotted name under (or just before) ``column`` of ``line``.

    Parameters
    ----------
    line : str
        One line of the editor.
    column : int
        The cursor's column.

    Returns
    -------
    str
        The name, without a trailing dot; empty when the cursor is on no name.
    """
    start = end = max(min(column, len(line)), 0)
    while start > 0 and _WORD_CHARACTER.match(line[start - 1]):
        start -= 1
    while end < len(line) and _WORD_CHARACTER.match(line[end]):
        end += 1
    return line[start:end].strip(".")


@cache
def parameter_lines(target: object) -> dict[str, str]:
    """Return each parameter's first line of description from a NumPy docstring.

    ``w, h : float`` gives both ``w`` and ``h`` the line under it.

    Parameters
    ----------
    target : object
        A function or class (must be hashable).

    Returns
    -------
    dict of str to str
        Parameter name to its first description line; empty when the docstring has
        no Parameters section.
    """
    lines = (inspect.getdoc(target) or "").splitlines()
    found: dict[str, str] = {}
    inside = False
    names: list[str] = []
    for number, line in enumerate(lines):
        following = lines[number + 1] if number + 1 < len(lines) else ""
        if _SECTION_RULE.match(following.strip()):  # a section header
            inside = line.strip() in ("Parameters", "Other Parameters")
            names = []
            continue
        if not inside or _SECTION_RULE.match(line.strip()):
            continue
        if line and not line[0].isspace():
            match = _FIELD.match(line)
            names = []
            if match:
                field = match.group(1) or match.group(2)
                names = [name.strip().lstrip("*") for name in field.split(",") if name.strip()]
        elif line.strip() and names:
            for name in names:
                found.setdefault(name, line.strip())
            names = []
    return found


def summary(target: object) -> str:
    """Return the first line of ``target``'s docstring (empty when it has none).

    Parameters
    ----------
    target : object
        Any object.

    Returns
    -------
    str
        The summary line.
    """
    try:
        documentation = inspect.getdoc(target) or ""
    except Exception:  # an object whose __doc__ raises
        return ""
    return documentation.strip().split("\n", 1)[0]


def candidates(text: str, namespace: dict[str, object] | None = None) -> list[Candidate]:
    """Return the completions for the code ``text`` (up to the cursor).

    Keyword arguments of the call being typed win over names, as in the classic REPL.

    Parameters
    ----------
    text : str
        The editor's text up to the cursor, every line.
    namespace : dict of str to object or None, default=None
        Where names are looked up; ``ggrust_namespace()`` when None.

    Returns
    -------
    list of Candidate
        Possibly empty; never raises.
    """
    namespace = ggrust_namespace() if namespace is None else namespace
    cleaned = code_before(text)
    if cleaned is None:
        return []  # inside a string or a comment
    typed = fragment(cleaned)
    head = typed.split(".", 1)[0]
    stand_in = namespace.get(head)
    if "." in typed and isinstance(stand_in, KernelName) and stand_in.value_type is None:
        return []  # a kernel value of a type the app does not have: nothing to offer
    before = cleaned[: len(cleaned) - len(typed)].rstrip()
    after_equals = before.endswith("=") and not before.endswith(("==", "<=", ">=", "!="))
    if after_equals and not typed:
        return []  # a value comes next, not a keyword
    # after ``name=`` only names complete: the completer sees no open call
    completer = _NamespaceCompleter(namespace, lambda: "" if after_equals else cleaned)
    try:
        matches: list[str] = []
        while (match := completer.complete(typed, len(matches))) is not None:
            matches.append(match)
    except Exception:  # completion must never raise
        return []
    call = _call_at_end(cleaned[: len(cleaned) - len(typed)])
    target = None
    if call is not None and not keyword.iskeyword(call[0]):
        target = completer.lookup(call[0])
    if after_equals:
        target = None
    if target is not None and _takes_aesthetics(call[0] if call else "", target):
        given = set(matches) | {
            f"{name}=" for name in _typed_keywords(cleaned[: len(cleaned) - len(typed)])
        }
        extra = [f"{name}=" for name in AESTHETICS if name.startswith(typed)]
        keywords = [match for match in matches if match.endswith("=")]
        if typed.isidentifier() or not typed:
            matches = (
                keywords
                + [name for name in extra if name not in given]
                + ([] if keywords or extra else matches)
            )
    found: list[Candidate] = []
    for match in matches:
        if match.endswith("=") and target is not None:
            try:
                detail = parameter_lines(target).get(match[:-1], "")
            except TypeError:  # an unhashable target
                detail = ""
            if not detail and match[:-1] in AESTHETICS:
                detail = "aesthetic: a constant, or a column inside aes()"
        else:
            detail = summary(completer.lookup(match.rstrip("(")))
        found.append(Candidate(match, detail))
    return found


def _takes_aesthetics(name: str, target: object) -> bool:
    """Whether ``target`` (called as ``name``) takes aesthetics through ``**kwargs``."""
    short = name.rsplit(".", 1)[-1]
    if isinstance(target, KernelName):
        return False  # a user's own function, even if named ``geom_mine``
    if not (short == "aes" or short.startswith(("geom_", "stat_"))):
        return False
    try:
        parameters = inspect.signature(target).parameters.values()  # ty: ignore[invalid-argument-type]
    except (TypeError, ValueError):
        return False
    return any(parameter.kind is inspect.Parameter.VAR_KEYWORD for parameter in parameters)


def lookup(name: str, namespace: dict[str, object] | None = None) -> object | None:
    """Return the object a dotted name refers to, without calling anything.

    Parameters
    ----------
    name : str
        Such as ``geom_point`` or ``ggrust.ggsave``.
    namespace : dict of str to object or None, default=None
        Where to look; ``ggrust_namespace()`` when None.

    Returns
    -------
    object or None
        None when the name is not there.
    """
    namespace = ggrust_namespace() if namespace is None else namespace
    if not name:
        return None
    try:
        return _NamespaceCompleter(namespace, lambda: "").lookup(name)
    except Exception:  # a lookup must never raise
        return None
