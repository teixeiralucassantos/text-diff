import pytest

from text_diff import Op, diff_sequences, similarity


def rendered(old, new):
    """The diff as (op, text) pairs, for readable assertions."""
    edits = diff_sequences(list(old), list(new))
    return [
        (
            edit.op.value,
            "".join(old[edit.old_start : edit.old_end])
            or "".join(new[edit.new_start : edit.new_end]),
        )
        for edit in edits
    ]


def reconstruct(old, new):
    """Rebuild `new` from the diff, which must always be possible."""
    pieces = []
    for edit in diff_sequences(list(old), list(new)):
        if edit.op is Op.EQUAL:
            pieces.append("".join(old[edit.old_start : edit.old_end]))
        elif edit.op is Op.INSERT:
            pieces.append("".join(new[edit.new_start : edit.new_end]))
    return "".join(pieces)


def edit_distance(old, new):
    return sum(
        edit.old_length + edit.new_length
        for edit in diff_sequences(list(old), list(new))
        if edit.op is not Op.EQUAL
    )


class TestBasics:
    def test_identical_sequences_are_one_equal_run(self):
        assert rendered("abc", "abc") == [("equal", "abc")]

    def test_two_empty_sequences_produce_nothing(self):
        assert diff_sequences([], []) == []

    def test_an_insertion_into_nothing(self):
        assert rendered("", "abc") == [("insert", "abc")]

    def test_a_deletion_to_nothing(self):
        assert rendered("abc", "") == [("delete", "abc")]

    def test_a_single_substitution(self):
        assert rendered("abc", "abd") == [
            ("equal", "ab"),
            ("delete", "c"),
            ("insert", "d"),
        ]

    def test_an_appended_tail(self):
        assert rendered("abc", "abcdef") == [("equal", "abc"), ("insert", "def")]

    def test_a_removed_tail(self):
        assert rendered("abcdef", "abc") == [("equal", "abc"), ("delete", "def")]

    def test_a_prepended_head(self):
        assert rendered("def", "abcdef") == [("insert", "abc"), ("equal", "def")]


class TestRuns:
    def test_consecutive_equal_items_form_one_run(self):
        """A thousand unchanged lines must be one edit, not a thousand."""
        edits = diff_sequences(list("a" * 100), list("a" * 100))
        assert len(edits) == 1

    def test_consecutive_insertions_form_one_run(self):
        edits = diff_sequences([], list("abcdef"))
        assert len(edits) == 1 and edits[0].new_length == 6

    def test_no_zero_length_edits_are_emitted(self):
        for old, new in [("abcabba", "cbabac"), ("abc", "xyz"), ("aab", "aba")]:
            edits = diff_sequences(list(old), list(new))
            assert all(e.old_length or e.new_length for e in edits)


class TestCorrectness:
    CASES = [
        ("abcabba", "cbabac"),
        ("kitten", "sitting"),
        ("", ""),
        ("", "x"),
        ("x", ""),
        ("aaa", "aaa"),
        ("abab", "baba"),
        ("the quick brown fox", "the quick red fox"),
        ("same middle x", "same middle y"),
        ("aaaaaaaaab", "baaaaaaaaa"),
    ]

    @pytest.mark.parametrize("old,new", CASES)
    def test_the_diff_reconstructs_the_new_sequence(self, old, new):
        """The one invariant that must never break."""
        assert reconstruct(old, new) == new

    @pytest.mark.parametrize("old,new", CASES)
    def test_equal_runs_match_on_both_sides(self, old, new):
        for edit in diff_sequences(list(old), list(new)):
            if edit.op is Op.EQUAL:
                assert old[edit.old_start : edit.old_end] == new[edit.new_start : edit.new_end]

    @pytest.mark.parametrize("old,new", CASES)
    def test_indices_cover_both_sequences_exactly(self, old, new):
        edits = diff_sequences(list(old), list(new))
        old_cursor = new_cursor = 0
        for edit in edits:
            assert edit.old_start == old_cursor
            assert edit.new_start == new_cursor
            old_cursor, new_cursor = edit.old_end, edit.new_end
        assert old_cursor == len(old) and new_cursor == len(new)

    def test_the_canonical_myers_example_is_minimal(self):
        """abcabba -> cbabac has an edit distance of 5."""
        assert edit_distance("abcabba", "cbabac") == 5

    def test_a_substitution_costs_two(self):
        assert edit_distance("abc", "abd") == 2

    def test_an_unchanged_sequence_costs_nothing(self):
        assert edit_distance("abcdef", "abcdef") == 0

    @pytest.mark.parametrize("old,new", CASES)
    def test_reversing_the_arguments_mirrors_the_diff(self, old, new):
        forward = edit_distance(old, new)
        backward = edit_distance(new, old)
        assert forward == backward


class TestPrefixSuffixStripping:
    def test_a_long_shared_prefix_is_one_run(self):
        """Not an optimisation detail: without it, two files differing in one
        middle line cost the full quadratic search."""
        old = "x" * 500 + "a"
        new = "x" * 500 + "b"
        edits = diff_sequences(list(old), list(new))
        assert edits[0].op is Op.EQUAL and edits[0].old_length == 500

    def test_a_long_shared_suffix_is_one_run(self):
        old = "a" + "x" * 500
        new = "b" + "x" * 500
        edits = diff_sequences(list(old), list(new))
        assert edits[-1].op is Op.EQUAL and edits[-1].old_length == 500

    def test_prefix_and_suffix_do_not_overlap(self):
        """With 'aaa' and 'aaaaa' a naive prefix plus suffix would double-count."""
        assert reconstruct("aaa", "aaaaa") == "aaaaa"

    def test_a_fully_shared_sequence_needs_no_search(self):
        edits = diff_sequences(list("x" * 1000), list("x" * 1000))
        assert len(edits) == 1

    def test_large_inputs_complete(self):
        old = [f"line {i}" for i in range(800)]
        new = [f"line {i}" for i in range(800)]
        new[400] = "changed"
        edits = diff_sequences(old, new)
        assert sum(1 for e in edits if e.op is not Op.EQUAL) == 2


class TestNonStringSequences:
    def test_works_on_lists_of_anything_hashable(self):
        edits = diff_sequences([1, 2, 3], [1, 9, 3])
        assert [e.op for e in edits] == [Op.EQUAL, Op.DELETE, Op.INSERT, Op.EQUAL]

    def test_works_on_tuples(self):
        edits = diff_sequences([("a", 1)], [("a", 2)])
        assert [e.op for e in edits] == [Op.DELETE, Op.INSERT]

    def test_edits_can_slice_the_originals(self):
        old, new = [10, 20, 30], [10, 99, 30]
        edit = diff_sequences(old, new)[1]
        assert edit.old_slice(old) == [20]


class TestSimilarity:
    def test_identical_is_one(self):
        assert similarity(list("abc"), list("abc")) == 1.0

    def test_disjoint_is_zero(self):
        assert similarity(list("abc"), list("xyz")) == 0.0

    def test_two_empty_sequences_are_identical(self):
        """Not undefined: nothing differs between them."""
        assert similarity([], []) == 1.0

    def test_empty_against_non_empty_is_zero(self):
        assert similarity([], list("abc")) == 0.0

    def test_partial_overlap_is_between(self):
        assert 0.0 < similarity(list("kitten"), list("sitting")) < 1.0

    def test_it_is_symmetric(self):
        assert similarity(list("abc"), list("abd")) == similarity(list("abd"), list("abc"))
