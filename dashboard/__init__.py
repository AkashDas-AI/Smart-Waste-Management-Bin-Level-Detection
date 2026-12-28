"""Streamlit dashboard package for the Smart Waste Management system."""

from dashboard.data_adapter import (
    BinSnapshot,
    PipelineDashboardAdapter,
    build_default_adapter,
)

__all__ = [
    "BinSnapshot",
    "PipelineDashboardAdapter",
    "build_default_adapter",
]
