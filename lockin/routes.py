"""HTTP routes: pages, JSON API and report download."""
from datetime import datetime, timezone

from flask import Blueprint, Response, jsonify, render_template, request
from werkzeug.exceptions import HTTPException

from . import scoring
from .validation import ValidationError, parse_architecture

bp = Blueprint("main", __name__)


def _json_body():
    data = request.get_json(silent=True)
    if data is None:
        raise ValidationError(["Send a JSON body with Content-Type: application/json."])
    return data


def _api(payload, status=200):
    resp = jsonify(payload)
    resp.status_code = status
    resp.headers["Cache-Control"] = "no-store"
    return resp


@bp.get("/")
def index():
    return render_template("index.html")


@bp.get("/methodology")
def methodology_page():
    return render_template("methodology.html", m=scoring.methodology())


@bp.get("/health")
def health():
    return _api({"status": "ok", "methodology_version": scoring.METHODOLOGY_VERSION})


@bp.get("/api/catalog")
def catalog():
    cat = scoring.load_catalog()
    return _api({
        "providers": scoring.PROVIDERS,
        "categories": {k: {"label": v["label"], "weight": v["weight"]} for k, v in scoring.CATEGORIES.items()},
        "factors": [{"key": f["key"], "label": f["label"], "attribute": f["attribute"], "question": f["question"],
                     "options": [{"value": o["value"], "label": o["label"]} for o in f["options"]]} for f in scoring.FACTORS],
        "services": [{k: s[k] for k in ("id", "name", "provider", "category", "aliases")} for s in cat["services"]],
    })


@bp.get("/api/examples")
def examples():
    import json
    from pathlib import Path
    path = Path(__file__).resolve().parent / "data" / "examples.json"
    return _api(json.loads(path.read_text(encoding="utf-8")))


@bp.post("/api/assess")
def assess():
    return _api(scoring.assess(parse_architecture(_json_body())))


@bp.post("/api/compare")
def compare():
    body = _json_body()
    if not isinstance(body, dict):
        raise ValidationError(["Request body must be a JSON object with 'a' and 'b'."])
    errors, parsed = [], {}
    for side in ("a", "b"):
        try:
            parsed[side] = parse_architecture(body.get(side))
        except ValidationError as exc:
            errors += [f"Architecture {side.upper()}: {e}" for e in exc.errors]
    if errors:
        raise ValidationError(errors)
    ra, rb = scoring.assess(parsed["a"]), scoring.assess(parsed["b"])
    return _api({"a": ra, "b": rb, "comparison": scoring.compare(ra, rb)})


@bp.post("/api/report")
def report():
    result = scoring.assess(parse_architecture(_json_body()))
    fmt = request.args.get("format", "html")
    stamp = datetime.now(timezone.utc)
    slug = "".join(c if c.isalnum() else "-" for c in result["application"].lower()).strip("-")[:40] or "assessment"
    if fmt == "json":
        resp = _api(result)
        resp.headers["Content-Disposition"] = f'attachment; filename="lock-in-{slug}.json"'
        return resp
    if fmt != "html":
        raise ValidationError(["format must be 'html' or 'json'."])
    html = render_template("report.html", r=result, m=scoring.methodology(), generated=stamp.strftime("%Y-%m-%d %H:%M UTC"))
    return Response(html, mimetype="text/html", headers={
        "Content-Disposition": f'attachment; filename="lock-in-{slug}.html"', "Cache-Control": "no-store"})


def register_error_handlers(app):
    @app.errorhandler(ValidationError)
    def on_validation(exc):
        return _api({"error": "Validation failed", "details": exc.errors}, 400)

    @app.errorhandler(HTTPException)
    def on_http(exc):
        if request.path.startswith("/api/"):
            return _api({"error": exc.name, "details": [exc.description]}, exc.code)
        return render_template("error.html", code=exc.code, name=exc.name, message=exc.description), exc.code

    @app.errorhandler(Exception)
    def on_error(exc):  # pragma: no cover - last-resort safety net
        app.logger.exception("Unhandled error")
        if request.path.startswith("/api/"):
            return _api({"error": "Internal server error", "details": []}, 500)
        return render_template("error.html", code=500, name="Internal Server Error",
                               message="Something went wrong. Please try again."), 500
