import json
import anthropic
from backend.config import ANTHROPIC_API_KEY, CLAUDE_MODEL

CLASSIFIER_SYSTEM_PROMPT = """You are a community analyst. Given a list of posts (with idx, title, body) and a product JSON,
return a JSON array where each element has exactly these fields:
- idx: the original idx integer (unchanged)
- intent: one of: support_query, feature_comparison, complaint, recommendation_request, general_discussion
- relevance: integer 1-10 (10=directly about this product, 1=barely relevant)
- summary: one sentence max 20 words describing the post
Respond only with a valid JSON array. No preamble, no markdown, no backticks."""


def _parse_json(text: str) -> list:
    text = text.strip()
    if text.startswith("```"):
        text = text.split("```")[1]
        if text.startswith("json"):
            text = text[4:]
    return json.loads(text.strip())


def classify(results: list, product: dict) -> list:
    if not results:
        return results
    if not ANTHROPIC_API_KEY:
        from backend.mock_ai import mock_classify
        print("[classifier] no API key — using mock")
        return mock_classify(results, product)
    try:
        client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
        slim = [{"idx": i, "title": r.get("title",""), "body": (r.get("body","") or "")[:200]} for i, r in enumerate(results)]
        user_content = json.dumps({"product": product, "results": slim})
        message = client.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=4000,
            system=CLASSIFIER_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_content}],
        )
        classified = _parse_json(message.content[0].text)
        if isinstance(classified, list):
            # Merge intent/relevance/summary back into original full results by idx
            lookup = {c["idx"]: c for c in classified if isinstance(c, dict) and "idx" in c}
            for i, r in enumerate(results):
                c = lookup.get(i, {})
                r["intent"] = c.get("intent", "general_discussion")
                r["relevance"] = c.get("relevance", 5)
                r["summary"] = c.get("summary", "")
            return results
        return results
    except Exception as e:
        print(f"[classifier] error: {e}")
        return results
