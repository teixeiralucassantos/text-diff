"""The diff algorithm itself: Myers' shortest edit script."""

from __future__ import annotations

from collections.abc import Hashable, Sequence
from dataclasses import dataclass
from enum import Enum


class Op(str, Enum):
    EQUAL = "equal"
    INSERT = "insert"
    DELETE = "delete"


@dataclass(frozen=True)
class Edit:
    """One run of equal, inserted or deleted items.

    Runs rather than single items: a diff of a thousand unchanged lines should
    be one edit, not a thousand.
    """

    op: Op
    old_start: int
    old_end: int
    new_start: int
    new_end: int

    @property
    def old_length(self) -> int:
        return self.old_end - self.old_start

    @property
    def new_length(self) -> int:
        return self.new_end - self.new_start

    def old_slice(self, sequence: Sequence):
        return sequence[self.old_start : self.old_end]

    def new_slice(self, sequence: Sequence):
        return sequence[self.new_start : self.new_end]


def _common_prefix(old: Sequence[Hashable], new: Sequence[Hashable]) -> int:
    limit = min(len(old), len(new))
    index = 0
    while index < limit and old[index] == new[index]:
        index += 1
    return index


def _common_suffix(old: Sequence[Hashable], new: Sequence[Hashable], floor: int) -> int:
    limit = min(len(old), len(new)) - floor
    index = 0
    while index < limit and old[len(old) - 1 - index] == new[len(new) - 1 - index]:
        index += 1
    return index


def _myers_trace(old: Sequence[Hashable], new: Sequence[Hashable]) -> list[dict[int, int]]:
    """Record the furthest-reaching path on each diagonal, per edit distance.

    This is the greedy half of Myers' algorithm. Each entry is the state
    *after* finishing one edit distance, which is what the backtrack needs:
    recording the state before it instead shifts every decision by one and
    produces spurious edits.
    """
    n, m = len(old), len(new)
    maximum = n + m
    furthest = {1: 0}
    trace: list[dict[int, int]] = []

    for distance in range(maximum + 1):
        for diagonal in range(-distance, distance + 1, 2):
            # Choose the move that reaches further: down (insert) when the
            # diagonal below is behind, right (delete) otherwise.
            if diagonal == -distance or (
                diagonal != distance
                and furthest.get(diagonal - 1, -1) < furthest.get(diagonal + 1, -1)
            ):
                x = furthest.get(diagonal + 1, 0)
            else:
                x = furthest.get(diagonal - 1, 0) + 1

            y = x - diagonal
            while x < n and y < m and old[x] == new[y]:
                x += 1
                y += 1
            furthest[diagonal] = x

            if x >= n and y >= m:
                trace.append(dict(furthest))
                return trace

        trace.append(dict(furthest))

    return trace  # pragma: no cover - unreachable for finite sequences


def _backtrack(trace: list[dict[int, int]], n: int, m: int) -> list[tuple[int, int, int, int]]:
    """Walk the trace backwards into concrete moves.

    Each move is ``(old_from, new_from, old_to, new_to)``: a diagonal step is
    a match, a horizontal one a deletion, a vertical one an insertion.
    """
    moves: list[tuple[int, int, int, int]] = []
    x, y = n, m

    for distance in range(len(trace) - 1, -1, -1):
        furthest = trace[distance]
        diagonal = x - y

        if diagonal == -distance or (
            diagonal != distance
            and furthest.get(diagonal - 1, -1) < furthest.get(diagonal + 1, -1)
        ):
            previous_diagonal = diagonal + 1
        else:
            previous_diagonal = diagonal - 1

        previous_x = furthest.get(previous_diagonal, 0)
        previous_y = previous_x - previous_diagonal

        # Walk back along the snake of matches first.
        while x > previous_x and y > previous_y:
            moves.append((x - 1, y - 1, x, y))
            x -= 1
            y -= 1

        if distance > 0:
            moves.append((previous_x, previous_y, x, y))

        x, y = previous_x, previous_y

    moves.reverse()
    return moves


def diff_sequences(old: Sequence[Hashable], new: Sequence[Hashable]) -> list[Edit]:
    """The shortest edit script turning ``old`` into ``new``, as runs.

    Common prefixes and suffixes are stripped first. This is not an
    optimisation detail: two files differing in one line in the middle would
    otherwise cost the full quadratic search.
    """
    prefix = _common_prefix(old, new)
    suffix = _common_suffix(old, new, prefix)

    core_old = old[prefix : len(old) - suffix]
    core_new = new[prefix : len(new) - suffix]

    edits: list[Edit] = []
    if prefix:
        edits.append(Edit(Op.EQUAL, 0, prefix, 0, prefix))

    if core_old and not core_new:
        edits.append(
            Edit(Op.DELETE, prefix, prefix + len(core_old), prefix, prefix)
        )
    elif core_new and not core_old:
        edits.append(
            Edit(Op.INSERT, prefix, prefix, prefix, prefix + len(core_new))
        )
    elif core_old and core_new:
        trace = _myers_trace(core_old, core_new)
        moves = _backtrack(trace, len(core_old), len(core_new))
        edits.extend(_moves_to_edits(moves, offset_old=prefix, offset_new=prefix))

    if suffix:
        edits.append(
            Edit(
                Op.EQUAL,
                len(old) - suffix,
                len(old),
                len(new) - suffix,
                len(new),
            )
        )

    return _merge_runs(edits)


def _moves_to_edits(
    moves: list[tuple[int, int, int, int]], *, offset_old: int, offset_new: int
) -> list[Edit]:
    edits: list[Edit] = []
    for previous_x, previous_y, x, y in moves:
        if x == previous_x:
            op = Op.INSERT
        elif y == previous_y:
            op = Op.DELETE
        else:
            op = Op.EQUAL
        edits.append(
            Edit(
                op,
                previous_x + offset_old,
                x + offset_old,
                previous_y + offset_new,
                y + offset_new,
            )
        )
    return edits


def _merge_runs(edits: Sequence[Edit]) -> list[Edit]:
    """Collapse consecutive edits of the same kind into one run."""
    merged: list[Edit] = []
    for edit in edits:
        if edit.old_length == 0 and edit.new_length == 0:
            continue
        if merged and merged[-1].op is edit.op:
            previous = merged[-1]
            merged[-1] = Edit(
                edit.op,
                previous.old_start,
                edit.old_end,
                previous.new_start,
                edit.new_end,
            )
        else:
            merged.append(edit)
    return merged


def similarity(old: Sequence[Hashable], new: Sequence[Hashable]) -> float:
    """How much of the two sequences is shared, from 0.0 to 1.0."""
    total = len(old) + len(new)
    if total == 0:
        # Two empty sequences are identical, not undefined.
        return 1.0
    common = sum(
        edit.old_length for edit in diff_sequences(old, new) if edit.op is Op.EQUAL
    )
    return 2.0 * common / total
