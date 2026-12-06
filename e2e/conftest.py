"""End-to-end tests: the built web app, served by the real API, driven by a real browser.

    cd frontend && npm run build
    cd ../backend && uv run --with playwright python -m playwright install chromium
    uv run --with playwright pytest ../e2e
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from playwright.sync_api import Browser, ConsoleMessage, Page, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "frontend" / "dist"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="session")
def base_url(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    if not (DIST / "index.html").exists():
        pytest.skip("build the web app first: cd frontend && npm run build")
    port = _free_port()
    data = tmp_path_factory.mktemp("e2e")
    env = {
        **os.environ,
        "STUDYFLOW_ENV": "dev",
        "STUDYFLOW_DATABASE_URL": f"sqlite:///{data / 'e2e.db'}",
        "STUDYFLOW_SECRET_KEY": "e2e-secret-key-that-is-long-enough-0123456789",
        "STUDYFLOW_STATIC_DIR": str(DIST),
        "STUDYFLOW_AI_PROVIDER": "replay",
        "STUDYFLOW_DEMO_SEED": "2026",
    }
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "--factory", "studyflow.main:create_app", "--port", str(port)],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.STDOUT,
    )
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            try:
                if httpx.get(f"{url}/healthz", timeout=1).status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.1)
        else:
            pytest.fail("the server did not start")
        yield url
    finally:
        server.terminate()
        server.wait(timeout=10)


@pytest.fixture(scope="session")
def browser() -> Iterator[Browser]:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        yield browser
        browser.close()


@pytest.fixture
def page(browser: Browser, base_url: str) -> Iterator[Page]:
    """A fresh browser context per test. Any console error or page crash fails the test."""
    context = browser.new_context(base_url=base_url, viewport={"width": 1280, "height": 860})
    page = context.new_page()
    problems: list[str] = []

    def on_console(message: ConsoleMessage) -> None:
        if message.type == "error":
            problems.append(message.text)

    page.on("console", on_console)
    page.on("pageerror", lambda error: problems.append(str(error)))
    yield page
    context.close()
    assert problems == [], f"browser errors: {problems}"
