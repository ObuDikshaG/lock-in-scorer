"""Input validation and normalisation for architecture payloads."""
import re

from .scoring import ATTRIBUTES, CATEGORIES, PROVIDERS, check_attributes, load_catalog, normalize

MAX_SERVICES = 60
MAX_NAME = 80
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


class ValidationError(Exception):
    def __init__(self, errors):
        super().__init__("; ".join(errors))
        self.errors = errors


def _text(value):
    if not isinstance(value, str):
        return ""
    return re.sub(r"\s+", " ", _CONTROL.sub(" ", value)).strip()


def parse_architecture(payload):
    """Validate a payload and return {"name", "provider", "services"}; raise ValidationError otherwise."""
    if not isinstance(payload, dict):
        raise ValidationError(["Request body must be a JSON object."])
    errors = []
    catalog = load_catalog()

    name = _text(payload.get("name"))
    if not name:
        errors.append("Application name is required.")
    elif len(name) > MAX_NAME:
        errors.append(f"Application name must be at most {MAX_NAME} characters.")

    provider = payload.get("provider") or "Other"
    if provider not in PROVIDERS:
        errors.append(f"Provider must be one of: {', '.join(PROVIDERS)}.")

    raw = payload.get("services")
    cleaned, seen = [], set()
    if not isinstance(raw, list) or not raw:
        errors.append("Add at least one service.")
    elif len(raw) > MAX_SERVICES:
        errors.append(f"At most {MAX_SERVICES} services are allowed.")
    else:
        for i, item in enumerate(raw, 1):
            prefix = f"Service #{i}: "
            if not isinstance(item, dict):
                errors.append(prefix + "must be an object.")
                continue
            if item.get("service_id") is not None:
                sid = item["service_id"]
                if not isinstance(sid, str) or sid not in catalog["by_id"]:
                    errors.append(prefix + "unknown service_id.")
                    continue
                key, entry = ("id", sid), {"service_id": sid}
            else:
                sname = _text(item.get("name"))
                if not sname or len(sname) > MAX_NAME:
                    errors.append(prefix + f"name is required (max {MAX_NAME} characters).")
                    continue
                category = item.get("category") or "other"
                if category not in CATEGORIES:
                    errors.append(prefix + f"category must be one of: {', '.join(CATEGORIES)}.")
                    continue
                attrs = item.get("attributes") or None
                if attrs is not None:
                    if not isinstance(attrs, dict):
                        errors.append(prefix + "attributes must be an object.")
                        continue
                    try:
                        check_attributes(attrs)
                    except ValueError as exc:
                        errors.append(prefix + f"declare all six attributes or none ({exc}).")
                        continue
                key, entry = ("custom", normalize(sname), category), {"name": sname, "category": category, "attributes": attrs}
            if key not in seen:
                seen.add(key)
                cleaned.append(entry)
    if errors:
        raise ValidationError(errors)
    return {"name": name, "provider": provider, "services": cleaned}
