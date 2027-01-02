"""Every page has its own address, so a refresh, Back, Forward and a shared link keep your place. In Chromium, Firefox and WebKit, as a phone and as a
desktop; a browser that Playwright hasn't installed is skipped."""
import pytest

sync_api = pytest.importorskip("playwright.sync_api")
PAGES = ("home", "scan", "vehicles", "copilot", "spark", "lookup", "log")


@pytest.fixture(scope="module")
def play():
    with sync_api.sync_playwright() as p:
        yield p


@pytest.mark.parametrize("width,height", ((390, 844), (1280, 800)))
@pytest.mark.parametrize("name", ("chromium", "firefox", "webkit"))
def test_refresh_back_forward_and_links(run, play, name, width, height):
    try:
        browser = getattr(play, name).launch()
    except sync_api.Error as e:
        pytest.skip("no %s: %s" % (name, str(e)[:80]))
    url, bad = run().url, []
    try:
        p = browser.new_page(viewport=dict(width=width, height=height))
        p.on("pageerror", lambda e: bad.append(str(e)))
        shown = lambda page: p.wait_for_selector("#%s.page.on" % page)      # noqa: E731
        press = lambda page: p.click(".nav [data-page=%s]" % page)          # noqa: E731
        p.goto(url)
        shown("home")
        for page in PAGES[1:]:
            press(page)
            shown(page)
            assert p.url == url + "/#" + page
            with p.expect_navigation():
                p.evaluate("location.reload()")             # the page's own refresh: Playwright's adds a step in Firefox
            shown(page)
        steps = p.evaluate("history.length")
        press(PAGES[-1])                                     # the page you are on is no new step
        assert p.evaluate("history.length") == steps
        for page in PAGES[-2::-1]:
            p.go_back()
            shown(page)
        for page in PAGES[1:]:
            p.go_forward()
            shown(page)
        for address, page in (("vehicles", "vehicles"), ("garage", "vehicles"), ("copilot", "copilot"), ("nonsense", "home")):
            p.goto("about:blank")
            p.goto(url + "/#" + address)
            shown(page)
        assert bad == []
    finally:
        browser.close()
