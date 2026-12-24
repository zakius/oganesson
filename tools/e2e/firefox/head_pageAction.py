"""Firefox's browser/components/extensions/test/browser/head_pageAction.js:
runTests(), which the ports of Firefox's pageAction context and title tests
share.

The add-on's background is Firefox's, as it is. It runs the test's steps,
and after each one it checks what pageAction's getters give. Then Firefox
checks the page action's button in the location bar (checkDetails(),
head.page_action_button()): it is there where the step expects details, and
gone where it expects none. Firefox also waits for the button to change
(waitForDetails()) and compares its icon, tooltip and accessible name with
the step's: those checks wait for the button too. Then the add-on runs its
steps again in a new window.

Firefox requests the locale `es-ES` while the add-on runs: this browser takes
it as its UI language (--lang), so the browser restarts before the add-on
loads, and again when the test ends. Left out: the mocked
`Services.locale.availableLocales`, the languages Firefox ships, a Gecko
internal.

The popup ports share the helpers under "popup ports", which are head.js's
in Firefox: the add-on's popup page, its bubble, and its size.
"""

import json

from firefox import head
from extension_test_utils import JS
from harness import Page, wait_for

BACKGROUND = r'''function background(getTests) {
  let tests;

  // Gets the current details of the page action, and returns a
  // promise that resolves to an object containing them.
  async function getDetails(tabId) {
    return {
      title: await browser.pageAction.getTitle({ tabId }),
      popup: await browser.pageAction.getPopup({ tabId }),
      isShown: await browser.pageAction.isShown({ tabId }),
    };
  }

  // Runs the next test in the `tests` array, checks the results,
  // and passes control back to the outer test scope.
  function nextTest() {
    let test = tests.shift();

    test(async expecting => {
      let [tab] = await browser.tabs.query({
        active: true,
        currentWindow: true,
      });
      let { id: tabId, windowId, url } = tab;

      browser.test.log(`Get details: tab={id: ${tabId}, url: ${url}}`);

      // Check that the API returns the expected values, and then
      // run the next test.
      let details = await getDetails(tabId);
      if (expecting) {
        browser.test.assertEq(
          expecting.title,
          details.title,
          "expected value from getTitle"
        );

        browser.test.assertEq(
          expecting.popup,
          details.popup,
          "expected value from getPopup"
        );
      }

      browser.test.assertEq(
        !!expecting,
        details.isShown,
        "expected value from isShown"
      );

      // Check that the actual icon has the expected values, then
      // run the next test.
      browser.test.sendMessage("nextTest", expecting, windowId, tests.length);
    });
  }

  async function runTests() {
    let tabs = [];
    let windows = [];
    tests = getTests(tabs, windows);

    let resultTabs = await browser.tabs.query({
      active: true,
      currentWindow: true,
    });

    tabs[0] = resultTabs[0].id;
    windows[0] = resultTabs[0].windowId;

    nextTest();
  }

  browser.test.onMessage.addListener(msg => {
    if (msg == "runTests") {
      runTests();
    } else if (msg == "runNextTest") {
      nextTest();
    } else {
      browser.test.fail(`Unexpected message: ${msg}`);
    }
  });

  runTests();
}'''


def request_locale(test, lang):
    """Services.locale.requestedLocales = [lang]: the browser restarts in
    `lang`, its last --lang."""
    test.browser.args = [arg for arg in test.browser.args if not arg.startswith('--lang=')]
    test.browser.args.append(f'--lang={lang}')
    test.restart_browser()
    # The window's tab loads the new tab page after the start: a step that
    # waits for a new tab's webNavigation.onCompleted of that page would
    # take this one's, and its own tab's load would then reset the values it
    # sets.
    for target in [t for t in test.browser.targets() if t['type'] == 'page']:
        page = Page(target)
        try:
            # Not the empty document a tab has before its page commits.
            wait_for(lambda: page.eval("document.readyState == 'complete' && "
                                       "location.href != 'about:blank'"),
                     what='the tab to load')
        finally:
            page.close()


def check_details(test, extension, details):
    """checkDetails(): the add-on's page action button is hidden when the
    step expects no details, and is there when it expects some. The browser
    lays the location bar out after the add-on's call returns, so the check
    waits a moment for the button to come or go."""
    def as_expected():
        return (head.page_action_button(test, extension) is None) == (details is None)
    try:
        wait_for(as_expected, timeout=2, what='the page action button')
    except AssertionError:
        pass
    button = head.page_action_button(test, extension)
    if details is None:
        test.check(button is None, 'image is disabled')
    else:
        test.check(button is not None, 'image exists')


def run_tests(test, manifest, files, get_tests):
    """runTests(): the add-on with `manifest` and `files` runs the steps of
    `get_tests`, the source of Firefox's getTests function, in the first
    window and then in a new one."""
    extension = test.load_extension(manifest=manifest, files=files,
                                    background=JS(BACKGROUND, get_tests))
    steps = []
    extension.on_message('nextTest', lambda *args: steps.append(args))

    def next_step():
        if steps:
            return steps.pop(0)
        return None

    windows = []
    test_new_windows = 1
    request_locale(test, 'es-ES')
    test.addCleanup(request_locale, test, 'en-US')
    extension.startup()
    while True:
        # Firefox reads the button in the window of `window_id`.
        expecting, window_id, tests_remaining = test.wait_reports(next_step, 'the next test')
        check_details(test, extension, expecting)
        if tests_remaining:
            extension.send_message('runNextTest')
        elif test_new_windows:
            test_new_windows -= 1
            windows.append(head.open_new_browser_window(test))
            extension.send_message('runTests')
        else:
            break

    extension.unload()

    test.check(head.page_action_button(test, extension) is None,
               'pageAction image removed from document')
    for window in windows:
        test.check(head.page_action_button(test, extension) is None,
                   'pageAction image removed from second document')
        head.close_window(test, window)


