"""Shared in-memory notification lifecycle engine (Phase 7).

Consumes Phase 5 BinStatusResult events without reimplementing status
classification. Maintains independent active notification state per bin in
memory only (no persistence across application restarts in Version 1).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Callable
from uuid import uuid4

from backend.alert_classifier import BinStatus, BinStatusResult
from notifications.models import NotificationEvent, NotificationType


def _default_utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _default_id() -> str:
    return str(uuid4())


class NotificationEngine:
    """Generates immutable COLLECTION_REQUIRED and COLLECTION_RESOLVED events."""

    def __init__(
        self,
        clock_fn: Callable[[], datetime] = _default_utc_now,
        id_fn: Callable[[], str] = _default_id,
    ) -> None:
        self._clock_fn = clock_fn
        self._id_fn = id_fn
        self._active_notifications: dict[str, NotificationEvent] = {}
        self._events: list[NotificationEvent] = []

    @property
    def active_notifications(self) -> tuple[NotificationEvent, ...]:
        """Return currently active COLLECTION_REQUIRED events across all bins."""
        return tuple(self._active_notifications.values())

    @property
    def event_history(self) -> tuple[NotificationEvent, ...]:
        """Return all emitted immutable NotificationEvent objects in order."""
        return tuple(self._events)

    @property
    def resolved_events(self) -> tuple[NotificationEvent, ...]:
        """Return all emitted COLLECTION_RESOLVED events in order."""
        return tuple(
            e for e in self._events if e.notification_type is NotificationType.COLLECTION_RESOLVED
        )

    def get_active_notification(self, bin_id: str) -> NotificationEvent | None:
        """Return the active COLLECTION_REQUIRED event for bin_id, or None."""
        return self._active_notifications.get(bin_id)

    def reset(self, bin_id: str) -> None:
        """Clear in-memory active notification state for bin_id.

        Note: Resetting does NOT emit a COLLECTION_RESOLVED event and discards
        active in-memory tracking for that bin.
        """
        self._active_notifications.pop(bin_id, None)

    def reset_all(self) -> None:
        """Clear all in-memory active notifications and event history.

        Note: Resetting does NOT emit COLLECTION_RESOLVED events and discards
        in-memory notification tracking.
        """
        self._active_notifications.clear()
        self._events.clear()

    def process(
        self,
        status_result: BinStatusResult,
        source: str = "virtual_esp32_hcsr04",
    ) -> NotificationEvent | None:
        """Process one BinStatusResult and return a new event if lifecycle changes."""
        if not isinstance(status_result, BinStatusResult):
            raise TypeError("status_result must be a BinStatusResult instance.")

        bin_id = status_result.bin_id
        if not isinstance(bin_id, str) or not bin_id.strip():
            return None

        # Invalid or UNKNOWN status never generates or resolves notifications.
        if not status_result.is_valid or status_result.status is BinStatus.UNKNOWN:
            return None

        active = self._active_notifications.get(bin_id)

        if status_result.status is BinStatus.FULL:
            # Suppress duplicates while FULL persists or on UNKNOWN -> FULL recovery.
            if active is not None:
                return None

            pct_text = (
                f"{status_result.fill_percent:.1f}%"
                if status_result.fill_percent is not None
                else "N/A"
            )
            notification_id = self._id_fn()
            event = NotificationEvent(
                event_id=self._id_fn(),
                notification_id=notification_id,
                bin_id=bin_id,
                notification_type=NotificationType.COLLECTION_REQUIRED,
                message=f"[SIMULATED] Waste collection required for {bin_id} (fill: {pct_text}, status: FULL).",
                fill_percent=status_result.fill_percent,
                status=BinStatus.FULL,
                reading_timestamp_utc=status_result.timestamp_utc,
                generated_at_utc=self._clock_fn(),
                source=source,
            )
            self._active_notifications[bin_id] = event
            self._events.append(event)
            return event

        # Valid NORMAL or WARNING status: resolve active notification if one exists.
        if active is not None:
            pct_text = (
                f"{status_result.fill_percent:.1f}%"
                if status_result.fill_percent is not None
                else "N/A"
            )
            resolved_event = NotificationEvent(
                event_id=self._id_fn(),
                notification_id=active.notification_id,
                bin_id=bin_id,
                notification_type=NotificationType.COLLECTION_RESOLVED,
                message=(
                    f"[SIMULATED] Collection alert resolved for {bin_id} "
                    f"(fill: {pct_text}, status: {status_result.status.value})."
                ),
                fill_percent=status_result.fill_percent,
                status=status_result.status,
                reading_timestamp_utc=status_result.timestamp_utc,
                generated_at_utc=self._clock_fn(),
                source=source,
            )
            self._active_notifications.pop(bin_id, None)
            self._events.append(resolved_event)
            return resolved_event

        return None
