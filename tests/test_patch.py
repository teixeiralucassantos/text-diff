import pytest

from text_diff import (
    NO_NEWLINE,
    Op,
    PatchError,
    apply_patch,
    make_patch,
    parse_patch,
    reverse_patch,
    unified_diff,
)

NUMBERED = "".join(f"line {i}\n" for i in range(1, 21))


def change_line(text, number, replacement):
    lines = text.splitlines(keepends=True)
    lines[number - 1] = replacement
    return "".join(lines)


class TestMakePatch:
    def test_identical_text_produces_nothing(self):
        assert make_patch("a\nb\n", "a\nb\n").is_empty

    def test_an_empty_patch_formats_as_nothing(self):
        assert make_patch("a\n", "a\n").format() == ""

    def test_a_single_change(self):
        patch = make_patch("a\nb\nc\n", "a\nX\nc\n")
        assert len(patch.hunks) == 1
        assert patch.additions == 1 and patch.deletions == 1

    def test_the_header_names_the_files(self):
        patch = make_patch("a\n", "b\n", old_name="a/f.txt", new_name="b/f.txt")
        assert "--- a/f.txt" in patch.format()
        assert "+++ b/f.txt" in patch.format()

    def test_context_lines_surround_the_change(self):
        patch = make_patch(NUMBERED, change_line(NUMBERED, 10, "changed\n"))
        body = patch.format()
        assert " line 7\n" in body and " line 12\n" in body
        assert " line 6\n" not in body

    def test_context_can_be_widened(self):
        patch = make_patch(
            NUMBERED, change_line(NUMBERED, 10, "changed\n"), context=5
        )
        assert " line 5\n" in patch.format()

    def test_zero_context_shows_only_the_change(self):
        patch = make_patch(NUMBERED, change_line(NUMBERED, 10, "changed\n"), context=0)
        body = patch.format()
        assert "-line 10" in body and "+changed" in body
        assert " line 9" not in body

    def test_negative_context_is_refused(self):
        with pytest.raises(ValueError, match="cannot be negative"):
            make_patch("a\n", "b\n", context=-1)

    def test_nearby_changes_share_one_hunk(self):
        """Two edits two lines apart must not make two hunks with overlapping
        context."""
        new = change_line(change_line(NUMBERED, 10, "ten\n"), 12, "twelve\n")
        assert len(make_patch(NUMBERED, new).hunks) == 1

    def test_distant_changes_get_separate_hunks(self):
        new = change_line(change_line(NUMBERED, 2, "two\n"), 19, "nineteen\n")
        assert len(make_patch(NUMBERED, new).hunks) == 2

    def test_hunk_headers_count_the_lines(self):
        patch = make_patch("a\nb\nc\n", "a\nX\nc\n")
        header = patch.hunks[0].header()
        assert header == "@@ -1,3 +1,3 @@"

    def test_a_single_line_count_is_omitted(self):
        """Git writes '@@ -1 +1 @@' rather than '@@ -1,1 +1,1 @@'."""
        patch = make_patch("a\n", "b\n", context=0)
        assert patch.hunks[0].header() == "@@ -1 +1 @@"

    def test_an_insertion_into_an_empty_file(self):
        patch = make_patch("", "a\nb\n")
        assert patch.additions == 2 and patch.deletions == 0

    def test_a_deletion_to_an_empty_file(self):
        patch = make_patch("a\nb\n", "")
        assert patch.deletions == 2 and patch.additions == 0

    def test_a_missing_final_newline_is_marked(self):
        patch = make_patch("a\nb\n", "a\nb")
        assert NO_NEWLINE in patch.format()

    def test_stat_summarises(self):
        patch = make_patch("a\nb\nc\n", "a\nX\nc\nd\n", new_name="f.txt")
        assert patch.stat().startswith("f.txt | 3")


class TestUnifiedDiff:
    def test_produces_a_complete_patch(self):
        text = unified_diff("a\nb\n", "a\nX\n", old_name="old", new_name="new")
        assert text.startswith("--- old\n+++ new\n@@")

    def test_ends_with_a_newline(self):
        assert unified_diff("a\n", "b\n").endswith("\n")

    def test_identical_text_is_empty(self):
        assert unified_diff("a\n", "a\n") == ""


