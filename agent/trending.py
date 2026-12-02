"""
agent/trending.py
Real-time gaming & anime trend researcher for Meta Threads.
Discovers live search queries and fetches fresh gaming updates/patch news
with verified public image URLs for Threads image posts.
"""
import html
import json
import logging
import random
import re
import urllib.parse
import requests

logger = logging.getLogger(__name__)

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)
HEADERS = {"User-Agent": USER_AGENT}

DEFAULT_GAMING_PRIORITY_TERMS = [
    "valorant",
    "patch",
    "buff",
    "nerf",
    "update",
    "riot",
    "esports",
    "cs2",
    "gta",
    "fortnite",
    "fps",
    "anime",
    "steam",
]


def _clean_html(raw: str) -> str:
    """Strips HTML tags and decodes HTML entities into clean single-line text."""
    text = html.unescape(raw or "")
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _is_valid_public_image(image_url: str) -> bool:
    """Verifies an image URL is reachable over HTTPS and returns an image content type."""
    if not image_url or not image_url.startswith("https://"):
        return False

    try:
        res = requests.head(image_url, headers=HEADERS, timeout=8, allow_redirects=True)
        if res.status_code == 405:
            res = requests.get(image_url, headers=HEADERS, timeout=8, stream=True)
        if res.status_code != 200:
            return False
        content_type = res.headers.get("Content-Type", "").lower()
        return content_type.startswith("image/")
    except requests.RequestException:
        return False


def _score_relevance(title: str, summary: str, keywords: list[str]) -> int:
    """Scores how well a gaming news item matches the account's niche."""
    haystack = f"{title} {summary}".lower()
    score = 0
    for kw in keywords:
        if kw.lower() in haystack:
            score += 3 if kw.lower() in title.lower() else 1
    return score


def _fetch_beebom_posts(params: dict) -> list[dict]:
    """Fetches gaming posts from Beebom's public WordPress REST API."""
    url = "https://beebom.com/wp-json/wp/v2/posts"
    items = []
    try:
        res = requests.get(url, params=params, headers=HEADERS, timeout=12)
        res.raise_for_status()
        for post in res.json():
            title = _clean_html(post.get("title", {}).get("rendered", ""))
            summary = _clean_html(post.get("excerpt", {}).get("rendered", ""))
            link = post.get("link", "").strip()
            img_url = (post.get("jetpack_featured_media_url") or "").strip()
            # Strip resize query params if present to get clean original image URL
            if img_url and "?" in img_url:
                img_url = img_url.split("?")[0]
            if title and link and img_url:
                items.append({
                    "title": title,
                    "summary": summary[:320],
                    "url": link,
                    "image_url": img_url,
                    "published_at": post.get("date", ""),
                    "source": "Beebom",
                })
    except Exception as e:
        logger.warning("Failed to fetch Beebom gaming feed: %s", e)
    return items


def _fetch_esports_net_posts() -> list[dict]:
    """Fetches competitive gaming/esports news with featured images from Esports.net."""
    url = "https://www.esports.net/wp-json/wp/v2/posts"
    params = {
        "per_page": 8,
        "_embed": "wp:featuredmedia",
        "_fields": "id,date,title,link,excerpt,_embedded",
    }
    items = []
    try:
        res = requests.get(url, params=params, headers=HEADERS, timeout=12)
        res.raise_for_status()
        for post in res.json():
            title = _clean_html(post.get("title", {}).get("rendered", ""))
            summary = _clean_html(post.get("excerpt", {}).get("rendered", ""))
            link = post.get("link", "").strip()
            media = post.get("_embedded", {}).get("wp:featuredmedia", [])
            img_url = ""
            if media and isinstance(media, list):
                img_url = (media[0].get("source_url") or "").strip()
            if title and link and img_url:
                items.append({
                    "title": title,
                    "summary": summary[:320],
                    "url": link,
                    "image_url": img_url,
                    "published_at": post.get("date", ""),
                    "source": "Esports.net",
                })
    except Exception as e:
        logger.warning("Failed to fetch Esports.net feed: %s", e)
    return items


