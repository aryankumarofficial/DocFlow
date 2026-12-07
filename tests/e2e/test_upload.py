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
from tests.synthetic import MATCH, pdf_bytes

REVIEW_PASSWORD = "synthetic-browser-review-password"


@pytest.fixture
def server(
    database: URL, request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> Iterator[str]:
    monkeypatch.delenv("DOCFLOW_LOCAL_REVIEW_PASSWORD", raising=False)
    if getattr(request, "param", None) is not None:
        monkeypatch.setenv("DOCFLOW_LOCAL_REVIEW_PASSWORD", request.param)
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


@pytest.mark.parametrize("server", [REVIEW_PASSWORD], indirect=True)
def test_browser_upload_to_audited_review_decision(server: str) -> None:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.environ.get("CHROMIUM_EXECUTABLE"))
        context = browser.new_context(
            http_credentials={
                "username": "demo-reviewer",
                "password": REVIEW_PASSWORD,
            }
        )
        page = context.new_page()
        page.goto(server)
        with page.expect_download() as sample:
            page.get_by_role("link", name="amount mismatch", exact=True).click()
        page.get_by_label("Registration ID").fill("SYNTH-REVIEW-BROWSER")
        page.get_by_label("PDF receipt").set_input_files(sample.value.path())
        page.get_by_role("button", name="Check receipt").click()
        expect(page.get_by_role("heading", name="Receipt result")).to_be_visible()

        page.get_by_role("link", name="Reviewer inbox").click()
        expect(page.get_by_role("heading", name="Reviewer inbox")).to_be_visible()
        page.get_by_label("Automated result").select_option("needs_review")
        page.get_by_label("Review state").select_option("pending")
        page.get_by_role("button", name="Apply filters").click()
        page.get_by_role("link", name="SYNTH-REVIEW-BROWSER").click()
        expect(page.get_by_role("heading", name="Review SYNTH-REVIEW-BROWSER")).to_be_visible()
        expect(page.get_by_text("INR 499.00", exact=True)).to_be_visible()
        expect(page.get_by_text("INR 349.00", exact=True)).to_be_visible()
        page.get_by_text("Amount paid (page 1)", exact=True).click()
        open_evidence = page.locator("details[open]")
        expect(open_evidence.get_by_text("Amount paid: INR 349.00", exact=True)).to_be_visible()

        stale_page = context.new_page()
        stale_page.goto(page.url)

        page.get_by_label("Decision", exact=True).select_option("request_replacement")
        expect(page.get_by_label("Note", exact=True)).to_have_attribute("required", "")
        page.get_by_label("Note", exact=True).fill("Please send a receipt for the full fee.")
        page.get_by_role("button", name="Save decision").click()
        expect(page.get_by_text("Current state: Replacement requested")).to_be_visible()
        history = page.get_by_role("list", name="Decisions, newest first")
        expect(history.get_by_text("Please send a receipt for the full fee.")).to_be_visible()
        expect(history.get_by_text("Previous state: Pending · Revision 1")).to_be_visible()
        expect(history.get_by_text("demo-reviewer", exact=False)).to_be_visible()
        expect(page.get_by_role("heading", name="Needs review")).to_be_visible()
        stale_page.get_by_label("Decision", exact=True).select_option("approve")
        stale_page.get_by_role("button", name="Save decision").click()
        expect(
            stale_page.get_by_role("alert").filter(has_text="Another decision was saved")
        ).to_be_visible()
        expect(stale_page.get_by_text("Current state: Replacement requested")).to_be_visible()
        stale_history = stale_page.get_by_role("list", name="Decisions, newest first")
        expect(stale_history.get_by_role("listitem")).to_have_count(1)
        browser.close()


@pytest.mark.parametrize("server", [REVIEW_PASSWORD], indirect=True)
def test_browser_shows_reused_reference_in_reviewer_desk(server: str) -> None:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.environ.get("CHROMIUM_EXECUTABLE"))
        page = browser.new_page(
            http_credentials={"username": "demo-reviewer", "password": REVIEW_PASSWORD}
        )
        reference_line = "Payment reference: BROWSER-REUSE"
        receipt = pdf_bytes((MATCH[0],), (reference_line,))
        for registration in ("SYNTH-BROWSER-OWNER", "SYNTH-BROWSER-REUSE"):
            page.goto(server)
            page.get_by_label("Registration ID").fill(registration)
            page.get_by_label("PDF receipt").set_input_files(
                {"name": "reuse.pdf", "mimeType": "application/pdf", "buffer": receipt}
            )
            page.get_by_role("button", name="Check receipt").click()
            expect(page.get_by_role("heading", name="Receipt result")).to_be_visible()
        expect(page.get_by_role("heading", name="Needs review")).to_be_visible()
        page.get_by_role("link", name="Reviewer inbox").click()
        page.get_by_label("Automated result").select_option("needs_review")
        page.get_by_role("button", name="Apply filters").click()
        page.get_by_role("link", name="SYNTH-BROWSER-REUSE").click()

        finding = "This payment reference also appears on a receipt for a different registration."
        expect(page.get_by_text(finding, exact=True)).to_be_visible()
        expect(page.get_by_text("SYNTH-BROWSER-OWNER")).to_have_count(0)
        page.get_by_text("Payment reference (page 2)", exact=True).click()
        expect(page.get_by_text(reference_line, exact=True)).to_be_visible()
        expect(page.get_by_text("Payment settlement has not been verified.")).to_be_visible()
        browser.close()


