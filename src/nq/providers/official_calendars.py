"""Schedule-only normalization for official economic calendars."""

from __future__ import annotations

from typing import Any, Iterable, Mapping

import pandas as pd

from src.nq.events import EVENT_COLUMNS, normalize_event


def normalize_official_schedule(
    rows: Iterable[Mapping[str, Any]],
    *,
    provider: str,
    collected_at: str,
) -> pd.DataFrame:
    events: list[dict[str, Any]] = []
    for row in rows:
        event_type = str(row.get("event_type", "")).strip().upper()
        scheduled_date = row.get("scheduled_date")
        if not event_type or not scheduled_date:
            continue
        category = "FOMC" if event_type == "FOMC" else "ENERGY_INVENTORY" if event_type.startswith("EIA_") else "MACRO_DATA"
        precision = str(row.get("time_precision", "DATE_ONLY"))
        events.append(
            normalize_event(
                event_category=category,
                event_type=event_type,
                scheduled_date=str(scheduled_date),
                time_precision=precision,
                scheduled_at=row.get("scheduled_at"),
                scheduled_timezone=str(row.get("scheduled_timezone", "America/New_York")),
                reference_period=str(row.get("reference_period", "")),
                source=provider,
                source_role="OFFICIAL_SCHEDULE",
                source_identifier=str(row.get("source_identifier") or f"{provider}:{event_type}:{scheduled_date}"),
                collected_at=collected_at,
                available_at=str(row.get("available_at") or collected_at),
                quality_status=str(row.get("quality_status", "CONSENSUS_UNAVAILABLE")),
                notes=str(row.get("notes", "Official schedule; consensus unavailable.")),
            )
        )
    return pd.DataFrame(events, columns=EVENT_COLUMNS)