class TestApplyPatch:
    CASES = [
        ("a\nb\nc\n", "a\nX\nc\n"),
        (NUMBERED, change_line(NUMBERED, 10, "changed\n")),
        (NUMBERED, change_line(change_line(NUMBERED, 2, "two\n"), 19, "nineteen\n")),
        ("", "a\nb\n"),
        ("a\nb\n", ""),
        ("a\nb\n", "a\nb\nc\n"),
        ("a\nb\nc\n", "a\n"),
        ("a\nb\n", "a\nb"),
        ("a\nb", "a\nb\n"),
        ("one\ntwo\nthree\n", "three\ntwo\none\n"),
    ]

    @pytest.mark.parametrize("old,new", CASES)
    def test_a_patch_reproduces_the_new_text(self, old, new):
        """The invariant the whole module exists for."""
        assert apply_patch(old, make_patch(old, new)) == new

    @pytest.mark.parametrize("old,new", CASES)
    def test_a_patch_survives_a_round_trip_through_text(self, old, new):
        formatted = unified_diff(old, new)
        if not formatted:
            assert old == new
            return
        assert apply_patch(old, parse_patch(formatted)) == new

    @pytest.mark.parametrize("old,new", CASES)
    def test_the_reverse_patch_undoes_it(self, old, new):
        patch = make_patch(old, new)
        assert apply_patch(new, reverse_patch(patch)) == old

    def test_applying_an_empty_patch_changes_nothing(self):
        assert apply_patch("a\nb\n", make_patch("a\nb\n", "a\nb\n")) == "a\nb\n"

    def test_a_patch_can_be_applied_from_its_text(self):
        assert apply_patch("a\nb\n", unified_diff("a\nb\n", "a\nX\n")) == "a\nX\n"

    def test_a_context_mismatch_is_refused(self):
        """Applying by line number alone is how a patch corrupts a file that
        moved on."""
        patch = make_patch("a\nb\nc\n", "a\nX\nc\n")
        with pytest.raises(PatchError, match="context mismatch"):
            apply_patch("a\nDIFFERENT\nc\n", patch)

    def test_a_mismatch_names_the_line(self):
        patch = make_patch("a\nb\nc\n", "a\nX\nc\n")
        with pytest.raises(PatchError, match="line 2"):
            apply_patch("a\nDIFFERENT\nc\n", patch)

    def test_strict_can_be_switched_off(self):
        patch = make_patch("a\nb\nc\n", "a\nX\nc\n")
        assert apply_patch("a\nDIFFERENT\nc\n", patch, strict=False) == "a\nX\nc\n"

    def test_a_hunk_past_the_end_of_the_file_is_refused(self):
        patch = parse_patch("--- a\n+++ b\n@@ -50,1 +50,1 @@\n-x\n+y\n")
        with pytest.raises(PatchError, match="has 2 line"):
            apply_patch("a\nb\n", patch)

    def test_a_patch_expecting_more_lines_is_refused(self):
        patch = parse_patch("--- a\n+++ b\n@@ -1,3 +1,3 @@\n a\n b\n-c\n+X\n")
        with pytest.raises(PatchError, match="more lines than the file has"):
            apply_patch("a\nb\n", patch)

    def test_overlapping_hunks_are_refused(self):
        patch = parse_patch(
            "--- a\n+++ b\n@@ -1,2 +1,2 @@\n-a\n+X\n b\n@@ -1,2 +1,2 @@\n-a\n+Y\n b\n"
        )
        with pytest.raises(PatchError, match="overlaps"):
            apply_patch("a\nb\nc\n", patch)


