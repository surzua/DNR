"""Unit tests for the Reddit ingestion module."""

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch
import pytest

from src.ingestion.reddit_client import (
    fetch_reddit_threads,
    fetch_subreddit_posts,
    parse_reddit_json_post,
    parse_reddit_rss_entry,
)


def test_parse_reddit_json_post():
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=24)

    # Post con alto score (cumple umbral)
    valid_data = {
        "title": "Debate sobre tarifas de transporte en Santiago",
        "permalink": "/r/chile/comments/abc123/debate/",
        "selftext": "Opiniones sobre la nueva alza...",
        "score": 120,
        "num_comments": 45,
        "created_utc": (now - timedelta(hours=3)).timestamp(),
    }
    article = parse_reddit_json_post(
        post_data=valid_data,
        subreddit="chile",
        cutoff_time=cutoff,
        min_score=50,
        min_comments=30,
    )
    assert article is not None
    assert article.title == "Debate sobre tarifas de transporte en Santiago"
    assert article.link == "https://www.reddit.com/r/chile/comments/abc123/debate/"
    assert article.score == 120
    assert article.comments_count == 45
    assert article.source == "Reddit (r/chile)"

    # Post con bajo engagement (rechazado)
    low_engagement = {
        "title": "Foto de mi gato",
        "permalink": "/r/chile/comments/cat/",
        "score": 10,
        "num_comments": 5,
        "created_utc": (now - timedelta(hours=1)).timestamp(),
    }
    assert parse_reddit_json_post(low_engagement, subreddit="chile", min_score=50, min_comments=30) is None

    # Post fuera de la ventana de 24h (rechazado)
    old_post = {
        "title": "Noticia de la semana pasada",
        "permalink": "/r/chile/comments/old/",
        "score": 300,
        "num_comments": 100,
        "created_utc": (now - timedelta(hours=48)).timestamp(),
    }
    assert parse_reddit_json_post(old_post, subreddit="chile", cutoff_time=cutoff) is None


def test_parse_reddit_rss_entry():
    now = datetime.now(timezone.utc)
    entry = {
        "title": "Hilo de discusión en Reddit",
        "link": "https://www.reddit.com/r/chile/comments/xyz/",
        "updated_parsed": (now - timedelta(hours=1)).timetuple(),
        "content": [{"value": "<p>Contenido del post</p>"}],
    }
    article = parse_reddit_rss_entry(entry, subreddit="chile")
    assert article is not None
    assert article.title == "Hilo de discusión en Reddit"
    assert article.source == "Reddit (r/chile)"
    assert article.summary == "Contenido del post"


@patch("src.ingestion.reddit_client.requests.get")
def test_fetch_subreddit_posts_json_success(mock_get):
    now = datetime.now(timezone.utc)
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "data": {
            "children": [
                {
                    "data": {
                        "title": "Post viral",
                        "permalink": "/r/chile/comments/viral/",
                        "score": 150,
                        "num_comments": 80,
                        "created_utc": (now - timedelta(hours=2)).timestamp(),
                    }
                }
            ]
        }
    }
    mock_get.return_value = mock_response

    articles = fetch_subreddit_posts(subreddit="chile", min_score=50, min_comments=30)
    assert len(articles) == 1
    assert articles[0].title == "Post viral"


@patch("src.ingestion.reddit_client.feedparser.parse")
@patch("src.ingestion.reddit_client.requests.get")
def test_fetch_subreddit_posts_fallback_to_rss(mock_get, mock_feedparser):
    # Simula JSON retornando 403 y luego RSS retornando 200
    json_resp = MagicMock()
    json_resp.status_code = 403

    rss_resp = MagicMock()
    rss_resp.status_code = 200
    rss_resp.text = "<rss></rss>"

    mock_get.side_effect = [json_resp, rss_resp]

    mock_feed = MagicMock()
    mock_feed.entries = [
        {
            "title": "Noticia recuperada via RSS",
            "link": "https://www.reddit.com/r/chile/comments/rss/",
        }
    ]
    mock_feedparser.return_value = mock_feed

    articles = fetch_subreddit_posts(subreddit="chile")
    assert len(articles) == 1
    assert articles[0].title == "Noticia recuperada via RSS"


