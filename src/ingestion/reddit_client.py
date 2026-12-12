"""Cliente de Reddit para monitoreo de debates en subreddits (Chile y Global).

Soporta OAuth2 Client Credentials oficial (``oauth.reddit.com``) cuando existen
``REDDIT_CLIENT_ID`` y ``REDDIT_CLIENT_SECRET``, umbrales configurables por
subreddit, interruptor ``reddit.enabled`` y fallback JSON/RSS con degradación suave.
"""

from datetime import datetime, timedelta, timezone
import logging
import os
from pathlib import Path
import re
import time
from typing import Any, Dict, List, Optional
import feedparser
import requests
import yaml

from src.ingestion.http_client import DEFAULT_HEADERS
from src.ingestion.models import NewsArticle

logger = logging.getLogger("dnr.reddit_client")

SUBREDDIT_REGEX = re.compile(r"^[a-zA-Z0-9_]{1,50}$")
REDDIT_TOKEN_URL = "https://www.reddit.com/api/v1/access_token"
DEFAULT_REDDIT_USER_AGENT = "python:cl.dnr.radar:v0.3 (public trend radar)"


def get_reddit_oauth_token(
    client_id: Optional[str] = None,
    client_secret: Optional[str] = None,
    user_agent: Optional[str] = None,
    timeout: int = 10,
) -> Optional[str]:
    """Solicita un bearer token OAuth2 (application-only) a Reddit.

    Retorna ``None`` si no hay credenciales configuradas o si Reddit rechaza la
    solicitud, permitiendo degradar sin detener el pipeline.
    """
    cid = (client_id if client_id is not None else os.getenv("REDDIT_CLIENT_ID", "")).strip()
    csec = (client_secret if client_secret is not None else os.getenv("REDDIT_CLIENT_SECRET", "")).strip()
    if not cid or not csec:
        return None

    ua = (user_agent or os.getenv("REDDIT_USER_AGENT") or DEFAULT_REDDIT_USER_AGENT).strip()
    try:
        response = requests.post(
            REDDIT_TOKEN_URL,
            auth=(cid, csec),
            data={"grant_type": "client_credentials"},
            headers={"User-Agent": ua},
            timeout=timeout,
        )
        if response.status_code == 200:
            token = response.json().get("access_token")
            if isinstance(token, str) and token.strip():
                return token.strip()
        logger.warning("Reddit OAuth2 retornó HTTP %s; no se obtuvo token.", response.status_code)
    except Exception as exc:
        logger.warning("Error solicitando token OAuth2 de Reddit: %s", exc)
    return None


def parse_reddit_json_post(
    post_data: Dict[str, Any],
    subreddit: str,
    cutoff_time: Optional[datetime] = None,
    min_score: int = 50,
    min_comments: int = 30,
    region: Optional[str] = None,
) -> Optional[NewsArticle]:
    """Parsea un post individual obtenido via API JSON/OAuth de Reddit."""
    title = post_data.get("title", "").strip()
    permalink = post_data.get("permalink", "").strip()
    if not title or not permalink:
        return None

    score = post_data.get("score", 0)
    num_comments = post_data.get("num_comments", 0)

    # Filtrar por umbral de viralidad/engagement
    if score < min_score and num_comments < min_comments:
        return None

    # Filtrar por fecha
    created_utc = post_data.get("created_utc")
    if created_utc:
        pub_dt = datetime.fromtimestamp(created_utc, tz=timezone.utc)
    else:
        pub_dt = datetime.now(timezone.utc)

    if cutoff_time and pub_dt < cutoff_time:
        return None

    full_link = f"https://www.reddit.com{permalink}"
    selftext = post_data.get("selftext", "")[:500]
    summary = selftext if selftext else f"[Score: {score} | Comentarios: {num_comments}]"

    return NewsArticle(
        title=title,
        link=full_link,
        summary=summary,
        published_at=pub_dt,
        source=f"Reddit (r/{subreddit})",
        category="Debate & Comunidad",
        region=region if region in ("Chile", "Global") else None,
        score=score,
        comments_count=num_comments,
        first_detected_at=datetime.now(timezone.utc),
        signal_type="community",
        signal_limitations="Conversación pública; no equivale a interés de búsqueda ni confirma hechos.",
    )


