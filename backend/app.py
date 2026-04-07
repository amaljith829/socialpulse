import json
import os
from datetime import datetime, timezone, timedelta

from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS

from backend import extractor, query_gen, classifier, responder, scorer, deduper
from backend.searchers import (
    duckduckgo_search, reddit_fetch, reddit_rss,
    wordpress_fetch, shopify_fetch,
    hackernews_fetch, appstore_fetch,
)

app = Flask(__name__)
CORS(app)

FRONTEND_DIR = os.path.join(os.path.dirname(__file__), '..', 'frontend')


# ── Frontend routes ───────────────────────────────────────────────────────────

@app.route('/')
@app.route('/index.html')
def serve_index():
    return send_from_directory(FRONTEND_DIR, 'index.html')


@app.route('/results.html')
def serve_results():
    return send_from_directory(FRONTEND_DIR, 'results.html')


@app.route('/monitor.html')
def serve_monitor():
    return send_from_directory(FRONTEND_DIR, 'monitor.html')


# ── Shared helpers ────────────────────────────────────────────────────────────

def _is_open(r: dict) -> bool:
    m = r.get("metadata", {})
    if r.get("platform") == "wordpress":
        return m.get("resolved") is False
    if r.get("platform") == "shopify":
        return m.get("solved") is False
    return False


