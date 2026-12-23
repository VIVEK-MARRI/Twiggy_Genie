"""Free browser smoke test for a local Twiggy instance using a disposable database.

Install Playwright and Chromium separately, then run `python -m evals.browser_smoke`.
Set TWIGGY_BROWSER_URL and CHROME_EXECUTABLE to use a different local port or Chrome.
"""

import os
import secrets
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import Page, expect, sync_playwright

URL = os.getenv("TWIGGY_BROWSER_URL", "http://127.0.0.1:8000")
SPEECH_FIXTURE = """
window.SpeechRecognition = class {
  start() {
    setTimeout(() => {
      this.onresult({results: [Object.assign([{transcript: 'Masala dosa'}], {isFinal: true})]});
      this.onend();
    }, 100);
  }
  stop() { this.onend(); }
  abort() {}
};
window.speechSynthesis.speak = message => { window.testSpokenText = message.text; };
"""


def say(page: Page, message: str) -> None:
    page.get_by_role("textbox", name="Message to Genie").fill(message)
    page.get_by_role("button", name="Send", exact=True).click()


def main() -> None:
    # This test creates example accounts and orders, so keep it on a disposable local instance.
    if urlparse(URL).hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise SystemExit("Use a localhost Twiggy server with a disposable database.")
    screenshots = os.getenv("TWIGGY_SCREENSHOTS")

    def capture(page: Page, name: str) -> None:
        if screenshots:
            directory = Path(screenshots)
            directory.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=directory / f"{name}.png")

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.getenv("CHROME_EXECUTABLE"))
        context = browser.new_context(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
        context.add_init_script(SPEECH_FIXTURE)
        page = context.new_page()
        page_errors: list[str] = []
        page.on("pageerror", lambda error: page_errors.append(str(error)))
        page.goto(URL)
        landing = page.get_by_role("heading", name="Order food from any AI assistant.")
        expect(landing).to_be_visible()
        capture(page, "landing-desktop")

        page.get_by_role("link", name="Create an account").click()
        expect(page.get_by_role("heading", name="Create your account")).to_be_visible()
        capture(page, "signup-desktop")
        email = f"browser-{secrets.token_hex(8)}@example.test"
        password = "LocalSmokeTest123!"
        page.get_by_label("Usual budget in rupees").fill("5000")
        page.get_by_label("Your name").fill("Browser Tester")
        page.get_by_label("Delivery address").fill("Indiranagar Bengaluru")
        page.get_by_label("Email").fill(email)
        page.get_by_label("Password").fill(password)
        page.get_by_role("button", name="Create account").click()
        expect(page.locator(".ideas li").first).to_be_visible(timeout=15000)
        capture(page, "chat-desktop")

        # Exercise the browser speech event integration with a deterministic transcript.
        page.get_by_role("checkbox", name="Read replies aloud").check()
        page.get_by_role("button", name="Speak", exact=True).click()
        expect(page.get_by_text("Shall I add", exact=False)).to_be_visible(timeout=20000)
        page.wait_for_function("window.testSpokenText?.includes('Shall I add')")
        say(page, "yes")
        expect(page.get_by_role("region", name="Order preview")).to_be_visible(timeout=20000)
        capture(page, "cart-desktop")

        page.get_by_role("button", name="Invite friends to add dishes").click()
        invite = page.locator(".invite a")
        expect(invite).to_be_visible()
        group_url = invite.get_attribute("href")
        assert group_url
        guest_context = browser.new_context(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
        guest = guest_context.new_page()
        guest.goto(group_url)
        guest.get_by_label("Your name").fill("Friend")
        guest.get_by_role("button", name="See the menu").click()
        guest_order = guest.get_by_role("region", name="Everyone's order")
        expect(guest_order).to_be_visible(timeout=15000)
        guest.get_by_role("button", name="Add ", exact=False).first.click()
        expect(guest_order.get_by_text("for Friend", exact=False)).to_be_visible(timeout=10000)
        capture(guest, "group-mobile")
        expect(page.get_by_text("for Friend", exact=False)).to_be_visible(timeout=15000)

        # A guest edit invalidates any previous preview; show the new bill before placing.
        page.get_by_role("button", name="Review order").click()
        expect(page.get_by_role("region", name="Order preview").last).to_be_visible(timeout=20000)
        say(page, "yes")
        expect(page.get_by_text("has your order", exact=False)).to_be_visible(timeout=20000)
        expect(page.get_by_role("region", name="Your order").get_by_text("Order placed")).to_be_visible()
        # Earlier chats: start a second chat, go back to the first one, carry on in it, delete one.
        chats = page.get_by_role("navigation", name="Your chats")
        expect(chats.locator("li")).to_have_count(1)
        chats.get_by_role("button", name="New chat").click()
        expect(page.locator(".ideas li").first).to_be_visible()
        say(page, "masala dosa")
        expect(page.get_by_text("Shall I add", exact=False)).to_be_visible(timeout=20000)
        expect(chats.locator("li")).to_have_count(2)
        expect(chats.locator("li").first.get_by_role("button").first).to_contain_text("masala dosa")
        chats.locator("li").nth(1).get_by_role("button").first.click()
        expect(page.get_by_text("has your order", exact=False)).to_be_visible(timeout=15000)
        say(page, "a plain dosa")
        expect(page.get_by_text("Shall I add", exact=False).last).to_be_visible(timeout=20000)
        expect(chats.locator("li")).to_have_count(2)  # carrying on did not start a third chat
        capture(page, "history-desktop")
        # The cross closes the sidebar and the hamburger brings it back.
        page.get_by_role("button", name="Close sidebar").click()
        expect(chats).to_be_hidden()
        capture(page, "history-closed-desktop")
        page.get_by_role("button", name="Earlier chats").click()
        expect(chats).to_be_visible()
        expect(page.get_by_role("button", name="Earlier chats")).to_have_count(0)
        chats.locator("li").first.get_by_role("button", name="Delete chat:", exact=False).click()
        chats.get_by_role("button", name="Delete", exact=True).click()
        expect(chats.locator("li")).to_have_count(1)

        page.get_by_role("link", name="Orders", exact=True).click()
        expect(page.locator(".orders > li").first).to_be_visible(timeout=10000)
        capture(page, "orders-desktop")

        page.get_by_role("link", name="Connect", exact=True).click()
        page.get_by_role("button", name="Create a token").click()
        expect(page.get_by_text("Copy it now", exact=False)).to_be_visible()
        page.get_by_role("button", name="Revoke").click()
        expect(page.get_by_role("button", name="Revoke")).to_have_count(0)
        capture(page, "connect-desktop")

        page.get_by_role("link", name="Profile", exact=True).click()
        page.get_by_label("Name", exact=True).fill("Browser Tester Updated")
        page.get_by_role("button", name="Save profile").click()
        expect(page.get_by_text("Profile saved", exact=False)).to_be_visible()
        capture(page, "profile-desktop")
        page.locator(".bar-logout").click()
        expect(landing).to_be_visible()

        page.get_by_role("link", name="Log in", exact=True).first.click()
        page.get_by_label("Email").fill(email)
        page.get_by_label("Password").fill(password)
        page.get_by_role("button", name="Log in", exact=True).click()
        expect(page.locator(".ideas li").first).to_be_visible(timeout=15000)
        page.set_viewport_size({"width": 390, "height": 844})
        capture(page, "chat-mobile")
        page.get_by_role("button", name="Earlier chats").click()
        expect(page.get_by_role("navigation", name="Your chats").locator("li")).to_have_count(1)
        capture(page, "history-mobile")
        page.get_by_role("button", name="Close sidebar").click()
        expect(page.get_by_role("textbox", name="Message to Genie")).to_be_visible()
        page.get_by_role("button", name="Earlier chats").click()
        page.get_by_role("navigation", name="Your chats").get_by_role("button", name="New chat").click()
        expect(page.locator(".ideas li").first).to_be_visible()
        say(page, "kuch teekha 300 ke andar, bina moongfali")
        expect(page.get_by_text("Shall I add", exact=False)).to_be_visible(timeout=20000)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.locator(".bar-logout").click()
        expect(landing).to_be_visible()
        capture(page, "landing-mobile")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not page_errors, page_errors
        browser.close()
        print(
            "Browser smoke passed: auth, suggestions, speech, cart, group, order, "
            "earlier chats, MCP, profile, Hinglish, mobile."
        )


if __name__ == "__main__":
    main()
