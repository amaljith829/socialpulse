import json
import anthropic
from backend.config import ANTHROPIC_API_KEY, CLAUDE_MODEL

RESPONDER_SYSTEM_PROMPT = """You are a helpful product expert writing a genuine community response.
Platform tone rules:
- reddit: conversational, direct, helpful. Paragraphs not bullets. No corporate language.
- youtube: brief and friendly. 1-3 sentences max.
- twitter: concise and natural. 1-3 sentences max. No hashtag spam. Direct reply tone.
- wordpress: helpful and technical. Can reference plugin settings, hooks, or documentation. Structured if steps are needed.
- shopify: helpful and merchant-focused. Reference Shopify admin, apps, or theme settings where relevant. Friendly tone.
- web/forum: structured, professional, can use bullet points for steps.
Intent rules:
- support_query: answer the question directly first
- recommendation_request: honest recommendation with concrete reasons
- complaint: acknowledge issue first, then offer solution
- feature_comparison: honest comparison, no overselling
- general_discussion: add value naturally
HARD RULES:
- Never start with "Great question!" "Certainly!" or any hollow opener
- Get to the point in the first sentence
- Never sound like a sales pitch
Return plain text only. No JSON."""


def generate_response(result: dict, product: dict) -> str:
    if not ANTHROPIC_API_KEY:
        from backend.mock_ai import mock_respond
        print("[responder] no API key — using mock")
        return mock_respond(result, product)
    try:
        client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
        platform = result.get("platform", "web")
        intent = result.get("intent", "general_discussion")
        subreddit = result.get("subreddit", "")
        title = result.get("title", "")
        body = result.get("body", "")

        user_content = (
            f"Platform: {platform}\n"
            f"Intent: {intent}\n"
            f"Subreddit: {subreddit}\n\n"
            f"Post: {title}\n{body}\n\n"
            f"Product:\n{json.dumps(product)}"
        )

        message = client.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=1500,
            system=RESPONDER_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_content}],
        )
        return message.content[0].text
    except Exception as e:
        return f"[responder error: {e}]"