class TestParsePatch:
    def test_reads_the_file_names(self):
        patch = parse_patch("--- old.txt\n+++ new.txt\n@@ -1 +1 @@\n-a\n+b\n")
        assert patch.old_name == "old.txt" and patch.new_name == "new.txt"

    def test_reads_hunk_boundaries(self):
        patch = parse_patch("--- a\n+++ b\n@@ -5,3 +5,4 @@\n a\n-b\n+X\n+Y\n a\n")
        hunk = patch.hunks[0]
        assert hunk.old_start == 5 and hunk.old_count == 3
        assert hunk.new_start == 5 and hunk.new_count == 4

    def test_a_header_without_counts_means_one_line(self):
        patch = parse_patch("--- a\n+++ b\n@@ -1 +1 @@\n-a\n+b\n")
        assert patch.hunks[0].old_count == 1

    def test_classifies_each_line(self):
        patch = parse_patch("--- a\n+++ b\n@@ -1,2 +1,2 @@\n a\n-b\n+X\n")
        assert [line.op for line in patch.hunks[0].lines] == [
            Op.EQUAL,
            Op.DELETE,
            Op.INSERT,
        ]

    def test_a_preamble_before_the_first_hunk_is_ignored(self):
        text = "diff --git a/f b/f\nindex 1234..5678 100644\n--- a/f\n+++ b/f\n@@ -1 +1 @@\n-a\n+b\n"
        patch = parse_patch(text)
        assert len(patch.hunks) == 1 and patch.old_name == "a/f"

    def test_an_empty_line_in_a_hunk_is_an_unchanged_blank(self):
        """Editors and mail clients strip the single leading space."""
        patch = parse_patch("--- a\n+++ b\n@@ -1,3 +1,3 @@\n a\n\n-b\n+X\n")
        assert patch.hunks[0].lines[1] == type(patch.hunks[0].lines[1])(Op.EQUAL, "\n")

    def test_the_no_newline_marker_strips_the_terminator(self):
        patch = parse_patch(f"--- a\n+++ b\n@@ -1 +1 @@\n-a\n+b\n{NO_NEWLINE}\n")
        assert patch.hunks[0].lines[-1].text == "b"

    def test_an_unexpected_line_is_refused(self):
        with pytest.raises(PatchError, match="unexpected line"):
            parse_patch("--- a\n+++ b\n@@ -1 +1 @@\n?what\n")

    def test_formatting_a_parsed_patch_round_trips(self):
        original = unified_diff(NUMBERED, change_line(NUMBERED, 10, "changed\n"))
        assert parse_patch(original).format() == original

    def test_a_multi_hunk_patch_round_trips(self):
        new = change_line(change_line(NUMBERED, 2, "two\n"), 19, "nineteen\n")
        original = unified_diff(NUMBERED, new)
        assert parse_patch(original).format() == original


class TestReversePatch:
    def test_swaps_the_names(self):
        patch = make_patch("a\n", "b\n", old_name="old", new_name="new")
        flipped = reverse_patch(patch)
        assert flipped.old_name == "new" and flipped.new_name == "old"

    def test_swaps_additions_and_deletions(self):
        patch = make_patch("a\nb\nc\n", "a\nX\nc\nd\n")
        flipped = reverse_patch(patch)
        assert flipped.additions == patch.deletions
        assert flipped.deletions == patch.additions

    def test_reversing_twice_restores_the_original(self):
        patch = make_patch(NUMBERED, change_line(NUMBERED, 10, "changed\n"))
        assert reverse_patch(reverse_patch(patch)).format() == patch.format()

    def test_the_reverse_of_an_empty_patch_is_empty(self):
        assert reverse_patch(make_patch("a\n", "a\n")).is_empty


class TestRealisticEdits:
    """Whole-file edits of the shape a code review produces."""

    BEFORE = """def total(items):
    result = 0
    for item in items:
        result += item.price
    return result
"""

    AFTER = """def total(items, *, tax=0.0):
    result = 0
    for item in items:
        if item.price < 0:
            raise ValueError("negative price")
        result += item.price
    return result * (1 + tax)
"""

    def test_the_patch_applies(self):
        patch = make_patch(self.BEFORE, self.AFTER, old_name="a/t.py", new_name="b/t.py")
        assert apply_patch(self.BEFORE, patch) == self.AFTER

    def test_the_patch_round_trips_through_text(self):
        text = unified_diff(self.BEFORE, self.AFTER)
        assert apply_patch(self.BEFORE, parse_patch(text)) == self.AFTER

    def test_it_reverses(self):
        patch = make_patch(self.BEFORE, self.AFTER)
        assert apply_patch(self.AFTER, reverse_patch(patch)) == self.BEFORE

    def test_unchanged_lines_are_not_rewritten(self):
        patch = make_patch(self.BEFORE, self.AFTER)
        body = patch.format()
        assert "-    for item in items:" not in body
        assert "    for item in items:" in body

    def test_it_applies_to_the_file_it_was_made_from_only(self):
        patch = make_patch(self.BEFORE, self.AFTER)
        with pytest.raises(PatchError):
            apply_patch(self.BEFORE.replace("result = 0", "result = 1"), patch)


