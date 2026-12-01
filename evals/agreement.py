"""How far the two judges agree with each other.

This is agreement between two models, not calibration against human labels.
Every kappa is reported with the raw agreement rate and each judge's share of
"yes" answers, because when almost every answer is "yes" (as with "is this item
supported?"), kappa can be low even when the judges agree on nearly everything.
"""

KAPPA_LABEL = "judge-to-judge agreement, not human calibration"
KAPPA_NOTE = (
    "When nearly every verdict is the same answer, kappa can be low even with high raw agreement, "
    "so read each kappa together with the raw agreement and each judge's share of yes answers."
)


def cohen_kappa(first: list[bool], second: list[bool]) -> dict:
    """Cohen's kappa for two raters giving yes or no answers to the same items.

    kappa = (observed agreement - agreement expected by chance) / (1 - agreement expected by chance).
    Chance agreement comes from each rater's own share of yes answers. When both raters give the
    same single answer every time, chance agreement is 1 and kappa is undefined, so it is None.
    """
    if len(first) != len(second):
        raise ValueError("both raters must answer the same items")
    n = len(first)
    if n == 0:
        return {"kappa": None, "raw_agreement": None, "items": 0, "yes_share_first": None, "yes_share_second": None}
    observed = sum(a == b for a, b in zip(first, second)) / n
    yes_first, yes_second = sum(first) / n, sum(second) / n
    chance = yes_first * yes_second + (1 - yes_first) * (1 - yes_second)
    kappa = None if chance == 1 else round((observed - chance) / (1 - chance), 3)
    return {
        "kappa": kappa,
        "raw_agreement": round(observed, 3),
        "items": n,
        "yes_share_first": round(yes_first, 3),
        "yes_share_second": round(yes_second, 3),
    }


def weighted_kappa(first: list[int], second: list[int], categories: tuple[int, ...] = (1, 2, 3, 4, 5)) -> dict:
    """Quadratic weighted kappa for scores on an ordered scale.

    A 4 against a 5 counts as a small disagreement and a 1 against a 5 as a large one:
    the penalty grows with the square of the gap.
    """
    if len(first) != len(second):
        raise ValueError("both raters must score the same items")
    n = len(first)
    if n == 0:
        return {"weighted_kappa": None, "exact_agreement": None, "items": 0}
    k = len(categories)
    index = {category: i for i, category in enumerate(categories)}
    weight = [[(i - j) ** 2 / (k - 1) ** 2 for j in range(k)] for i in range(k)]
    observed = [[0.0] * k for _ in range(k)]
    for a, b in zip(first, second):
        observed[index[a]][index[b]] += 1 / n
    row = [sum(observed[i]) for i in range(k)]
    column = [sum(observed[i][j] for i in range(k)) for j in range(k)]
    disagreement_observed = sum(weight[i][j] * observed[i][j] for i in range(k) for j in range(k))
    disagreement_expected = sum(weight[i][j] * row[i] * column[j] for i in range(k) for j in range(k))
    value = None if disagreement_expected == 0 else round(1 - disagreement_observed / disagreement_expected, 3)
    return {
        "weighted_kappa": value,
        "exact_agreement": round(sum(a == b for a, b in zip(first, second)) / n, 3),
        "items": n,
    }


def compare_judges(judgements: dict[str, dict[str, dict]], first: str, second: str) -> dict:
    """Agreement between two judges over every case they both judged.

    judgements is {case_id: {judge model: judgement as a dict}}. Only items both judges
    answered are compared; the rest are counted as skipped.
    """
    item_pairs, question_pairs, disagreements = [], [], []
    scores: dict[str, tuple[list[int], list[int]]] = {}
    skipped = 0
    for case_id, by_model in sorted(judgements.items()):
        if first not in by_model or second not in by_model:
            continue
        a, b = by_model[first], by_model[second]
        for field, reasons_field, store in (
            ("item_supported", "item_reasons", item_pairs),
            ("uncertain_answers", "uncertain_reasons", question_pairs),
        ):
            for item_id, verdict_a in a[field].items():
                verdict_b = b[field].get(item_id)
                if verdict_a is None or verdict_b is None:
                    skipped += 1
                    continue
                store.append((verdict_a, verdict_b))
                if verdict_a != verdict_b:
                    disagreements.append({
                        "case_id": case_id,
                        "id": item_id,
                        "verdicts": {first: verdict_a, second: verdict_b},
                        "reasons": {first: a[reasons_field].get(item_id), second: b[reasons_field].get(item_id)},
                    })
        for name, value in a["scores"].items():
            pair = scores.setdefault(name, ([], []))
            pair[0].append(value)
            pair[1].append(b["scores"][name])

    def kappa_for(pairs: list[tuple[bool, bool]]) -> dict:
        result = cohen_kappa([p[0] for p in pairs], [p[1] for p in pairs])
        result[f"yes_share_{first}"] = result.pop("yes_share_first")
        result[f"yes_share_{second}"] = result.pop("yes_share_second")
        return result

    return {
        "label": KAPPA_LABEL,
        "note": KAPPA_NOTE,
        "judges": [first, second],
        "item_supported": kappa_for(item_pairs),
        "uncertain_answers": kappa_for(question_pairs),
        "scores": {name: weighted_kappa(*pair) for name, pair in scores.items()},
        "skipped_unanswered": skipped,
        "disagreements": disagreements,
    }


def known_truth_check(matched_ids: dict[str, list[str]], judgements: dict[str, dict[str, dict]]) -> dict:
    """On generated cases, an item code matched to a planted item is known to be backed by the
    transcript. The share of those each judge calls supported is a sanity check on that judge.

    matched_ids is {case_id: ["A1", "D2", ...]}.
    """
    result = {}
    models = sorted({model for by_model in judgements.values() for model in by_model})
    for model in models:
        verdicts = [
            judgements[case_id][model]["item_supported"].get(item_id)
            for case_id, ids in matched_ids.items()
            if model in judgements.get(case_id, {})
            for item_id in ids
        ]
        answered = [verdict for verdict in verdicts if verdict is not None]
        result[model] = {
            "called_supported": sum(answered),
            "known_supported_items": len(answered),
            "rate": round(sum(answered) / len(answered), 3) if answered else None,
        }
    return result


CONSENSUS_RULE = (
    "An item counts as missing only when every judge reports it, on the same transcript line or with a "
    "matching description. Each judge's own list is kept, so a judge that over-reports stays visible."
)


def consensus_missing(missing_by_judge: dict[str, list[dict]]) -> list[dict]:
    """Missing items every judge reported, matched by line number or by description.

    missing_by_judge is {judge model: [{"line": n, "what": text}, ...]}. The first judge's
    wording is kept for each agreed item.
    """
    from evals.metrics import match_level

    judges = list(missing_by_judge)
    if not judges:
        return []
    agreed = []
    for item in missing_by_judge[judges[0]]:
        if all(
            any(other["line"] == item["line"] or match_level(other["what"], item["what"]) == "match"
                for other in missing_by_judge[judge])
            for judge in judges[1:]
        ):
            agreed.append({"line": item["line"], "what": item["what"]})
    return agreed
