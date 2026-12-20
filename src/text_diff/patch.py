"""Unified diff: formatting it, parsing it, and applying it."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from .sequence import Edit, Op, diff_sequences
from .text import split_lines

#: Lines of unchanged context around each change.
DEFAULT_CONTEXT = 3

_HUNK_HEADER = re.compile(
    r"^@@ -(?P<old_start>\d+)(?:,(?P<old_count>\d+))? "
    r"\+(?P<new_start>\d+)(?:,(?P<new_count>\d+))? @@"
)

#: What git writes when a file does not end in a newline.
NO_NEWLINE = "\\ No newline at end of file"


CR_ONLY = chr(13)
LF_ONLY = chr(10)
CRLF = CR_ONLY + LF_ONLY


class PatchError(ValueError):
    """A patch that cannot be parsed or cannot be applied."""


@dataclass(frozen=True)
class HunkLine:
    op: Op
    text: str

    @property
    def prefix(self) -> str:
        return {Op.EQUAL: " ", Op.INSERT: "+", Op.DELETE: "-"}[self.op]


@dataclass
class Hunk:
    """One contiguous region of change, with its context."""

    old_start: int
    old_count: int
    new_start: int
    new_count: int
    lines: list[HunkLine] = field(default_factory=list)

    def header(self) -> str:
        old = f"{self.old_start},{self.old_count}" if self.old_count != 1 else f"{self.old_start}"
        new = f"{self.new_start},{self.new_count}" if self.new_count != 1 else f"{self.new_start}"
        return f"@@ -{old} +{new} @@"

    def format(self) -> str:
        body = [self.header()]
        for line in self.lines:
            text = line.text
            if text.endswith("\n"):
                body.append(f"{line.prefix}{text.rstrip(chr(10))}")
            else:
                body.append(f"{line.prefix}{text}")
                body.append(NO_NEWLINE)
        return "\n".join(body)

    @property
    def additions(self) -> int:
        return sum(1 for line in self.lines if line.op is Op.INSERT)

    @property
    def deletions(self) -> int:
        return sum(1 for line in self.lines if line.op is Op.DELETE)


@dataclass
class Patch:
    """A unified diff between two files."""

    old_name: str = "a"
    new_name: str = "b"
    hunks: list[Hunk] = field(default_factory=list)

    def format(self) -> str:
        if not self.hunks:
            return ""
        parts = [f"--- {self.old_name}", f"+++ {self.new_name}"]
        parts.extend(hunk.format() for hunk in self.hunks)
        return "\n".join(parts) + "\n"

    def __str__(self) -> str:
        return self.format()

    @property
    def additions(self) -> int:
        return sum(hunk.additions for hunk in self.hunks)

    @property
    def deletions(self) -> int:
        return sum(hunk.deletions for hunk in self.hunks)

    @property
    def is_empty(self) -> bool:
        return not self.hunks

    def stat(self) -> str:
        """A one-line summary in the shape git uses."""
        changed = self.additions + self.deletions
        if changed == 0:
            return f"{self.new_name} | 0"
        return (
            f"{self.new_name} | {changed} "
            f"{'+' * self.additions}{'-' * self.deletions}"
        )


def make_patch(
    old: str,
    new: str,
    *,
    old_name: str = "a",
    new_name: str = "b",
    context: int = DEFAULT_CONTEXT,
) -> Patch:
    """Build a unified diff between two texts."""
    if context < 0:
        raise ValueError("context cannot be negative")

    old_lines = split_lines(old)
    new_lines = split_lines(new)
    edits = diff_sequences(old_lines, new_lines)

    if all(edit.op is Op.EQUAL for edit in edits):
        return Patch(old_name=old_name, new_name=new_name)

    patch = Patch(old_name=old_name, new_name=new_name)
    index = 0
    while index < len(edits):
        if edits[index].op is Op.EQUAL:
            index += 1
            continue

        # Gather every change close enough to share one hunk, so two edits
        # two lines apart do not produce two hunks with overlapping context.
        first = index
        last = index
        probe = index + 1
        while probe < len(edits):
            if edits[probe].op is not Op.EQUAL:
                last = probe
                probe += 1
                continue
            gap = edits[probe].old_length
            following = probe + 1
            if following < len(edits) and gap <= context * 2:
                probe += 1
                continue
            break

        patch.hunks.append(
            _build_hunk(edits, first, last, old_lines, new_lines, context)
        )
        index = last + 1

    return patch


def _build_hunk(
    edits: Sequence[Edit],
    first: int,
    last: int,
    old_lines: Sequence[str],
    new_lines: Sequence[str],
    context: int,
) -> Hunk:
    lines: list[HunkLine] = []

    leading = edits[first - 1] if first > 0 else None
    old_start = edits[first].old_start
    new_start = edits[first].new_start
    if leading is not None and leading.op is Op.EQUAL:
        take = min(context, leading.old_length)
        for offset in range(leading.old_end - take, leading.old_end):
            lines.append(HunkLine(Op.EQUAL, old_lines[offset]))
        old_start -= take
        new_start -= take

    for edit in edits[first : last + 1]:
        if edit.op is Op.EQUAL:
            for offset in range(edit.old_start, edit.old_end):
                lines.append(HunkLine(Op.EQUAL, old_lines[offset]))
        elif edit.op is Op.DELETE:
            for offset in range(edit.old_start, edit.old_end):
                lines.append(HunkLine(Op.DELETE, old_lines[offset]))
        else:
            for offset in range(edit.new_start, edit.new_end):
                lines.append(HunkLine(Op.INSERT, new_lines[offset]))

    trailing = edits[last + 1] if last + 1 < len(edits) else None
    if trailing is not None and trailing.op is Op.EQUAL:
        take = min(context, trailing.old_length)
        for offset in range(trailing.old_start, trailing.old_start + take):
            lines.append(HunkLine(Op.EQUAL, old_lines[offset]))

    old_count = sum(1 for line in lines if line.op in (Op.EQUAL, Op.DELETE))
    new_count = sum(1 for line in lines if line.op in (Op.EQUAL, Op.INSERT))

    return Hunk(
        # Unified diff line numbers are 1-based, and a zero-length side is
        # reported as starting at 0, which is what git does.
        old_start=old_start + 1 if old_count else 0,
        old_count=old_count,
        new_start=new_start + 1 if new_count else 0,
        new_count=new_count,
        lines=lines,
    )


def unified_diff(
    old: str,
    new: str,
    *,
    old_name: str = "a",
    new_name: str = "b",
    context: int = DEFAULT_CONTEXT,
) -> str:
    return make_patch(
        old, new, old_name=old_name, new_name=new_name, context=context
    ).format()


def parse_patch(text: str) -> Patch:
    """Read a unified diff back into a :class:`Patch`."""
    # Split on LF only. ``str.splitlines`` also breaks on CR, which would eat
    # the carriage return belonging to a CRLF content line and silently
    # convert it to LF. In a unified diff the patch's own lines are separated
    # by LF; a CR before that LF is part of the content.
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    patch = Patch()
    hunk: Hunk | None = None
    index = 0

    while index < len(lines):
        line = lines[index]

        if line.startswith("--- "):
            patch.old_name = line[4:].strip()
            index += 1
            continue
        if line.startswith("+++ "):
            patch.new_name = line[4:].strip()
            index += 1
            continue

        match = _HUNK_HEADER.match(line)
        if match:
            hunk = Hunk(
                old_start=int(match.group("old_start")),
                old_count=int(match.group("old_count") or 1),
                new_start=int(match.group("new_start")),
                new_count=int(match.group("new_count") or 1),
            )
            patch.hunks.append(hunk)
            index += 1
            continue

        if hunk is None:
            # Anything before the first hunk header is a preamble, not content.
            index += 1
            continue

        if line == NO_NEWLINE:
            if hunk.lines:
                last = hunk.lines[-1]
                hunk.lines[-1] = HunkLine(last.op, last.text.rstrip("\n"))
            index += 1
            continue

        if not line:
            # An empty line in a hunk body is an unchanged empty line whose
            # single space was stripped by an editor or a mail client.
            hunk.lines.append(HunkLine(Op.EQUAL, "\n"))
            index += 1
            continue

        marker, body = line[0], line[1:]
        if marker == " ":
            hunk.lines.append(HunkLine(Op.EQUAL, body + "\n"))
        elif marker == "+":
            hunk.lines.append(HunkLine(Op.INSERT, body + "\n"))
        elif marker == "-":
            hunk.lines.append(HunkLine(Op.DELETE, body + "\n"))
        else:
            raise PatchError(f"unexpected line in hunk: {line!r}")
        index += 1

    return patch


def dominant_terminator(lines: Sequence[str]) -> str | None:
    """The line ending a file uses throughout, or ``None`` if it is mixed.

    A unified diff cannot carry a line ending: the format's own lines are
    separated by LF. So an LF patch applied to a CRLF file would insert LF
    lines among CRLF ones, leaving the file mixed. When the target is
    consistent, inserted lines adopt its ending; when it is already mixed,
    nothing is assumed.
    """
    endings = {
        line[-2:] if line.endswith(CRLF) else line[-1:]
        for line in lines
        if line.endswith((CRLF, LF_ONLY, CR_ONLY))
    }
    if len(endings) == 1:
        return endings.pop()
    return None


def _reterminate(text: str, terminator: str | None) -> str:
    """Give ``text`` the target file's line ending, if it has one to give."""
    if terminator is None:
        return text
    if text.endswith(CRLF):
        body = text[:-2]
    elif text.endswith((LF_ONLY, CR_ONLY)):
        body = text[:-1]
    else:
        # No terminator at all: the last line of a file without a final
        # newline, which must stay that way.
        return text
    return body + terminator


