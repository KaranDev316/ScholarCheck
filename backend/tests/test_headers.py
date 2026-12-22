"""Security and caching headers on API and website responses."""

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def _site(tmp_path: Path, app_env: str = "production") -> TestClient:
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html><div id=root></div>")
    (tmp_path / "assets" / "index-abc123.js").write_text("console.log(1)")
    settings = Settings(
        app_env=app_env,
        cors_allowed_origins=("https://example.org",),
        database_url=None,
        frontend_dist=str(tmp_path),
    )
    return TestClient(create_app(settings))


def test_api_responses_carry_security_headers(client: TestClient) -> None:
    response = client.get("/api/health")

    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    assert "strict-transport-security" not in response.headers


def test_swagger_docs_are_not_blocked_by_the_policy(client: TestClient) -> None:
    response = client.get("/api/docs")

    assert response.status_code == 200
    assert "content-security-policy" not in response.headers
    assert response.headers["x-content-type-options"] == "nosniff"


def test_production_site_sets_hsts_and_cache_rules(tmp_path: Path) -> None:
    site = _site(tmp_path)

    index = site.get("/")
    assert index.status_code == 200
    assert index.headers["cache-control"] == "no-cache"
    assert index.headers["strict-transport-security"].startswith("max-age=31536000")
    assert "script-src 'self'" in index.headers["content-security-policy"]

    asset = site.get("/assets/index-abc123.js")
    assert asset.status_code == 200
    assert asset.headers["cache-control"] == "public, max-age=31536000, immutable"

    missing = site.get("/assets/missing.js")
    assert missing.status_code == 404
    assert "immutable" not in missing.headers.get("cache-control", "")


def test_development_does_not_send_hsts(tmp_path: Path) -> None:
    site = _site(tmp_path, app_env="development")
    assert "strict-transport-security" not in site.get("/").headers
