"""Immutable data models for Phase 7 waste collection notifications."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
import math

from backend.alert_classifier import BinStatus


class NotificationType(Enum):
    """Lifecycle event types emitted by the shared NotificationEngine."""

    COLLECTION_REQUIRED = "COLLECTION_REQUIRED"
    COLLECTION_RESOLVED = "COLLECTION_RESOLVED"


def _validate_non_empty_str(name: str, value: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string.")


def _is_utc_datetime(value: object) -> bool:
    return (
        isinstance(value, datetime)
        and value.tzinfo is not None
        and value.utcoffset() == timedelta(0)
    )


def _is_finite_number(value: object) -> bool:
    return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)


@dataclass(frozen=True)
class NotificationEvent:
    """Immutable lifecycle event shared by console and dashboard channels.

    When a collection alert is resolved, a new COLLECTION_RESOLVED event is
    created referencing the original notification_id; the original event is
    never mutated.
    """

    event_id: str
    notification_id: str
    bin_id: str
    notification_type: NotificationType
    message: str
    fill_percent: float | None
    status: BinStatus
    reading_timestamp_utc: datetime
    generated_at_utc: datetime
    source: str

    def __post_init__(self) -> None:
        _validate_non_empty_str("event_id", self.event_id)
        _validate_non_empty_str("notification_id", self.notification_id)
        _validate_non_empty_str("bin_id", self.bin_id)
        _validate_non_empty_str("message", self.message)
        _validate_non_empty_str("source", self.source)

        if not isinstance(self.notification_type, NotificationType):
            raise ValueError("notification_type must be a NotificationType member.")
        if not isinstance(self.status, BinStatus):
            raise ValueError("status must be a BinStatus member.")
        if self.fill_percent is not None and not _is_finite_number(self.fill_percent):
            raise ValueError("fill_percent must be a finite numeric value or None.")
        if not _is_utc_datetime(self.reading_timestamp_utc):
            raise ValueError("reading_timestamp_utc must be timezone-aware UTC.")
        if not _is_utc_datetime(self.generated_at_utc):
            raise ValueError("generated_at_utc must be timezone-aware UTC.")