def parse_reddit_rss_entry(
    entry: Any,
    subreddit: str,
    cutoff_time: Optional[datetime] = None,
    region: Optional[str] = None,
) -> Optional[NewsArticle]:
    """Parsea una entrada de feed RSS de Reddit (.rss)."""
    title = entry.get("title", "").strip()
    link = entry.get("link", "").strip()
    if not title or not link:
        return None

    pub_dt: Optional[datetime] = None
    upd_parsed = entry.get("updated_parsed")
    pub_parsed = entry.get("published_parsed")
    if upd_parsed:
        try:
            pub_dt = datetime(*upd_parsed[:6], tzinfo=timezone.utc)
        except Exception:
            pub_dt = None
    elif pub_parsed:
        try:
            pub_dt = datetime(*pub_parsed[:6], tzinfo=timezone.utc)
        except Exception:
            pub_dt = None

    if pub_dt is None:
        pub_dt = datetime.now(timezone.utc)

    if cutoff_time and pub_dt < cutoff_time:
        return None

    content_list = entry.get("content", [])
    raw_content = content_list[0].get("value", "") if content_list else entry.get("summary", "")

    return NewsArticle(
        title=title,
        link=link,
        summary=raw_content[:500],
        published_at=pub_dt,
        source=f"Reddit (r/{subreddit})",
        category="Debate & Comunidad",
        region=region if region in ("Chile", "Global") else None,
        first_detected_at=datetime.now(timezone.utc),
        signal_type="community",
        signal_limitations="Conversación pública; no equivale a interés de búsqueda ni confirma hechos.",
    )


def fetch_subreddit_posts(
    subreddit: str,
    min_score: int = 50,
    min_comments: int = 30,
    limit: int = 50,
    cutoff_time: Optional[datetime] = None,
    timeout: int = 10,
    oauth_token: Optional[str] = None,
    region: Optional[str] = None,
) -> List[NewsArticle]:
    """Obtiene publicaciones de un subreddit (OAuth2 si hay token; si no, JSON/RSS)."""
    ua = (os.getenv("REDDIT_USER_AGENT") or DEFAULT_REDDIT_USER_AGENT).strip()
    headers = {
        **DEFAULT_HEADERS,
        "User-Agent": ua,
    }
    articles: List[NewsArticle] = []
    if not subreddit or not SUBREDDIT_REGEX.match(subreddit.strip()):
        logger.warning("Nombre de subreddit inválido o con caracteres no permitidos: %r", subreddit)
        return []

    clean_sub = subreddit.strip()
    if oauth_token:
        headers["Authorization"] = f"Bearer {oauth_token}"
        json_url = f"https://oauth.reddit.com/r/{clean_sub}/hot?limit={limit}"
        top_url = f"https://oauth.reddit.com/r/{clean_sub}/top?t=week&limit={limit}"
        mode = "Reddit OAuth2"
    else:
        json_url = f"https://www.reddit.com/r/{clean_sub}/hot.json?limit={limit}"
        top_url = f"https://www.reddit.com/r/{clean_sub}/top.json?t=week&limit={limit}"
        mode = "Reddit JSON"

    logger.info("Consultando %s: r/%s", mode, clean_sub)
    try:
        response = requests.get(json_url, headers=headers, timeout=timeout)
        if response.status_code == 200:
            data = response.json()
            children = list(data.get("data", {}).get("children", []))

            now = datetime.now(timezone.utc)
            if cutoff_time and (now - cutoff_time).total_seconds() > 90000:
                try:
                    time.sleep(1)
                    top_resp = requests.get(top_url, headers=headers, timeout=timeout)
                    if top_resp.status_code == 200:
                        top_children = top_resp.json().get("data", {}).get("children", [])
                        seen_permalinks = {
                            c.get("data", {}).get("permalink")
                            for c in children
                            if c.get("data", {}).get("permalink")
                        }
                        for tc in top_children:
                            plink = tc.get("data", {}).get("permalink")
                            if plink and plink not in seen_permalinks:
                                children.append(tc)
                                seen_permalinks.add(plink)
                except Exception as top_exc:
                    logger.warning("No se pudo obtener Reddit top semanal para r/%s: %s", clean_sub, top_exc)

            for child in children:
                post_data = child.get("data", {})
                art = parse_reddit_json_post(
                    post_data=post_data,
                    subreddit=clean_sub,
                    cutoff_time=cutoff_time,
                    min_score=min_score,
                    min_comments=min_comments,
                    region=region,
                )
                if art:
                    articles.append(art)
            logger.info("%s r/%s: %d hilos filtrados con éxito", mode, clean_sub, len(articles))
            return articles
        logger.warning(
            "%s r/%s retornó HTTP %d. Intentando fallback a RSS...",
            mode,
            clean_sub,
            response.status_code,
        )
    except Exception as exc:
        logger.warning("Fallo al conectar con %s r/%s: %s. Probando fallback RSS...", mode, clean_sub, exc)

    # Intento 2: Fallback a RSS (solo sin OAuth)
    rss_headers = {k: v for k, v in headers.items() if k != "Authorization"}
    rss_url = f"https://www.reddit.com/r/{clean_sub}/.rss"
    try:
        response = requests.get(rss_url, headers=rss_headers, timeout=timeout)
        if response.status_code == 200:
            feed = feedparser.parse(response.text)
            for entry in feed.entries:
                art = parse_reddit_rss_entry(
                    entry=entry,
                    subreddit=clean_sub,
                    cutoff_time=cutoff_time,
                    region=region,
                )
                if art:
                    articles.append(art)
            logger.info("Reddit RSS fallback r/%s: %d hilos recuperados", clean_sub, len(articles))
        else:
            logger.warning(
                "Reddit RSS r/%s retornó HTTP %d (requiere OAuth2 o rate limit). Omitiendo subreddit.",
                clean_sub,
                response.status_code,
            )
    except Exception as exc:
        logger.warning("Fallo en fallback RSS de Reddit r/%s: %s", clean_sub, exc)

    return articles


