"""Real local CRUD workflows in disposable data; no account or service outside this run."""

from contextlib import contextmanager
from pathlib import Path
import json, os, socket, subprocess, sys, time

from playwright.sync_api import sync_playwright, expect

expect.set_options(timeout=60000)

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(
    os.environ.get("HELPDESK_BROWSER_OUTPUT", ROOT / "verification-browser")
).resolve()
OUT.mkdir(parents=True, exist_ok=False)
DATA = OUT / "data"
DATA.mkdir()
env = {**os.environ, "HELPDESK_DATA_DIR": str(DATA), "PYTHONIOENCODING": "utf-8"}
flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
checks = []


@contextmanager
def check(name):
    try:
        yield
        checks.append({"name": name, "passed": True})
    except Exception as error:
        checks.append({"name": name, "passed": False, "error": str(error)})
        if "page" in globals():
            try:
                page.screenshot(path=str(OUT / "failure.png"), full_page=True)
                (OUT / "failure-context.json").write_text(
                    json.dumps({"url": page.url, "scriptErrors": errors}, indent=2),
                    encoding="utf-8",
                )
            except Exception:
                pass
        raise
    finally:
        (OUT / "results.json").write_text(
            json.dumps(
                {
                    "passed": all(item["passed"] for item in checks),
                    "total": len(checks),
                    "checks": checks,
                },
                indent=2,
            ),
            encoding="utf-8",
        )


def screenshot(page, name):
    page.evaluate("window.scrollTo(0,0)")
    page.evaluate(
        "()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))"
    )
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1"), (
        "Horizontal page overflow"
    )
    page.screenshot(path=str(OUT / name), full_page=True)


def api_ok(response):
    assert response.ok, (response.status, response.text())
    return response.json()


with (OUT / "setup.log").open("w", encoding="utf-8") as log:
    setup = subprocess.run(
        [sys.executable, "-m", "app.setup", "demo", "--acknowledge-local-only"],
        cwd=ROOT,
        env=env,
        stdout=log,
        stderr=subprocess.STDOUT,
        creationflags=flags,
    )
