def _tokenize(text: str) -> set:
    return set(text.lower().split())


def _jaccard(a: str, b: str) -> float:
    tokens_a = _tokenize(a)
    tokens_b = _tokenize(b)
    if not tokens_a and not tokens_b:
        return 1.0
    if not tokens_a or not tokens_b:
        return 0.0
    intersection = tokens_a & tokens_b
    union = tokens_a | tokens_b
    return len(intersection) / len(union)


def _engagement_score(result: dict) -> int:
    eng = result.get("engagement", {})
    return eng.get("upvotes", 0) + eng.get("comments", 0) + eng.get("views", 0)


def dedupe(results: list) -> list:
    if not results:
        return results

    max_removals = len(results) // 2
    removed = set()

    for i in range(len(results)):
        if i in removed:
            continue
        if len(removed) >= max_removals:
            break
        for j in range(i + 1, len(results)):
            if j in removed:
                continue
            text_i = (results[i].get("title", "") + " " + results[i].get("body", ""))
            text_j = (results[j].get("title", "") + " " + results[j].get("body", ""))
            if _jaccard(text_i, text_j) > 0.8:
                loser = j if _engagement_score(results[i]) >= _engagement_score(results[j]) else i
                removed.add(loser)
                if len(removed) >= max_removals:
                    break

    return [r for idx, r in enumerate(results) if idx not in removed]