def apply_patch(old: str, patch: Patch | str, *, strict: bool = True) -> str:
    """Apply a patch to ``old`` and return the result.

    ``strict`` verifies that the context and deleted lines match what the
    patch expects. Turning it off applies by line number alone, which is how a
    patch silently corrupts a file that moved on.
    """
    if isinstance(patch, str):
        patch = parse_patch(patch)

    old_lines = split_lines(old)
    terminator = dominant_terminator(old_lines)
    result: list[str] = []
    cursor = 0

    for hunk in patch.hunks:
        start = max(0, hunk.old_start - 1)
        if start > len(old_lines):
            raise PatchError(
                f"hunk starts at line {hunk.old_start} but the file has "
                f"{len(old_lines)} line(s)"
            )
        if start < cursor:
            raise PatchError(
                f"hunk at line {hunk.old_start} overlaps the previous one"
            )

        result.extend(old_lines[cursor:start])
        cursor = start

        for line in hunk.lines:
            if line.op is Op.INSERT:
                result.append(_reterminate(line.text, terminator))
                continue

            if cursor >= len(old_lines):
                raise PatchError(
                    f"patch expects more lines than the file has at line {cursor + 1}"
                )

            actual = old_lines[cursor]
            if strict and actual.rstrip("\r\n") != line.text.rstrip("\r\n"):
                raise PatchError(
                    f"context mismatch at line {cursor + 1}: "
                    f"expected {line.text.rstrip()!r}, found {actual.rstrip()!r}"
                )

            if line.op is Op.EQUAL:
                result.append(actual)
            cursor += 1

    result.extend(old_lines[cursor:])
    return "".join(result)


def reverse_patch(patch: Patch) -> Patch:
    """The patch that undoes this one."""
    flipped = Patch(old_name=patch.new_name, new_name=patch.old_name)
    for hunk in patch.hunks:
        lines = [
            HunkLine(
                {Op.EQUAL: Op.EQUAL, Op.INSERT: Op.DELETE, Op.DELETE: Op.INSERT}[
                    line.op
                ],
                line.text,
            )
            for line in hunk.lines
        ]
        flipped.hunks.append(
            Hunk(
                old_start=hunk.new_start,
                old_count=hunk.new_count,
                new_start=hunk.old_start,
                new_count=hunk.old_count,
                lines=lines,
            )
        )
    return flipped
