"""Command-line interface: ``text-diff``."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .patch import PatchError, apply_patch, make_patch, parse_patch, reverse_patch
from .sequence import Op
from .text import ratio, statistics, word_diff_within

#: ANSI colours, used only when the output is a terminal.
_GREEN, _RED, _CYAN, _DIM, _RESET = (
    "\033[32m", "\033[31m", "\033[36m", "\033[2m", "\033[0m",
)


def _read(path: str) -> str:
    """Read a file without translating its line endings.

    ``read_text`` applies universal newlines, which turns every CRLF into LF.
    A CRLF file would then diff as though it were LF and be written back as
    LF, silently rewriting every line in the file — exactly what the careful
    line splitting in this package exists to avoid.
    """
    try:
        with open(path, encoding="utf-8", newline="") as handle:
            return handle.read()
    except FileNotFoundError:
        raise SystemExit(f"error: no such file: {path}")
    except UnicodeDecodeError:
        raise SystemExit(f"error: {path} is not UTF-8 text")


def _write(path: str, text: str) -> None:
    """Write without translating either: the text already has its own endings."""
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)


def _colourise(patch_text: str, *, colour: bool) -> str:
    if not colour:
        return patch_text
    lines = []
    for line in patch_text.splitlines():
        if line.startswith("@@"):
            lines.append(f"{_CYAN}{line}{_RESET}")
        elif line.startswith("+++") or line.startswith("---"):
            lines.append(f"{_DIM}{line}{_RESET}")
        elif line.startswith("+"):
            lines.append(f"{_GREEN}{line}{_RESET}")
        elif line.startswith("-"):
            lines.append(f"{_RED}{line}{_RESET}")
        else:
            lines.append(line)
    return "\n".join(lines) + "\n"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="text-diff",
        description="Diff two text files, or apply a unified patch.",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    diff = commands.add_parser("diff", help="print a unified diff of two files")
    diff.add_argument("old")
    diff.add_argument("new")
    diff.add_argument("-U", "--context", type=int, default=3)
    diff.add_argument("--words", action="store_true",
                      help="also show which words changed inside each line")
    diff.add_argument("--stat", action="store_true", help="summary only")
    diff.add_argument("--colour", "--color", dest="colour",
                      choices=("auto", "always", "never"), default="auto")

    apply_command = commands.add_parser("apply", help="apply a patch to a file")
    apply_command.add_argument("file")
    apply_command.add_argument("patch")
    apply_command.add_argument("-R", "--reverse", action="store_true")
    apply_command.add_argument("-o", "--output", help="write here instead of stdout")
    apply_command.add_argument("--loose", action="store_true",
                               help="do not verify context (dangerous)")

    return parser


def _word_detail(old: str, new: str) -> list[str]:
    """Which words changed, for lines that were replaced."""
    detail = []
    for change in word_diff_within(old, new):
        if change.op is Op.DELETE and change.old.strip():
            detail.append(f"  - {change.old!r}")
        elif change.op is Op.INSERT and change.new.strip():
            detail.append(f"  + {change.new!r}")
    return detail


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.command == "diff":
        old = _read(args.old)
        new = _read(args.new)
        patch = make_patch(
            old, new, old_name=args.old, new_name=args.new, context=args.context
        )

        if patch.is_empty:
            print("files are identical")
            return 0

        if args.stat:
            stats = statistics(old, new)
            print(patch.stat())
            print(f"{stats.format()}, {ratio(old, new):.1%} similar")
            return 1

        colour = args.colour == "always" or (
            args.colour == "auto" and sys.stdout.isatty()
        )
        print(_colourise(patch.format(), colour=colour), end="")

        if args.words:
            print()
            for hunk in patch.hunks:
                removed = "".join(l.text for l in hunk.lines if l.op is Op.DELETE)
                added = "".join(l.text for l in hunk.lines if l.op is Op.INSERT)
                if removed and added:
                    print(hunk.header())
                    for line in _word_detail(removed, added):
                        print(line)
        return 1

    target = _read(args.file)
    patch_text = _read(args.patch)
    try:
        patch = parse_patch(patch_text)
        if args.reverse:
            patch = reverse_patch(patch)
        result = apply_patch(target, patch, strict=not args.loose)
    except PatchError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    if args.output:
        _write(args.output, result)
        print(f"wrote {args.output}")
    else:
        print(result, end="")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
