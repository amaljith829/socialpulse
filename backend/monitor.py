"""
Background monitoring scheduler for SocialPulse.

Runs periodic scans, detects NEW results since the last run,
saves an alert history, and optionally posts to a Slack webhook.

State is stored in data/monitor_state.json (gitignored).
Alerts are stored in data/alerts.json (gitignored).
"""
import json
import os
import requests as _requests
from datetime import datetime, timezone, timedelta
from pathlib import Path

from apscheduler.schedulers.background import BackgroundScheduler

# ── Paths ────────────────────────────────────────────────────────────────────
DATA_DIR    = Path("data")
STATE_FILE  = DATA_DIR / "monitor_state.json"
ALERT_FILE  = DATA_DIR / "alerts.json"

# ── Scheduler singleton ───────────────────────────────────────────────────────
_scheduler = BackgroundScheduler(daemon=True)
_scheduler.start()


# ── State helpers ─────────────────────────────────────────────────────────────

def _load_state() -> dict:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text())
        except Exception:
            pass
    return {
        "seen_urls":      [],
        "schedule":       None,
        "last_checked":   None,
        "product_input":  None,
    }


def _save_state(state: dict):
    DATA_DIR.mkdir(exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, indent=2, default=str))


def _load_alerts() -> list:
    if ALERT_FILE.exists():
        try:
            return json.loads(ALERT_FILE.read_text())
        except Exception:
            pass
    return []


def _append_alert(alert: dict):
    DATA_DIR.mkdir(exist_ok=True)
    alerts = _load_alerts()
    alerts.insert(0, alert)
    ALERT_FILE.write_text(json.dumps(alerts[:50], indent=2, default=str))


# ── Slack helper ──────────────────────────────────────────────────────────────

def _send_slack(webhook_url: str, blocks: list, fallback: str):
    """Post a Block Kit message to a Slack incoming webhook."""
    try:
        _requests.post(
            webhook_url,
            json={"text": fallback, "blocks": blocks},
            timeout=10,
        )
        print(f"[monitor] Slack alert sent")
    except Exception as e:
        print(f"[monitor] Slack error: {e}")


def _build_slack_message(product_name: str, new_results: list) -> tuple:
    """Return (blocks, fallback_text) for a Slack alert."""
    fallback = f"SocialPulse: {len(new_results)} new mentions of {product_name}"
    blocks = [
        {
            "type": "header",
            "text": {"type": "plain_text", "text": f"SocialPulse — {len(new_results)} new mentions"},
        },
        {
            "type": "section",
            "text": {"type": "mrkdwn", "text": f"*Product:* {product_name}"},
        },
        {"type": "divider"},
    ]
    for r in new_results[:5]:
        intent   = (r.get("intent") or "unknown").replace("_", " ")
        platform = r.get("platform", "")
        title    = r.get("title", r.get("url", ""))[:100]
        url      = r.get("url", "")
        score    = r.get("score", 0)
        blocks.append({
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": (
                    f"*[{platform}]* _{intent}_ — score {score:.2f}\n"
                    f"<{url}|{title}>"
                ),
            },
        })
    blocks.append({
        "type": "context",
        "elements": [{"type": "mrkdwn", "text": f"Checked at {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}"}],
    })
    return blocks, fallback


# ── Recency / open helpers (duplicated from app.py to avoid circular import) ──

def _filter_recent(results: list, days: int = 60) -> list:
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    kept = []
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
        except Exception:
            kept.append(r)
    return kept


def _is_open(r: dict) -> bool:
    m = r.get("metadata", {})
    if r.get("platform") == "wordpress":
        return m.get("resolved") is False
    if r.get("platform") == "shopify":
        return m.get("solved") is False
    return False


# ── Core scan ─────────────────────────────────────────────────────────────────

