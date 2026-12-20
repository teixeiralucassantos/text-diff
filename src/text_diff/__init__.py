"""text-diff: line, word and character diffs with unified patches."""

from .cli import main
from .patch import (
    DEFAULT_CONTEXT,
    NO_NEWLINE,
    Hunk,
    HunkLine,
    Patch,
    PatchError,
    apply_patch,
    dominant_terminator,
    make_patch,
    parse_patch,
    reverse_patch,
    unified_diff,
)
from .sequence import Edit, Op, diff_sequences, similarity
from .text import (
    Change,
    Statistics,
    changes,
    diff_characters,
    diff_lines,
    diff_words,
    ratio,
    split_lines,
    split_words,
    statistics,
    word_diff_within,
)

__version__ = "0.1.0"

__all__ = [
    "DEFAULT_CONTEXT",
    "NO_NEWLINE",
    "Change",
    "Edit",
    "Hunk",
    "HunkLine",
    "Op",
    "Patch",
    "PatchError",
    "Statistics",
    "apply_patch",
    "changes",
    "dominant_terminator",
    "diff_characters",
    "diff_lines",
    "diff_sequences",
    "diff_words",
    "main",
    "make_patch",
    "parse_patch",
    "ratio",
    "reverse_patch",
    "similarity",
    "split_lines",
    "split_words",
    "statistics",
    "unified_diff",
    "word_diff_within",
]
