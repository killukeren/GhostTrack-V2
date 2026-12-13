"""Loading animation tests, mainly the "must switch itself off" path."""

import io

from ghosttrack.progress import (HEAD_CLOSED, HEAD_OPEN, PELLET, PELLETS,
                                 RAIL, Loading, anim_enabled)


class _FakeStream(io.StringIO):
    def __init__(self, tty: bool):
        super().__init__()
        self._tty = tty

    def isatty(self) -> bool:
        return self._tty


def test_anim_disabled_when_not_tty():
    stream = _FakeStream(tty=False)
    import ghosttrack.progress as prog

    original = prog.sys.stderr
    try:
        prog.sys.stderr = stream
        assert anim_enabled() is False
    finally:
        prog.sys.stderr = original


def test_anim_can_be_forced():
    assert anim_enabled(True) is True
    assert anim_enabled(False) is False


def test_disabled_loading_writes_nothing():
    stream = _FakeStream(tty=False)
    load = Loading("uji", total=5, enabled=False, stream=stream)
    with load:
        load.tick()
        load.tick()
    assert stream.getvalue() == ""
    assert load.done == 2


# -- the train -----------------------------------------------------------

def _load(total=14) -> Loading:
    return Loading("x", total=total, enabled=False, stream=_FakeStream(tty=True))


def test_render_is_three_lines_with_a_rail_and_counter():
    lines = _load(10)._render(0, 4, 10)
    assert len(lines) == 3
    assert RAIL in lines[2]
    assert "4/10" in lines[2]


def test_ghost_rides_on_the_row_above_the_rail():
    lines = _load()._render(0, 2, 14)
    assert "(o" in lines[0] or "(o" in lines[1]
    assert "(o" not in lines[2]


def test_head_bobs_between_the_two_rows():
    load = _load()
    top = load._render(0, 1, 14)
    bottom = load._render(1, 1, 14)
    assert "(o" in top[0] and not top[1].strip()
    assert "(o" in bottom[1] and not bottom[0].strip()


def test_pellets_disappear_as_work_completes():
    load = _load()
    assert "".join(load._render(0, 0, 14)).count(PELLET) == PELLETS
    assert "".join(load._render(0, 7, 14)).count(PELLET) < PELLETS
    assert "".join(load._render(0, 14, 14, final=True)).count(PELLET) == 0


def test_ghost_moves_right_as_work_completes():
    load = _load()
    early = load._render(0, 0, 14)[0].index("(o")
    late = load._render(0, 12, 14)[0].index("(o")
    assert late > early


def test_rail_keeps_its_full_width_all_the_way():
    load = _load()
    first = load._render(0, 0, 14)[2].split()[0]
    last = load._render(0, 14, 14, final=True)[2].split()[0]
    assert len(first) == len(last)


def test_final_frame_settles_and_closes_the_mouth():
    lines = _load(5)._render(0, 5, 5, final=True)
    assert HEAD_CLOSED in lines[1]
    assert not lines[0].strip()


def test_open_mouth_alternates_while_running():
    load = _load()
    first = load._render(0, 1, 14)
    second = load._render(1, 1, 14)
    assert HEAD_OPEN in first[0]
    assert HEAD_CLOSED in second[1]


def test_small_batches_use_fewer_pellets():
    load = _load(3)
    assert "".join(load._render(0, 0, 3)).count(PELLET) == 3


def test_all_lines_share_one_width():
    load = _load()
    lines = load._render(0, 5, 14)
    assert len({len(line) for line in lines}) == 1


def test_line_without_total_keeps_the_ghost_and_makes_no_progress_claim():
    load = Loading("x", total=None, enabled=False, stream=_FakeStream(tty=True))
    lines = load._render(3, 3, None)
    assert len(lines) == 3
    assert "(o" in "".join(lines)
    assert RAIL in lines[2]
    assert "/" not in lines[2].split("s")[0]    # no x/y counter
    assert "s" in lines[2]


# -- in-place painting ---------------------------------------------------

def test_first_paint_does_not_move_the_cursor():
    from ghosttrack.progress import _paint

    stream = io.StringIO()
    _paint(stream, ["a", "b", "c"], 0)
    assert "\033[2A" not in stream.getvalue()


def test_later_paints_move_up_before_redrawing():
    from ghosttrack.progress import _paint

    stream = io.StringIO()
    _paint(stream, ["a", "b", "c"], 3)
    assert stream.getvalue().startswith("\033[2A\r")


def test_every_line_clears_its_tail():
    from ghosttrack.progress import _paint

    stream = io.StringIO()
    _paint(stream, ["short", "another"], 0)
    assert stream.getvalue().count("\033[K") == 2


def test_clear_returns_to_the_block_start_and_wipes():
    from ghosttrack.progress import _clear

    stream = io.StringIO()
    _clear(stream, 3)
    assert stream.getvalue() == "\033[2A\r\033[J"


def test_clear_without_drawing_is_a_no_op():
    from ghosttrack.progress import _clear

    stream = io.StringIO()
    _clear(stream, 0)
    assert stream.getvalue() == ""