# popup ports

def popup_targets(test, extension):
    """The add-on's popup pages open in the browser: its DevTools targets
    other than its background, its sidebars and its pages in tabs."""
    prefix = f'chrome-extension://{extension.id}/'
    sidebar = (extension.manifest.get('sidebar_action') or {}).get('default_panel')

    def in_tab(target):
        try:
            test.browser.browser_call('Browser.getWindowForTarget', targetId=target['id'])
        except RuntimeError:
            return False
        return True
    return [t for t in test.browser.targets() if t['url'].startswith(prefix)
            and t['type'] not in ('background_page', 'service_worker')
            and (not sidebar or t['url'] != prefix + sidebar.lstrip('/'))
            and not in_tab(t)]


def popup_view(test):
    """The popup bubble (Chromium's ExtensionPopup) that is shown, or None.
    The browser shows one popup at a time."""
    return next((v for v in test.browser.views('ExtensionPopup') if v.visible), None)


def wait_popup_shown(test):
    """promisePopupShown(): the popup bubble shows, and stops moving."""
    return test.browser.wait_view('ExtensionPopup')


def wait_popup_hidden(test, extension):
    """promisePopupHidden(): the popup bubble is gone, and so is the add-on's
    popup page."""
    wait_for(lambda: popup_view(test) is None and not popup_targets(test, extension),
             what="the add-on's popup to close")


def await_extension_panel(test, extension):
    """awaitExtensionPanel(): the add-on's popup page once it has loaded
    and its bubble shows."""
    from harness import Page
    target = wait_for(lambda: next(iter(popup_targets(test, extension)), None),
                      what="the add-on's popup")
    page = Page(target)
    page.wait_loaded("the add-on's popup", gesture=False)
    wait_popup_shown(test)
    return page


# promisePossiblyInaccurateContentDimensions(): Firefox's, in the popup.
# Gecko's window.scrollMaxX and scrollMaxY, which Chromium lacks, are the
# page's scroll range: the scrolling element's scroll size less its client
# size. That element is the root, or in quirks mode the body, whose sizes are
# the viewport's there; the root's own sizes in quirks mode are its box's,
# which fills the viewport and grows with its content, so they never differ.
DIMENSIONS = '''(() => {
    function copyProps(obj, props) {
      let res = {};
      for (let prop of props) {
        res[prop] = obj[prop];
      }
      return res;
    }

    let content = window;
    let root = content.document.documentElement;
    let scroller = content.document.scrollingElement;
    return {
      window: {
        ...copyProps(content, [
          "innerWidth",
          "innerHeight",
          "outerWidth",
          "outerHeight",
          "scrollX",
          "scrollY",
        ]),
        scrollMaxX: scroller.scrollWidth - scroller.clientWidth,
        scrollMaxY: scroller.scrollHeight - scroller.clientHeight,
      },
      body: copyProps(content.document.body, [
        "clientWidth",
        "clientHeight",
        "scrollWidth",
        "scrollHeight",
      ]),
      root: copyProps(content.document.documentElement, [
        "clientWidth",
        "clientHeight",
        "scrollWidth",
        "scrollHeight",
      ]),
      visualViewport: copyProps(content.visualViewport, [
        "width",
        "height",
        "scale",
      ]),
      isStandards: content.document.compatMode !== "BackCompat",
    };
  })()'''


def popup_web_view(test):
    """Firefox's popup browser: the popup's web view, Chromium's
    ExtensionViewViews in the popup bubble, once it stops moving."""
    return test.browser.wait_view('ExtensionViewViews')


def content_dimensions(test, popup, tolerated_width_size_diff=1):
    """promiseContentDimensions(): the popup's dimensions, once its window
    is as large as its web view."""
    def matching():
        dims = popup.eval(DIMENSIONS, gesture=False)
        bounds = popup_web_view(test).bounds
        if (abs(bounds['width'] - dims['window']['innerWidth']) <= tolerated_width_size_diff
                and bounds['height'] == round(dims['window']['innerHeight'])):
            return dims
        return None

    dims = wait_for(matching, what="the popup's content to fit its web view")
    test.is_(dims['visualViewport']['scale'], 1, 'We expect no pinch zoom on these tests')
    if not dims['window']['scrollMaxY'] and not dims['window']['scrollMaxX']:
        test.check(abs(dims['window']['innerHeight'] - dims['visualViewport']['height']) <= 1,
                   'VisualViewport and window height are consistent - '
                   f"Expected: {dims['window']['innerHeight']}, "
                   f"Actual: {dims['visualViewport']['height']}")
        test.check(abs(dims['window']['innerWidth'] - dims['visualViewport']['width']) <= 1,
                   'VisualViewport and window width are consistent - '
                   f"Expected: {dims['window']['innerWidth']}, "
                   f"Actual: {dims['visualViewport']['width']}")
    return dims


def alter_content(test, popup, task, arg=None):
    """alterContent(): runs `task`, a function's source, in the popup with
    `arg` (SpecialPowers.spawn(), with `content` the popup's window), then
    awaitPopupResize(). Firefox waits for its WebExtPopupResized event; here
    the browser resizes the web view to the content, so this waits for the
    web view to change its size (2 seconds at most: a size can stay the
    same) and to stop changing."""
    before = popup_web_view(test).bounds
    popup.eval(f'((content, arg) => ({task})(arg))(window, {json.dumps(arg)})', gesture=False)
    try:
        wait_for(lambda: popup_web_view(test).bounds != before, timeout=2,
                 what="the popup's web view to change size")
    except AssertionError:
        pass
    return content_dimensions(test, popup)
