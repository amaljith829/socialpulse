import feedparser
import requests


def fetch_rss(query: str, time_filter: str = "month") -> list:
    url = f"https://www.reddit.com/search.rss?q={requests.utils.quote(query)}&sort=relevance&limit=10&t={time_filter}"
    try:
        feed = feedparser.parse(url)
        results = []
        for entry in feed.entries:
            body = (entry.get("summary", "") or "")[:500]
            date = entry.get("published", None)
            results.append({
                "platform": "reddit",
                "title": entry.get("title", ""),
                "url": entry.get("link", ""),
                "body": body,
                "date": date,
                "subreddit": None,
                "engagement": {"upvotes": 0, "comments": 0, "views": 0},
                "score": 0.0,
                "intent": None,
                "relevance": 5,
                "summary": None,
                "response_draft": None,
                "metadata": {},
            })
        return results
    except Exception as e:
        print(f"[reddit_rss] error: {e}")
        return []