assert setup.returncode == 0, (OUT / "setup.log").read_text()
with socket.socket() as sock:
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
base = f"http://127.0.0.1:{port}"
server_log = (OUT / "server.log").open("w", encoding="utf-8")
server = subprocess.Popen(
    [
        sys.executable,
        "-m",
        "uvicorn",
        "app.main:app",
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
    ],
    cwd=ROOT,
    env=env,
    stdout=server_log,
    stderr=subprocess.STDOUT,
    creationflags=flags,
)
try:
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=True, executable_path=os.environ.get("ASTRA_BROWSER_EXECUTABLE")
        )
        context = browser.new_context(
            base_url=base,
            viewport={"width": 1440, "height": 1000},
            accept_downloads=True,
        )
        page = context.new_page()
        page.set_default_timeout(60000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("dialog", lambda dialog: dialog.accept())
        deadline = time.monotonic() + 180
        while True:
            try:
                response = context.request.get(base + "/", timeout=10000)
                if response.ok:
                    break
            except Exception:
                pass
            if server.poll() is not None or time.monotonic() > deadline:
                raise RuntimeError(
                    "Disposable server did not start; inspect server.log"
                )
            time.sleep(0.5)
        with check("home has labeled empty login fields and navigation"):
            page.goto("/")
            expect(page.get_by_label("Email", exact=True)).to_have_value("")
            expect(page.get_by_label("Password", exact=True)).to_have_value("")
            screenshot(page, "01-home-desktop.png")
        with check("administrator signs in through the interface"):
            page.get_by_label("Email", exact=True).fill("admin@example.com")
            page.get_by_label("Password", exact=True).fill("changeme123")
            page.get_by_role("button", name="Sign In", exact=True).click()
            page.wait_for_url("**/admin")
            expect(page.locator("#resource-title")).to_have_text("New customer")
        with check("customer create edit and literal hostile text"):
            page.locator("#resource-form [name=name]").fill(
                "Browser <img src=x onerror=alert(1)> learner"
            )
            page.locator("#resource-form [name=email]").fill("browser@example.invalid")
            page.locator("#resource-form [name=notes]").fill("First note\nSecond line")
            page.get_by_role("button", name="Save record", exact=True).click()
            expect(page.locator("#admin-flash")).to_contain_text("Saved.")
            expect(page.locator("#resource-title")).to_contain_text("Edit customer")
            assert page.locator("#resource-list img").count() == 0
            screenshot(page, "02-customer-editor.png")
            page.locator("#resource-form [name=name]").fill("Browser learner updated")
            page.get_by_role("button", name="Save record", exact=True).click()
            expect(page.locator("#resource-list")).to_contain_text(
                "Browser learner updated"
            )
        customer = api_ok(
            context.request.get("/manage/customers?search=browser%40example.invalid")
        )["items"][0]
        with check(
            "stale administration edit retains draft and supports explicit review"
        ):
            page.locator("#resource-form [name=notes]").fill("Retained local draft")
            body = {
                key: customer[key]
                for key in ["name", "email", "phone", "company", "notes"]
            }
            body["notes"] = "Concurrent accepted edit"
            api_ok(
                context.request.put(
                    f"/manage/customers/{customer['id']}",
                    data=body,
                    headers={"If-Match": str(customer["version"])},
                )
            )
            page.get_by_role("button", name="Save record", exact=True).click()
            expect(page.locator("#admin-flash")).to_contain_text("changed since")
            expect(page.locator("#resource-form [name=notes]")).to_have_value(
                "Retained local draft"
            )
            page.get_by_role(
                "button", name="Review latest while keeping draft", exact=True
            ).click()
            expect(page.locator("#resource-latest")).to_contain_text(
                "Concurrent accepted edit"
            )
            screenshot(page, "03-conflict-review.png")
            page.locator("#resource-accept").click()
            page.get_by_role("button", name="Save record", exact=True).click()
            expect(page.locator("#admin-flash")).to_contain_text("Saved.")
        with check("all seven administration forms open with labeled inputs"):
            for kind in [
                "teams",
                "channels",
                "slas",
                "business-hours",
                "automations",
                "canned-replies",
                "customers",
            ]:
                page.get_by_label("Manage", exact=True).select_option(kind)
                expect(page.locator("#resource-fields label").first).to_be_visible()
                assert (
                    page.locator(
                        "#resource-fields input,#resource-fields select,#resource-fields textarea"
                    ).count()
                    > 0
                )
            screenshot(page, "04-administration-desktop.png")
        with check("canned reply CRUD through the interface"):
            page.get_by_label("Manage", exact=True).select_option("canned-replies")
            page.get_by_label("Title", exact=True).fill("Browser greeting")
            page.get_by_label("Reply template", exact=True).fill(
                "Hello {{ customer_name }}"
            )
            refresh_checks = []

            def check_busy_refresh(route):
                # The record has been accepted, but follow-up reads still run.
                # Actions must remain visibly disabled instead of silently ignoring clicks.
                assert page.locator("#resource-delete").is_disabled()
                assert page.locator("#resource-kind").is_disabled()
                assert page.get_by_label("Title", exact=True).is_disabled()
                refresh_checks.append(True)
                route.continue_()

            page.route("**/data/bootstrap", check_busy_refresh)
            page.get_by_role("button", name="Save record", exact=True).click()
            expect(page.locator("#resource-title")).to_contain_text("Edit canned reply")
            expect(page.locator("#resource-delete")).to_be_enabled()
            assert refresh_checks == [True]
            page.unroute("**/data/bootstrap", check_busy_refresh)
            page.get_by_role("button", name="Delete record", exact=True).click()
            expect(page.locator("#admin-flash")).to_have_text("Record deleted.")
        with check("staff creates a ticket for a selected customer"):
            page.get_by_role("link", name="Staff workspace", exact=True).click()
            expect(page.locator("#ticket-title")).to_contain_text("#1000")
            page.locator("#staff-create-panel summary").click()
            page.locator("#create-requester").select_option(str(customer["id"]))
            page.locator("#staff-create-form [name=subject]").fill(
                "Browser CRUD ticket"
            )
            page.locator("#staff-create-form [name=body]").fill(
                "An initial request for browser verification."
            )
            page.locator("#staff-create-form button[type=submit]").click()
            expect(page.locator("#workspace-flash")).to_contain_text(
                "Submitted ticket #"
            )
            page.locator("#ticket-list button").filter(
                has_text="Browser CRUD ticket"
            ).click()
            expect(page.locator("#ticket-title")).to_contain_text("Browser CRUD ticket")
            page.locator("#staff-create-panel summary").click()
        ticket = api_ok(context.request.get("/tickets?search=Browser%20CRUD%20ticket"))[
            "items"
        ][0]
        with check("staff edits subject and status then sends a public reply"):
            page.locator("#ticket-update-form [name=subject]").fill(
                "Browser CRUD ticket edited"
            )
            page.locator("#ticket-update-form [name=status]").select_option("pending")
            page.locator("#ticket-update-form button[type=submit]").click()
            expect(page.locator("#ticket-title")).to_contain_text(
                "Browser CRUD ticket edited"
            )
            page.locator("#reply-form [name=body]").fill(
                "A public answer with <b>literal markup</b>."
            )
            page.locator("#reply-form button[type=submit]").click()
            expect(page.locator("#ticket-messages")).to_contain_text(
                "A public answer with <b>literal markup</b>."
            )
            expect(page.locator("#reply-form [name=body]")).to_have_value("")
            screenshot(page, "05-staff-desktop.png")
        with check("staff uploads a private attachment and downloads exact bytes"):
            page.locator("#note-form [name=body]").fill("Private browser attachment")
            page.locator("#note-form [name=files]").set_input_files(
                {
                    "name": "browser-proof.txt",
                    "mimeType": "text/plain",
                    "buffer": b"Exact browser proof bytes",
                }
            )
            page.locator("#note-form button[type=submit]").click()
            expect(page.locator("#ticket-messages")).to_contain_text(
                "browser-proof.txt"
            )
            with page.expect_download() as downloading:
                page.locator("#ticket-messages a").filter(
                    has_text="browser-proof.txt"
                ).click()
            download = downloading.value
            download.save_as(OUT / "download-proof.txt")
            assert (
                OUT / "download-proof.txt"
            ).read_bytes() == b"Exact browser proof bytes"
        with check("stale ticket edit preserves draft until latest-version review"):
            page.locator("#ticket-update-form [name=subject]").fill(
                "Retained stale browser draft"
            )
            latest = api_ok(context.request.get(f"/tickets/{ticket['id']}"))
            api_ok(
                context.request.patch(
                    f"/tickets/{ticket['id']}",
                    data={"priority": "urgent"},
                    headers={"If-Match": str(latest["version"])},
                )
            )
            page.locator("#ticket-update-form button[type=submit]").click()
            expect(page.locator("#workspace-flash")).to_contain_text("changed since")
            expect(page.locator("#ticket-update-form [name=subject]")).to_have_value(
                "Retained stale browser draft"
            )
            page.locator("#review-latest").click()
            expect(page.locator("#latest-review")).to_contain_text("urgent")
            page.locator("#accept-latest").click()
            page.locator("#ticket-update-form button[type=submit]").click()
            expect(page.locator("#ticket-title")).to_contain_text(
                "Retained stale browser draft"
            )
        with check("staff and administration layouts fit a narrow viewport"):
            page.set_viewport_size({"width": 390, "height": 844})
            screenshot(page, "06-staff-mobile.png")
            page.get_by_role("link", name="Administration", exact=True).click()
            expect(page.locator("#resource-title")).to_have_text("New customer")
            expect(page.locator('#resource-form [name=name]')).to_be_visible()
            expect(page.locator('#resource-page')).to_contain_text('records')
            expect(page.locator('#report-summary')).to_contain_text('Open backlog')
            screenshot(page, "07-administration-mobile.png")
        portal_context = browser.new_context(
            base_url=base, viewport={"width": 390, "height": 844}
        )
        portal = portal_context.new_page()
        portal.set_default_timeout(60000)
        portal.on("dialog", lambda dialog: dialog.accept())
        portal.on("pageerror", lambda error: errors.append(str(error)))
        with check(
            "anonymous portal submission survives an accepted response that is lost"
        ):
            portal.goto("/portal")
            expect(portal.locator("#portal-ticket-list")).to_contain_text("Sign in")
            portal.get_by_label("Your name", exact=True).fill("Browser anonymous")
            portal.get_by_label("Your email", exact=True).fill(
                "anonymous-browser@example.invalid"
            )
            portal.get_by_label("Subject", exact=True).fill(
                "Lost response browser ticket"
            )
            portal.get_by_label("How can we help?", exact=True).fill(
                "Retry this exact draft."
            )

            def lose_ack(route):
                if route.request.method == "POST":
                    route.fetch()
                    route.abort()
                else:
                    route.continue_()

            portal.route("**/portal/tickets", lose_ack)
            portal.get_by_role("button", name="Create ticket", exact=True).click()
            expect(portal.locator("#portal-flash")).to_contain_text("may have saved")
            expect(portal.get_by_label("Subject", exact=True)).to_have_value(
                "Lost response browser ticket"
            )
            operation = portal.locator("#portal-create-form").get_attribute(
                "data-operation-key"
            )
            assert operation
            portal.unroute("**/portal/tickets", lose_ack)
            portal.get_by_role("button", name="Create ticket", exact=True).click()
            expect(portal.locator("#portal-flash")).to_contain_text(
                "Submitted ticket #"
            )
            expect(portal.get_by_label("Subject", exact=True)).to_have_value("")
            records = api_ok(
                context.request.get(
                    "/tickets?search=Lost%20response%20browser%20ticket"
                )
            )
            assert records["total"] == 1
            screenshot(portal, "08-portal-mobile.png")
        with check("customer sign-in sees public history and can reply"):
            portal.locator("#portal-login-form [name=email]").fill(
                "customer@example.com"
            )
            portal.locator("#portal-login-form [name=password]").fill("changeme123")
            portal.locator("#portal-login-form button[type=submit]").click()
            expect(portal.locator("#portal-ticket-title")).to_contain_text("#1000")
            portal.locator("#portal-reply-form [name=body]").fill(
                "Customer browser follow-up"
            )
            portal.locator("#portal-reply-form button[type=submit]").click()
            expect(portal.locator("#portal-ticket-detail")).to_contain_text(
                "Customer browser follow-up"
            )
            expect(portal.locator("#portal-reply-form [name=body]")).to_have_value("")
            portal.set_viewport_size({"width": 1280, "height": 900})
            screenshot(portal, "09-portal-history.png")
        with check("ticket deletion keeps its history out of active queues"):
            latest = api_ok(context.request.get(f"/tickets/{ticket['id']}"))
            api_ok(
                context.request.delete(
                    f"/tickets/{ticket['id']}",
                    headers={"If-Match": str(latest["version"])},
                )
            )
            assert context.request.get(f"/tickets/{ticket['id']}").status == 404
            assert (
                api_ok(
                    context.request.get(
                        "/tickets?search=Retained%20stale%20browser%20draft"
                    )
                )["total"]
                == 0
            )
        with check("no uncaught browser script errors"):
            assert errors == [], errors
        browser.close()
finally:
    server.terminate()
    try:
        server.wait(timeout=20)
    except subprocess.TimeoutExpired:
        server.kill()
        server.wait(timeout=10)
    server_log.close()
print(json.dumps({"passed": True, "total": len(checks), "output": str(OUT)}))
