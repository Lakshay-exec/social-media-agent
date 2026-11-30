"""
agent/trending.py
Comprehensive trending & real-time research engine for Meta Threads.
Scrapes and discovers live trending topics across multiple sources:
1. Google Autosuggest & Search Trends (Niche-focused query discovery)
2. Live Gaming & Anime Hot Topics (Wikipedia recent gaming events, patches & debates)
3. HackerNews FrontPage & Tech/Gaming discussions
Synthesizes researched topics into structured hot take & debate angles for Gemini.
"""
import json
import logging
import random
import urllib.parse
import urllib.request

logger = logging.getLogger(__name__)

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"


def fetch_search_trends(queries: list[str]) -> list[str]:
    """Discovers autocomplete search queries and trending variations."""
    trends = []
    selected_queries = random.sample(queries, min(3, len(queries)))

    for q in selected_queries:
        try:
            url = f"https://suggestqueries.google.com/complete/search?client=chrome&q={urllib.parse.quote(q)}"
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=5) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="ignore"))
                if len(data) > 1 and isinstance(data[1], list):
                    clean = [
                        item for item in data[1]
                        if isinstance(item, str) and not item.startswith("http") and len(item) > 3
                    ]
                    trends.extend(clean[:4])
        except Exception as e:
            logger.warning("Error fetching search trends for '%s': %s", q, e)

    return list(dict.fromkeys(trends))


def fetch_wiki_recent_topics(search_terms: list[str]) -> list[str]:
    """Fetches recently active gaming & anime discussion topics from Wikipedia search."""
    topics = []
    query = random.choice(search_terms)

    try:
        url = (
            "https://en.wikipedia.org/w/api.php?action=query&list=search&format=json"
            f"&srsearch={urllib.parse.quote(query)}&srlimit=5"
        )
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
            results = data.get("query", {}).get("search", [])
            for r in results:
                title = r.get("title", "")
                if title and not any(bad in title.lower() for bad in ["list of", "category:", "template:"]):
                    topics.append(title)
    except Exception as e:
        logger.warning("Error fetching Wikipedia topics for '%s': %s", query, e)

    return topics[:4]


def fetch_hackernews_topics() -> list[str]:
    """Fetches high-engagement tech, AI, and developer topics from HackerNews."""
    hn_topics = []
    try:
        url = "https://hn.algolia.com/api/v1/search?tags=front_page&hitsPerPage=6"
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
            hits = data.get("hits", [])
            for hit in hits:
                title = hit.get("title")
                points = hit.get("points", 0)
                if title and points > 150:
                    hn_topics.append(title)
    except Exception as e:
        logger.warning("Error fetching HackerNews topics: %s", e)

    return hn_topics[:3]


def get_trending_research(config: dict) -> dict:
    """
    Main research orchestrator for Threads.
    Returns a structured dictionary of trending angles:
    - search_queries: What people are searching right now
    - active_discussions: High-relevance gaming/anime subjects
    - prompt_summary: A formatted string ready to inject into the Gemini prompt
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
        ]
    )

    search_trends = fetch_search_trends(niche_keywords)
    wiki_topics = fetch_wiki_recent_topics(["valorant competitive", "anime controversy 2026", "game of the year"])
    hn_topics = fetch_hackernews_topics()

    # Consolidate highlights
    highlights = []
    if search_trends:
        highlights.append(f"Searched by thousands today: {', '.join(search_trends[:5])}")
    if wiki_topics:
        highlights.append(f"Active gaming/anime topics: {', '.join(wiki_topics[:3])}")
    if hn_topics:
        highlights.append(f"Trending tech/culture talk: {', '.join(hn_topics[:2])}")

    prompt_summary = "\n".join(f"- {h}" for h in highlights)

    logger.info("Researched %d search trends and %d topics for Threads.", len(search_trends), len(wiki_topics) + len(hn_topics))

    return {
        "search_trends": search_trends,
        "wiki_topics": wiki_topics,
        "hn_topics": hn_topics,
        "prompt_summary": prompt_summary,
    }
