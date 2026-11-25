"""Shared settings for opt-in plot output."""

from collections.abc import Iterable, Sequence
from contextlib import contextmanager
from itertools import cycle

from . import theme

MAX_FIGURES = 6
MAX_QUERY_POINTS = 25
COLORS = theme.CATEGORICAL
MARKERS = {
    "circle": ("o", "circle"),
    "square": ("s", "square"),
    "diamond": ("D", "diamond"),
    "triangle-up": ("^", "triangle-up"),
    "cross": ("P", "cross"),
    "x": ("X", "x"),
}


def require_figure_limit(count: int, limit: int = MAX_FIGURES) -> None:
    if count > limit:
        raise ValueError(
            f"{count} figures requested. Select a narrower view of up to {limit} figures."
        )


def query_values(values, limit: int = MAX_QUERY_POINTS) -> list:
    if values is None:
        return []
    if isinstance(values, Sequence) and not isinstance(values, (str, bytes)):
        if len(values) > limit:
            raise ValueError(
                f"Select a narrower query of up to {limit} points."
            )
        return list(values)
    return [values]


def stable_categories(values: Iterable, universe: Iterable) -> dict[str, int]:
    """Map each category to its index in ``sorted(set(universe))``.

    The universe is the category column of the unfiltered source table, so filtering a category out never moves
    the colour or marker of the others. A category missing from the universe follows it, in sorted order.
    """
    order = {name: i for i, name in enumerate(sorted({str(u) for u in universe}))}
    wanted = list(dict.fromkeys(str(v) for v in values))
    order.update((name, len(order) + i) for i, name in enumerate(sorted(set(wanted) - order.keys())))
    return {name: order[name] for name in wanted}


def style_map(values, supplied, defaults, universe=None, stagger=False) -> dict:
    """Style per category: a supplied override wins, else ``defaults`` cycled by position.

    With a ``universe`` the position is the category's index among all categories (``stable_categories``);
    without one it is the order of first appearance. ``stagger`` shifts the cycle by one after every full turn, so
    when colours and markers both cycle, the pair (colour, marker) stays distinct for the first n x n categories.
    """
    if universe is not None:
        n = len(defaults)
        return {
            name: supplied.get(name, defaults[(i + (i // n if stagger else 0)) % n])
            for name, i in stable_categories(values, universe).items()
        }
    return {
        name: supplied.get(name, default)
        for name, default in zip(dict.fromkeys(values), cycle(defaults))
    }


def _artists(ax):
    return [*ax.lines, *ax.collections, *ax.patches]


def mark_series(artists, key) -> None:
    """Remember which legend series each artist belongs to; ``assign_series_gids`` turns the keys into gids."""
    for artist in artists:
        artist._prism_series = str(key)


@contextmanager
def series(ax, key):
    """Mark every artist drawn on ``ax`` inside the block (points, curves, bands, bars, error bars) as one series."""
    before = {id(a) for a in _artists(ax)}
    yield
    mark_series([a for a in _artists(ax) if id(a) not in before], key)


def assign_series_gids(fig) -> None:
    """Give each marked artist ``gid="series:<i>"``, i = position of its series among the figure's sorted series.

    The order matches the sorted legend, and one figure uses one numbering in every panel.
    """
    found = [(a, a._prism_series) for ax in fig.axes for a in _artists(ax) if hasattr(a, "_prism_series")]
    order = {key: i for i, key in enumerate(sorted({key for _, key in found}))}
    for artist, key in found:
        artist.set_gid(f"series:{order[key]}")