def fetch_gaming_updates(
    seen_urls: set[str] | None = None,
    preferred_keywords: list[str] | None = None,
    require_image: bool = True,
) -> list[dict]:
    """
    Fetches fresh, unseen gaming & esports updates with verified public image URLs.
    Prioritizes items matching Valorant / competitive gaming / patch notes keywords.
    """
    seen = seen_urls or set()
    keywords = preferred_keywords or DEFAULT_GAMING_PRIORITY_TERMS

    candidates = []
    # 1. Latest Beebom Gaming category (ID 1209)
    candidates.extend(_fetch_beebom_posts({
        "categories": 1209,
        "per_page": 10,
        "_fields": "id,date,title,link,jetpack_featured_media_url,excerpt",
    }))
    # 2. Latest Valorant-focused updates on Beebom
    candidates.extend(_fetch_beebom_posts({
        "search": "valorant",
        "orderby": "date",
        "order": "desc",
        "per_page": 4,
        "_fields": "id,date,title,link,jetpack_featured_media_url,excerpt",
    }))
    # 3. Latest competitive gaming/esports news on Esports.net
    candidates.extend(_fetch_esports_net_posts())

    # Deduplicate by URL and exclude previously posted news
    unique_candidates = []
    seen_in_batch = set()
    for item in candidates:
        url = item.get("url")
        if not url or url in seen or url in seen_in_batch:
            continue
        seen_in_batch.add(url)
        item["relevance_score"] = _score_relevance(item["title"], item["summary"], keywords)
        unique_candidates.append(item)

    # Sort primarily by niche relevance, preserving recency order among ties
    unique_candidates.sort(key=lambda x: x["relevance_score"], reverse=True)

    verified = []
    for item in unique_candidates:
        if require_image and not _is_valid_public_image(item["image_url"]):
            logger.info("Skipping update with unreachable image: %s", item["image_url"])
            continue
        verified.append(item)
        if len(verified) >= 5:
            break

    logger.info("Fetched %d verified unseen gaming updates.", len(verified))
    return verified


def fetch_search_trends(queries: list[str]) -> list[str]:
    """Discovers autocomplete search queries and trending variations."""
    trends = []
    selected_queries = random.sample(queries, min(3, len(queries)))

    for q in selected_queries:
        try:
            url = f"https://suggestqueries.google.com/complete/search?client=chrome&q={urllib.parse.quote(q)}"
            res = requests.get(url, headers=HEADERS, timeout=5)
            data = json.loads(res.text)
            if len(data) > 1 and isinstance(data[1], list):
                clean = [
                    item for item in data[1]
                    if isinstance(item, str) and not item.startswith("http") and len(item) > 3
                ]
                trends.extend(clean[:4])
        except Exception as e:
            logger.warning("Error fetching search trends for '%s': %s", q, e)

    return list(dict.fromkeys(trends))


def get_trending_research(config: dict) -> dict:
    """
    Research orchestrator for text-based Threads posts.
    Combines niche Google search trends with live gaming headlines (no off-topic finance/general news).
    """
    niche_keywords = config.get(
        "trending_keywords",
        [
            "valorant patch",
            "valorant meta",
            "psychological anime",
            "anime 2026",
            "game awards 2026",
            "gaming setup",
            "fps games ranked",
        ],
    )

    search_trends = fetch_search_trends(niche_keywords)
    gaming_news = fetch_gaming_updates(require_image=False)
    headlines = [item["title"] for item in gaming_news[:3]]

    highlights = []
    if search_trends:
        highlights.append(f"Searched by gamers/anime fans today: {', '.join(search_trends[:5])}")
    if headlines:
        highlights.append(f"Latest gaming updates: {' | '.join(headlines)}")

    prompt_summary = "\n".join(f"- {h}" for h in highlights)
    logger.info("Researched %d search trends and %d gaming headlines.", len(search_trends), len(headlines))

    return {
        "search_trends": search_trends,
        "gaming_headlines": headlines,
        "prompt_summary": prompt_summary,
    }