class TestCLI:
    def write(self, tmp_path, name, content):
        """Write bytes, not translated text: a helper that turns LF into CRLF
        makes every assertion about line endings meaningless."""
        path = tmp_path / name
        path.write_bytes(content.encode("utf-8"))
        return str(path)

    def test_diff_prints_a_patch(self, tmp_path, capsys):
        from text_diff.cli import main

        old = self.write(tmp_path, "old.txt", "a\nb\nc\n")
        new = self.write(tmp_path, "new.txt", "a\nX\nc\n")
        assert main(["diff", old, new, "--colour", "never"]) == 1
        output = capsys.readouterr().out
        assert "-b" in output and "+X" in output

    def test_identical_files_exit_zero(self, tmp_path, capsys):
        from text_diff.cli import main

        old = self.write(tmp_path, "a.txt", "same\n")
        new = self.write(tmp_path, "b.txt", "same\n")
        assert main(["diff", old, new]) == 0
        assert "identical" in capsys.readouterr().out

    def test_stat_summarises(self, tmp_path, capsys):
        from text_diff.cli import main

        old = self.write(tmp_path, "old.txt", "a\nb\n")
        new = self.write(tmp_path, "new.txt", "a\nX\n")
        main(["diff", old, new, "--stat"])
        assert "similar" in capsys.readouterr().out

    def test_words_shows_the_inner_change(self, tmp_path, capsys):
        from text_diff.cli import main

        old = self.write(tmp_path, "old.txt", "the quick brown fox\n")
        new = self.write(tmp_path, "new.txt", "the quick red fox\n")
        main(["diff", old, new, "--words", "--colour", "never"])
        output = capsys.readouterr().out
        assert "'brown'" in output and "'red'" in output

    def test_colour_can_be_forced(self, tmp_path, capsys):
        from text_diff.cli import main

        old = self.write(tmp_path, "old.txt", "a\n")
        new = self.write(tmp_path, "new.txt", "b\n")
        main(["diff", old, new, "--colour", "always"])
        assert "\033[32m" in capsys.readouterr().out

    def test_apply_writes_the_result(self, tmp_path, capsys):
        from text_diff.cli import main

        target = self.write(tmp_path, "f.txt", "a\nb\nc\n")
        patch = self.write(
            tmp_path, "p.diff", unified_diff("a\nb\nc\n", "a\nX\nc\n")
        )
        output = tmp_path / "out.txt"
        assert main(["apply", target, patch, "-o", str(output)]) == 0
        assert output.read_text(encoding="utf-8") == "a\nX\nc\n"

    def test_apply_reverse(self, tmp_path, capsys):
        from text_diff.cli import main

        target = self.write(tmp_path, "f.txt", "a\nX\nc\n")
        patch = self.write(
            tmp_path, "p.diff", unified_diff("a\nb\nc\n", "a\nX\nc\n")
        )
        main(["apply", target, patch, "-R"])
        assert capsys.readouterr().out == "a\nb\nc\n"

    def test_apply_refuses_a_mismatch(self, tmp_path, capsys):
        from text_diff.cli import main

        target = self.write(tmp_path, "f.txt", "a\nDIFFERENT\nc\n")
        patch = self.write(
            tmp_path, "p.diff", unified_diff("a\nb\nc\n", "a\nX\nc\n")
        )
        assert main(["apply", target, patch]) == 1
        assert "context mismatch" in capsys.readouterr().err

    def test_a_missing_file_exits(self, tmp_path):
        from text_diff.cli import main

        with pytest.raises(SystemExit, match="no such file"):
            main(["diff", str(tmp_path / "nope.txt"), str(tmp_path / "also.txt")])

    def test_a_round_trip_through_files_is_byte_identical(self, tmp_path):
        """Caught a real bug: the CLI read and wrote in text mode, so Windows
        translated every line ending and silently rewrote the whole file."""
        from text_diff.cli import main

        before = "def f():\n    return 1\n"
        after = "def f():\n    return 2\n"
        old = self.write(tmp_path, "old.py", before)
        new = self.write(tmp_path, "new.py", after)
        patch = tmp_path / "p.diff"
        rebuilt = tmp_path / "rebuilt.py"

        main(["diff", old, new, "--colour", "never"])
        patch.write_bytes(
            unified_diff(before, after, old_name=old, new_name=new).encode("utf-8")
        )
        main(["apply", old, str(patch), "-o", str(rebuilt)])

        assert rebuilt.read_bytes() == (tmp_path / "new.py").read_bytes()

    def test_crlf_files_keep_their_endings(self, tmp_path):
        """A CRLF file must not come back as LF, which would rewrite every
        line in it."""
        from text_diff.cli import main

        before = "a\r\nb\r\nc\r\n"
        after = "a\r\nX\r\nc\r\n"
        old = tmp_path / "old.txt"
        old.write_bytes(before.encode("utf-8"))
        patch = tmp_path / "p.diff"
        patch.write_bytes(unified_diff(before, after).encode("utf-8"))
        rebuilt = tmp_path / "rebuilt.txt"

        main(["apply", str(old), str(patch), "-o", str(rebuilt)])
        assert rebuilt.read_bytes() == after.encode("utf-8")

    def test_a_file_with_mixed_endings_is_preserved(self, tmp_path):
        from text_diff.cli import main

        before = "a\nb\r\nc\r"
        old = tmp_path / "old.txt"
        old.write_bytes(before.encode("utf-8"))
        patch = tmp_path / "p.diff"
        patch.write_bytes(
            unified_diff(before, before.replace("b", "X")).encode("utf-8")
        )
        rebuilt = tmp_path / "rebuilt.txt"

        main(["apply", str(old), str(patch), "-o", str(rebuilt)])
        assert rebuilt.read_bytes() == before.replace("b", "X").encode("utf-8")


