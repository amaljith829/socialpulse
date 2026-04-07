# SocialPulse

Product-aware social listening and AI response generation. Give it a product URL or description and it searches Reddit, WordPress.org, Shopify Community, Hacker News, and the Apple App Store for real user discussions — complaints, support questions, feature requests — then lets you generate AI-drafted responses and track them.

---

## Features

- **Multi-source search** — Reddit, WordPress.org support forums, Shopify Community, Hacker News, Apple App Store reviews
- **AI pipeline** — Claude extracts product details, generates targeted queries, classifies intent (complaint / support / recommendation / comparison), drafts responses
- **Results page** — sidebar filters by intent, source, and tracking status; stats strip; score bars
- **Response tracking** — mark results as Responded or Dismissed, add private notes, all saved in browser localStorage
- **Scheduled monitoring** — check for new mentions every 1–24 hours; Slack webhook alerts with Block Kit formatting
- **Suggest keywords** — AI-powered keyword suggestions to refine searches

---

## Stack

| Layer    | Technology |
|----------|-----------|
| Backend  | Python 3, Flask, flask-cors |
| AI       | Anthropic Claude API (`claude-sonnet-4-6`) |
| Frontend | Vanilla JS, inline CSS — no framework |
| Sources  | Reddit search API, WordPress.org Plugin API + RSS, Shopify Community Discourse API, Algolia HN Search API, iTunes RSS API |
| Scheduler | APScheduler (BackgroundScheduler) |

---

## Setup

```bash
# 1. Clone and enter the project
git clone <repo-url>
cd socialpulse

# 2. Add your Anthropic API key
cp .env.template .env
# Edit .env and set ANTHROPIC_API_KEY=sk-ant-...

# 3. Install dependencies
pip install -r requirements.txt

# 4. Start the server
python -m flask --app backend.app run --port 5000
```

Then open **`http://localhost:5000`** in your browser.

> Do not open the HTML files directly — always use `http://localhost:5000` so the pages can communicate.

---

## Pages

| URL | Description |
|-----|-------------|
| `http://localhost:5000` | Search — enter a product URL or description |
| `http://localhost:5000/results.html` | Results — opens automatically after analysis |
| `http://localhost:5000/monitor.html` | Monitor — configure scheduled scans and view alerts |

---

## How it works

```
Input (URL or description)
  → extractor.py       Claude extracts product name, features, category
  → query_gen.py       Claude generates platform-specific search queries
  → reddit_fetch.py    Reddit search API (relevance sort, 60-day cutoff)
  → wordpress_fetch.py WordPress.org Plugin API + support forum RSS
  → shopify_fetch.py   Shopify Community Discourse search
  → hackernews_fetch.py Algolia HN Search API
  → appstore_fetch.py  iTunes RSS customer reviews
  → scorer.py          Keyword pre-filter + weighted scoring
  → deduper.py         Jaccard similarity deduplication
  → classifier.py      Claude adds intent, relevance score, summary (top 25)
  → scorer.py          Re-rank with intent multipliers
  → results.html       Rendered in browser
```

---

## Monitoring

1. Open `http://localhost:5000/monitor.html`
2. Enter the product URL, set an interval (1–24h), optionally add a Slack webhook
3. Click **Enable monitoring**
4. Click **Reset seen URLs** then **Run now** to trigger an immediate scan
5. New mentions appear in Recent Alerts and are posted to Slack

Slack messages use Block Kit format with platform badges and direct links.

---

## Environment variables

```
ANTHROPIC_API_KEY=sk-ant-...   # Required
```

Optional (not currently used in the pipeline):
```
REDDIT_CLIENT_ID=
REDDIT_CLIENT_SECRET=
REDDIT_USER_AGENT=python:socialpulse:v1.0 (by /u/socialpulse_bot)
```

---

## Project structure

```
backend/
  app.py               Flask routes + pipeline orchestration
  extractor.py         Claude product extraction
  query_gen.py         Claude search query generation
  classifier.py        Claude intent / relevance / summary classification
  responder.py         Claude response drafting
  scorer.py            Keyword pre-filter + weighted scoring
  deduper.py           Jaccard deduplication
  monitor.py           APScheduler monitoring + Slack alerts
  config.py            API keys and model constants
  searchers/
    reddit_fetch.py    Reddit search API
    reddit_rss.py      Reddit RSS fallback
    wordpress_fetch.py WordPress.org Plugin API + forum RSS
    shopify_fetch.py   Shopify Community Discourse API
    hackernews_fetch.py Algolia HN Search API
    appstore_fetch.py  Apple App Store iTunes RSS
frontend/
  index.html           Search page
  results.html         Results page (sidebar filters, tracking, response generation)
  monitor.html         Monitoring dashboard
data/                  Runtime state (gitignored)
```
