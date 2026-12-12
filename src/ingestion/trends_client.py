"""Señales opcionales desde el RSS público de Google Trends (Chile y Global)."""

from datetime import datetime, timezone
import logging
from pathlib import Path
from typing import Any, Dict, List

import feedparser
import requests
import yaml
from dateutil import parser as date_parser

from src.ingestion.http_client import DEFAULT_HEADERS
from src.ingestion.models import NewsArticle

logger = logging.getLogger("dnr.trends_client")
TRENDS_RSS_URL = "https://trends.google.com/trending/rss?geo=CL"

_GEO_LABELS = {
    "CL": ("Google Trends Chile (RSS público)", "Chile"),
    "US": ("Google Trends US (RSS público)", "Global"),
}


def _trends_url_for_geo(geo: str) -> str:
    clean_geo = geo.strip().upper()
    if clean_geo == "CL":
        return TRENDS_RSS_URL
    return f"https://trends.google.com/trending/rss?geo={clean_geo}"


def _fetch_single_geo(geo: str, limit: int, now: datetime) -> List[NewsArticle]:
    clean_geo = geo.strip().upper()
    url = _trends_url_for_geo(clean_geo)
    source_name, region = _GEO_LABELS.get(clean_geo, (f"Google Trends {clean_geo} (RSS público)", "Global"))
    try:
        response = requests.get(url, headers=DEFAULT_HEADERS, timeout=10)
        content_type = str(getattr(response, "headers", {}).get("content-type", "")).lower()
        if response.status_code != 200:
            logger.warning("Trends %s no disponible: HTTP %s; se continúa sin esta señal.", clean_geo, response.status_code)
            return []
        if content_type and "xml" not in content_type and "rss" not in content_type:
            logger.warning("Trends %s devolvió un tipo no XML (%s); se continúa sin esta señal.", clean_geo, content_type)
            return []
        feed = feedparser.parse(response.content)
    except (requests.RequestException, ValueError) as exc:
        logger.warning("Trends %s no disponible: %s; se continúa sin esta señal.", clean_geo, exc)
        return []

    if getattr(feed, "bozo", False) and not feed.entries:
        logger.warning("Trends %s devolvió XML inválido sin entradas; se continúa sin esta señal.", clean_geo)
        return []

    topics: List[NewsArticle] = []
    for entry in feed.entries[:limit]:
        title = str(entry.get("title", "")).strip()
        if not title:
            continue
        published_at = now
        estimated_date = True
        raw_published = entry.get("published") or entry.get("updated")
        if raw_published:
            try:
                parsed_date = date_parser.parse(str(raw_published))
                published_at = parsed_date.astimezone(timezone.utc) if parsed_date.tzinfo else parsed_date.replace(tzinfo=timezone.utc)
                estimated_date = False
            except (TypeError, ValueError, OverflowError):
                logger.warning("Trends %s: fecha inválida para %r; se usará la hora de detección.", clean_geo, title)

        def _as_list(value: Any) -> List[str]:
            if isinstance(value, (list, tuple)):
                return [str(item).strip() for item in value if str(item).strip()]
            cleaned = str(value or "").strip()
            return [cleaned] if cleaned else []

        news_urls = _as_list(entry.get("ht_news_item_url"))
        news_sources = _as_list(entry.get("ht_news_item_source"))
        headlines = _as_list(entry.get("ht_news_item_title"))
        traffic_label = str(entry.get("ht_approx_traffic", "")).strip() or None
        summary = str(entry.get("summary", "")).strip()
        link = news_urls[0] if news_urls else (str(entry.get("link", url)).strip() or url)
        if headlines:
            summary = (summary + " " if summary else "") + "Noticias relacionadas: " + "; ".join(headlines[:3])
        topics.append(NewsArticle(
            title=title,
            link=link,
            summary=summary,
            published_at=published_at,
            first_detected_at=now,
            publication_date_is_estimated=estimated_date,
            source=source_name,
            category="Señal de búsqueda",
            region=region,
            signal_type="search_trend",
            signal_limitations="Interés observado en el RSS; approx_traffic es un intervalo y no confirma hechos ni causalidad.",
            search_traffic_label=traffic_label,
            related_news_urls=news_urls,
            related_news_sources=news_sources,
            signal_source_url=url,
        ))
    logger.info("Trends %s: %d señales públicas recuperadas.", clean_geo, len(topics))
    return topics


def fetch_trending_topics(config_path: str = "config/sources.yaml") -> List[NewsArticle]:
    """Lee tendencias públicas de Google Trends con degradación suave."""
    try:
        raw_config: Dict[str, Any] = yaml.safe_load(Path(config_path).read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as exc:
        logger.warning("Trends omitido: no se pudo leer configuración (%s)", exc)
        return []
    trends_config = raw_config.get("trends", {})
    if not trends_config.get("enabled", False):
        return []

    now = datetime.now(timezone.utc)
    default_limit = int(trends_config.get("limit", 10))
    geos_cfg = trends_config.get("geos")

    topics: List[NewsArticle] = []
    if isinstance(geos_cfg, list) and geos_cfg:
        for item in geos_cfg:
            if isinstance(item, dict):
                geo = str(item.get("geo", "")).strip()
                limit = int(item.get("limit", default_limit))
            else:
                geo = str(item).strip()
                limit = default_limit
            if geo:
                topics.extend(_fetch_single_geo(geo, limit=limit, now=now))
    else:
        topics.extend(_fetch_single_geo("CL", limit=default_limit, now=now))

    return topics