def fetch_reddit_threads(
    config_path: str = "config/sources.yaml",
    lookback_hours: Optional[int] = None,
) -> List[NewsArticle]:
    """Obtiene hilos destacados de los subreddits configurados cuando Reddit está habilitado."""
    path = Path(config_path)
    if not path.exists():
        logger.error("Archivo de configuración %s no encontrado", config_path)
        return []

    with open(path, "r", encoding="utf-8") as f:
        config: Dict[str, Any] = yaml.safe_load(f) or {}

    reddit_cfg = config.get("reddit", {})
    if reddit_cfg.get("enabled", True) is False:
        logger.info("Reddit desactivado en %s (reddit.enabled=false); omitiendo consulta.", config_path)
        return []

    subreddits = reddit_cfg.get("subreddits", [])
    if not subreddits:
        logger.info("No hay subreddits configurados en %s", config_path)
        return []

    oauth_token = get_reddit_oauth_token()
    if oauth_token:
        logger.info("Reddit OAuth2 autenticado correctamente.")
    else:
        logger.info("Reddit sin credenciales OAuth2; se intentará consulta pública con degradación suave.")

    filters = reddit_cfg.get("filters", {})
    default_min_score = filters.get("min_score", 50)
    default_min_comments = filters.get("min_comments", 30)
    default_limit = filters.get("limit", 50)

    pipeline_cfg = config.get("pipeline", {})
    hours = lookback_hours if lookback_hours is not None else pipeline_cfg.get("max_hours_lookback", 24)
    cutoff_time = datetime.now(timezone.utc) - timedelta(hours=hours)

    all_articles: List[NewsArticle] = []

    for idx, sub_entry in enumerate(subreddits):
        if idx > 0:
            time.sleep(1 if oauth_token else 2)

        if isinstance(sub_entry, dict):
            sub_name = str(sub_entry.get("name", "")).strip()
            min_score = int(sub_entry.get("min_score", default_min_score))
            min_comments = int(sub_entry.get("min_comments", default_min_comments))
            limit = int(sub_entry.get("limit", default_limit))
            region = sub_entry.get("region")
        else:
            sub_name = str(sub_entry).strip()
            min_score = default_min_score
            min_comments = default_min_comments
            limit = default_limit
            region = None

        if not sub_name:
            continue

        sub_articles = fetch_subreddit_posts(
            subreddit=sub_name,
            min_score=min_score,
            min_comments=min_comments,
            limit=limit,
            cutoff_time=cutoff_time,
            oauth_token=oauth_token,
            region=region,
        )
        all_articles.extend(sub_articles)

    logger.info("Ingesta Reddit completada: %d hilos totales recopilados", len(all_articles))
    return all_articles
