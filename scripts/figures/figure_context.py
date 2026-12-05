"""Shared execution context for documentation figure builders."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import numpy as np

import figure_style as style

THEMES = {
    "light": {"fg": "#2d2d2d", "edge": "#8a8a8a", "faint": "#8a8a8a", "suffix": ".png"},
    "dark": {"fg": "#e0e0e0", "edge": "#707070", "faint": "#707070", "suffix": ".dark.png"},
}

AREA_COLOURS = style.AREA


@dataclass
class FigureContext:
    """Per-run context passed into every figure builder."""

    theme: str = "light"
    out_dir: Path | None = None
    sink: Callable[[Any, str], None] | None = None
    samples: list[tuple[int, str]] | None = None
    seeds: list[int] = field(default_factory=list)
    jnwb: Any = None
    inches_axes: Callable[..., Any] | None = None

    @property
    def c_dark(self) -> str:
        return THEMES[self.theme]["fg"]

    @property
    def c_light_gray(self) -> str:
        return THEMES[self.theme]["faint"]

    @property
    def c_highlight(self) -> str:
        return style.HIGHLIGHT[self.theme]

    @property
    def suffix(self) -> str:
        return THEMES[self.theme]["suffix"]

    def class_colours(self) -> dict[str, str]:
        """The depth class colours of fig01 panel B: the highlight for superficial, a series for deep."""
        return {"Superficial": self.c_highlight, "Deep": style.SERIES[3]}

    def record_seed(self, seed: int) -> None:
        """Record an integer seed used by this figure without monkeypatching global state."""
        if isinstance(seed, int) and not isinstance(seed, bool):
            self.seeds.append(seed)

    def rng(self, seed: int) -> np.random.Generator:
        """Create a NumPy Generator and record integer seeds without monkeypatching global state."""
        self.record_seed(seed)
        return np.random.default_rng(seed)

    def sample(self, n: int, unit: str) -> None:
        """Record the sample size a figure's statistic rests on: the count and the unit it counts."""
        if self.samples is not None:
            self.samples.append((int(n), unit))

    def save(self, fig: Any, name: str) -> None:
        if self.sink is not None:
            self.sink(fig, name)
            return
        if self.out_dir is None:
            raise ValueError("FigureContext requires either sink or out_dir to save a figure")
        fig.savefig(self.out_dir / name.replace(".png", self.suffix))


_DEFAULT_PROVIDER: Callable[[], FigureContext] | None = None


def register_default_provider(provider: Callable[[], FigureContext]) -> None:
    """Register the fallback context provider for direct no-arg builder calls."""
    global _DEFAULT_PROVIDER
    _DEFAULT_PROVIDER = provider


def resolve_context(ctx: FigureContext | None) -> FigureContext:
    """Return ``ctx`` when given, else build one from the active generator module."""
    if ctx is not None:
        return ctx
    if _DEFAULT_PROVIDER is not None:
        return _DEFAULT_PROVIDER()
    import jnwb

    return FigureContext(theme="light", jnwb=jnwb)
