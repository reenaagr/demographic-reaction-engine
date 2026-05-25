"""Server-side aggregation of per-agent Gemini reactions.

Lifted from the prior web-app/src/utils/evaluationMapper.ts so the frontend
no longer needs the full persona pool or the bucketing logic — it receives a
fully-shaped EvaluationResult plus one record per reacted agent.
"""

from __future__ import annotations

import re
from collections import OrderedDict
from typing import Any, Callable, Iterable

# ── Bucket vocabularies (must stay in sync with the TS frontend types) ──

AGE_BUCKETS = ("18-24", "25-34", "35-44", "45-54", "55-64", "65+")
EDUCATION_BUCKETS = (
    "High School or less",
    "Some College / Associate",
    "Bachelor's Degree",
    "Postgraduate / Advanced",
)
REGION_BUCKETS = ("Northeast", "Midwest", "South", "West")
GENDER_BUCKETS = ("Male", "Female")
MARITAL_BUCKETS = ("Single", "Married", "Divorced", "Widowed", "Separated")
INCOME_BUCKETS = (
    "Under $25K",
    "$25K-$50K",
    "$50K-$100K",
    "$100K-$150K",
    "$150K+",
)
OCCUPATION_BUCKETS = (
    "Professional / Technical",
    "Management / Business",
    "Service",
    "Sales / Office",
    "Trades / Construction / Maintenance",
    "Production / Transport",
    "Not in Workforce / Retired",
)
ETHNICITY_BUCKETS = (
    "White",
    "Black / African-American",
    "Hispanic / Latino",
    "Asian / Pacific Islander",
    "Native American",
    "Multiracial / Other",
)


# ── Classifiers (regex-driven, mirror of the original TS) ──

_OCC_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(r"(retired|not in workforce|unemployed|homemaker|student)"),
        "Not in Workforce / Retired",
    ),
    (
        re.compile(r"(manager|director|executive|chief|administrator|owner|supervisor|principal)"),
        "Management / Business",
    ),
    (
        re.compile(
            r"(engineer|scientist|developer|programmer|analyst|architect|nurse|"
            r"physician|doctor|teacher|professor|lawyer|accountant|designer|"
            r"researcher|technician|therapist|pharmacist|consultant|auditor|"
            r"paralegal|social worker|librarian|journalist|editor|artist|musician)"
        ),
        "Professional / Technical",
    ),
    (
        re.compile(
            r"(electrician|plumber|carpenter|mechanic|installer|repair|"
            r"construction|maintenance|painter|welder|hvac|roofer|mason|"
            r"technician helper|locksmith|firefighter|fire captain)"
        ),
        "Trades / Construction / Maintenance",
    ),
    (
        re.compile(
            r"(driver|operator|production|assembler|machinist|truck|delivery|"
            r"warehouse|laborer|factory|miner|packer|forklift|courier|"
            r"conductor|pilot|sailor)"
        ),
        "Production / Transport",
    ),
    (
        re.compile(
            r"(cashier|sales|retail|clerk|secretary|office|receptionist|"
            r"telemarketer|customer service|bank teller|broker)"
        ),
        "Sales / Office",
    ),
    (
        re.compile(
            r"(server|cook|chef|janitor|cleaner|barista|waiter|waitress|food|"
            r"hairdresser|barber|childcare|home health|security guard|aide|"
            r"attendant|housekeeper|caregiver|usher|bartender)"
        ),
        "Service",
    ),
]

_ETHNICITY_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(r"(african[- ]american|black\b|afro[- ])"),
        "Black / African-American",
    ),
    (
        re.compile(
            r"(hispanic|latino|latina|mexican|puerto rican|cuban|dominican|"
            r"salvadoran|guatemalan|colombian|chicano|central american|"
            r"south american)"
        ),
        "Hispanic / Latino",
    ),
    (
        re.compile(
            r"(asian|chinese|japanese|korean|vietnamese|filipino|"
            r"indian-american|south asian|pakistani|bangladeshi|hmong|"
            r"cambodian|thai|pacific islander|hawaiian|samoan|tongan)"
        ),
        "Asian / Pacific Islander",
    ),
    (
        re.compile(
            r"(native american|navajo|cherokee|sioux|apache|hopi|lakota|pueblo|"
            r"indigenous|first nations|tribal|ute\b)"
        ),
        "Native American",
    ),
    (
        re.compile(r"(multiracial|biracial|mixed[- ]race|multi-ethnic|mixed heritage)"),
        "Multiracial / Other",
    ),
]


