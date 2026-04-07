import re
import json
import requests
import anthropic
from backend.config import ANTHROPIC_API_KEY, CLAUDE_MODEL

EXTRACTOR_SYSTEM_PROMPT = """You are a product analyst. The user will give you a product URL, name, or description.
Extract and return as JSON:
- name: product name (string)
- category: type of product e.g. "WooCommerce plugin", "Shopify app", "SaaS tool" (string)
- features: list of core features/capabilities (list of strings, max 8)
- problems_solved: list of problems this product helps users solve (list of strings, max 6)
- target_audience: who uses this product (string)
Be specific. Use the page content provided to extract real feature names and pain points in the
language customers actually use — not marketing fluff.
Respond only with valid JSON. No preamble, no markdown, no backticks."""


def _extract_wp_slug(url: str):
    m = re.search(r"wordpress\.org/plugins/([^/?#\s]+)", url)
    if m:
        return m.group(1).rstrip("/")
    m = re.search(r"wordpress\.org/support/plugin/([^/?#\s]+)", url)
    if m:
        return m.group(1).rstrip("/")
    return None


def _fetch_wp_plugin_page(slug: str) -> str:
    """Fetch rich plugin content from WP.org Plugin API — description, FAQ, tags."""
    try:
        resp = requests.get(
            "https://api.wordpress.org/plugins/info/1.2/",
            params={
                "action": "plugin_information",
                "request[slug]": slug,
                "request[fields][description]": "true",
                "request[fields][short_description]": "true",
                "request[fields][tags]": "true",
                "request[fields][sections]": "true",
                "request[fields][ratings]": "true",
                "request[fields][active_installs]": "true",
                "request[fields][support_threads_resolved]": "true",
            },
            timeout=10,
        )
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        print(f"[extractor] WP plugin API error for {slug}: {e}")
        return ""

    name = data.get("name", slug)
    short_desc = re.sub(r"<[^>]+>", " ", data.get("short_description", "") or "").strip()
    tags = list(data.get("tags", {}).values()) if isinstance(data.get("tags"), dict) else []

    sections = data.get("sections", {}) or {}
    description = re.sub(r"<[^>]+>", " ", sections.get("description", "") or "").strip()
    faq = re.sub(r"<[^>]+>", " ", sections.get("faq", "") or "").strip()

    lines = [
        f"Plugin: {name}",
        f"Short description: {short_desc}",
        f"Tags: {', '.join(tags)}",
        f"Active installs: {data.get('active_installs', 'unknown')}",
        f"Rating: {data.get('rating', '?')}/100 from {data.get('num_ratings', 0)} reviews",
        "",
        "=== Full description ===",
        description[:2500],
    ]
    if faq:
        lines += ["", "=== FAQ ===", faq[:1000]]

    content = "\n".join(lines)
    print(f"[extractor] fetched WP plugin page for '{name}' ({len(content)} chars)")
    return content


def _fetch_generic_url(url: str) -> str:
    """Fetch any URL and extract readable text by stripping HTML."""
    try:
        resp = requests.get(
            url,
            headers={"User-Agent": "Mozilla/5.0 (compatible; SocialPulse/1.0)"},
            timeout=12,
        )
        resp.raise_for_status()
        html = resp.text

        # Remove script, style, nav, footer blocks
        for tag in ("script", "style", "nav", "footer", "header", "noscript"):
            html = re.sub(rf"<{tag}[^>]*>.*?</{tag}>", " ", html, flags=re.DOTALL | re.IGNORECASE)

        # Strip remaining tags
        text = re.sub(r"<[^>]+>", " ", html)
        # Collapse whitespace
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"\n{3,}", "\n\n", text).strip()

        # Keep first 3000 chars — enough for features/description, not too much noise
        content = text[:3000]
        print(f"[extractor] fetched URL ({len(content)} chars): {url[:60]}")
        return content
    except Exception as e:
        print(f"[extractor] URL fetch error for {url}: {e}")
        return ""


def extract_shopify_app_slug(url: str):
    """Extract app slug from apps.shopify.com URL."""
    m = re.search(r"apps\.shopify\.com/([^/?#\s]+)", url)
    return m.group(1).rstrip("/") if m else None


def _enrich_input(input_text: str) -> str:
    """
    If input looks like a URL, fetch the actual page content and prepend it
    so Claude has real product text to work from, not just a slug guess.
    """
    text = input_text.strip()
    if not text.startswith("http"):
        return text  # plain text / product name — use as-is

    # WordPress.org plugin page → use structured Plugin API (much richer than HTML scrape)
    wp_slug = _extract_wp_slug(text)
    if wp_slug:
        page_content = _fetch_wp_plugin_page(wp_slug)
        if page_content:
            return f"URL: {text}\n\n{page_content}"

    # Any other URL (including apps.shopify.com) → fetch and strip HTML
    page_content = _fetch_generic_url(text)
    if page_content:
        return f"URL: {text}\n\nPage content:\n{page_content}"

    return text  # fetch failed — fall back to URL-only


def _parse_json(text: str) -> dict:
    text = text.strip()
    if text.startswith("```"):
        text = text.split("```")[1]
        if text.startswith("json"):
            text = text[4:]
    return json.loads(text.strip())


def extract(input_text: str) -> dict:
    if not ANTHROPIC_API_KEY:
        from backend.mock_ai import mock_extract
        print("[extractor] no API key — using mock")
        return mock_extract(input_text)
    try:
        enriched = _enrich_input(input_text)
        client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
        message = client.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=600,
            system=EXTRACTOR_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": enriched}],
        )
        return _parse_json(message.content[0].text)
    except Exception as e:
        return {"error": True, "message": str(e), "stage": "extractor"}
