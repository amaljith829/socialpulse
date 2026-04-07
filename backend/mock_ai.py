"""
Rule-based mock for all Claude API calls.
Used automatically when ANTHROPIC_API_KEY is not set.
"""
import re
from urllib.parse import urlparse


def mock_extract(input_text: str) -> dict:
    """Infer product details from URL path or plain text."""
    name = "Unknown Product"
    category = "SaaS tool"
    features = []
    problems_solved = []
    target_audience = "online businesses"

    text = input_text.lower()

    # Try to pull a readable name from URL path
    try:
        path = urlparse(input_text).path
        slug = [p for p in path.split("/") if p][-1] if path else ""
        name = slug.replace("-", " ").replace("_", " ").title()
    except Exception:
        name = input_text[:60]

    # Category + feature heuristics
    if "woocommerce" in text or "woo" in text:
        category = "WooCommerce plugin"
        target_audience = "WooCommerce store owners"
    elif "shopify" in text:
        category = "Shopify app"
        target_audience = "Shopify merchants"
    elif "wordpress" in text or "wp" in text:
        category = "WordPress plugin"
        target_audience = "WordPress site owners"
    elif "saas" in text or "app" in text:
        category = "SaaS tool"

    if "export" in text:
        features = ["CSV export", "Excel export", "Scheduled exports", "Custom column mapping", "FTP delivery"]
        problems_solved = ["Manual data downloads", "Accounting software sync", "Warehouse integration", "Automated reporting"]
    elif "import" in text:
        features = ["CSV import", "Bulk import", "Field mapping", "Error handling"]
        problems_solved = ["Manual data entry", "Migration from other platforms", "Bulk updates"]
    elif "payment" in text or "checkout" in text:
        features = ["Multiple payment gateways", "One-click checkout", "Subscription billing"]
        problems_solved = ["Cart abandonment", "Payment failures", "Complex checkout flow"]
    elif "email" in text or "mail" in text:
        features = ["Email automation", "Segmentation", "A/B testing", "Analytics"]
        problems_solved = ["Low email open rates", "Manual follow-ups", "Poor deliverability"]
    elif "seo" in text:
        features = ["On-page SEO", "Schema markup", "XML sitemap", "Meta tags"]
        problems_solved = ["Poor search rankings", "Missing meta data", "Slow indexing"]
    else:
        features = ["Core functionality", "Dashboard", "Reporting", "Integrations"]
        problems_solved = ["Manual workflows", "Lack of automation", "Data silos"]

    return {
        "name": name,
        "category": category,
        "features": features,
        "problems_solved": problems_solved,
        "target_audience": target_audience,
    }


def mock_generate_queries(product: dict) -> dict:
    name = product.get("name", "product")
    features = product.get("features", [])
    problems = product.get("problems_solved", [])
    category = product.get("category", "")

    feat1 = features[0].lower() if features else "features"
    feat2 = features[1].lower() if len(features) > 1 else feat1
    prob1 = problems[0].lower() if problems else "automation"

    return {
        "reddit": [
            f"{name} review",
            f"best plugin for {feat1} {category}",
            f"how to {feat1} woocommerce",
            f"{name} vs alternatives",
            f"{prob1} {category} recommendation",
            f"{name} not working",
            f"{category} {feat1} issue",
            f"{name} problems reddit",
        ],
        "wordpress": [
            f"{name}",
            f"{feat1} plugin wordpress",
            f"{prob1} wordpress plugin",
        ],
        "shopify_community": [
            f"{feat1} shopify",
            f"{prob1} shopify store",
            f"{name} shopify equivalent",
        ],
        "shopify_app": [
            f"{feat1}",
            f"{name} shopify",
            f"{prob1} app",
        ],
        "web": [
            f"{name} review {category}",
            f"best {feat1} tool for {category}",
            f"{feat2} plugin comparison",
        ],
    }


_INTENT_RULES = [
    (["not working", "broken", "bug", "error", "fail", "issue", "problem", "crash", "stopped"], "complaint"),
    (["recommend", "best", "suggest", "which one", "should i use", "looking for"], "recommendation_request"),
    (["vs", " or ", "compare", "comparison", "alternative", "difference between", "better than"], "feature_comparison"),
    (["how to", "how do i", "help", "tutorial", "guide", "step", "where do i", "can i"], "support_query"),
]


def _detect_intent(title: str, body: str) -> str:
    text = (title + " " + body).lower()
    for keywords, intent in _INTENT_RULES:
        if any(kw in text for kw in keywords):
            return intent
    return "general_discussion"


def _detect_relevance(title: str, body: str, product: dict) -> int:
    name = product.get("name", "").lower()
    category = product.get("category", "").lower()
    features = [f.lower() for f in product.get("features", [])]
    text = (title + " " + body).lower()

    score = 3
    if name and name in text:
        score += 4
    elif any(word in text for word in name.split() if len(word) > 3):
        score += 2
    if category.split()[0] in text:
        score += 1
    if any(f.split()[0] in text for f in features):
        score += 1
    if "reddit" in text or "review" in text:
        score += 1
    return min(score, 10)


def mock_classify(results: list, product: dict) -> list:
    for r in results:
        title = r.get("title", "")
        body = r.get("body", "")
        r["intent"] = _detect_intent(title, body)
        r["relevance"] = _detect_relevance(title, body, product)
        words = (title + " " + body).split()
        r["summary"] = " ".join(words[:18]) + ("..." if len(words) > 18 else "")
    return results


_RESPONSE_TEMPLATES = {
    "recommendation_request": (
        "If you're looking for {feature}, {name} handles this well — "
        "it covers {feat2} out of the box without needing extra configuration. "
        "Worth checking their docs for setup specifics since the options can be granular, "
        "but day-to-day it's fairly hands-off once configured."
    ),
    "complaint": (
        "That issue with {feature} is usually caused by a plugin conflict or a caching layer "
        "intercepting the request. Try disabling other plugins one by one to isolate it, "
        "and clear any server-side cache. If you're using {name}, their support team is "
        "generally responsive — worth raising a ticket with your error log attached."
    ),
    "support_query": (
        "To set up {feature} in {name}: go to the plugin settings, find the {feature} section, "
        "and configure the schedule or mapping there. "
        "If you need custom fields included, look for the 'advanced columns' or 'meta fields' option — "
        "most setups expose that under the export template builder."
    ),
    "feature_comparison": (
        "{name} and the alternatives each have trade-offs. "
        "{name} is stronger on {feature} and scheduling, "
        "while others may offer more flexibility on custom field mapping. "
        "If {feature} is your main need, {name} is solid. "
        "If you need heavy customization, {feat2} might matter more — "
        "worth spinning up a trial on each."
    ),
    "general_discussion": (
        "Worth noting that {name} handles {feature} natively, "
        "which saves a lot of manual work. "
        "The setup is straightforward and the scheduled {feat2} runs reliably in most hosting environments."
    ),
}


def mock_respond(result: dict, product: dict) -> str:
    intent = result.get("intent", "general_discussion")
    name = product.get("name", "the plugin")
    features = product.get("features", ["exports"])
    template = _RESPONSE_TEMPLATES.get(intent, _RESPONSE_TEMPLATES["general_discussion"])
    return template.format(
        name=name,
        feature=features[0].lower() if features else "this feature",
        feat2=features[1].lower() if len(features) > 1 else "the core features",
    )
