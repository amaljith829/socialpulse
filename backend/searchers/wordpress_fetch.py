import re
import requests
import feedparser
from datetime import datetime, timezone


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _extract_plugin_slug(url: str):
    """Extract plugin slug from a wordpress.org/plugins/SLUG or /support/plugin/SLUG URL."""
    m = re.search(r"wordpress\.org/plugins/([^/?#]+)", url)
    if m:
        return m.group(1)
    m = re.search(r"wordpress\.org/support/plugin/([^/?#]+)", url)
    if m:
        return m.group(1)
    return None


def _parse_wp_date(date_str: str):
    """Parse WP.org last_updated like '2024-03-15 12:00am GMT' → ISO string."""
    if not date_str:
        return None
    try:
        dt = datetime.strptime(date_str.strip(), "%Y-%m-%d %I:%M%p %Z")
        return dt.replace(tzinfo=timezone.utc).isoformat()
    except Exception:
        try:
            # Fallback: just grab the date part
            dt = datetime.strptime(date_str.strip()[:10], "%Y-%m-%d")
            return dt.replace(tzinfo=timezone.utc).isoformat()
        except Exception:
            return None


def _make_result_from_plugin(plugin: dict) -> dict:
    """Build a standard result dict from a WP.org plugin API response."""
    slug = plugin.get("slug", "")
    name = plugin.get("name", slug)
    url = f"https://wordpress.org/plugins/{slug}/"

    return {
        "platform": "wordpress",
        "title": name,
        "url": url,
        "body": (plugin.get("short_description", "") or "")[:500],
        "date": _parse_wp_date(plugin.get("last_updated", "")),
        "subreddit": None,
        "engagement": {
            "upvotes": plugin.get("num_ratings", 0),
            "comments": plugin.get("support_threads", 0),
            "views": plugin.get("active_installs", 0),
        },
        "score": 0.0,
        "intent": None,
        "relevance": 5,
        "summary": None,
        "response_draft": None,
        "metadata": {
            "rating": plugin.get("rating", 0),       # 0–100
            "num_ratings": plugin.get("num_ratings", 0),
            "active_installs": plugin.get("active_installs", 0),
            "version": plugin.get("version", ""),
            "slug": slug,
        },
    }


# ---------------------------------------------------------------------------
# Layer 1 (free, no key): Plugin API enrichment
# Enriches wordpress.org/plugins/* or /support/plugin/* URLs found by DDG.
# ---------------------------------------------------------------------------

def _enrich_plugin_url(result: dict, slug: str) -> dict:
    """Enrich a plugin URL with data from the WP.org Plugin API."""
    try:
        resp = requests.get(
            "https://api.wordpress.org/plugins/info/1.2/",
            params={
                "action": "plugin_information",
                "request[slug]": slug,
                "request[fields][short_description]": "true",
                "request[fields][ratings]": "true",
                "request[fields][active_installs]": "true",
                "request[fields][support_threads]": "true",
            },
            timeout=10,
        )
        resp.raise_for_status()
        data = resp.json()
        if data and isinstance(data, dict) and data.get("slug"):
            result["title"] = data.get("name", result["title"])
            result["body"] = (data.get("short_description", "") or result["body"])[:500]
            result["date"] = _parse_wp_date(data.get("last_updated", "")) or result["date"]
            result["engagement"]["upvotes"] = data.get("num_ratings", 0)
            result["engagement"]["comments"] = data.get("support_threads", 0)
            result["engagement"]["views"] = data.get("active_installs", 0)
            result["metadata"].update({
                "rating": data.get("rating", 0),
                "num_ratings": data.get("num_ratings", 0),
                "active_installs": data.get("active_installs", 0),
                "version": data.get("version", ""),
                "slug": data.get("slug", ""),
                "source": "wp_plugin_api",
            })
    except Exception as e:
        print(f"[wordpress_fetch] plugin API error for {slug}: {e}")
        result["metadata"]["source"] = "ddg_snippet"
    return result


# ---------------------------------------------------------------------------
# Public: enrich
# ---------------------------------------------------------------------------

def enrich(results: list) -> list:
    """
    Enrich DDG-discovered wordpress.org results.
    - Plugin pages & support forum pages: call WP.org Plugin API using slug
    - Other wordpress.org pages: kept as-is with DDG snippet
    """
    enriched = []
    for result in results:
        if result.get("platform") != "wordpress":
            enriched.append(result)
            continue

        slug = _extract_plugin_slug(result.get("url", ""))
        if slug:
            result = _enrich_plugin_url(result, slug)
        else:
            result["metadata"]["source"] = "ddg_snippet"

        enriched.append(result)

    return enriched


# ---------------------------------------------------------------------------
# Public: fetch_rss  (WP.org plugin support feed — free, no key, like Reddit RSS)
# Finds the best matching plugin slug first via the API, then pulls its
# support forum RSS feed (wordpress.org/support/plugin/SLUG/feed/).
# ---------------------------------------------------------------------------

def _parse_rss_date(date_str: str):
    """Parse RSS date like 'Mon, 07 Apr 2026 10:00:00 +0000' → ISO string."""
    if not date_str:
        return None
    import email.utils
    try:
        ts = email.utils.parsedate_to_datetime(date_str)
        return ts.isoformat()
    except Exception:
        try:
            # feedparser sometimes gives a struct_time tuple
            import time as _time
            if hasattr(date_str, 'tm_year'):
                ts = datetime(*date_str[:6], tzinfo=timezone.utc)
                return ts.isoformat()
        except Exception:
            pass
        return None


def _is_resolved(entry: dict) -> bool:
    """Check if a support topic is marked as resolved (from title HTML)."""
    title_raw = entry.get("title", "")
    return "resolved" in title_raw.lower() and "<span" in title_raw.lower()


