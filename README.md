# text-diff

Myers diff over lines, words or characters, and unified patches that actually
apply — including to files whose line endings are not yours.

## Problem

Writing a diff is easy; writing one whose patches apply is not:

- A diff built on `str.splitlines()` breaks on form feeds, vertical tabs and
  Unicode separators, silently renumbering the file.
- A word diff that drops whitespace cannot rebuild the text it described.
- A patch generated on Linux applies to a Windows file and quietly rewrites
  every line in it, because the inserted lines came out LF among CRLF.
- A patch parser built on `splitlines()` eats the carriage return belonging to
  a CRLF content line.
- A patch applies by line number alone, so a file that moved on is corrupted
  rather than rejected.
- Two edits two lines apart produce two hunks with overlapping context.

All of these are tested here, most of them because they happened.

## Install

```bash
pip install -e ".[dev]"
```

Requires Python 3.10+. No runtime dependencies.

## Usage

### A unified diff

```python
from text_diff import unified_diff

print(unified_diff(before, after, old_name="a/total.py", new_name="b/total.py"))
```

```diff
--- a/total.py
+++ b/total.py
@@ -1,5 +1,7 @@
-def total(items):
+def total(items, *, tax=0.0):
     result = 0
     for item in items:
+        if item.price < 0:
+            raise ValueError("negative price")
         result += item.price
-    return result
+    return result * (1 + tax)
```

### Applying and reversing

```python
from text_diff import apply_patch, make_patch, reverse_patch

patch = make_patch(before, after)

apply_patch(before, patch) == after               # True
apply_patch(after, reverse_patch(patch)) == before  # True
apply_patch(before, str(patch)) == after          # patches round-trip as text
```

A patch refuses to apply to the wrong file:

```python
apply_patch(modified_since, patch)
# PatchError: context mismatch at line 2:
#   expected '    result = 0', found '    result = 1'
```

`strict=False` applies by line number alone — which is exactly how a patch
corrupts a file, so it is opt-in and documented as dangerous.

### Granularity

```python
from text_diff import changes, ratio, word_diff_within

changes(before, after)                    # by line, with line numbers
changes(before, after, by="word")
changes(before, after, by="character")

word_diff_within("the quick brown fox", "the quick red fox")
# [Change(EQUAL, 'the quick '), Change(DELETE, 'brown'),
#  Change(INSERT, 'red'), Change(EQUAL, ' fox')]

ratio(before, after)                      # 0.50  — by line
ratio(before, after, by="word")           # 0.86  — one word changed
```

### Any sequence, not just text

```python
from text_diff import diff_sequences

diff_sequences([1, 2, 3], [1, 9, 3])
# [Edit(EQUAL, ...), Edit(DELETE, ...), Edit(INSERT, ...), Edit(EQUAL, ...)]
```

Anything hashable works — lists of tokens, AST nodes, database rows.

### Command line

```bash
text-diff diff before.py after.py            # coloured when it is a terminal
text-diff diff before.py after.py --stat
text-diff diff before.py after.py --words    # which words moved inside a line
text-diff apply file.txt changes.diff -o out.txt
text-diff apply file.txt changes.diff -R     # undo it
```

```
after.py | 6 ++++--
+4 -2 (3 unchanged), 50.0% similar
```

Exit codes follow `diff`: `0` identical, `1` they differ or a patch failed.

## Decisions worth knowing

**Lines are split with an explicit pattern, not `str.splitlines()`.** That
function also breaks on `\x0b`, `\x0c`, `\x1c`–`\x1e`, `\u2028` and `\u2029`,
so a file containing any of them gets different line numbers than every other
tool reports.

**Word splitting keeps every character**, whitespace and punctuation included.
A word diff that drops spaces cannot rebuild the text it just described, which
makes it useless for anything but display.

**Common prefixes and suffixes are stripped before the search.** Not an
optimisation detail: two 500-line files differing in one middle line would
otherwise pay the full quadratic cost.

**Edits are runs, not items.** A thousand unchanged lines is one edit.

**Nearby changes share a hunk.** Two edits within `2 × context` lines of each
other become one hunk, rather than two with overlapping context.

**Inserted lines adopt the target file's line ending.** A unified diff cannot
carry one — the format's own lines are separated by LF — so an LF patch
applied to a CRLF file would leave it mixed. When the target is consistent, its
ending wins; when it is already mixed, nothing is assumed.

**`parse_patch` splits on LF only.** `splitlines()` would consume the carriage
return that belongs to a CRLF content line and convert it to LF.

**The CLI reads and writes without newline translation.** Python's text mode
would turn every CRLF into LF on the way in and back on the way out — undoing
all of the above.

**An empty line inside a hunk is an unchanged blank line.** Editors and mail
clients strip the single leading space, and refusing such a patch helps nobody.

**`'a'` and `'a\n'` are different files**, and the patch says so with the
`\ No newline at end of file` marker, as git does.

## Architecture

| Module        | Responsibility                                                  |
| ------------- | --------------------------------------------------------------- |
| `sequence.py` | Myers' algorithm over any hashable sequence; `Edit`, `similarity`.    |
| `text.py`     | Splitting text; line, word and character diffs; statistics.            |
| `patch.py`    | Unified diff: format, parse, apply, reverse, line endings.            |
| `cli.py`      | `text-diff diff` and `text-diff apply`.                                |

```
src/text_diff/
    __init__.py  __main__.py  sequence.py  text.py  patch.py  cli.py
tests/
    test_sequence.py   test_text.py   test_patch.py
```

## Tests

```bash
pytest
```

203 tests. The diff itself is checked against invariants rather than fixed
expectations: for every case, the diff must reconstruct the new sequence, each
equal run must match on both sides, and the indices must cover both sequences
exactly with no gaps. The canonical Myers example `abcabba → cbabac` is
asserted to have edit distance 5, so a regression to a non-minimal diff fails.

Patches are checked by round trip: generate, format, parse, apply, and compare
— then reverse and compare again, over ten shapes of edit including empty
files, missing final newlines and a full reordering.

Bugs these tests and the demo caught:

- **The Myers trace recorded the state *before* each edit distance**, shifting
  every backtrack decision by one and emitting a spurious insertion plus a
  zero-length edit.
- **The CLI read and wrote in text mode**, so Windows translated every line
  ending and a round trip through the disk was not byte-identical — found by
  the demo, not by the in-memory tests.
- **`parse_patch` used `str.splitlines()`**, eating the `\r` of CRLF content.
- **An LF patch applied to a CRLF file left it mixed**, which is how a one-line
  change turns into a whole-file rewrite in review.
- **The test helper itself wrote translated text**, which made every assertion
  about line endings meaningless until it was fixed.

## Known limitations

- **No three-way merge.** Two patches against a common ancestor are not
  reconciled; conflicts are not detected or marked.
- **No fuzzy matching.** A patch applies at its stated line or not at all —
  `patch`'s offset search and fuzz factor are not implemented. `strict=False`
  is the only escape, and it checks nothing.
- **One file per patch.** Multi-file diffs (`diff --git` with several
  `---`/`+++` pairs) are not parsed as separate files; the preamble is skipped
  and the last header wins.
- **No binary diffs** and no rename or mode detection.
- **No histogram or patience heuristic.** Myers finds *a* minimal edit script,
  not always the most readable one; a moved block may diff as unrelated
  deletions and insertions.
- **O(ND) time and memory.** Two very large, very different files will be slow
  — the linear-space refinement is not implemented.
- **The word diff is regex-based**, so it tokenises by Unicode word characters
  and does not know about CJK text, where words are not space-separated.

## License

MIT — see [LICENSE](LICENSE).
