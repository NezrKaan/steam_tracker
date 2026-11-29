"""Small rich building blocks: section headers, key/value grids, charts."""
from __future__ import annotations

from collections.abc import Iterable, Sequence

from rich import box
from rich.console import Group, RenderableType
from rich.padding import Padding
from rich.rule import Rule
from rich.table import Table
from rich.text import Text

from .theme import DASH


class PlainTable(Table):
    """Table that never interprets cell strings as rich markup.

    Persona names, game names and other Steam data can contain things like "[TR]",
    "[/]" or "[bold]"; rendering them as markup would mangle or crash the output.
    """

    def add_row(self, *renderables, **kwargs):  # type: ignore[override]
        cells = [Text(cell) if isinstance(cell, str) else cell for cell in renderables]
        return super().add_row(*cells, **kwargs)


_EIGHTHS = " ▁▂▃▄▅▆▇█"
_SHADES = ("░", "▒", "▓", "█")
_HBAR = " ▏▎▍▌▋▊▉█"


def section(title: str, note: str | None = None) -> RenderableType:
    text = Text()
    text.append(title.upper(), style="title")
    if note:
        text.append(f"   {note}", style="muted")
    return Group(Text(""), text, Rule(style="rule", characters="─"))


def kv_grid(rows: Sequence[tuple[str, RenderableType | str | None]], *, columns: int = 2, label_width: int = 14) -> PlainTable:
    """Key/value pairs laid out in `columns` side-by-side columns."""
    grid = PlainTable.grid(padding=(0, 2), expand=False)
    for _ in range(columns):
        grid.add_column(style="label", no_wrap=True, min_width=label_width)
        grid.add_column(overflow="fold", min_width=18)
    cells: list[RenderableType | str] = []
    for label, value in rows:
        cells.append(label)
        cells.append(value if value not in (None, "") else Text(DASH, style="muted"))
    while len(cells) % (2 * columns):
        cells.append("")
    for i in range(0, len(cells), 2 * columns):
        grid.add_row(*cells[i : i + 2 * columns])
    return grid


def indent(renderable: RenderableType, left: int = 2) -> RenderableType:
    return Padding(renderable, (0, 0, 0, left))


def simple_table(*headers: str, expand: bool = False) -> PlainTable:
    table = PlainTable(
        box=box.SIMPLE_HEAD,
        show_edge=False,
        pad_edge=False,
        header_style="muted",
        expand=expand,
        padding=(0, 1),
    )
    for header in headers:
        table.add_column(header)
    return table


def hbar(value: float, maximum: float, width: int = 12, style: str = "chart") -> Text:
    """Horizontal bar with 1/8 character precision."""
    if maximum <= 0 or value <= 0:
        return Text("")
    eighths = int(round(min(1.0, value / maximum) * width * 8))
    full, rest = divmod(eighths, 8)
    bar = "█" * full + (_HBAR[rest] if rest else "")
    return Text(bar or "▏", style=style)


def hour_chart(
    values: Sequence[float | None],
    *,
    height: int = 4,
    col_width: int = 2,
    gap: int = 1,
    marked: Iterable[int] = (),
    style: str = "chart",
    marked_style: str = "muted",
) -> Group:
    """Vertical bar chart for 24 hourly values in [0, 1] (None = no data)."""
    marked = set(marked)
    top = max((v for v in values if v is not None), default=0.0) or 1.0
    levels = [None if v is None else max(0.0, v / top) * height * 8 for v in values]
    lines: list[Text] = []
    for row in range(height - 1, -1, -1):
        line = Text()
        for hour, level in enumerate(levels):
            if level is None:
                cell = ("·" if row == 0 else " ").center(col_width)
                line.append(cell, style="chart.empty")
            else:
                fill = level - row * 8
                if fill >= 8:
                    char = "█"
                elif fill > 0:
                    char = _EIGHTHS[max(1, int(round(fill)))]
                else:
                    char = "▁" if row == 0 and level > 0 else " "
                line.append(char * col_width, style=marked_style if hour in marked else style)
            line.append(" " * gap)
        lines.append(line)
    lines.append(hour_axis(col_width, gap))
    return Group(*lines)


def hour_axis(col_width: int = 2, gap: int = 1, every: int = 3) -> Text:
    step = col_width + gap
    axis = Text(style="muted")
    for hour in range(24):
        axis.append(f"{hour:02d}"[:step].ljust(step) if hour % every == 0 else " " * step)
    return axis


def heatmap(
    matrix: Sequence[Sequence[float | None]],
    row_labels: Sequence[str],
    *,
    col_width: int = 2,
    gap: int = 1,
    style: str = "chart",
) -> Group:
    """Weekday x hour heatmap using shade glyphs (readable without colour)."""
    values = [v for row in matrix for v in row if v is not None]
    top = max(values, default=0.0)
    lines: list[Text] = []
    for label, row in zip(row_labels, matrix):
        line = Text(f"{label:<4}", style="label")
        for value in row:
            if value is None:
                line.append("·".center(col_width), style="chart.empty")
            elif value <= 0 or top <= 0:
                line.append(" " * col_width)
            else:
                ratio = value / top
                glyph = _SHADES[min(3, int(ratio * 4 - 1e-9))] if ratio > 0.02 else "░"
                line.append(glyph * col_width, style=style)
            line.append(" " * gap)
        lines.append(line)
    axis = Text(" " * 4)
    axis.append_text(hour_axis(col_width, gap))
    lines.append(axis)
    legend = Text(" " * 4)
    legend.append("less ", style="muted")
    for glyph in _SHADES:
        legend.append(glyph * col_width, style=style)
        legend.append(" ")
    legend.append("more", style="muted")
    legend.append("     · not observed", style="muted")
    lines.append(legend)
    return Group(*lines)


def spark(values: Sequence[float | None], style: str = "chart") -> Text:
    """One-line sparkline (one character per value)."""
    top = max((v for v in values if v is not None), default=0.0) or 1.0
    text = Text()
    for v in values:
        if v is None:
            text.append("·", style="chart.empty")
        else:
            text.append(_EIGHTHS[min(8, max(1 if v > 0 else 0, int(round(v / top * 8))))] or " ", style=style)
    return text


def dash() -> Text:
    return Text(DASH, style="muted")
