"""ASCII loading animation.

Two hard rules:
- everything goes to stderr, so `-f json` / `-o file` stays clean
- it disables itself when output is not a TTY (pipe, redirect, CI)

Also off with `--no-anim`, and forceable with `--anim`.
"""

from __future__ import annotations

import shutil
import sys
import threading
import time

# Train-style progress: a small ghost head bobs above a rail, eating pellets.
PELLETS = 14
HEAD_OPEN = "(o o)"
HEAD_CLOSED = "(o_o)"
RAIL = "\u2550"            # ═
PELLET = "\u00b7"          # ·
CELL = 2                   # rail cells are 2 chars wide


def anim_enabled(force: bool | None = None) -> bool:
    if force is not None:
        return force
    try:
        return bool(sys.stderr.isatty())
    except (AttributeError, ValueError):
        return False


def _paint(stream, lines: list[str], previous: int) -> int:
    """Draw a block in place. Returns how many lines were drawn.

    Uses explicit cursor-up instead of save/restore: `ESC[s`/`ESC[u` do not
    survive a scroll on Windows consoles, which made the animation walk down
    the screen. Every line ends with `ESC[K` so a shorter frame cannot leave
    characters behind.
    """
    if previous:
        stream.write(f"\033[{previous - 1}A")
    stream.write("\r")
    stream.write("\r\n".join(f"{line}\033[K" for line in lines))
    stream.flush()
    return len(lines)


def _clear(stream, previous: int) -> None:
    if not previous:
        return
    stream.write(f"\033[{previous - 1}A\r\033[J")
    stream.flush()


class Loading:
    """Spinner plus progress bar on a single line.

        with Loading("scanning", total=29) as load:
            for ...:
                load.tick()

    `total` may be supplied later through `set_total`, because callers
    sometimes only know the count after filtering.
    """

    def __init__(self, label: str = "working", total: int | None = None,
                 enabled: bool = True, fps: int = 12, stream=None) -> None:
        self.label = label
        self.total = total
        self.done = 0
        self.enabled = enabled
        self.fps = max(4, fps)
        self.stream = stream or sys.stderr
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._started_at = 0.0
        self._last_len = 0
        self._lines_drawn = 0

    # -- control --------------------------------------------------------
    def __enter__(self) -> "Loading":
        self.start()
        return self

    def __exit__(self, *exc) -> None:
        self.stop()

    def start(self) -> None:
        if not self.enabled:
            return
        self._started_at = time.perf_counter()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if not self.enabled or self._thread is None:
            return
        self._stop.set()
        self._thread.join(timeout=1.0)
        self._thread = None
        self._clear_line()

    # -- state ----------------------------------------------------------
    def set_total(self, total: int) -> None:
        with self._lock:
            self.total = total

    def set_label(self, label: str) -> None:
        with self._lock:
            self.label = label

    def tick(self, n: int = 1) -> None:
        with self._lock:
            self.done += n

    # -- render ---------------------------------------------------------
    def _loop(self) -> None:
        frame = 0
        while not self._stop.wait(1.0 / self.fps):
            with self._lock:
                done, total = self.done, self.total
            self._draw(self._render(frame, done, total))
            frame += 1

        # One last frame, so the final count is visible before clearing.
        with self._lock:
            done, total = self.done, self.total
        self._draw(self._render(frame, done, total, final=True))

    def _render(self, frame: int, done: int, total: int | None,
                final: bool = False) -> list[str]:
        elapsed = time.perf_counter() - self._started_at

        if not total or total <= 0:
            # Unknown work: keep the ghost, but never fake progress.
            pellets = 6
            eaten = 0
            head = HEAD_CLOSED if final else (
                HEAD_OPEN if frame % 2 == 0 else HEAD_CLOSED)
            rail = "".join(
                PELLET if i % CELL == 1 else RAIL
                for i in range(pellets * CELL)
            )
            ghost = " " * 2 + head
            rows = ["", "", "  " + rail]
            rows[0 if frame % 2 == 0 and not final else 1] = ghost
            rows[2] += f"  {elapsed:5.1f}s"
            width = max(len(row) for row in rows)
            return [row.ljust(width) for row in rows]

        pellets = max(1, min(PELLETS, total))
        eaten = min(pellets, int(min(1.0, done / total) * pellets))

        # Rail: pellets sit on it ahead of the ghost and turn into rail once
        # eaten, so progress is visible as the track closing up.
        rail = []
        for index in range(pellets * CELL):
            is_pellet_slot = index % CELL == 1
            if is_pellet_slot and (index // CELL) >= eaten:
                rail.append(PELLET)
            else:
                rail.append(RAIL)
        rail_line = "  " + "".join(rail)

        head = HEAD_CLOSED if final else (
            HEAD_OPEN if frame % 2 == 0 else HEAD_CLOSED)
        column = 2 + eaten * CELL
        ghost_line = " " * column + head

        # Bob: the head rides one row higher on even frames, then settles.
        up = (frame % 2 == 0) and not final
        row_top = ghost_line if up else ""
        row_mid = "" if up else ghost_line

        counter = f"{done}/{total}  {elapsed:5.1f}s"
        rail_line = rail_line.ljust(max(len(row_top), len(row_mid),
                                        len(rail_line)) + 2) + counter
        width = len(rail_line)
        return [row_top.ljust(width), row_mid.ljust(width), rail_line]

    def _draw(self, lines: list[str]) -> None:
        width = shutil.get_terminal_size((100, 20)).columns
        lines = [line[: max(10, width - 1)] for line in lines]
        try:
            self._lines_drawn = _paint(self.stream, lines, self._lines_drawn)
            self._last_len = max(len(line) for line in lines)
        except (OSError, ValueError):
            self.enabled = False

    def _clear_line(self) -> None:
        try:
            _clear(self.stream, self._lines_drawn)
        except (OSError, ValueError):
            pass
        self._last_len = 0
        self._lines_drawn = 0


def boot(stream=None, frames: int = 14, delay: float = 0.045) -> None:
    """Short startup animation: the ghost head bobs along a rail."""
    out = stream or sys.stderr
    try:
        if not out.isatty():
            return
    except (AttributeError, ValueError):
        return

    drawn = 0
    for index in range(frames + 1):
        eaten = min(PELLETS, int(index / frames * PELLETS))
        head = HEAD_OPEN if index % 2 == 0 else HEAD_CLOSED

        rail = "".join(
            PELLET if (i % CELL == 1 and (i // CELL) >= eaten) else RAIL
            for i in range(PELLETS * CELL)
        )
        ghost = " " * (2 + eaten * CELL) + head

        rows = ["", "", "  " + rail]
        rows[0 if index % 2 == 0 else 1] = ghost

        percent = f"initializing {int(index / frames * 100):3d}%"
        rows[2] += "  " + percent

        drawn = _paint(out, rows, drawn)
        time.sleep(delay)

    _clear(out, drawn)
