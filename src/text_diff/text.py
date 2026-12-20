"""Diffing text: lines, words and characters."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from .sequence import Edit, Op, diff_sequences, similarity

#: Splits into words, whitespace runs and single punctuation marks, keeping
#: every piece. Dropping whitespace would make the diff unable to rebuild the
#: text, which is the whole point of a word diff.
_WORD = re.compile(r"\w+|\s+|[^\w\s]")

#: Recognises every line terminator, so a file with mixed endings does not
#: diff as one enormous line.
_LINE = re.compile(r"[^\r\n]*(?:\r\n|\r|\n|$)")


def split_lines(text: str, *, keepends: bool = True) -> list[str]:
    """Split into lines, keeping terminators by default.

    ``str.splitlines`` also splits on form feed, vertical tab and several
    Unicode separators, which silently changes the line numbering of any text
    containing them.
    """
    if not text:
        return []
    lines = [match.group() for match in _LINE.finditer(text) if match.group()]
    if not keepends:
        return [line.rstrip("\r\n") for line in lines]
    return lines


def split_words(text: str) -> list[str]:
    return _WORD.findall(text)


@dataclass(frozen=True)
class Change:
    """One change, as text rather than as indices."""

    op: Op
    old: str = ""
    new: str = ""
    old_line: int = 0
    new_line: int = 0

    @property
    def is_change(self) -> bool:
        return self.op is not Op.EQUAL


def diff_lines(old: str, new: str) -> list[Edit]:
    """Edits between two texts, by line."""
    return diff_sequences(split_lines(old), split_lines(new))


def diff_words(old: str, new: str) -> list[Edit]:
    """Edits between two texts, by word."""
    return diff_sequences(split_words(old), split_words(new))


def diff_characters(old: str, new: str) -> list[Edit]:
    return diff_sequences(list(old), list(new))


def changes(old: str, new: str, *, by: str = "line") -> list[Change]:
    """A readable list of changes, with line numbers for the line mode."""
    if by == "line":
        old_items, new_items = split_lines(old), split_lines(new)
    elif by == "word":
        old_items, new_items = split_words(old), split_words(new)
    elif by == "character":
        old_items, new_items = list(old), list(new)
    else:
        raise ValueError(f"unknown granularity: {by!r}; use line, word or character")

    result: list[Change] = []
    for edit in diff_sequences(old_items, new_items):
        result.append(
            Change(
                op=edit.op,
                old="".join(old_items[edit.old_start : edit.old_end]),
                new="".join(new_items[edit.new_start : edit.new_end]),
                old_line=edit.old_start + 1,
                new_line=edit.new_start + 1,
            )
        )
    return result


def word_diff_within(old_line: str, new_line: str) -> list[Change]:
    """A word-level diff of two lines, for highlighting what changed inside.

    A line diff says "this line was replaced"; this says which words moved,
    which is what a reviewer actually wants to see.
    """
    words_old, words_new = split_words(old_line), split_words(new_line)
    result: list[Change] = []
    for edit in diff_sequences(words_old, words_new):
        result.append(
            Change(
                op=edit.op,
                old="".join(words_old[edit.old_start : edit.old_end]),
                new="".join(words_new[edit.new_start : edit.new_end]),
            )
        )
    return result


@dataclass(frozen=True)
class Statistics:
    """How much changed."""

    added: int = 0
    removed: int = 0
    unchanged: int = 0

    @property
    def total(self) -> int:
        return self.added + self.removed + self.unchanged

    @property
    def changed(self) -> int:
        return self.added + self.removed

    def format(self) -> str:
        if self.changed == 0:
            return "no changes"
        parts = []
        if self.added:
            parts.append(f"+{self.added}")
        if self.removed:
            parts.append(f"-{self.removed}")
        return f"{' '.join(parts)} ({self.unchanged} unchanged)"


def statistics(old: str, new: str, *, by: str = "line") -> Statistics:
    added = removed = unchanged = 0
    for change in changes(old, new, by=by):
        count = len(split_lines(change.old or change.new)) if by == "line" else 1
        if change.op is Op.INSERT:
            added += len(split_lines(change.new)) if by == "line" else 1
        elif change.op is Op.DELETE:
            removed += len(split_lines(change.old)) if by == "line" else 1
        else:
            unchanged += len(split_lines(change.old)) if by == "line" else 1
    return Statistics(added=added, removed=removed, unchanged=unchanged)


def ratio(old: str, new: str, *, by: str = "line") -> float:
    """How similar two texts are, from 0.0 to 1.0."""
    if by == "line":
        return similarity(split_lines(old), split_lines(new))
    if by == "word":
        return similarity(split_words(old), split_words(new))
    if by == "character":
        return similarity(list(old), list(new))
    raise ValueError(f"unknown granularity: {by!r}")