def _filter_recent(results: list, days: int = 60) -> list:
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    kept, dropped = [], 0
    for r in results:
        date_str = r.get("date")
        if not date_str:
            kept.append(r)
            continue
        try:
            dt = datetime.fromisoformat(date_str.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            if dt >= cutoff:
                kept.append(r)
            else:
                dropped += 1
        except Exception:
            kept.append(r)
    if dropped:
        print(f"[app] recency filter dropped {dropped} results older than {days} days")
    return kept


def _inject_keywords(queries: dict, keywords: list, product: dict = None) -> dict:
    if not keywords:
        return queries
    name = (product or {}).get("name", "")
    for platform in ("reddit", "wordpress", "shopify", "hackernews"):
        existing = queries.get(platform, [])
        extra = [f"{name} {kw}".strip() for kw in keywords]
        extra = [q for q in extra if q not in existing]
        queries[platform] = extra + existing
    return queries


# ── Main pipeline ─────────────────────────────────────────────────────────────

def _run_pipeline(input_text: str, mode: str, keywords: list = None) -> dict:
    # Step 1: Extract product details
    product = extractor.extract(input_text)
    if product.get("error"):
        raise RuntimeError(f"extractor failed: {product['message']}")

    # Step 2: Generate search queries
    queries = query_gen.generate_queries(product)
    if queries.get("error"):
        raise RuntimeError(f"query_gen failed: {queries['message']}")

    # Step 2.5: Inject user-supplied keywords
    if keywords:
        queries = _inject_keywords(queries, keywords, product)

    # Detect Shopify App Store URL
    shopify_app_slug = extractor.extract_shopify_app_slug(input_text)
    is_shopify_app   = bool(shopify_app_slug) or "shopify" in product.get("category", "").lower()
    if shopify_app_slug:
        print(f"[app] Shopify App Store URL detected: slug={shopify_app_slug}")
        app_name = product.get("name", "")
        extra_shopify = ([app_name] if app_name else []) + [shopify_app_slug.replace("-", " ")]
        existing_shopify = queries.get("shopify", [])
        queries["shopify"] = extra_shopify + [q for q in existing_shopify if q not in extra_shopify]
        app_name_safe = app_name or shopify_app_slug.replace("-", " ")
        extra_reddit  = [f"{app_name_safe} review", f"{app_name_safe} problem"]
        existing_reddit = queries.get("reddit", [])
        queries["reddit"] = extra_reddit + [q for q in existing_reddit if q not in extra_reddit]

    # Detect Apple App Store ID
    apple_app_id = appstore_fetch.extract_app_id(input_text)
    if apple_app_id:
        print(f"[app] Apple App Store ID detected: {apple_app_id}")

    reddit_queries = queries.get("reddit", [])
    combined       = []

    # Step 3: Reddit
    reddit_results = []
    for q in reddit_queries[:8]:
        reddit_results.extend(reddit_fetch.fetch_by_query(q, time_filter="year"))
    if len(reddit_results) < 5:
        for q in reddit_queries[:3]:
            reddit_results.extend(reddit_rss.fetch_rss(q, time_filter="month"))
    print(f"[app] Reddit: {len(reddit_results)}")
    combined.extend(reddit_results)

    # Step 4: WordPress (skip for Shopify apps)
    if not is_shopify_app:
        wp_queries      = queries.get("wordpress", [])
        direct_wp_slug  = wordpress_fetch.extract_slug_from_url(input_text)
        direct_wp_slugs = [direct_wp_slug] if direct_wp_slug else []
        if direct_wp_slug:
            print(f"[app] direct WP slug: {direct_wp_slug}")
        if wp_queries or direct_wp_slugs:
            wp_results = wordpress_fetch.fetch_support_forums(wp_queries, direct_slugs=direct_wp_slugs)
            print(f"[app] WordPress: {len(wp_results)}")
            combined.extend(wp_results)
    else:
        print("[app] skipping WordPress (Shopify app detected)")

    # Step 5: Shopify Community
    shopify_queries    = queries.get("shopify", [])
    direct_shopify_id  = shopify_fetch.extract_topic_id_from_url(input_text)
    direct_shopify_ids = [direct_shopify_id] if direct_shopify_id else []
    if direct_shopify_id:
        print(f"[app] direct Shopify topic: {direct_shopify_id}")
    if shopify_queries or direct_shopify_ids:
        shopify_results = shopify_fetch.fetch_community_topics(
            shopify_queries, direct_topic_ids=direct_shopify_ids
        )
        print(f"[app] Shopify: {len(shopify_results)}")
        combined.extend(shopify_results)

    # Step 6: Hacker News
    hn_results = []
    for q in reddit_queries[:4]:
        hn_results.extend(hackernews_fetch.fetch_by_query(q))
    print(f"[app] HackerNews: {len(hn_results)}")
    combined.extend(hn_results)

    # Step 7: Apple App Store reviews
    if apple_app_id:
        appstore_results = appstore_fetch.fetch_reviews(apple_app_id)
        print(f"[app] App Store: {len(appstore_results)}")
        combined.extend(appstore_results)

    # Step 8: Recency filter
    open_forum  = [r for r in combined if _is_open(r)]
    rest        = [r for r in combined if not _is_open(r)]
    all_results = _filter_recent(rest, days=60) + _filter_recent(open_forum, days=90)

    # Step 9: Keyword prefilter
    all_results = scorer.keyword_prefilter(all_results, product)
    before      = len(all_results)
    all_results = [r for r in all_results if r.get("relevance", 0) > 2]
    print(f"[app] pre-filter dropped {before - len(all_results)}, {len(all_results)} remain")

    # Step 10: Score → dedupe → top 25 → classify → re-rank
    ranked     = scorer.score_and_rank(all_results)
    deduped    = deduper.dedupe(ranked)
    top_25     = deduped[:25]
    classified = classifier.classify(top_25, product)
    final      = scorer.score_and_rank(classified)

    return {
        "product":      product,
        "results":      final,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


# ── Routes ────────────────────────────────────────────────────────────────────

@app.route("/analyze", methods=["POST"])
def analyze():
    try:
        data       = request.get_json(force=True)
        input_text = data.get("input", "").strip()
        mode       = data.get("mode", "quick")
        keywords   = [k.strip() for k in data.get("keywords", []) if k.strip()]
        if not input_text:
            return jsonify({"error": "input is required"}), 400
        result = _run_pipeline(input_text, mode, keywords)
        return jsonify(result)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/suggest-keywords", methods=["POST"])
def suggest_keywords():
    try:
        import anthropic as _anthropic
        from backend.config import ANTHROPIC_API_KEY, CLAUDE_MODEL
        data    = request.get_json(force=True)
        product = data.get("product", {})
        if not product:
            input_text = data.get("input", "").strip()
            if input_text:
                product = extractor.extract(input_text)

        if not ANTHROPIC_API_KEY or not product:
            return jsonify({"keywords": []})

        client = _anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
        msg = client.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=300,
            system=(
                "You are a community search expert. Given a product JSON, return the 8 best "
                "short keywords (1-3 words each) that real users type on Reddit and forums "
                "when they have a problem with this product or category. "
                "Focus on: error terms, pain points, comparison terms, feature names users complain about. "
                "Return ONLY a JSON array of strings. No explanation, no markdown."
            ),
            messages=[{"role": "user", "content": json.dumps(product)}],
        )
        raw = msg.content[0].text.strip().strip("```").strip()
        kws = json.loads(raw)
        if isinstance(kws, list):
            return jsonify({"keywords": [str(k) for k in kws[:10]]})
        return jsonify({"keywords": []})
    except Exception as e:
        print(f"[suggest-keywords] error: {e}")
        return jsonify({"keywords": []})


@app.route("/respond", methods=["POST"])
def respond():
    try:
        data       = request.get_json(force=True)
        result_obj = data.get("result", {})
        product    = data.get("product", {})
        draft      = responder.generate_response(result_obj, product)
        return jsonify({"response_draft": draft})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ── Monitoring endpoints ───────────────────────────────────────────────────────

@app.route("/monitor/configure", methods=["POST"])
def monitor_configure():
    try:
        from backend.monitor import configure_schedule
        data           = request.get_json(force=True)
        input_text     = data.get("input", "").strip()
        interval_hours = int(data.get("interval_hours", 6))
        slack_webhook  = (data.get("slack_webhook") or "").strip() or None
        if not input_text:
            return jsonify({"error": "input is required"}), 400
        if interval_hours not in (1, 3, 6, 12, 24):
            return jsonify({"error": "interval_hours must be 1, 3, 6, 12, or 24"}), 400
        configure_schedule(input_text, interval_hours, slack_webhook)
        return jsonify({"ok": True, "interval_hours": interval_hours})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/monitor/status", methods=["GET"])
def monitor_status():
    try:
        from backend.monitor import get_status
        return jsonify(get_status())
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/monitor/stop", methods=["POST"])
def monitor_stop():
    try:
        from backend.monitor import stop_schedule
        stop_schedule()
        return jsonify({"ok": True})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/monitor/run-now", methods=["POST"])
def monitor_run_now():
    """Trigger an immediate scan in a background thread."""
    try:
        from backend.monitor import run_scan, _load_state
        import threading
        data       = request.get_json(force=True) or {}
        state      = _load_state()
        input_text = data.get("input") or state.get("product_input", "")
        if not input_text:
            return jsonify({"error": "no product configured — provide input"}), 400
        slack = (state.get("schedule") or {}).get("slack_webhook") or None
        t = threading.Thread(target=run_scan, args=[input_text, slack], daemon=True)
        t.start()
        return jsonify({"ok": True, "message": "Scan started in background"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/alerts", methods=["GET"])
def get_alerts():
    try:
        from backend.monitor import _load_alerts
        limit  = int(request.args.get("limit", 20))
        alerts = _load_alerts()
        return jsonify({"alerts": alerts[:limit]})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/alerts", methods=["DELETE"])
def clear_alerts():
    try:
        from backend.monitor import ALERT_FILE
        if ALERT_FILE.exists():
            ALERT_FILE.write_text("[]")
        return jsonify({"ok": True})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/monitor/reset-seen", methods=["POST"])
def monitor_reset_seen():
    """Clear the seen_urls list so the next scan treats everything as new."""
    try:
        from backend.monitor import _load_state, _save_state
        state = _load_state()
        state["seen_urls"] = []
        _save_state(state)
        return jsonify({"ok": True, "message": "Seen URLs cleared — next scan will alert on all results"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ── Startup ────────────────────────────────────────────────────────────────────

def _start_monitor():
    try:
        from backend.monitor import restore_from_state
        restore_from_state()
    except Exception as e:
        print(f"[app] monitor restore error: {e}")


# Restore schedule in actual worker process, not in Werkzeug reloader parent
if os.environ.get("WERKZEUG_RUN_MAIN") == "true" or not os.environ.get("FLASK_DEBUG"):
    _start_monitor()

if __name__ == "__main__":
    _start_monitor()
    app.run(port=5000, debug=True, use_reloader=False)
