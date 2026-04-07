"""
Apple App Store review fetcher using the public iTunes RSS API.
Free, no key required.
Fetch URL format:
  https://itunes.apple.com/{country}/rss/customerreviews/id={app_id}/sortBy=mostRecent/json
"""
import re
import requests


def extract_app_id(text: str):
    """
    Extract Apple App Store numeric app ID from a URL or raw string.
    Supports:
      https://apps.apple.com/us/app/appname/id123456789
      id123456789
    """
    m = re.search(r"apps\.apple\.com/[^/]+/app/[^/]+/id(\d+)", text)
    if m:
        return m.group(1)
    # bare id-prefixed number
    m = re.search(r"\bid(\d{6,})\b", text)
    if m:
        return m.group(1)
    return None


def _rating_stars(rating: int) -> str:
    return "★" * rating + "☆" * (5 - rating)


def fetch_reviews(app_id: str, country: str = "us", limit: int = 25) -> list:
    """Fetch recent App Store customer reviews for a given app ID."""
    try:
        resp = requests.get(
            f"https://itunes.apple.com/{country}/rss/customerreviews/id={app_id}/sortBy=mostRecent/json",
            headers={"User-Agent": "SocialPulse/1.0"},
            timeout=12,
        )
        resp.raise_for_status()
        feed = resp.json().get("feed", {})
        entries = feed.get("entry", [])
        if not entries:
            print(f"[appstore] no reviews found for app {app_id}")
            return []

        results = []
        for entry in entries[:limit]:
            # The first entry in the feed is app metadata — it has no "im:rating"
            if "im:rating" not in entry:
                continue

            rating  = int(entry.get("im:rating", {}).get("label", "3"))
            title   = entry.get("title",   {}).get("label", "").strip()
            content = entry.get("content", {}).get("label", "").strip()
            author  = entry.get("author",  {}).get("name", {}).get("label", "Anonymous")
            updated = entry.get("updated", {}).get("label")
            version = entry.get("im:version", {}).get("label", "")
            link    = (
                entry.get("link", {}).get("attributes", {}).get("href")
                or f"https://apps.apple.com/{country}/app/id{app_id}"
            )

            # Negative reviews (≤2★) are highest priority — complaints worth responding to
            if rating <= 2:
                relevance = 8
            elif rating == 3:
                relevance = 6
            else:
                relevance = 4   # happy users, lower urgency

            results.append({
                "platform":  "appstore",
                "title":     f"{_rating_stars(rating)} {title}"[:200],
                "url":       link,
                "body":      content[:500],
                "date":      updated,
                "subreddit": None,
                "engagement": {
                    "upvotes":  0,
                    "comments": 0,
                    "views":    0,
                },
                "score":          0.0,
                "intent":         None,
                "relevance":      relevance,
                "summary":        None,
                "response_draft": None,
                "metadata": {
                    "source":  "appstore",
                    "rating":  rating,
                    "author":  author,
                    "version": version,
                    "app_id":  app_id,
                },
            })

        print(f"[appstore] app {app_id} → {len(results)} reviews")
        return results
    except Exception as e:
        print(f"[appstore] error for app {app_id}: {e}")
        return []
