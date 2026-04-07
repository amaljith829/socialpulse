"""
Shopify Community searcher using the Discourse search API.
community.shopify.com runs on Discourse which has a public JSON search endpoint.
Returns real forum threads with solved/unsolved status — same pattern as WordPress.
"""
import re
import requests
from datetime import datetime, timezone, timedelta


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_result(topic: dict, direct: bool = False) -> dict:
    """Convert a Discourse topic object to the standard result shape."""
    topic_id = topic.get("id", "")
    slug = topic.get("slug", "")
    url = f"https://community.shopify.com/t/{slug}/{topic_id}"

    created_at = topic.get("created_at") or topic.get("last_posted_at")
    solved = topic.get("has_accepted_answer", False)

    # Unsolved = open problem (actionable), solved = already handled
    if direct:
        relevance = 5 if solved else 9
    else:
        relevance = 4 if solved else 7

    return {
        "platform": "shopify",
        "title": topic.get("title", topic.get("fancy_title", ""))[:200],
        "url": url,
        "body": re.sub(r"&[a-z]+;", " ", topic.get("excerpt", "") or "")[:500],
        "date": created_at,
        "subreddit": None,
        "engagement": {
            "upvotes": topic.get("like_count", 0),
            "comments": topic.get("reply_count", 0),
            "views": topic.get("views", 0),
        },
        "score": 0.0,
        "intent": None,
        "relevance": relevance,
        "summary": None,
        "response_draft": None,
        "metadata": {
            "source": "shopify_community",
            "solved": solved,
            "direct": direct,
            "topic_id": topic_id,
            "tags": [t["name"] for t in topic.get("tags", []) if isinstance(t, dict)],
        },
    }


def _search(query: str, per_page: int = 25) -> list:
    """Hit the Discourse search API for community.shopify.com."""
    try:
        resp = requests.get(
            "https://community.shopify.com/search.json",
            params={"q": query, "order": "latest", "page": 1},
            headers={"User-Agent": "SocialPulse/1.0", "Accept": "application/json"},
            timeout=12,
        )
        resp.raise_for_status()
        topics = resp.json().get("topics", [])[:per_page]
        return topics
    except Exception as e:
        print(f"[shopify_fetch] search error for '{query[:50]}': {e}")
        return []


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def fetch_community_topics(queries: list, direct_topic_ids: list = None) -> list:
    """
    Search Shopify community forum using Discourse search API.
    - direct_topic_ids: topic IDs from a user-supplied community URL (highest priority)
    - queries: short search terms Claude generated
    Marks solved/unsolved status. Returns standard result dicts.
    """
    seen_ids = set()
    all_results = []

    # Priority 1: topics directly linked by user
    for topic_id in (direct_topic_ids or []):
        if topic_id in seen_ids:
            continue
        seen_ids.add(topic_id)
        # Fetch the specific topic via Discourse topic endpoint
        try:
            resp = requests.get(
                f"https://community.shopify.com/t/{topic_id}.json",
                headers={"User-Agent": "SocialPulse/1.0", "Accept": "application/json"},
                timeout=12,
            )
            resp.raise_for_status()
            t = resp.json()
            result = _make_result({
                "id": t.get("id"),
                "slug": t.get("slug", ""),
                "title": t.get("title", ""),
                "fancy_title": t.get("fancy_title", ""),
                "created_at": t.get("created_at"),
                "last_posted_at": t.get("last_posted_at"),
                "reply_count": t.get("posts_count", 1) - 1,
                "views": t.get("views", 0),
                "like_count": t.get("like_count", 0),
                "has_accepted_answer": t.get("has_accepted_answer", False),
                "excerpt": (t.get("post_stream", {}).get("posts", [{}])[0].get("cooked", "") or ""),
                "tags": t.get("tags", []),
            }, direct=True)
            all_results.append(result)
            print(f"[shopify_fetch] DIRECT topic {topic_id} → {'solved' if result['metadata']['solved'] else 'OPEN'}")
        except Exception as e:
            print(f"[shopify_fetch] direct topic fetch error {topic_id}: {e}")

    # Priority 2: search by queries
    for query in queries:
        topics = _search(query)
        for topic in topics:
            tid = topic.get("id")
            if tid in seen_ids:
                continue
            seen_ids.add(tid)
            all_results.append(_make_result(topic))

        unsolved = sum(1 for t in topics if not t.get("has_accepted_answer"))
        print(f"[shopify_fetch] '{query[:45]}' → {len(topics)} topics ({unsolved} unsolved)")

    print(f"[shopify_fetch] total: {len(all_results)} topics from {len(seen_ids)} unique threads")
    return all_results


def extract_topic_id_from_url(text: str):
    """Extract Shopify community topic ID from a community.shopify.com URL."""
    m = re.search(r"community\.shopify\.com/(?:t|c)/[^/]+/(\d+)", text)
    if m:
        return m.group(1)
    # Fallback: just a numeric ID at end of path
    m = re.search(r"community\.shopify\.com/.*/(\d+)", text)
    if m:
        return m.group(1)
    return None


# ---------------------------------------------------------------------------
# Legacy stubs (kept for compatibility)
# ---------------------------------------------------------------------------

def enrich(results: list) -> list:
    for result in results:
        if result.get("platform") != "shopify":
            continue
        url = result.get("url", "")
        if "apps.shopify.com" in url:
            result.setdefault("metadata", {})["source"] = "shopify_app_store"
        else:
            result.setdefault("metadata", {})["source"] = "shopify_community"
    return results


def fetch_rss(query: str) -> list:
    return []


def fetch_by_query(query: str) -> list:
    return []
