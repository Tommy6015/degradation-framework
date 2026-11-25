"""Parameter specifications.

Each degradation declares its parameters with these classes. The GUI reads them
to build sliders / dropdowns / checkboxes / text fields automatically, and the
pipeline uses them to validate and fill in defaults.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Param:
    default: Any
    label: str = ""
    help: str = ""

    def validate(self, value: Any) -> Any:
        return value


@dataclass(frozen=True)
class Float(Param):
    default: float = 0.0
    min: float = 0.0
    max: float = 1.0
    step: float = 0.01

    def validate(self, value: Any) -> float:
        v = float(value)
        if not (self.min <= v <= self.max):
            raise ValueError(f"{v} not in [{self.min}, {self.max}]")
        return v


@dataclass(frozen=True)
class Int(Param):
    default: int = 0
    min: int = 0
    max: int = 100
    step: int = 1

    def validate(self, value: Any) -> int:
        v = int(value)
        if not (self.min <= v <= self.max):
            raise ValueError(f"{v} not in [{self.min}, {self.max}]")
        return v


@dataclass(frozen=True)
class Choice(Param):
    default: str = ""
    choices: tuple[str, ...] = field(default_factory=tuple)

    def validate(self, value: Any) -> str:
        v = str(value)
        if v not in self.choices:
            raise ValueError(f"{v!r} not in {self.choices}")
        return v


@dataclass(frozen=True)
class Bool(Param):
    default: bool = False

    def validate(self, value: Any) -> bool:
        return bool(value)


@dataclass(frozen=True)
class Folder(Param):
    """A folder on disk, as a string; "" (or None) = not given. A given folder must
    exist, so a wrong path stops the run before any work."""

    default: str = ""

    def validate(self, value: Any) -> str:
        v = "" if value is None else str(value).strip()
        if v and not Path(v).is_dir():
            raise ValueError(f"folder not found: {v}")
        return v


@dataclass(frozen=True)
class Table(Param):
    """Rows of numbers with fixed columns, e.g. one row x, y, size per raindrop. Each
    column has its range [min, max]; open_min makes a column's lower bound exclusive
    (e.g. size > 0). In a config: a list of rows, e.g. [[0.3, 0.4, 0.2], [0.7, 0.6, 0.15]]."""

    default: tuple = ()
    columns: tuple[str, ...] = ()
    min: tuple[float, ...] = ()
    max: tuple[float, ...] = ()
    open_min: tuple[bool, ...] = ()
    min_rows: int = 1

    def validate(self, value: Any) -> list[list[float]]:
        rows = [] if value is None else list(value)
        if len(rows) < self.min_rows:
            raise ValueError(f"needs at least {self.min_rows} row(s) of {', '.join(self.columns)}")
        out = []
        for n, row in enumerate(rows, start=1):
            try:
                numbers = [float(v) for v in row]
            except (TypeError, ValueError):
                raise ValueError(f"row {n}: expected numbers {', '.join(self.columns)}, got {row!r}") from None
            if len(numbers) != len(self.columns):
                raise ValueError(f"row {n}: expected {len(self.columns)} numbers ({', '.join(self.columns)}), "
                                 f"got {len(numbers)}")
            for name, v, lo, hi, open_lo in zip(self.columns, numbers, self.min, self.max,
                                                self.open_min or (False,) * len(self.columns)):
                if not (lo < v <= hi if open_lo else lo <= v <= hi) or v != v:  # v != v: NaN
                    bounds = f"({lo:g}, {hi:g}]" if open_lo else f"[{lo:g}, {hi:g}]"
                    raise ValueError(f"row {n}: {name} = {v:g} not in {bounds}")
            out.append(numbers)
        return out