def income_bracket_of(persona: dict[str, Any]) -> str:
    income = persona.get("income") or 0
    if income < 25_000:
        return "Under $25K"
    if income < 50_000:
        return "$25K-$50K"
    if income < 100_000:
        return "$50K-$100K"
    if income < 150_000:
        return "$100K-$150K"
    return "$150K+"


def occupation_category_of(persona: dict[str, Any]) -> str:
    occ = (persona.get("occupation") or "").lower()
    for pat, label in _OCC_PATTERNS:
        if pat.search(occ):
            return label
    return "Professional / Technical"


def ethnicity_of(persona: dict[str, Any]) -> str:
    bg = (persona.get("culturalBackground") or "").lower()
    for pat, label in _ETHNICITY_PATTERNS:
        if pat.search(bg):
            return label
    return "White"


# ── Aggregation helpers ──


def _top_unique(strings: Iterable[str], limit: int) -> list[str]:
    counts: "OrderedDict[str, dict[str, Any]]" = OrderedDict()
    for s in strings:
        trimmed = (s or "").strip()
        if not trimmed:
            continue
        key = trimmed.lower()
        existing = counts.get(key)
        if existing:
            existing["count"] += 1
        else:
            counts[key] = {"count": 1, "original": trimmed}
    ranked = sorted(counts.values(), key=lambda v: v["count"], reverse=True)
    return [v["original"] for v in ranked[:limit]]


def _build_dimension(items: list[dict[str, Any]]) -> dict[str, Any]:
    if not items:
        return {"score": 0, "concerns": [], "benefits": []}
    total = sum(int(it["reaction"]["score"]) for it in items)
    score = round(total / len(items))
    concerns_iter = (c for it in items for c in (it["reaction"].get("concerns") or []))
    benefits_iter = (b for it in items for b in (it["reaction"].get("benefits") or []))
    return {
        "score": score,
        "concerns": _top_unique(concerns_iter, 3),
        "benefits": _top_unique(benefits_iter, 3),
    }


