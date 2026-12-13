from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

ProgressCallback = Callable[[int, str], None]


@dataclass
class ConversionResult:
    success: bool
    output_paths: list[Path] = field(default_factory=list)
    message: str = ""
    input_bytes: int = 0
    output_bytes: int = 0

    @property
    def primary_output(self) -> Path | None:
        return self.output_paths[0] if self.output_paths else None


class CancelledError(Exception):
    """Raised when a user cancels an active conversion."""
