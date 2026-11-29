"""Compact ASCII-art banner (3 terminal rows, 64 columns) built from a tiny pixel font."""
from __future__ import annotations

from rich.console import Group
from rich.text import Text

# 5-row pixel glyphs; '#' = filled. Two pixel rows are packed into one text row with half blocks.
_GLYPHS = {
    "S": (".###", "#...", ".##.", "...#", "###."),
    "T": ("#####", "..#..", "..#..", "..#..", "..#.."),
    "E": ("####", "#...", "###.", "#...", "####"),
    "A": (".##.", "#..#", "####", "#..#", "#..#"),
    "M": ("#...#", "##.##", "#.#.#", "#...#", "#...#"),
    "R": ("###.", "#..#", "###.", "#.#.", "#..#"),
    "C": (".###", "#...", "#...", "#...", ".###"),
    "K": ("#..#", "#.#.", "##..", "#.#.", "#..#"),
    " ": ("..", "..", "..", "..", ".."),
}
_HALF = {(True, True): "█", (True, False): "▀", (False, True): "▄", (False, False): " "}


def banner_lines(text: str = "STEAM TRACKER") -> list[str]:
    rows = [""] * 5
    for i, char in enumerate(text.upper()):
        glyph = _GLYPHS[char]
        for r in range(5):
            rows[r] += glyph[r] + ("." if i < len(text) - 1 else "")
    rows.append("." * len(rows[0]))
    lines = []
    for top, bottom in ((rows[0], rows[1]), (rows[2], rows[3]), (rows[4], rows[5])):
        lines.append("".join(_HALF[(a == "#", b == "#")] for a, b in zip(top, bottom)).rstrip())
    return lines


def banner(subtitle: str | None = None) -> Group:
    parts = [Text(line, style="accent", no_wrap=True) for line in banner_lines()]
    if subtitle:
        parts.append(Text(subtitle, style="muted"))
    return Group(*parts)
