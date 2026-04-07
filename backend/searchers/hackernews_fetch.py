"""
Hacker News searcher using the Algolia HN Search API.
Free, no key required. Returns stories and comments matching the query.
https://hn.algolia.com/api
"""
import re
import requests

HN_API = "https://hn.algolia.com/api/v1/search"


def _make_result(hit: dict) -> dict:
    tags = hit.get("_tags", [])
    obj_type = tags[0] if tags else "story"

    story_id = hit.get("story_id") or hit.get("objectID", "")
    url = f"https://news.ycombinator.com/item?id={story_id}"

    if obj_type == "comment":
        # For comments, story_title is better than truncated comment text
        title = hit.get("story_title") or (hit.get("comment_text", "")[:80].strip())
        body = re.sub(r"<[^>]+>", " ", hit.get("comment_text", "") or "").strip()[:500]
    else:
        title = hit.get("title", "")
        body = re.sub(r"<[^>]+>", " ", hit.get("story_text", "") or "").strip()[:500]

    return {
        "platform": "hackernews",
        "title": title[:200],
        "url": url,
        "body": body,
        "date": hit.get("created_at"),
        "subreddit": None,
        "engagement": {
            "upvotes":  hit.get("points") or 0,
            "comments": hit.get("num_comments") or 0,
            "views":    0,
        },
        "score":         0.0,
        "intent":        None,
        "relevance":     5,
        "summary":       None,
        "response_draft": None,
        "metadata": {
            "source": "hackernews",
            "type":   obj_type,
            "author": hit.get("author", ""),
        },
    }


def fetch_by_query(query: str, per_page: int = 15) -> list:
    """Search HN via Algolia for stories and comments mentioning the query."""
    try:
        resp = requests.get(
            HN_API,
            params={
                "query":          query,
                "tags":           "(story,comment)",
                "hitsPerPage":    per_page,
            },
            headers={"User-Agent": "SocialPulse/1.0"},
            timeout=10,
        )
        resp.raise_for_status()
        hits = resp.json().get("hits", [])
        results = [
            _make_result(h) for h in hits
            if h.get("title") or h.get("comment_text") or h.get("story_title")
        ]
        print(f"[hackernews] '{query[:45]}' → {len(results)} results")
        return results
    except Exception as e:
        print(f"[hackernews] error for '{query[:45]}': {e}")
        return []
