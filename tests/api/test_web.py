"""The API serves the built frontend: SPA fallback for app routes, /api untouched."""

from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from telescore.api.app import create_app
from telescore.core.config import Settings
from telescore.storage.diagrams import LocalDiagramStore
from telescore.storage.memory import InMemoryStore

INDEX = "<!doctype html><title>Telescore</title><div id=root></div>"


@pytest.fixture
def web_dir(tmp_path: Path) -> Path:
    """A minimal fake Vite build."""
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text(INDEX)
    (dist / "assets" / "index-abc123.js").write_text("console.log('app')")
    (dist / "favicon.svg").write_text("<svg/>")
    (tmp_path / "secret.txt").write_text("outside the build")
    return dist


@pytest.fixture
def web_client(settings: Settings, web_dir: Path) -> Iterator[TestClient]:
    app = create_app(
        settings=replace(settings, web_dir=web_dir),
        store=InMemoryStore(),
        diagrams=LocalDiagramStore(settings.diagrams_dir),
    )
    with TestClient(app) as client:
        yield client


@pytest.mark.parametrize("path", ["/", "/teacher", "/p/p-123abc", "/blueprint", "/demo", "/no/such/page"])
def test_app_routes_return_index(web_client: TestClient, path: str) -> None:
    res = web_client.get(path)
    assert res.status_code == 200
    assert res.text == INDEX
    assert res.headers["content-type"].startswith("text/html")
    assert res.headers["cache-control"] == "no-cache"


def test_assets_are_served_and_cached_long(web_client: TestClient) -> None:
    res = web_client.get("/assets/index-abc123.js")
    assert res.status_code == 200
    assert "console.log" in res.text
    assert "immutable" in res.headers["cache-control"]


def test_missing_asset_is_404_not_index(web_client: TestClient) -> None:
    assert web_client.get("/assets/missing.js").status_code == 404


def test_top_level_static_file(web_client: TestClient) -> None:
    res = web_client.get("/favicon.svg")
    assert res.status_code == 200
    assert res.text == "<svg/>"


def test_api_still_wins(web_client: TestClient) -> None:
    assert web_client.get("/api/health").json()["status"] == "ok"


@pytest.mark.parametrize("path", ["/api", "/api/", "/api/nope", "/api/papers/x/y/z"])
def test_unknown_api_paths_are_json_404(web_client: TestClient, path: str) -> None:
    res = web_client.get(path)
    assert res.status_code == 404
    assert res.headers["content-type"] == "application/json"


def test_cannot_read_outside_the_build(web_client: TestClient) -> None:
    res = web_client.get("/..%2Fsecret.txt")
    assert "outside the build" not in res.text


def test_api_only_when_not_built(client: TestClient) -> None:
    assert client.get("/teacher").status_code == 404
    assert client.get("/api/health").status_code == 200
