"""Work13/14 frozen four-family P, PN, PM, PMN voting engine.

Pure research/model calculation only. No data fetch, order creation, simulated
macro releases, publication promotion, or broker API usage.
"""
from collections import Counter
import numpy as np

FAMILIES = ("P", "PN", "PM", "PMN")


def resolve_cases(cases, *, fold="2025H2", horizon=240, task="meta"):
    """Resolve the existing, frozen Work13 Linear h240 models for all four families."""
    selected = {}
    for family in FAMILIES:
        matched = [(cid, case) for cid, case in cases.items()
                   if (case.get("work") == "work13"
                       and case.get("fold") == fold
                       and case.get("group") == family
                       and case.get("horizon") == horizon
                       and case.get("task") == task
                       and case.get("algorithm") == "linear")]
        if len(matched) != 1:
            raise ValueError("FOUR_FAMILY_CASE_NOT_UNIQUE:" + family)
        selected[family] = matched[0][0]
    return selected


def vote_from_scores(scores):
    """Each net model votes on its real predicted long/short net-return scores.

    3:1 and 4:0 are direct majorities. For 2:2 use model score margins;
    an exact aggregate tie defers to the P model vote, deterministically.
    Valid finite model scores always resolve to LONG or SHORT; unavailable
    inputs remain a separate fail-closed status at the service layer.
    """
    if set(scores) != set(FAMILIES):
        raise ValueError("FOUR_FAMILY_SCORES_MISSING")
    votes, margins = {}, {}
    for family in FAMILIES:
        pair = np.asarray(scores[family], dtype=float).reshape(-1)
        if pair.size != 2 or not np.isfinite(pair).all():
            raise ValueError("FOUR_FAMILY_INVALID_MODEL_SCORE:" + family)
        margin = float(pair[0] - pair[1])
        votes[family] = "LONG" if margin >= 0 else "SHORT"
        margins[family] = margin
    tally = Counter(votes.values())
    if tally["LONG"] > tally["SHORT"]:
        direction, decision_rule = "LONG", "FOUR_FAMILY_MAJORITY"
    elif tally["SHORT"] > tally["LONG"]:
        direction, decision_rule = "SHORT", "FOUR_FAMILY_MAJORITY"
    else:
        total = sum(margins.values())
        if not np.isfinite(total):
            raise ValueError("FOUR_FAMILY_NONFINITE_AGGREGATE")
        if total == 0:
            direction, decision_rule = votes["P"], "FOUR_FAMILY_P_PRIORITY_TIEBREAK"
        else:
            direction, decision_rule = ("LONG" if total > 0 else "SHORT",
                                        "FOUR_FAMILY_SCORE_TIEBREAK")
    return dict(model_direction=direction, model_direction_status="RESEARCH_DIRECTION_AVAILABLE",
                direction_signal=direction, rule=decision_rule, votes=votes,
                vote_counts=dict(tally), score_margins=margins)


def predict_four_families(models, frames, *, fold="2025H2", horizon=240):
    """Run four existing hash-pinned frozen Work13 Linear models on their own frames.

    The caller must construct each group input from the same real, causal
    decision timestamp. Missing macro/news is not silently imputed into a
    non-macro/non-news model and never bypasses the source feature gates.
    """
    resolved = resolve_cases(models.cases, fold=fold, horizon=horizon)
    stamps = [frames[f].index[-1] for f in FAMILIES if f in frames and len(frames[f])]
    if len(stamps) != 4 or len(set(stamps)) != 1:
        raise ValueError("FOUR_FAMILY_SNAPSHOT_TIME_MISMATCH")
    scores = {}
    for family, cid in resolved.items():
        p = np.asarray(models.predict(cid, frames[family]), dtype=float)
        if p.ndim != 2 or p.shape[0] != 1 or p.shape[1] < 2:
            raise ValueError("FOUR_FAMILY_MODEL_OUTPUT_INVALID:" + family)
        scores[family] = p[0, :2].tolist()
    output = vote_from_scores(scores)
    output.update(case_ids=resolved, decision_at=stamps[0].isoformat(),
                  execution_permitted=False, scores=scores)
    return output
