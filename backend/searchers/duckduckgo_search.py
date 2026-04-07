import time
try:
    from ddgs import DDGS
except ImportError:
    from duckduckgo_search import DDGS


def _detect_platform(url: str) -> str:
    if "reddit.com" in url:
        return "reddit"
    if "youtube.com" in url or "youtu.be" in url:
        return "youtube"
    if "twitter.com" in url or ("x.com" in url and "/status/" in url):
        return "twitter"
    if "wordpress.org" in url:
        return "wordpress"
    if "community.shopify.com" in url or "apps.shopify.com" in url:
        return "shopify"
    return "web"


def _make_result(item: dict) -> dict:
    url = item.get("href", "")
    return {
        "platform": _detect_platform(url),
        "title": item.get("title", ""),
        "url": url,
        "body": (item.get("body", "") or "")[:500],
        "date": None,
        "subreddit": None,
        "engagement": {"upvotes": 0, "comments": 0, "views": 0},
        "score": 0.0,
        "intent": None,
        "relevance": 5,
        "summary": None,
        "response_draft": None,
        "metadata": {},
    }


def _with_retry(fn, retries=2, delay=2):
    for attempt in range(retries + 1):
        try:
            return fn()
        except Exception as e:
            if attempt < retries:
                time.sleep(delay)
            else:
                print(f"[duckduckgo_search] failed after {retries} retries: {e}")
                return []


def search(queries: dict, mode: str = "quick") -> list:
    default_limit = 5 if mode == "quick" else 15
    reddit_limit = 15 if mode == "quick" else 30
    all_results = []

    platform_prefixes = {
        "reddit": "site:reddit.com ",
        "wordpress": "site:wordpress.org/support ",
        "shopify_community": "site:community.shopify.com ",
        "shopify_app": "site:apps.shopify.com ",
        "web": "",
    }
    platform_suffixes = {
        "reddit": "",
        "wordpress": "",
        "shopify_community": "",
        "shopify_app": "",
        "web": " forum OR community OR discussion",
    }

    for platform, platform_queries in queries.items():
        if not isinstance(platform_queries, list):
            continue
        prefix = platform_prefixes.get(platform, "")
        suffix = platform_suffixes.get(platform, "")
        limit = reddit_limit if platform == "reddit" else default_limit
        platform_results = []

        # Reddit gets a month time limit; other platforms get no hard limit from DDG
        ddg_timelimit = "m" if platform == "reddit" else None

        for query in platform_queries:
            if len(platform_results) >= limit:
                break
            full_query = f"{prefix}{query}{suffix}"

            def _search(q=full_query, tl=ddg_timelimit):
                with DDGS() as ddgs:
                    return list(ddgs.text(q, max_results=5, timelimit=tl))

            items = _with_retry(_search)
            for item in items:
                if len(platform_results) >= limit:
                    break
                platform_results.append(_make_result(item))

            time.sleep(1)

        all_results.extend(platform_results)

    return all_results