def _bucket_by(
    items: list[dict[str, Any]],
    buckets: tuple[str, ...],
    key_fn: Callable[[dict[str, Any]], str],
) -> dict[str, dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = {b: [] for b in buckets}
    for it in items:
        k = key_fn(it)
        if k in grouped:
            grouped[k].append(it)
    return {b: _build_dimension(grouped[b]) for b in buckets}


def _pick_verbatims(items: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    with_quote = [
        it for it in items
        if it["reaction"].get("quote") and not it["reaction"].get("error")
    ]
    if not with_quote:
        return []

    sorted_items = sorted(with_quote, key=lambda it: it["reaction"]["score"])
    step = max(1, len(sorted_items) // limit)
    picked: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for i in range(0, len(sorted_items), step):
        if len(picked) >= limit:
            break
        it = sorted_items[i]
        if it["agent"]["id"] not in seen_ids:
            picked.append(it)
            seen_ids.add(it["agent"]["id"])
    for it in sorted_items:
        if len(picked) >= limit:
            break
        if it["agent"]["id"] not in seen_ids:
            picked.append(it)
            seen_ids.add(it["agent"]["id"])

    return [
        {
            "name": it["agent"]["name"],
            "age": it["agent"]["age"],
            "gender": it["agent"]["gender"],
            "maritalStatus": it["agent"]["maritalStatus"],
            "occupation": it["agent"]["occupation"],
            "state": it["agent"]["state"],
            "sentiment": it["reaction"]["score"],
            "quote": it["reaction"]["quote"],
        }
        for it in picked
    ]


def _describe_bucket_ranking(
    items: list[dict[str, Any]],
    label: str,
    key_fn: Callable[[dict[str, Any]], str],
    pick_highest: bool,
) -> str:
    groups: dict[str, dict[str, float]] = {}
    for it in items:
        k = key_fn(it)
        g = groups.setdefault(k, {"sum": 0.0, "count": 0})
        g["sum"] += float(it["reaction"]["score"])
        g["count"] += 1
    ranked = [
        {"key": k, "avg": g["sum"] / g["count"], "count": g["count"]}
        for k, g in groups.items() if g["count"] > 0
    ]
    ranked.sort(key=lambda r: r["avg"], reverse=pick_highest)
    top = ranked[:2]
    if not top:
        return ""
    return "; ".join(
        f"{label}: {r['key']} (avg {'+' if r['avg'] >= 0 else ''}{round(r['avg'])}, n={int(r['count'])})"
        for r in top
    )


# ── Public entry point ──


def aggregate(
    pitch: str,
    agents: list[dict[str, Any]],
    reactions: list[dict[str, Any]],
) -> dict[str, Any]:
    by_id = {a["id"]: a for a in agents}
    items: list[dict[str, Any]] = []
    for r in reactions:
        agent = by_id.get(r.get("agentId"))
        if agent is not None:
            items.append({"agent": agent, "reaction": r})

    if items:
        overall_score = round(sum(it["reaction"]["score"] for it in items) / len(items))
    else:
        overall_score = 0

    positive = sum(1 for it in items if it["reaction"]["score"] >= 20)
    negative = sum(1 for it in items if it["reaction"]["score"] <= -20)
    neutral = len(items) - positive - negative

    winners_edu = _describe_bucket_ranking(items, "education", lambda it: it["agent"]["education"], True)
    winners_reg = _describe_bucket_ranking(items, "region", lambda it: it["agent"]["region"], True)
    losers_edu = _describe_bucket_ranking(items, "education", lambda it: it["agent"]["education"], False)
    losers_reg = _describe_bucket_ranking(items, "region", lambda it: it["agent"]["region"], False)

    if overall_score >= 25:
        stance = "broadly favorable"
    elif overall_score >= 5:
        stance = "cautiously supportive"
    elif overall_score > -5:
        stance = "mixed"
    elif overall_score > -25:
        stance = "skeptical"
    else:
        stance = "broadly negative"

    sign = "+" if overall_score >= 0 else ""
    summary = (
        f"Across {len(items):,} simulated personas, response was {stance} "
        f"(avg {sign}{overall_score}). {positive} supported, {neutral} were neutral, {negative} opposed."
    )

    if overall_score >= 30:
        tagline = "Strong support across the simulated US population."
    elif overall_score >= 5:
        tagline = "Moderate, qualified support with notable concerns."
    elif overall_score > -5:
        tagline = "A polarized, near-evenly-split reaction."
    elif overall_score > -30:
        tagline = "Significant resistance with limited pockets of support."
    else:
        tagline = "Widespread opposition across most demographic segments."

    if positive > negative:
        key_takeaway = (
            f"Lean into the segments most aligned ({winners_edu or winners_reg}). "
            "Address the concerns from the resistant cohorts before broadening the message."
        )
    elif negative > positive:
        key_takeaway = (
            f"Reframe for the resistant cohorts ({losers_edu or losers_reg}). "
            "The current framing is not landing — surface tangible, near-term value to widen appeal."
        )
    else:
        key_takeaway = (
            "Audience is split — sharpen the value proposition and tailor versions "
            "to the most divided demographic axes before scaling."
        )

    def _join(a: str, b: str, fallback: str) -> str:
        if a and b:
            return f"{a}; {b}"
        return a or b or fallback

    return {
        "pitch": pitch,
        "tagline": tagline,
        "category": "Per-Agent Simulation",
        "synthesis": {
            "overallScore": overall_score,
            "summary": summary,
            "keyTakeaway": key_takeaway,
            "winners": _join(winners_edu, winners_reg, "No standout supportive segments detected."),
            "losers": _join(losers_edu, losers_reg, "No standout opposing segments detected."),
        },
        "ageGroup": _bucket_by(items, AGE_BUCKETS, lambda it: it["agent"]["ageGroup"]),
        "education": _bucket_by(items, EDUCATION_BUCKETS, lambda it: it["agent"]["education"]),
        "region": _bucket_by(items, REGION_BUCKETS, lambda it: it["agent"]["region"]),
        "gender": _bucket_by(items, GENDER_BUCKETS, lambda it: it["agent"]["gender"]),
        "maritalStatus": _bucket_by(items, MARITAL_BUCKETS, lambda it: it["agent"]["maritalStatus"]),
        "income": _bucket_by(items, INCOME_BUCKETS, lambda it: income_bracket_of(it["agent"])),
        "occupationCategory": _bucket_by(items, OCCUPATION_BUCKETS, lambda it: occupation_category_of(it["agent"])),
        "ethnicity": _bucket_by(items, ETHNICITY_BUCKETS, lambda it: ethnicity_of(it["agent"])),
        "verbatims": _pick_verbatims(items, 12),
    }