@patch("src.ingestion.reddit_client.requests.get")
def test_fetch_subreddit_posts_both_fail_gracefully(mock_get):
    # Ambos intentos fallan (error de red)
    mock_get.side_effect = Exception("Network down")

    articles = fetch_subreddit_posts(subreddit="chile")
    assert articles == []


def test_fetch_subreddit_posts_invalid_name():
    # Caracteres no permitidos / inyecciones de ruta o parámetros
    assert fetch_subreddit_posts(subreddit="../../etc/passwd") == []
    assert fetch_subreddit_posts(subreddit="chile?param=1") == []
    assert fetch_subreddit_posts(subreddit="") == []
    assert fetch_subreddit_posts(subreddit="a" * 60) == []


@patch("src.ingestion.reddit_client.time.sleep")
@patch("src.ingestion.reddit_client.requests.get")
def test_fetch_subreddit_posts_extended_lookback(mock_get, mock_sleep):
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=3)

    hot_resp = MagicMock()
    hot_resp.status_code = 200
    hot_resp.json.return_value = {
        "data": {
            "children": [
                {
                    "data": {
                        "id": "post_1",
                        "title": "Post de hoy",
                        "permalink": "/r/chile/comments/p1/",
                        "score": 100,
                        "num_comments": 50,
                        "created_utc": (now - timedelta(hours=2)).timestamp(),
                    }
                }
            ]
        }
    }

    top_resp = MagicMock()
    top_resp.status_code = 200
    top_resp.json.return_value = {
        "data": {
            "children": [
                {
                    "data": {
                        "id": "post_2",
                        "title": "Post de hace 2 días",
                        "permalink": "/r/chile/comments/p2/",
                        "score": 250,
                        "num_comments": 90,
                        "created_utc": (now - timedelta(days=2)).timestamp(),
                    }
                }
            ]
        }
    }

    mock_get.side_effect = [hot_resp, top_resp]

    articles = fetch_subreddit_posts(subreddit="chile", cutoff_time=cutoff, min_score=50, min_comments=30)
    assert len(articles) == 2
    titles = [a.title for a in articles]
    assert "Post de hoy" in titles
    assert "Post de hace 2 días" in titles


def test_fetch_reddit_threads_respects_enabled_false(tmp_path):
    cfg = tmp_path / "sources.yaml"
    cfg.write_text("reddit:\n  enabled: false\n  subreddits:\n    - chile\n", encoding="utf-8")
    with patch("src.ingestion.reddit_client.fetch_subreddit_posts") as mock_fetch:
        assert fetch_reddit_threads(config_path=str(cfg)) == []
        mock_fetch.assert_not_called()


@patch("src.ingestion.reddit_client.requests.get")
def test_fetch_subreddit_posts_uses_oauth_endpoint_with_token(mock_get):
    now = datetime.now(timezone.utc)
    resp = MagicMock(status_code=200)
    resp.json.return_value = {
        "data": {
            "children": [
                {
                    "data": {
                        "title": "Duda DAP vs UF",
                        "permalink": "/r/FinanzasChile/comments/abc/",
                        "score": 25,
                        "num_comments": 12,
                        "created_utc": (now - timedelta(hours=1)).timestamp(),
                    }
                }
            ]
        }
    }
    mock_get.return_value = resp
    articles = fetch_subreddit_posts(
        subreddit="FinanzasChile",
        min_score=10,
        min_comments=8,
        oauth_token="secret-oauth-token",
        region="Chile",
    )
    assert len(articles) == 1
    assert articles[0].region == "Chile"
    assert mock_get.call_args.args[0].startswith("https://oauth.reddit.com/r/FinanzasChile/hot")
    assert mock_get.call_args.kwargs["headers"]["Authorization"] == "Bearer secret-oauth-token"
