import os
import socket
import time
from collections.abc import Iterator
from threading import Thread

import pytest
import uvicorn
from playwright.sync_api import Route, expect, sync_playwright
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

from docflow.main import create_app
from tests.synthetic import MATCH


@pytest.fixture
def server(database: URL) -> Iterator[str]:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        address = f"http://127.0.0.1:{listener.getsockname()[1]}"
        config = uvicorn.Config(create_app(database), log_level="error", access_log=False)
        httpd = uvicorn.Server(config)
        thread = Thread(target=httpd.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not httpd.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            assert httpd.started
            yield address
        finally:
            httpd.should_exit = True
            thread.join(timeout=10)


def test_browser_retries_after_lost_response_and_shows_saved_result(
    server: str,
    database: URL,
) -> None:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.environ.get("CHROMIUM_EXECUTABLE"))
        page = browser.new_page()
        _ = page.goto(server)
        attempt_url = page.url
        page.reload()
        assert page.url == attempt_url
        with page.expect_download() as sample:
            page.get_by_role("link", name="matching receipt", exact=True).click()
        sample_pdf = sample.value.path()
        page.get_by_label("Registration ID").fill("SYNTH-BROWSER")
        page.get_by_label("PDF receipt").set_input_files(
            {"name": "match.pdf", "mimeType": "application/pdf", "buffer": sample_pdf.read_bytes()}
        )
        calls: list[tuple[str, int, str]] = []

        def lose_first_response(route: Route) -> None:
            original = route.fetch()
            calls.append(
                (
                    route.request.headers["idempotency-key"],
                    original.status,
                    original.json()["id"],
                )
            )
            if len(calls) == 1:
                route.abort("connectionreset")
            else:
                route.fulfill(response=original)

        page.route("**/v1/submissions", lose_first_response)
        page.get_by_role("button", name="Check receipt").click()
        expect(page.get_by_role("alert")).to_have_text(
            "The response was lost. Retry with the same fields and PDF."
        )
        page.get_by_role("button", name="Retry upload").click()
        expect(page.get_by_role("heading", name="Receipt result")).to_be_visible()
        assert len(calls) == 2
        key, status, saved_id = calls[0]
        assert key and status == 201
        assert calls[1] == (key, 200, saved_id)
        assert page.url == f"{server}/submissions/{saved_id}"
        expect(page.get_by_role("heading", name="Checks passed")).to_be_visible()
        expect(page.get_by_text("INR 499.00", exact=True)).to_have_count(2)
        expect(page.get_by_text("000123", exact=True)).to_be_visible()
        expect(page.get_by_text(MATCH[0], exact=True)).to_have_count(2)
        expect(page.get_by_text("Payment settlement has not been verified.")).to_be_visible()

        # Exercise the template's escaping even if the evidence format expands later.
        engine = create_engine(database)
        try:
            with engine.begin() as con:
                con.execute(
                    text("""
                    UPDATE extraction_results SET evidence = jsonb_set(
                        evidence, '{reference,snippet}', to_jsonb(CAST(:excerpt AS text))
                    ) WHERE submission_id = :id
                """),
                    {"id": saved_id, "excerpt": "<script id='evidence-script'>alert(1)</script>"},
                )
            page.reload()
            expect(
                page.get_by_text("<script id='evidence-script'>alert(1)</script>")
            ).to_be_visible()
            expect(page.locator("#evidence-script")).to_have_count(0)
        finally:
            engine.dispose()
        browser.close()
