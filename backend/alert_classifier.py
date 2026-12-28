"""Bin waste-level status classification and transition detection (Phase 5).

Version 1 uses exact fixed thresholds without hysteresis, debounce, cooldown,
or runtime-configurable thresholds:
    0.0 <= fill_percent < 50.0   -> NORMAL
    50.0 <= fill_percent < 80.0  -> WARNING
    80.0 <= fill_percent <= 100.0 -> FULL
    invalid / out-of-range       -> UNKNOWN

Notifications, MQTT, SQLite, dashboards, and hardware indicators are kept
strictly outside this module.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
import math

from backend.fill_level_calculator import FillLevelResult


class BinStatus(Enum):
    """Operational waste-level status assigned to a bin fill percentage."""

    NORMAL = "NORMAL"
    WARNING = "WARNING"
    FULL = "FULL"
    UNKNOWN = "UNKNOWN"


_WARNING_THRESHOLD = 50.0
_FULL_THRESHOLD = 80.0


def _is_utc_datetime(value: object) -> bool:
    return (
        isinstance(value, datetime)
        and value.tzinfo is not None
        and value.utcoffset() == timedelta(0)
    )


def _is_finite_number(value: object) -> bool:
    return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)


@dataclass(frozen=True)
class BinStatusResult:
    """Immutable classification and transition output for a single bin."""

    bin_id: str
    fill_percent: float | None
    status: BinStatus
    is_valid: bool
    previous_status: BinStatus | None
    status_changed: bool
    timestamp_utc: datetime
    error_message: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.bin_id, str) or not self.bin_id.strip():
            raise ValueError("bin_id must be a non-empty string.")
        if not isinstance(self.status, BinStatus):
            raise ValueError("status must be a BinStatus member.")
        if self.previous_status is not None and not isinstance(self.previous_status, BinStatus):
            raise ValueError("previous_status must be a BinStatus member or None.")
        if not isinstance(self.is_valid, bool):
            raise ValueError("is_valid must be a boolean.")
        if not isinstance(self.status_changed, bool):
            raise ValueError("status_changed must be a boolean.")
        if not _is_utc_datetime(self.timestamp_utc):
            raise ValueError("timestamp_utc must be a timezone-aware UTC datetime.")

        if self.is_valid:
            if self.status is BinStatus.UNKNOWN:
                raise ValueError("Valid BinStatusResult cannot have status BinStatus.UNKNOWN.")
            if self.fill_percent is None or not _is_finite_number(self.fill_percent):
                raise ValueError("Valid BinStatusResult must include a finite fill_percent.")
            if not (0.0 <= float(self.fill_percent) <= 100.0):
                raise ValueError("Valid BinStatusResult fill_percent must be within [0.0, 100.0].")
        else:
            if self.status is not BinStatus.UNKNOWN:
                raise ValueError("Invalid BinStatusResult must have status BinStatus.UNKNOWN.")
            if self.fill_percent is not None:
                raise ValueError("Invalid BinStatusResult must have fill_percent set to None.")
            if self.status_changed:
                raise ValueError("Invalid BinStatusResult cannot report status_changed=True.")
            if not self.error_message or not self.error_message.strip():
                raise ValueError("Invalid BinStatusResult must include a non-empty error_message.")


class BinStatusClassifier:
    """Classifies Phase 4 FillLevelResult objects and tracks per-bin transitions."""

    def __init__(self) -> None:
        self._last_valid_status: dict[str, BinStatus] = {}

    @property
    def tracked_bins(self) -> tuple[str, ...]:
        """Return bin IDs that currently have a recorded valid status."""
        return tuple(self._last_valid_status.keys())

    def get_last_status(self, bin_id: str) -> BinStatus | None:
        """Return the last known valid status for bin_id, or None if unknown."""
        return self._last_valid_status.get(bin_id)

    def reset(self, bin_id: str) -> None:
        """Clear stored status history for a single bin_id (no-op if unknown)."""
        self._last_valid_status.pop(bin_id, None)

    def reset_all(self) -> None:
        """Clear stored status history for all bins."""
        self._last_valid_status.clear()

    def _invalid_result(
        self,
        bin_id: str,
        timestamp_utc: datetime,
        previous_status: BinStatus | None,
        message: str,
    ) -> BinStatusResult:
        safe_id = bin_id if isinstance(bin_id, str) and bin_id.strip() else "UNKNOWN"
        safe_ts = timestamp_utc if _is_utc_datetime(timestamp_utc) else datetime.now(timezone.utc)
        return BinStatusResult(
            bin_id=safe_id,
            fill_percent=None,
            status=BinStatus.UNKNOWN,
            is_valid=False,
            previous_status=previous_status,
            status_changed=False,
            timestamp_utc=safe_ts,
            error_message=message,
        )

    def classify(self, fill_result: FillLevelResult) -> BinStatusResult:
        """Classify a FillLevelResult using exact Version 1 thresholds."""
        if not isinstance(fill_result, FillLevelResult):
            raise TypeError("fill_result must be a FillLevelResult instance.")

        bin_id = fill_result.bin_id
        if not isinstance(bin_id, str) or not bin_id.strip():
            return self._invalid_result(
                bin_id="UNKNOWN",
                timestamp_utc=fill_result.timestamp_utc,
                previous_status=None,
                message="Invalid bin_id: must be a non-empty string.",
            )

        previous_status = self._last_valid_status.get(bin_id)

        if not _is_utc_datetime(fill_result.timestamp_utc):
            return self._invalid_result(
                bin_id=bin_id,
                timestamp_utc=fill_result.timestamp_utc,
                previous_status=previous_status,
                message="Invalid timestamp_utc: must be a timezone-aware UTC datetime.",
            )

        if not fill_result.is_valid:
            reason = (
                fill_result.error_message.strip()
                if isinstance(fill_result.error_message, str) and fill_result.error_message.strip()
                else "Invalid FillLevelResult cannot be classified."
            )
            return self._invalid_result(
                bin_id=bin_id,
                timestamp_utc=fill_result.timestamp_utc,
                previous_status=previous_status,
                message=reason,
            )

        fill_percent = fill_result.fill_percent
        if fill_percent is None or not _is_finite_number(fill_percent):
            return self._invalid_result(
                bin_id=bin_id,
                timestamp_utc=fill_result.timestamp_utc,
                previous_status=previous_status,
                message="Cannot classify: fill_percent is missing or non-finite.",
            )

        pct = float(fill_percent)
        if not (0.0 <= pct <= 100.0):
            return self._invalid_result(
                bin_id=bin_id,
                timestamp_utc=fill_result.timestamp_utc,
                previous_status=previous_status,
                message=f"Cannot classify: fill_percent {pct} is outside [0.0, 100.0].",
            )

        if pct < _WARNING_THRESHOLD:
            new_status = BinStatus.NORMAL
        elif pct < _FULL_THRESHOLD:
            new_status = BinStatus.WARNING
        else:
            new_status = BinStatus.FULL

        status_changed = previous_status is not None and previous_status is not new_status
        self._last_valid_status[bin_id] = new_status

        return BinStatusResult(
            bin_id=bin_id,
            fill_percent=pct,
            status=new_status,
            is_valid=True,
            previous_status=previous_status,
            status_changed=status_changed,
            timestamp_utc=fill_result.timestamp_utc,
            error_message=None,
        )