@pytest.mark.parametrize("server", [REVIEW_PASSWORD], indirect=True)
def test_browser_uploads_and_reviews_a_linked_replacement(server: str) -> None:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.environ.get("CHROMIUM_EXECUTABLE"))
        page = browser.new_page(
            http_credentials={"username": "demo-reviewer", "password": REVIEW_PASSWORD}
        )
        reference = "Payment reference: BROWSER-REPLACEMENT"
        page.goto(server)
        page.get_by_label("Registration ID").fill("SYNTH-BROWSER-REPLACEMENT")
        page.get_by_label("PDF receipt").set_input_files(
            {
                "name": "original.pdf",
                "mimeType": "application/pdf",
                "buffer": pdf_bytes(("Amount paid: INR 349.00", reference)),
            }
        )
        page.get_by_role("button", name="Check receipt").click()
        expect(page.get_by_role("heading", name="Receipt result")).to_be_visible()
        page.get_by_role("link", name="Reviewer inbox").click()
        page.get_by_role("link", name="SYNTH-BROWSER-REPLACEMENT", exact=True).click()
        expect(page.get_by_role("heading", name="Needs review")).to_be_visible()
        original_url = page.url
        expect(page.get_by_role("button", name="Upload replacement")).to_have_count(0)

        page.get_by_label("Decision", exact=True).select_option("request_replacement")
        page.get_by_label("Note", exact=True).fill("Please upload a receipt for the full fee.")
        page.get_by_role("button", name="Save decision").click()
        page.get_by_label("Replacement PDF receipt").set_input_files(
            {
                "name": "corrected.pdf",
                "mimeType": "application/pdf",
                "buffer": pdf_bytes((MATCH[0],), (reference,)),
            }
        )

        calls: list[tuple[str, int, str]] = []

        def lose_first_response(route: Route) -> None:
            response = route.fetch()
            calls.append(
                (route.request.headers["idempotency-key"], response.status, response.json()["id"])
            )
            if len(calls) == 1:
                route.abort("connectionreset")
            else:
                route.fulfill(response=response)

        page.route("**/replacements", lose_first_response)
        page.get_by_role("button", name="Upload replacement").click()
        expect(page.get_by_role("alert").filter(has_text="Retry with the same PDF")).to_be_visible()
        page.get_by_role("button", name="Upload replacement").click()
        expect(page.get_by_role("heading", name="Checks passed")).to_be_visible()
        key, _, replacement_id = calls[0]
        assert calls == [(key, 201, replacement_id), (key, 200, replacement_id)]
        replacement_url = f"{server}/review/{replacement_id}"
        assert page.url == replacement_url
        expect(page.get_by_text("Current state: Pending")).to_be_visible()
        expect(page.get_by_text("No decisions recorded.")).to_be_visible()
        page.get_by_text("Payment reference (page 2)", exact=True).click()
        expect(page.get_by_text(reference, exact=True)).to_be_visible()

        page.get_by_label("Decision", exact=True).select_option("approve")
        page.get_by_role("button", name="Save decision").click()
        expect(page.get_by_text("Current state: Approved")).to_be_visible()
        page.get_by_role("link", name="Original attempt").click()
        assert page.url == original_url
        expect(page.get_by_role("heading", name="Needs review")).to_be_visible()
        expect(page.get_by_text("Current state: Replacement requested")).to_be_visible()
        expect(page.get_by_text("Please upload a receipt for the full fee.")).to_be_visible()
        expect(page.get_by_role("button", name="Upload replacement")).to_have_count(0)
        page.get_by_role("link", name="Replacement for revision 1").click()
        assert page.url == replacement_url
        expect(page.get_by_text("Current state: Approved")).to_be_visible()
        browser.close()