def _clean_title(title_raw: str) -> str:
    """Strip HTML tags from RSS topic title."""
    return re.sub(r"<[^>]+>", "", title_raw).strip()


def _fetch_support_feed(slug: str) -> list:
    """
    Fetch support forum RSS for a single plugin slug.
    Marks each topic with resolved status — unresolved topics are prioritised.
    """
    feed_url = f"https://wordpress.org/support/plugin/{slug}/feed/"
    results = []
    try:
        feed = feedparser.parse(feed_url)
        for entry in feed.entries:
            body = re.sub(r"<[^>]+>", "", entry.get("summary", "") or "").strip()
            raw_date = entry.get("published", None)
            parsed = entry.get("published_parsed", None)
            if parsed:
                try:
                    iso_date = datetime(*parsed[:6], tzinfo=timezone.utc).isoformat()
                except Exception:
                    iso_date = _parse_rss_date(raw_date)
            else:
                iso_date = _parse_rss_date(raw_date)

            resolved = _is_resolved(entry)
            clean_title = _clean_title(entry.get("title", ""))

            results.append({
                "platform": "wordpress",
                "title": clean_title[:200],
                "url": entry.get("link", ""),
                "body": (body or clean_title)[:500],
                "date": iso_date,
                "subreddit": None,
                "engagement": {"upvotes": 0, "comments": 0, "views": 0},
                "score": 0.0,
                "intent": None,
                # Relevance set here; direct-slug results get boosted below
                "relevance": 4 if resolved else 7,
                "summary": None,
                "response_draft": None,
                "metadata": {
                    "source": "wp_support_rss",
                    "plugin_slug": slug,
                    "resolved": resolved,
                    "direct": False,  # overridden below for direct slugs
                },
            })
    except Exception as e:
        print(f"[wordpress_fetch] support feed error for {slug}: {e}")
    return results


def fetch_support_forums(queries: list, direct_slugs: list = None) -> list:
    """
    Primary WordPress source — mirrors Reddit's subreddit-targeted approach.
    - direct_slugs: slugs extracted directly from user's input URL (highest priority)
    - queries: short search terms fed to WP plugin API to discover slugs
    Pulls support forum RSS for each slug. Marks resolved/unresolved status.
    """
    seen_slugs = set()
    all_results = []

    # Priority 1: slugs we know directly from user's plugin URL
    for slug in (direct_slugs or []):
        if slug in seen_slugs:
            continue
        seen_slugs.add(slug)
        results = _fetch_support_feed(slug)
        # Direct results: mark and boost relevance so they surface even if older
        for r in results:
            r["metadata"]["direct"] = True
            # Unresolved direct = highest priority (open problem on user's own plugin)
            # Resolved direct = medium (still about their plugin, but already handled)
            r["relevance"] = 5 if r["metadata"].get("resolved") else 9
        all_results.extend(results)
        unresolved = sum(1 for r in results if not r["metadata"].get("resolved"))
        print(f"[wordpress_fetch] DIRECT {slug} → {len(results)} topics ({unresolved} unresolved)")

    # Priority 2: discover slugs from search queries
    for query in queries:
        try:
            resp = requests.get(
                "https://api.wordpress.org/plugins/info/1.2/",
                params={
                    "action": "query_plugins",
                    "request[search]": query,
                    "request[per_page]": 5,
                },
                timeout=10,
            )
            resp.raise_for_status()
            plugins = resp.json().get("plugins", [])
            slugs = [p["slug"] for p in plugins if p.get("slug")]
        except Exception as e:
            print(f"[wordpress_fetch] slug lookup error for '{query}': {e}")
            continue

        for slug in slugs[:3]:
            if slug in seen_slugs:
                continue
            seen_slugs.add(slug)
            results = _fetch_support_feed(slug)
            all_results.extend(results)
            unresolved = sum(1 for r in results if not r["metadata"].get("resolved"))
            print(f"[wordpress_fetch] {slug} → {len(results)} topics ({unresolved} unresolved)")

    print(f"[wordpress_fetch] total: {len(all_results)} topics from {len(seen_slugs)} plugins")
    return all_results


def extract_slug_from_url(text: str):
    """
    Extract a WordPress.org plugin slug directly from input text.
    Handles: wordpress.org/plugins/SLUG/ and wordpress.org/support/plugin/SLUG/
    Returns slug string or None.
    """
    m = re.search(r"wordpress\.org/plugins/([^/?#\s]+)", text)
    if m:
        return m.group(1).rstrip("/")
    m = re.search(r"wordpress\.org/support/plugin/([^/?#\s]+)", text)
    if m:
        return m.group(1).rstrip("/")
    return None


def fetch_rss(query: str) -> list:
    """Legacy single-query wrapper around fetch_support_forums."""
    return fetch_support_forums([query])


# ---------------------------------------------------------------------------
# Public: fetch_by_query  (WP.org Plugin API search — free, no key)
# ---------------------------------------------------------------------------

def fetch_by_query(query: str, per_page: int = 10) -> list:
    """
    Search WordPress.org plugin repository directly via the public Plugin API.
    Free, no key needed.
    """
    try:
        resp = requests.get(
            "https://api.wordpress.org/plugins/info/1.2/",
            params={
                "action": "query_plugins",
                "request[search]": query,
                "request[per_page]": per_page,
                "request[fields][short_description]": "true",
                "request[fields][ratings]": "true",
                "request[fields][active_installs]": "true",
                "request[fields][support_threads]": "true",
            },
            timeout=15,
        )
        resp.raise_for_status()
        data = resp.json()
        plugins = data.get("plugins", [])
        return [_make_result_from_plugin(p) for p in plugins]
    except Exception as e:
        print(f"[wordpress_fetch] fetch_by_query error: {e}")
        return []
