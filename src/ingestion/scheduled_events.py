"""Eventos previsibles configurados manualmente como señales trazables."""

from datetime import datetime, timedelta, timezone
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

from src.ingestion.models import NewsArticle

logger = logging.getLogger("dnr.scheduled_events")


def fetch_scheduled_events(
    config_path: str = "config/sources.yaml",
    now: Optional[datetime] = None,
    lookahead_days: Optional[int] = None,
) -> List[NewsArticle]:
    """Convierte eventos con fecha y fuente configuradas en señales del radar.

    Soporta eventos con fecha ISO explícita o recurrentes por ``month`` y ``day``
    (resueltos al próximo hito vigente) y filtra por ventana de anticipación
    (``scheduled_events_lookahead_days``, por defecto 21 días) para avisar antes
    del pico de demanda sin llenar el prompt con hitos lejanos.
    """
    try:
        raw_config: Dict[str, Any] = yaml.safe_load(Path(config_path).read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as exc:
        logger.warning("Eventos programados omitidos: %s", exc)
        return []

    current_time = now or datetime.now(timezone.utc)
    configured_lookahead = lookahead_days
    if configured_lookahead is None:
        raw_lookahead = raw_config.get("scheduled_events_lookahead_days", 21)
        configured_lookahead = int(raw_lookahead) if raw_lookahead is not None else 21

    events: List[NewsArticle] = []
    for item in raw_config.get("scheduled_events", []):
        if not isinstance(item, dict) or not item.get("title") or not item.get("source_url"):
            logger.warning("Evento programado inválido u omitido: %r", item)
            continue

        event_date: Optional[datetime] = None
        if item.get("date"):
            try:
                parsed = datetime.fromisoformat(str(item["date"]).replace("Z", "+00:00"))
                event_date = parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)
            except ValueError:
                logger.warning("Evento programado con fecha inválida: %r", item.get("date"))
                continue
        elif item.get("month") and item.get("day"):
            try:
                month = int(item["month"])
                day = int(item["day"])
                candidate = datetime(current_time.year, month, day, tzinfo=timezone.utc)
                if candidate < current_time - timedelta(days=2):
                    candidate = datetime(current_time.year + 1, month, day, tzinfo=timezone.utc)
                event_date = candidate
            except (TypeError, ValueError):
                logger.warning("Evento recurrente con mes/día inválidos: %r", item)
                continue
        else:
            logger.warning("Evento programado sin fecha válida: %r", item)
            continue

        # Mantener solo eventos activos dentro de [-2 días, +lookahead_days]
        if configured_lookahead > 0:
            delta_days = (event_date - current_time).total_seconds() / 86400.0
            if delta_days < -2 or delta_days > configured_lookahead:
                continue

        region = item.get("region", "Chile")
        events.append(NewsArticle(
            title=str(item["title"]),
            link=str(item["source_url"]),
            summary=str(item.get("summary", "Evento futuro configurado manualmente.")),
            published_at=event_date,
            first_detected_at=current_time,
            source=str(item.get("source", "Calendario oficial")),
            category=item.get("category"),
            region=region if region in ("Chile", "Global") else "Chile",
            signal_type="scheduled_event",
            signal_limitations="Evento previsto: confirmar fecha exacta, reglas y vigencia con la fuente oficial enlazada.",
        ))
    return events
