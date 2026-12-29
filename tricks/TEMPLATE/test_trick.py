"""FILL IN: what is tested. Make small data here, no files from outside, no network."""
import contextlib
import io

from trick import answer, main


def test_a_case_where_the_answer_is_known():
    assert answer([1, 3, 2]) == 3          # FILL IN: your own case, best the one that went wrong for you


def test_the_whole_program_gives_the_same_answer():
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        assert main(["1", "3", "2"]) == 0          # FILL IN: your own call. Does it write files? Look into them, tricks/sharp-frames/test_trick.py shows how
    assert float(said.getvalue()) == 3
