# CLAUDE.md — SocialPulse Project Brain

## What This Is

SocialPulse is a product-aware social listening tool. Give it a product URL or description and it
searches Reddit, WordPress.org support forums, and Shopify Community for real user discussions —
complaints, support questions, feature requests — then lets you generate AI-drafted responses.

---

## Stack

| Layer     | Technology                                      |
|-----------|-------------------------------------------------|
| Backend   | Python 3, Flask, flask-cors                     |
| AI        | Anthropic Claude API (claude-sonnet-4-6 via SDK)|
| Frontend  | Single HTML file — vanilla JS, inline CSS       |
| Sources   | Reddit search API, WordPress.org Plugin API + RSS, Shopify Community Discourse API |

---

## How to Run

```bash
cp .env.template .env          # add ANTHROPIC_API_KEY=sk-ant-...
pip install -r requirements.txt
python -m flask --app backend.app run --port 5000
open frontend/index.html
```

---

## Architecture — Pipeline

```
Input (URL or text)
  → extractor.py          — Claude extracts product name, features, problems_solved
  → query_gen.py          — Claude generates reddit / wordpress / shopify queries
  → reddit_fetch.py       — Reddit native search API (t=year, sort=relevance)
  → wordpress_fetch.py    — WP.org Plugin API slug lookup → support forum RSS
  → shopify_fetch.py      — Shopify Community Discourse search API
  → _filter_recent()      — Hard 60-day cutoff (90 days for open/unresolved)
  → scorer.keyword_prefilter() — Two-tier relevance scoring
  → scorer.score_and_rank()    — Weighted score: relevance×0.5 + recency×0.3 + engagement×0.2
  → deduper.dedupe()      — Jaccard similarity deduplication
  → classifier.py         — Claude adds intent, relevance, summary fields (top 25)
  → scorer.score_and_rank()    — Re-rank with intent multipliers
  → /analyze response     — Returns {product, results, generated_at}
```

---

## Sources

### Reddit
- **API**: `https://www.reddit.com/search.json?q=QUERY&sort=relevance&t=year&limit=15`
- **Key queries**: at least 4 with `subreddit:NAME` prefix for precision
- **Why t=year not t=month**: Reddit's relevance ranking degrades with shorter time windows
- **Recency**: enforced by our own 60-day hard cutoff in `_filter_recent()`

### WordPress.org
- **Plugin lookup**: `https://api.wordpress.org/plugins/info/1.2/` with `action=query_plugins`
- **Support RSS**: `https://wordpress.org/support/plugin/SLUG/feed/` — 30 topics per plugin
- **Direct URL**: if user pastes `wordpress.org/plugins/SLUG`, that slug is Priority 1
- **Resolved detection**: HTML `<span>` tags in RSS title contain "resolved" keyword
- **Unresolved topics get 90-day window** (open problems worth engaging)

### Shopify Community
- **API**: `https://community.shopify.com/search.json?q=QUERY&order=latest` (Discourse)
- **Solved detection**: `has_accepted_answer` field in Discourse topic JSON
- **Direct URL**: if user pastes `community.shopify.com/t/slug/ID`, that topic is Priority 1
- **Shopify App Store URLs**: `apps.shopify.com/slug` — page is server-side rendered, fetched via requests

### Shopify App Store URL handling
- `extractor.extract_shopify_app_slug(url)` detects `apps.shopify.com` URLs
- WordPress pipeline is **skipped** for Shopify apps (irrelevant platform)
- App name/slug prepended as high-priority Shopify community search queries

---

## Key Files

```
backend/
  app.py              — Flask routes, pipeline orchestration
  extractor.py        — Claude product extraction + URL content fetching
  query_gen.py        — Claude search query generation (reddit/wordpress/shopify)
  classifier.py       — Claude intent/relevance/summary classification
  responder.py        — Claude response drafting
  scorer.py           — keyword_prefilter + score_and_rank
  deduper.py          — Jaccard deduplication
  config.py           — ANTHROPIC_API_KEY, CLAUDE_MODEL constants
  mock_ai.py          — Mock responses when no API key set
  searchers/
    reddit_fetch.py   — Reddit search.json API
    reddit_rss.py     — Reddit RSS fallback (feedparser)
    wordpress_fetch.py— WP Plugin API + support forum RSS
    shopify_fetch.py  — Shopify Community Discourse search API
    duckduckgo_search.py — DDG fallback (used sparingly)
frontend/
  index.html          — Full single-page app (HTML + CSS + JS inline)
```

---

## Result Object Shape

Every source produces results in this exact shape:

```python
{
    "platform":  "reddit | wordpress | shopify | web",
    "title":     "string",
    "url":       "string",
    "body":      "string (max 500 chars)",
    "date":      "ISO 8601 or null",
    "subreddit": "string or null",
    "engagement": {"upvotes": 0, "comments": 0, "views": 0},
    "score":     0.0,
    "intent":    None,           # set by classifier: complaint | support_query | ...
    "relevance": 5,              # 1-10, set by prefilter then classifier
    "summary":   None,           # set by classifier: one sentence
    "response_draft": None,
    "metadata":  {},             # platform-specific: plugin_slug, resolved, solved, direct, etc.
}
```

---

## Scoring

```python
# Intent multipliers (applied after classification)
complaint:              1.25x
support_query:          1.15x
recommendation_request: 1.05x
feature_comparison:     1.00x
general_discussion:     0.85x

# Unresolved forum topics
unresolved_boost = 1.1  # WP resolved=False OR Shopify solved=False

# Base score
base = (relevance/10 × 0.5) + (recency × 0.3) + (normalised_engagement × 0.2)
score = base × intent_mult × unresolved_boost
```

---

## Design System — Slate-blue Mist

CSS variables defined in `frontend/index.html`:

```css
--sp-bg:       #EEF1F5   /* page background */
--sp-surface:  #E1E6EE   /* card / panel surface */
--sp-surface2: #D2D9E5   /* inner card / input background */
--sp-border:   #BDC5D4   /* all borders (0.5px) */
--sp-text:     #2A3245   /* primary text */
--sp-muted:    #525F72   /* secondary text / body */
--sp-hint:     #6B7A8D   /* labels / placeholders */
--sp-accent:   #3D5E94   /* primary actions */
--sp-pos:      #5DCAA5   /* positive — teal-green */
--sp-neg:      #E28080   /* negative — muted red */
--sp-neu:      #A0AABB   /* neutral — grey-blue */
```

All combinations meet WCAG 2.1 AA (4.5:1 minimum for normal text).

---

## Environment Variables

```
ANTHROPIC_API_KEY=sk-ant-...    # Required for AI features
```

Optional (not currently used):
```
YOUTUBE_API_KEY=...             # YouTube Data API v3 (dropped from pipeline)
TWITTER_BEARER_TOKEN=...        # Twitter API v2 (dropped from pipeline)
```

---

## Rules

- Never throw from search/enrichment functions — catch all exceptions, return `[]`
- Log errors with `print(f"[module_name] error: {e}")`
- Store all Claude prompts as named constants at the top of each module
- All JSON responses from Claude must be parsed with `_parse_json()` (handles markdown fences)
- WordPress pipeline is skipped when input is a Shopify app URL
