from datetime import datetime, timezone


def keyword_prefilter(results: list, product: dict) -> list:
    """
    Two-tier relevance filter:
    - name_kws: specific words from the product name (length > 6, platform-specific terms
      like "woocommerce", "shopify"). A post MUST contain at least one to pass.
    - feature_kws: words from features/problems_solved — used to boost score.

    If the product name has no long unique words (all generic), fall back to requiring
    3+ feature keyword matches.
    """
    name = product.get("name", "")

    # Name-specific keywords: only very specific long words (> 6 chars, not generic)
    _generic = {"plugin", "export", "import", "orders", "order", "store", "manager", "tools"}
    name_kws = {w for w in name.lower().split() if len(w) > 6 and w not in _generic}

    # Category adds platform terms (e.g. "woocommerce", "shopify", "wordpress")
    for w in product.get("category", "").lower().split():
        if len(w) > 6 and w not in _generic:
            name_kws.add(w)

    # Feature keywords: descriptive product-specific terms
    feature_kws = set()
    for feature in product.get("features", []):
        for w in feature.lower().split():
            if len(w) > 6 and w not in _generic:
                feature_kws.add(w)
    for problem in product.get("problems_solved", []):
        for w in problem.lower().split():
            if len(w) > 6 and w not in _generic:
                feature_kws.add(w)

    has_name_anchors = bool(name_kws)

    for r in results:
        # Direct forum threads (user's own plugin/community URL) keep pre-assigned
        # relevance — they are by definition on-topic, skip keyword check
        if r.get("metadata", {}).get("direct"):
            continue

        # Include subreddit (Reddit) and plugin_slug (WordPress) in text match
        subreddit = (r.get("subreddit") or "").lower()
        plugin_slug = (r.get("metadata", {}).get("plugin_slug") or "").replace("-", " ")
        text = (r.get("title", "") + " " + r.get("body", "") + " " + subreddit + " " + plugin_slug).lower()
        name_hits = sum(1 for kw in name_kws if kw in text)
        feature_hits = sum(1 for kw in feature_kws if kw in text)

        if has_name_anchors:
            if name_hits == 0:
                # Product name not mentioned at all — off-topic
                r["relevance"] = 2
            elif feature_hits == 0:
                r["relevance"] = 5   # product name present, no feature match
            elif feature_hits <= 2:
                r["relevance"] = 7
            else:
                r["relevance"] = 9
        else:
            # No specific name anchors — rely on feature keyword density
            if feature_hits == 0:
                r["relevance"] = 2
            elif feature_hits <= 2:
                r["relevance"] = 5
            elif feature_hits <= 4:
                r["relevance"] = 7
            else:
                r["relevance"] = 9

    return results


def _recency_score(date_str):
    if not date_str:
        return 0.5  # unknown date — neutral
    try:
        dt = datetime.fromisoformat(date_str.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        now = datetime.now(timezone.utc)
        days = (now - dt).days
        if days < 7:
            return 1.0
        if days < 14:
            return 0.9
        if days < 30:
            return 0.75
        if days < 60:
            return 0.5
        if days < 90:
            return 0.2
        return 0.05  # very old — should be filtered out already
    except Exception:
        return 0.5


# Intent multipliers — complaints and unanswered support queries are the
# highest-value engagement opportunities for a brand
_INTENT_MULTIPLIER = {
    "complaint":              1.25,
    "support_query":          1.15,
    "recommendation_request": 1.05,
    "feature_comparison":     1.00,
    "general_discussion":     0.85,
}


def score_and_rank(results: list) -> list:
    if not results:
        return results

    engagements = []
    for r in results:
        eng = r.get("engagement", {})
        raw = (
            eng.get("upvotes", 0)
            + eng.get("comments", 0)
            + eng.get("views", 0) / 100
        )
        engagements.append(raw)

    max_eng = max(engagements) if any(e > 0 for e in engagements) else 1.0

    for r, eng_raw in zip(results, engagements):
        recency = _recency_score(r.get("date"))
        relevance = r.get("relevance", 5) / 10
        engagement = eng_raw / max_eng
        intent_mult = _INTENT_MULTIPLIER.get(r.get("intent", "general_discussion"), 1.0)

        # Unresolved WP/Shopify topics = open problems brands can respond to
        m = r.get("metadata", {})
        is_open = (
            (r.get("platform") == "wordpress" and m.get("resolved") is False) or
            (r.get("platform") == "shopify" and m.get("solved") is False)
        )
        unresolved_boost = 1.1 if is_open else 1.0

        base = (relevance * 0.5) + (recency * 0.3) + (engagement * 0.2)
        r["score"] = round(base * intent_mult * unresolved_boost, 3)

    return sorted(results, key=lambda x: x.get("score", 0), reverse=True)
