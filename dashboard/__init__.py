"""Dashboard package for simulation-based monitoring and analytics."""

from dashboard.analytics import (
    DEFAULT_ANALYTICS_LIMIT,
    MAX_ANALYTICS_LIMIT,
    STATUS_COLOR_MAP,
    STATUS_ORDER,
    NotificationCycleSummary,
    OperationalSummary,
    analyze_notification_cycles,
    build_historical_trend_df,
    build_live_fill_df,
    clamp_analytics_limit,
    compute_operational_summary,
    compute_status_distribution_df,
    compute_status_totals_df,
)
from dashboard.data_adapter import (
    BinSnapshot,
    PipelineDashboardAdapter,
    build_default_adapter,
)

__all__ = [
    "BinSnapshot",
    "DEFAULT_ANALYTICS_LIMIT",
    "MAX_ANALYTICS_LIMIT",
    "NotificationCycleSummary",
    "OperationalSummary",
    "PipelineDashboardAdapter",
    "STATUS_COLOR_MAP",
    "STATUS_ORDER",
    "analyze_notification_cycles",
    "build_default_adapter",
    "build_historical_trend_df",
    "build_live_fill_df",
    "clamp_analytics_limit",
    "compute_operational_summary",
    "compute_status_distribution_df",
    "compute_status_totals_df",
]
