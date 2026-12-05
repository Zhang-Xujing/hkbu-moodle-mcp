import secrets
import sys
import time
from urllib.parse import urlencode, urlsplit

from playwright.sync_api import Error as BrowserError
from playwright.sync_api import sync_playwright

from server import CREDENTIAL_SERVICE, SITE, SITE_HOST, VAULT, MoodleError, api, token_from_callback

LAUNCH_PATH = "/admin/tool/mobile/launch.php"


def is_signed_in(page) -> bool:
    parts = urlsplit(page.url)
    if (parts.scheme, parts.netloc) != ("https", SITE_HOST):
        return False
    return parts.path.startswith("/my/") or bool(page.locator("body:not(.notloggedin) #user-menu-toggle").count())


def sign_in() -> None:
    passport = secrets.token_hex(16)
    query = urlencode({
        "service": "moodle_mobile_app",
        "passport": passport,
        "urlscheme": "moodlemobile",
    })
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=False)
        try:
            context = browser.new_context()
            page = context.new_page()
            page.goto(f"{SITE}/my/courses.php", wait_until="domcontentloaded", timeout=30000)
            print("Waiting for HKBU sign-in in the Edge window.", flush=True)
            deadline = time.monotonic() + 600
            while time.monotonic() < deadline:
                pages = context.pages
                if not pages:
                    raise MoodleError("The HKBU sign-in window was closed.")
                if any(is_signed_in(open_page) for open_page in pages):
                    break
                pages[-1].wait_for_timeout(350)
            else:
                raise MoodleError("The HKBU sign-in window timed out. Open it again to retry.")

            # Redeem the school's mobile-app handoff in the same browser session.
            launch = context.request.get(f"{SITE}{LAUNCH_PATH}?{query}", max_redirects=0, timeout=25000)
            token = token_from_callback(launch.headers.get("location", ""), passport)
            info = api("core_webservice_get_site_info", token=token)
            api("core_enrol_get_users_courses", token=token, userid=info["userid"])
            VAULT.set_password(CREDENTIAL_SERVICE, SITE_HOST, token)
        finally:
            browser.close()
    print("HKBU Moodle sign-in saved in Windows Credential Manager.", flush=True)


if __name__ == "__main__":
    try:
        sign_in()
    except MoodleError as error:
        sys.exit(str(error))
    except BrowserError:
        sys.exit("The Edge sign-in window could not complete the HKBU Moodle connection.")