class TestLineEndings:
    """A unified diff cannot carry a line ending, so applying one must not
    silently change the ones already in the file."""

    def test_an_lf_patch_applied_to_a_crlf_file_stays_crlf(self):
        from text_diff import apply_patch, unified_diff

        target = "a\r\nb\r\nc\r\n"
        patch = unified_diff("a\nb\nc\n", "a\nX\nc\n")
        assert apply_patch(target, patch) == "a\r\nX\r\nc\r\n"

    def test_a_crlf_patch_applied_to_an_lf_file_stays_lf(self):
        from text_diff import apply_patch, unified_diff

        target = "a\nb\nc\n"
        patch = unified_diff("a\r\nb\r\nc\r\n", "a\r\nX\r\nc\r\n")
        assert apply_patch(target, patch) == "a\nX\nc\n"

    def test_a_mixed_file_is_left_alone(self):
        """Nothing is assumed when the file is already inconsistent."""
        from text_diff import apply_patch, make_patch

        target = "a\nb\r\nc\n"
        patch = make_patch(target, "a\nX\r\nc\n")
        assert apply_patch(target, patch) == "a\nX\r\nc\n"

    def test_a_missing_final_newline_stays_missing(self):
        from text_diff import apply_patch, make_patch

        target = "a\r\nb\r\nc"
        patch = make_patch(target, "a\r\nX\r\nc")
        assert apply_patch(target, patch) == "a\r\nX\r\nc"

    def test_dominant_terminator_detects_each_kind(self):
        from text_diff import dominant_terminator, split_lines

        assert dominant_terminator(split_lines("a\nb\n")) == "\n"
        assert dominant_terminator(split_lines("a\r\nb\r\n")) == "\r\n"
        assert dominant_terminator(split_lines("a\rb\r")) == "\r"

    def test_dominant_terminator_is_none_when_mixed(self):
        from text_diff import dominant_terminator, split_lines

        assert dominant_terminator(split_lines("a\nb\r\n")) is None

    def test_dominant_terminator_of_nothing(self):
        from text_diff import dominant_terminator

        assert dominant_terminator([]) is None

    def test_a_crlf_file_round_trips_through_its_own_patch(self):
        from text_diff import apply_patch, make_patch, parse_patch, unified_diff

        before = "a\r\nb\r\nc\r\n"
        after = "a\r\nX\r\nc\r\n"
        assert apply_patch(before, parse_patch(unified_diff(before, after))) == after
