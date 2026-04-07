import time
import requests
from datetime import datetime, timezone
from backend.config import REDDIT_USER_AGENT


def _unix_to_iso(timestamp) -> str:
    try:
        dt = datetime.utcfromtimestamp(float(timestamp)).replace(tzinfo=timezone.utc)
        return dt.isoformat()
    except Exception:
        return None


def _make_result(post_data: dict) -> dict:
    return {
        "platform": "reddit",
        "title": post_data.get("title", ""),
        "url": post_data.get("url", ""),
        "body": (post_data.get("selftext", "") or "")[:500],
        "date": _unix_to_iso(post_data.get("created_utc")),
        "subreddit": post_data.get("subreddit", None),
        "engagement": {
            "upvotes": post_data.get("score", 0),
            "comments": post_data.get("num_comments", 0),
            "views": 0,
        },
        "score": 0.0,
        "intent": None,
        "relevance": 5,
        "summary": None,
        "response_draft": None,
        "metadata": {"permalink": post_data.get("permalink", "")},
    }


def fetch(results: list) -> list:
    headers = {"User-Agent": REDDIT_USER_AGENT}
    enriched = []

    for result in results:
        if result.get("platform") != "reddit":
            enriched.append(result)
            continue

        url = result.get("url", "").rstrip("/")
        if not url:
            enriched.append(result)
            continue

        json_url = url + ".json"
        try:
            resp = requests.get(json_url, headers=headers, timeout=10)
            resp.raise_for_status()
            data = resp.json()
            post_data = data[0]["data"]["children"][0]["data"]
            result["title"] = post_data.get("title", result["title"])
            result["body"] = (post_data.get("selftext", "") or "")[:500]
            result["subreddit"] = post_data.get("subreddit", None)
            result["date"] = _unix_to_iso(post_data.get("created_utc"))
            result["engagement"]["upvotes"] = post_data.get("score", 0)
            result["engagement"]["comments"] = post_data.get("num_comments", 0)
            result["metadata"]["permalink"] = post_data.get("permalink", "")
        except Exception as e:
            print(f"[reddit_fetch] error fetching {json_url}: {e}")

        enriched.append(result)
        time.sleep(0.5)

    return enriched


def fetch_by_query(query: str, time_filter: str = "month") -> list:
    """Search Reddit directly by relevance. time_filter: hour/day/week/month/year/all"""
    headers = {"User-Agent": REDDIT_USER_AGENT}
    url = (
        f"https://www.reddit.com/search.json"
        f"?q={requests.utils.quote(query)}"
        f"&sort=relevance&limit=15&t={time_filter}"
    )
    try:
        resp = requests.get(url, headers=headers, timeout=10)
        resp.raise_for_status()
        posts = resp.json().get("data", {}).get("children", [])
        results = [_make_result(p["data"]) for p in posts if p.get("data")]
        print(f"[reddit_fetch] fetch_by_query '{query[:50]}' t={time_filter} → {len(results)} results")
        return results
    except Exception as e:
        print(f"[reddit_fetch] fetch_by_query error: {e}")
        return []
