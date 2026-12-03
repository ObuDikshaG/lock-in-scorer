"""Deterministic vendor lock-in scoring engine.

Method (see the /methodology page and README):

1. Every service is described by six ordinal attributes, one per risk factor.
   Each attribute choice maps to a fixed level: 0.0 (low lock-in), 0.5 or 1.0 (high).
2. Service score  S = sum over factors of ( weight_f * level_f * 100 )         -> 0..100
3. Architecture score  A = sum( c_i * S_i ) / sum( c_i ), where c_i is the weight of
   service i's category (data-bearing categories count more).                    -> 0..100
4. Services without known characteristics are NEVER scored. They are listed for
   manual assessment, and a best/worst-case range is reported instead.

No randomness, no network access, no hidden inputs: the same input always gives the same output.
The cloud provider the user picks is descriptive metadata only and does not change the score.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

METHODOLOGY_VERSION = "1.0"
DATA_FILE = Path(__file__).resolve().parent / "data" / "services.json"

PROVIDERS = [
    "Microsoft Azure",
    "Amazon Web Services",
    "Google Cloud",
    "Multi-cloud",
    "On-premises / self-hosted",
    "Other",
]

# Weights sum to 1.0. Vendor dependency and runtime portability describe the *structural*
# dependency, so they carry 0.20; the other four factors carry 0.15 each.
FACTORS = [
    {
        "key": "vendor_dependency",
        "label": "Vendor-specific dependency",
        "weight": 0.20,
        "attribute": "vendor_availability",
        "question": "How many vendors offer this service or a compatible API?",
        "options": [
            {"value": "multi_vendor", "label": "Many vendors, or self-hostable", "level": 0.0},
            {"value": "limited", "label": "A few vendors or partial compatibility", "level": 0.5},
            {"value": "single_vendor", "label": "A single vendor only", "level": 1.0},
        ],
        "mitigation": "Prefer services, or compatible APIs, that several vendors offer, and document an equivalent at another vendor.",
    },
    {
        "key": "portability",
        "label": "Portability",
        "weight": 0.20,
        "attribute": "runtime_portability",
        "question": "Can the workload or service run unchanged outside this vendor?",
        "options": [
            {"value": "portable", "label": "Runs unchanged elsewhere", "level": 0.0},
            {"value": "adaptation", "label": "Needs configuration or code changes elsewhere", "level": 0.5},
            {"value": "bound", "label": "Cannot run outside the vendor", "level": 1.0},
        ],
        "mitigation": "Package workloads in containers or use open-source runtimes that can also run outside this vendor.",
    },
    {
        "key": "alternatives",
        "label": "Availability of alternatives",
        "weight": 0.15,
        "attribute": "alternatives_availability",
        "question": "How many mature, comparable alternatives exist?",
        "options": [
            {"value": "many", "label": "Many mature alternatives", "level": 0.0},
            {"value": "some", "label": "Some alternatives with feature gaps", "level": 0.5},
            {"value": "few", "label": "Few or no comparable alternatives", "level": 1.0},
        ],
        "mitigation": "Identify and prototype at least one alternative, and keep the alternatives list reviewed.",
    },
    {
        "key": "data_portability",
        "label": "Data portability",
        "weight": 0.15,
        "attribute": "data_portability",
        "question": "How easily can your data be taken out in usable form?",
        "options": [
            {"value": "open_format", "label": "Open formats or standard protocols", "level": 0.0},
            {"value": "export_tools", "label": "Export needs vendor tooling or conversion", "level": 0.5},
            {"value": "restricted", "label": "Proprietary format or limited export", "level": 1.0},
        ],
        "mitigation": "Schedule regular exports in open formats (SQL dumps, CSV/Parquet, plain objects) and test restoring them elsewhere.",
    },
    {
        "key": "migration_complexity",
        "label": "Migration complexity",
        "weight": 0.15,
        "attribute": "migration_effort",
        "question": "How much work is a migration to an alternative?",
        "options": [
            {"value": "low", "label": "Low effort", "level": 0.0},
            {"value": "moderate", "label": "Moderate effort", "level": 0.5},
            {"value": "high", "label": "High effort (redesign or rewrite)", "level": 1.0},
        ],
        "mitigation": "Isolate the service behind an interface or adapter, and keep infrastructure as code to shrink migration effort.",
    },
    {
        "key": "proprietary_api",
        "label": "Proprietary API dependency",
        "weight": 0.15,
        "attribute": "api_openness",
        "question": "How proprietary is the API your code calls?",
        "options": [
            {"value": "standard", "label": "Open standard or protocol", "level": 0.0},
            {"value": "mixed", "label": "Standard core with proprietary extensions", "level": 0.5},
            {"value": "proprietary", "label": "Proprietary API or SDK", "level": 1.0},
        ],
        "mitigation": "Wrap vendor SDK calls in an internal abstraction layer, or adopt an open or compatible API.",
    },
]
MITIGATION = {f["key"]: f["mitigation"] for f in FACTORS}
ATTRIBUTES = {f["attribute"]: {o["value"]: o for o in f["options"]} for f in FACTORS}

# Category weights: data-bearing and identity services are costlier to move ("data gravity"),
# observability and networking are usually easier to swap.
CATEGORIES = {
    "database": {"label": "Database", "weight": 1.5},
    "storage": {"label": "Storage", "weight": 1.25},
    "authentication": {"label": "Authentication", "weight": 1.25},
    "compute": {"label": "Compute", "weight": 1.0},
    "messaging": {"label": "Messaging", "weight": 1.0},
    "networking": {"label": "Networking", "weight": 0.75},
    "monitoring": {"label": "Monitoring", "weight": 0.5},
    "other": {"label": "Other", "weight": 1.0},
}

BANDS = [
    {"name": "Low", "range": "0-30", "max": 30},
    {"name": "Medium", "range": "31-60", "max": 60},
    {"name": "High", "range": "61-100", "max": 100},
]


def normalize(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(text).lower())


def classify(score):
    """0-30 Low, 31-60 Medium, 61-100 High. The score is rounded half-up to a whole number first."""
    if score is None:
        return "Not assessable"
    rounded = int(score + 0.5)
    if rounded <= 30:
        return "Low"
    if rounded <= 60:
        return "Medium"
    return "High"


@lru_cache(maxsize=1)
def load_catalog():
    with open(DATA_FILE, encoding="utf-8") as fh:
        raw = json.load(fh)
    services = raw["services"]
    by_id = {s["id"]: s for s in services}
    by_name = {}
    for s in services:
        for n in [s["name"], *s.get("aliases", [])]:
            by_name.setdefault(normalize(n), s)
    return {"meta": raw.get("meta", {}), "services": services, "by_id": by_id, "by_name": by_name}


def check_attributes(attributes):
    """Raise ValueError unless all six attributes are present with allowed values."""
    problems = []
    for f in FACTORS:
        value = attributes.get(f["attribute"])
        if value not in ATTRIBUTES[f["attribute"]]:
            problems.append(f"'{f['attribute']}' must be one of {list(ATTRIBUTES[f['attribute']])}")
    extra = set(attributes) - set(ATTRIBUTES)
    if extra:
        problems.append(f"unknown attribute(s): {sorted(extra)}")
    if problems:
        raise ValueError("; ".join(problems))


def score_attributes(attributes):
    """Return (score 0-100, per-factor details) for one service."""
    check_attributes(attributes)
    total, details = 0.0, []
    for f in FACTORS:
        value = attributes[f["attribute"]]
        option = ATTRIBUTES[f["attribute"]][value]
        points = f["weight"] * option["level"] * 100
        total += points
        details.append({
            "key": f["key"], "label": f["label"], "weight": f["weight"],
            "choice": value, "choice_label": option["label"], "level": option["level"],
            "points": round(points, 2), "max_points": round(f["weight"] * 100, 2),
        })
    return total, details


@lru_cache(maxsize=1)
def catalog_scores():
    return {s["id"]: score_attributes(s["attributes"])[0] for s in load_catalog()["services"]}


def _explain(name, score, details):
    drivers = sorted((d for d in details if d["level"] > 0), key=lambda d: -d["points"])
    head = f"{name} scores {score:.0f}/100 ({classify(score)} risk)."
    if not drivers:
        return head + " No factor was rated above low."
    parts = [f"{d['label']} ({d['choice_label'].lower()}, +{d['points']:.1f} pts)" for d in drivers[:2]]
    return head + " Largest contributors: " + "; ".join(parts) + "."


def _resolve(item, catalog):
    """Turn a validated input item into a rated service dict, or None if it cannot be rated."""
    if "service_id" in item:
        svc = catalog["by_id"][item["service_id"]]
        return {"id": svc["id"], "name": svc["name"], "provider": svc["provider"], "category": svc["category"],
                "attributes": svc["attributes"], "source": "catalog", "basis": svc["basis"]}
    if item.get("attributes"):
        return {"id": None, "name": item["name"], "provider": "Custom", "category": item["category"],
                "attributes": item["attributes"], "source": "user_declared",
                "basis": "Characteristics declared by the user; not verified by the tool."}
    svc = catalog["by_name"].get(normalize(item["name"]))
    if svc:
        return {"id": svc["id"], "name": svc["name"], "provider": svc["provider"], "category": svc["category"],
                "attributes": svc["attributes"], "source": "catalog", "basis": svc["basis"]}
    return None


def assess(arch):
    """Score a validated architecture dict (see validation.parse_architecture)."""
    catalog = load_catalog()
    rated, unassessed = [], []
    for item in arch["services"]:
        entry = _resolve(item, catalog)
        if entry is None:
            unassessed.append({
                "name": item["name"], "category": item.get("category", "other"),
                "reason": "Not in the service catalog and no characteristics were declared. Assess it manually; it is excluded from the score.",
            })
        else:
            rated.append(entry)

    total_weight = sum(CATEGORIES[s["category"]]["weight"] for s in rated)
    weighted_sum = 0.0
    for s in rated:
        score, details = score_attributes(s["attributes"])
        s["score"] = score
        s["classification"] = classify(score)
        s["factors"] = details
        s["explanation"] = _explain(s["name"], score, details)
        s["category_weight"] = CATEGORIES[s["category"]]["weight"]
        share = s["category_weight"] / total_weight
        s["share_percent"] = share * 100
        s["contribution"] = share * score
        weighted_sum += s["category_weight"] * score

    overall = (weighted_sum / total_weight) if rated else None

    factor_breakdown = []
    for i, f in enumerate(FACTORS):
        avg = (sum(s["category_weight"] * s["factors"][i]["level"] for s in rated) / total_weight * 100) if rated else None
        factor_breakdown.append({
            "key": f["key"], "label": f["label"], "weight": f["weight"], "average_score": avg,
            "contribution": None if avg is None else f["weight"] * avg, "max_contribution": f["weight"] * 100,
        })

    category_breakdown = []
    for key, meta in CATEGORIES.items():
        members = [s for s in rated if s["category"] == key]
        if members:
            category_breakdown.append({
                "category": key, "label": meta["label"], "weight": meta["weight"], "count": len(members),
                "average_score": sum(s["score"] for s in members) / len(members),
                "contribution": sum(s["contribution"] for s in members),
            })

    score_range = None
    if rated and unassessed:
        unknown_weight = sum(CATEGORIES[u["category"]]["weight"] for u in unassessed)
        denom = total_weight + unknown_weight
        score_range = {"min": weighted_sum / denom, "max": (weighted_sum + 100 * unknown_weight) / denom}

    n_total = len(rated) + len(unassessed)
    result = {
        "application": arch["name"], "provider": arch["provider"], "methodology_version": METHODOLOGY_VERSION,
        "overall": {
            "score": overall, "classification": classify(overall),
            "coverage": {"rated": len(rated), "total": n_total, "percent": round(100 * len(rated) / n_total) if n_total else 0},
            "range_if_unassessed": score_range,
        },
        "services": sorted(rated, key=lambda s: -s["contribution"]),
        "unassessed": unassessed,
        "factor_breakdown": factor_breakdown,
        "category_breakdown": category_breakdown,
    }
    result["recommendations"] = _recommendations(result)
    return _round(result)


def _recommendations(result):
    recs = []
    services, unassessed = result["services"], result["unassessed"]
    if not services:
        recs.append({"priority": "info", "title": "Nothing could be scored",
                     "detail": "Pick services from the catalog or declare the characteristics of custom services to receive a score."})
    if unassessed:
        names = ", ".join(u["name"] for u in unassessed)
        recs.append({"priority": "medium", "title": f"Assess {len(unassessed)} service(s) manually",
                     "detail": f"{names} could not be rated automatically. Rate them with the six factors in the methodology and re-run the assessment; "
                               "the score range above shows the best and worst case."})
    used_ids = {s["id"] for s in services if s["id"]}
    scores = catalog_scores()
    catalog = load_catalog()
    for s in [x for x in services if x["classification"] == "High"][:3]:
        drivers = sorted((f for f in s["factors"] if f["level"] > 0), key=lambda f: -f["points"])[:2]
        detail = " ".join(MITIGATION[d["key"]] for d in drivers)
        options = [c["name"] for c in sorted(catalog["services"], key=lambda c: (scores[c["id"]], c["name"]))
                   if c["category"] == s["category"] and c["id"] not in used_ids and scores[c["id"]] <= 30][:3]
        if options and s["category"] != "other":
            detail += " Lower-lock-in options in the catalog for this category: " + ", ".join(options) + "."
        recs.append({"priority": "high", "title": f"Reduce dependency on {s['name']}", "detail": detail})
    for s in [x for x in services if x["classification"] == "Medium"][:2]:
        top = max(s["factors"], key=lambda f: f["points"])
        recs.append({"priority": "medium", "title": f"Keep an exit path for {s['name']}",
                     "detail": f"Its largest contributor is {top['label'].lower()}. " + MITIGATION[top["key"]]})
    data_services = [s for s in services if s["category"] in ("database", "storage")]
    if data_services and sum(s["score"] for s in data_services) / len(data_services) > 60:
        recs.append({"priority": "high", "title": "Plan a data exit strategy",
                     "detail": "Your data layer is highly locked in. Schedule regular exports in open formats and rehearse a restore outside the vendor."})
    if services and result["overall"]["classification"] == "Low" and not unassessed:
        recs.append({"priority": "info", "title": "Keep the architecture portable",
                     "detail": "No action is required now. Re-run the assessment whenever a managed service is added."})
    return recs


_EXACT = {"weight", "category_weight"}


def _round(obj):
    """Round floats for output only (calculation uses full precision)."""
    if isinstance(obj, float):
        return round(obj, 1)
    if isinstance(obj, dict):
        return {k: (v if k in _EXACT else _round(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_round(v) for v in obj]
    return obj


def compare(a, b):
    sa, sb = a["overall"]["score"], b["overall"]["score"]
    if sa is None or sb is None:
        return {"score_delta": None, "lower_risk": None,
                "summary": "At least one architecture has no scorable services, so they cannot be compared."}
    ra, rb = int(sa + 0.5), int(sb + 0.5)
    delta = round(sb - sa, 1)
    if ra == rb:
        lower, summary = "tie", f"Both architectures score {ra}/100 ({a['overall']['classification']} risk)."
    else:
        lower = "a" if ra < rb else "b"
        low, high = (a, b) if lower == "a" else (b, a)
        summary = (f"{low['application']} has lower lock-in risk: {low['overall']['score']:.0f}/100 "
                   f"({low['overall']['classification']}) versus {high['overall']['score']:.0f}/100 ({high['overall']['classification']}).")
    factors = []
    for fa, fb in zip(a["factor_breakdown"], b["factor_breakdown"]):
        factors.append({"key": fa["key"], "label": fa["label"], "a": fa["average_score"], "b": fb["average_score"],
                        "delta": round(fb["average_score"] - fa["average_score"], 1)})
    return {"score_delta": delta, "lower_risk": lower, "summary": summary, "factors": factors}


def methodology():
    """Everything the methodology page and report need, derived from the live constants."""
    return {"version": METHODOLOGY_VERSION, "factors": FACTORS, "categories": CATEGORIES, "bands": BANDS,
            "meta": load_catalog()["meta"]}