def run_scan(input_text: str, slack_webhook: str = None):
    """
    Run a full pipeline scan.
    Compares results against previously seen URLs.
    Saves new results as an alert and optionally posts to Slack.
    """
    from backend import extractor, query_gen, scorer, deduper, classifier
    from backend.searchers import (
        reddit_fetch, reddit_rss,
        wordpress_fetch, shopify_fetch,
        hackernews_fetch, appstore_fetch,
    )

    print(f"[monitor] ── scan start: {input_text[:60]}")
    state    = _load_state()
    seen_urls = set(state.get("seen_urls", []))

    try:
        product = extractor.extract(input_text)
        if product.get("error"):
            print(f"[monitor] extractor error: {product['message']}")
            return

        queries = query_gen.generate_queries(product)
        if queries.get("error"):
            print(f"[monitor] query_gen error: {queries['message']}")
            return

        all_results = []
        is_shopify_app = bool(appstore_fetch.extract_app_id(input_text)) or \
                         "shopify" in product.get("category", "").lower()

        # Reddit
        for q in queries.get("reddit", [])[:6]:
            all_results.extend(reddit_fetch.fetch_by_query(q, time_filter="year"))
        if len(all_results) < 5:
            for q in queries.get("reddit", [])[:3]:
                all_results.extend(reddit_rss.fetch_rss(q))

        # WordPress (skip for Shopify apps)
        if not is_shopify_app:
            wp_direct = wordpress_fetch.extract_slug_from_url(input_text)
            all_results.extend(
                wordpress_fetch.fetch_support_forums(
                    queries.get("wordpress", []),
                    direct_slugs=[wp_direct] if wp_direct else [],
                )
            )

        # Shopify Community
        all_results.extend(
            shopify_fetch.fetch_community_topics(queries.get("shopify", []))
        )

        # Hacker News (reuse reddit queries — same short keyword format)
        for q in queries.get("reddit", [])[:3]:
            all_results.extend(hackernews_fetch.fetch_by_query(q))

        # Apple App Store (if URL contains an App Store ID)
        apple_id = appstore_fetch.extract_app_id(input_text)
        if apple_id:
            all_results.extend(appstore_fetch.fetch_reviews(apple_id))

        # Recency filter
        open_forum  = [r for r in all_results if _is_open(r)]
        rest        = [r for r in all_results if not _is_open(r)]
        all_results = _filter_recent(rest, days=60) + _filter_recent(open_forum, days=90)

        # Relevance pre-filter
        all_results = scorer.keyword_prefilter(all_results, product)
        all_results = [r for r in all_results if r.get("relevance", 0) > 2]

        ranked  = scorer.score_and_rank(all_results)
        deduped = deduper.dedupe(ranked)

        # Find NEW results not seen before
        new_results = [r for r in deduped if r["url"] not in seen_urls]

        # Update seen URL set (cap at 1000)
        all_urls = list(seen_urls | {r["url"] for r in deduped})
        state["seen_urls"]     = all_urls[-1000:]
        state["last_checked"]  = datetime.now(timezone.utc).isoformat()
        _save_state(state)

        if new_results:
            top_new    = new_results[:10]
            classified = classifier.classify(top_new, product)
            ranked_new = scorer.score_and_rank(classified)

            alert = {
                "timestamp":   datetime.now(timezone.utc).isoformat(),
                "product":     product.get("name", input_text[:40]),
                "new_count":   len(new_results),
                "results":     ranked_new[:5],
            }
            _append_alert(alert)
            print(f"[monitor] {len(new_results)} new results → alert saved")

            if slack_webhook:
                blocks, fallback = _build_slack_message(
                    product.get("name", "your product"), ranked_new[:5]
                )
                _send_slack(slack_webhook, blocks, fallback)
        else:
            print(f"[monitor] 0 new results (total seen: {len(seen_urls)})")

    except Exception as e:
        print(f"[monitor] scan error: {e}")
        import traceback; traceback.print_exc()


# ── Schedule management ───────────────────────────────────────────────────────

def configure_schedule(input_text: str, interval_hours: int, slack_webhook: str = None):
    """Set up or replace the monitoring schedule."""
    state = _load_state()
    state["product_input"] = input_text
    state["schedule"] = {
        "interval_hours": interval_hours,
        "slack_webhook":  slack_webhook or "",
    }
    _save_state(state)

    if _scheduler.get_job("sp_monitor"):
        _scheduler.remove_job("sp_monitor")

    if interval_hours > 0:
        _scheduler.add_job(
            run_scan,
            trigger="interval",
            hours=interval_hours,
            args=[input_text, slack_webhook],
            id="sp_monitor",
            replace_existing=True,
            max_instances=1,
        )
        print(f"[monitor] scheduled every {interval_hours}h for: {input_text[:50]}")


def stop_schedule():
    """Cancel the active monitoring job."""
    if _scheduler.get_job("sp_monitor"):
        _scheduler.remove_job("sp_monitor")
    state = _load_state()
    state["schedule"] = None
    _save_state(state)
    print("[monitor] schedule stopped")


def get_status() -> dict:
    """Return current monitoring status for the API."""
    state = _load_state()
    job   = _scheduler.get_job("sp_monitor")
    return {
        "active":        job is not None,
        "product_input": state.get("product_input"),
        "schedule":      state.get("schedule"),
        "last_checked":  state.get("last_checked"),
        "seen_count":    len(state.get("seen_urls", [])),
        "next_run":      job.next_run_time.isoformat() if job and job.next_run_time else None,
    }


def restore_from_state():
    """Re-attach a schedule from saved state on server restart."""
    state = _load_state()
    schedule = state.get("schedule")
    if not schedule or not schedule.get("interval_hours"):
        return
    input_text = state.get("product_input")
    if not input_text:
        return
    configure_schedule(
        input_text,
        schedule["interval_hours"],
        schedule.get("slack_webhook") or None,
    )
    print(f"[monitor] restored schedule: every {schedule['interval_hours']}h")
