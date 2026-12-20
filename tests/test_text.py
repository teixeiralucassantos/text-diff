import pytest

from text_diff import (
    Op,
    changes,
    diff_lines,
    diff_words,
    ratio,
    split_lines,
    split_words,
    statistics,
    word_diff_within,
)


class TestSplitLines:
    def test_keeps_terminators(self):
        assert split_lines("a\nb\n") == ["a\n", "b\n"]

    def test_a_final_line_without_a_newline(self):
        assert split_lines("a\nb") == ["a\n", "b"]

    def test_empty_text_has_no_lines(self):
        assert split_lines("") == []

    def test_a_lone_newline_is_one_empty_line(self):
        assert split_lines("\n") == ["\n"]

    def test_handles_crlf(self):
        assert split_lines("a\r\nb\r\n") == ["a\r\n", "b\r\n"]

    def test_handles_a_lone_cr(self):
        assert split_lines("a\rb\r") == ["a\r", "b\r"]

    def test_mixed_endings_do_not_merge(self):
        """A file with mixed endings must not diff as one enormous line."""
        assert len(split_lines("a\nb\r\nc\rd")) == 4

    def test_a_form_feed_is_not_a_line_break(self):
        """str.splitlines breaks on it and silently renumbers the file."""
        assert split_lines("a\x0cb\n") == ["a\x0cb\n"]

    def test_a_unicode_separator_is_not_a_line_break(self):
        assert len(split_lines("a\u2028b\n")) == 1

    def test_keepends_false_strips(self):
        assert split_lines("a\r\nb\n", keepends=False) == ["a", "b"]


class TestSplitWords:
    def test_splits_into_words_and_spaces(self):
        assert split_words("one two") == ["one", " ", "two"]

    def test_keeps_every_character(self):
        """Dropping whitespace would make the diff unable to rebuild the text."""
        for text in ["a  b", "a\tb", "hello, world!", "  leading", "trailing  "]:
            assert "".join(split_words(text)) == text

    def test_punctuation_is_its_own_token(self):
        assert split_words("a, b") == ["a", ",", " ", "b"]

    def test_empty_text(self):
        assert split_words("") == []

    def test_accented_words_stay_whole(self):
        assert split_words("ação") == ["ação"]


class TestDiffLines:
    def test_a_changed_line(self):
        edits = diff_lines("a\nb\nc\n", "a\nX\nc\n")
        assert [e.op for e in edits] == [Op.EQUAL, Op.DELETE, Op.INSERT, Op.EQUAL]

    def test_identical_text(self):
        edits = diff_lines("a\nb\n", "a\nb\n")
        assert [e.op for e in edits] == [Op.EQUAL]

    def test_a_trailing_newline_difference_is_a_change(self):
        """'a' and 'a\n' are different files, and git says so too."""
        edits = diff_lines("a", "a\n")
        assert any(e.op is not Op.EQUAL for e in edits)


class TestChanges:
    def test_reports_text_not_indices(self):
        result = changes("a\nb\n", "a\nX\n")
        assert any(c.old == "b\n" and c.op is Op.DELETE for c in result)

    def test_line_numbers_are_one_based(self):
        result = changes("a\nb\nc\n", "a\nX\nc\n")
        deletion = next(c for c in result if c.op is Op.DELETE)
        assert deletion.old_line == 2

    def test_is_change_flags_the_right_ones(self):
        result = changes("a\nb\n", "a\nX\n")
        assert sum(1 for c in result if c.is_change) == 2

    def test_word_granularity(self):
        result = changes("the quick fox", "the slow fox", by="word")
        assert any(c.old == "quick" for c in result)

    def test_character_granularity(self):
        result = changes("abc", "abd", by="character")
        assert any(c.old == "c" for c in result)

    def test_an_unknown_granularity_is_refused(self):
        with pytest.raises(ValueError, match="unknown granularity"):
            changes("a", "b", by="paragraph")


class TestWordDiffWithin:
    def test_shows_which_words_moved(self):
        result = word_diff_within("the quick brown fox", "the quick red fox")
        assert any(c.old == "brown" for c in result)
        assert any(c.new == "red" for c in result)

    def test_unchanged_words_are_reported_as_equal(self):
        result = word_diff_within("a b c", "a b c")
        assert all(c.op is Op.EQUAL for c in result)

    def test_the_pieces_rebuild_the_new_line(self):
        old, new = "the quick brown fox", "the quick red fox jumped"
        rebuilt = "".join(
            c.new if c.op is Op.INSERT else (c.old if c.op is Op.EQUAL else "")
            for c in word_diff_within(old, new)
        )
        assert rebuilt == new


class TestStatistics:
    def test_counts_added_and_removed_lines(self):
        stats = statistics("a\nb\nc\n", "a\nX\nc\nd\n")
        assert stats.added == 2 and stats.removed == 1

    def test_counts_unchanged_lines(self):
        stats = statistics("a\nb\nc\n", "a\nX\nc\n")
        assert stats.unchanged == 2

    def test_no_changes(self):
        assert statistics("a\n", "a\n").format() == "no changes"

    def test_format_shows_both_directions(self):
        stats = statistics("a\nb\n", "a\nX\n")
        assert "+1" in stats.format() and "-1" in stats.format()

    def test_only_additions(self):
        stats = statistics("a\n", "a\nb\n")
        assert stats.added == 1 and stats.removed == 0

    def test_changed_sums_both(self):
        stats = statistics("a\nb\n", "a\nX\n")
        assert stats.changed == 2


class TestRatio:
    def test_identical_text_is_one(self):
        assert ratio("a\nb\n", "a\nb\n") == 1.0

    def test_disjoint_text_is_zero(self):
        assert ratio("a\nb\n", "x\ny\n") == 0.0

    def test_a_small_edit_scores_high(self):
        text = "".join(f"line {i}\n" for i in range(100))
        changed = text.replace("line 50\n", "LINE 50\n")
        assert ratio(text, changed) > 0.98

    def test_word_granularity_sees_more_similarity(self):
        """One word changed in a line: by line it is a total loss, by word
        it is nearly identical."""
        old, new = "the quick brown fox\n", "the quick red fox\n"
        assert ratio(old, new, by="word") > ratio(old, new, by="line")

    def test_an_unknown_granularity_is_refused(self):
        with pytest.raises(ValueError, match="unknown granularity"):
            ratio("a", "b", by="paragraph")

    def test_two_empty_texts(self):
        assert ratio("", "") == 1.0
