import json
import anthropic
from backend.config import ANTHROPIC_API_KEY, CLAUDE_MODEL

QUERY_GEN_SYSTEM_PROMPT = """You are a search strategist. Given a product JSON, generate search queries.
Return JSON with three keys: "reddit", "wordpress", and "shopify".

CRITICAL RULES FOR REDDIT QUERIES:
1. At least 4 queries MUST start with "subreddit:SUBREDDIT_NAME" to target specific communities.
   Pick subreddits that are highly relevant to the product category. Examples:
   - WooCommerce plugin → subreddit:woocommerce, subreddit:Wordpress, subreddit:ecommerce
   - Shopify app → subreddit:shopify, subreddit:ecommerce, subreddit:smallbusiness
   - SaaS tool → subreddit:SaaS, subreddit:startups, subreddit:entrepreneur
   - Email marketing → subreddit:Emailmarketing, subreddit:marketing
   After "subreddit:NAME", write a SHORT (2-4 word) problem-focused query, e.g.:
   "subreddit:woocommerce order export broken"
   "subreddit:Wordpress export plugin issue"

2. The remaining 4-8 queries are GLOBAL searches (no subreddit prefix). Keep them SHORT and specific:
   - Include the product name + 1-2 problem words: "WooCommerce order export not working"
   - Use the product name or category + pain point: "WooCommerce CSV export missing columns"
   - Comparisons: "WooCommerce order export vs alternatives"
   - DO NOT write long sentences — Reddit search does loose keyword matching, so short queries work better.

Focus areas for all queries:
- Problems and errors ("not working", "broken", "error", "issue", "failed")
- Help requests ("how to", "need help", "recommendation")
- Comparisons and alternatives
- Complaints about the product category

WORDPRESS KEY — "wordpress": list of 3-5 SHORT plugin search terms (2-4 words max).
These are fed to the WordPress.org plugin search API to find relevant plugins,
then we pull their support forum threads for real user complaints.
Rules:
- Write the plugin/product name + 1 keyword: "woocommerce order export", "csv export plugin"
- Include the main product and close competitors/alternatives
- Keep it SHORT — the WP plugin API does keyword matching, not semantic search
- Do NOT write long sentences or questions

SHOPIFY KEY — "shopify": list of 3-5 SHORT search queries (2-5 words) for the Shopify Community forum.
These are fed to community.shopify.com's search API. Rules:
- Focus on merchant pain points, app problems, feature requests
- Use Shopify-specific terminology: "Shopify", "merchant", "store", "app"
- Short and specific: "order export CSV problem", "bulk export not working"
- Include comparisons or alternatives if relevant

Respond only with valid JSON. No preamble, no markdown, no backticks.
Example format: {
  "reddit": ["subreddit:woocommerce order export issue", "WooCommerce CSV export broken", ...],
  "wordpress": ["woocommerce order export", "woo csv export", "order export plugin"],
  "shopify": ["order export CSV problem", "bulk order export", "export app recommendation"]
}"""


def _parse_json(text: str) -> dict:
    text = text.strip()
    if text.startswith("```"):
        text = text.split("```")[1]
        if text.startswith("json"):
            text = text[4:]
    return json.loads(text.strip())


def generate_queries(product: dict) -> dict:
    if not ANTHROPIC_API_KEY:
        from backend.mock_ai import mock_generate_queries
        print("[query_gen] no API key — using mock")
        return mock_generate_queries(product)
    try:
        client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
        message = client.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=1200,
            system=QUERY_GEN_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": json.dumps(product)}],
        )
        return _parse_json(message.content[0].text)
    except Exception as e:
        return {"error": True, "message": str(e), "stage": "query_gen"}
