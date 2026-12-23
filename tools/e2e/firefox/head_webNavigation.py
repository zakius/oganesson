"""Firefox's browser/components/extensions/test/browser/head_webNavigation.js,
for the ports of the onCreatedNavigationTarget tests, with the pages they
open; and the pages of mochitest's webNavigation tests
(toolkit/components/extensions/test/mochitest/), with the class that serves
them.

window.open() runs in a content script without a click, as in Firefox, whose
mochitests let pages open popups (dom.disable_open_during_load);
--disable-popup-blocking is that pref here."""

import json
import tempfile
from pathlib import Path

from extension_test_utils import JS, FirefoxTest
from firefox import head
from harness import Server
from test_browser_traffic import certificate

HTML = {'Content-Type': 'text/html'}

BASE_URL = f'http://mochi.test:8888{head.DIR}'.rstrip('/')
SOURCE_PAGE = f'{BASE_URL}/webNav_createdTargetSource.html'
OPENED_PAGE = f'{BASE_URL}/webNav_createdTarget.html'

TARGET_ROUTES = {
    f'{head.DIR}webNav_createdTarget.html': (200, HTML, b'''<!DOCTYPE html>
<html>
  <head>
    <title>WebNavigatio onCreatedNavigationTarget target</title>
    <meta charset="utf-8">
  </head>
  <body>
    <a id="other-link" href="webNav_createdTarget_source.html">Go back to the source page</a>
  </body>
</html>
'''),
    f'{head.DIR}webNav_createdTargetSource.html': (200, HTML, b'''<!DOCTYPE html>
<html>
  <head>
    <title>WebNavigatio onCreatedNavigationTarget source</title>
    <meta charset="utf-8">
  </head>
  <body>
    <ul>
      <li>
        <a id="test-create-new-tab-from-context-menu"
            href="webNav_createdTarget.html#new-tab-from-context-menu">
          Open a target page in a new tab from the context menu
        </a>
      </li>
      <li>
        <a id="test-create-new-window-from-context-menu"
           href="webNav_createdTarget.html#new-window-from-context-menu">
          Open a target page in a new window from the context menu
        </a>
      </li>
      <li>
        <a id="test-create-new-tab-from-mouse-click"
           href="webNav_createdTarget.html#new-tab-from-mouse-click">
          Open a target page in a new tab from mouse click
        </a>
      </li>
      <li>
        <a id="test-create-new-window-from-mouse-click"
           href="webNav_createdTarget.html#new-window-from-mouse-click">
          Open a target page in a new window from mouse click
        </a>
      </li>
      <li>
        <a id="test-create-new-tab-from-targetblank-click"
           href="webNav_createdTarget.html#new-tab-from-targetblank-click"
           target="_blank" rel="opener">
          Open a target page in a new tab from click to link with target="_blank"
        </a>
      </li>
    </ul>

    <iframe src="webNav_createdTargetSource_subframe.html" style="width: 100%; height: 100%;">
    </iframe>
  </body>
</html>
'''),
    f'{head.DIR}webNav_createdTargetSource_subframe.html': (200, HTML, b'''<!DOCTYPE html>
<html>
  <head>
    <title>WebNavigatio onCreatedNavigationTarget source subframe</title>
    <meta charset="utf-8">
  </head>
  <body>
    <ul>
      <li>
        <a id="test-create-new-tab-from-context-menu-subframe"
            href="webNav_createdTarget.html#new-tab-from-context-menu-subframe">
          Open a target page in a new tab from the context menu (subframe)
        </a>
      </li>
      <li>
        <a id="test-create-new-window-from-context-menu-subframe"
           href="webNav_createdTarget.html#new-window-from-context-menu-subframe">
          Open a target page in a new window from the context menu (subframe)
        </a>
      </li>
      <li>
        <a id="test-create-new-tab-from-mouse-click-subframe"
           href="webNav_createdTarget.html#new-tab-from-mouse-click-subframe">
          Open a target page in a new tab from mouse click (subframe)
        </a>
      </li>
      <li>
        <a id="test-create-new-window-from-mouse-click-subframe"
           href="webNav_createdTarget.html#new-window-from-mouse-click-subframe">
          Open a target page in a new window from mouse click (subframe)
        </a>
      </li>
      <li>
        <a id="test-create-new-tab-from-targetblank-click-subframe"
           href="webNav_createdTarget.html#new-tab-from-targetblank-click-subframe"
           target="_blank" rel="opener">
          Open a target page in a new tab from click to link with target="_blank"
        </a>
      </li>
    </ul>
  </body>
</html>
'''),
}

MOCHITEST = '/tests/toolkit/components/extensions/test/mochitest/'

# dummy_page.html is a page of mochitest's own, and redirection.sjs answers
# with a redirect to it.
MOCHITEST_ROUTES = {
    '/': (200, HTML, b'<!DOCTYPE html><title>mochitest index /</title><p>index'),
    '/browser': (200, HTML, b'<!DOCTYPE html><title>mochitest index /browser</title><p>index'),
    f'{MOCHITEST}dummy_page.html': (200, HTML, b'<!DOCTYPE html><title>Dummy test page</title>'
                                              b'<p>Dummy test page'),
    f'{MOCHITEST}redirection.sjs': (302, {'Location': './dummy_page.html'}, b''),
    f'{MOCHITEST}file_WebNavigation_page1.html': (200, HTML, b'''<!DOCTYPE HTML>

<html>
<body>

<iframe src="file_WebNavigation_page2.html" width="200" height="200"></iframe>

<form>
</form>

</body>
</html>
'''),
    f'{MOCHITEST}file_WebNavigation_page2.html': (200, HTML, b'''<!DOCTYPE HTML>

<html>
<body>

</body>
</html>
'''),
    f'{MOCHITEST}file_WebNavigation_page3.html': (200, HTML, b'''<!DOCTYPE HTML>

<html>
<body>

<a id="elt" href="file_WebNavigation_page3.html#ref">click me</a>

</body>
</html>
'''),
    f'{MOCHITEST}file_webNavigation_clientRedirect.html': (200, HTML, b'''<!DOCTYPE HTML>

<html>
  <head>
    <meta http-equiv="refresh" content="1;dummy_page.html">
  </head>
  <body>
  </body>
</html>
'''),
    f'{MOCHITEST}file_webNavigation_clientRedirect_httpHeaders.html': (
        200, {**HTML, 'Refresh': '1;url=dummy_page.html'}, b'''<!DOCTYPE HTML>

<html>
  <head>
  </head>
  <body>
  </body>
</html>
'''),
    f'{MOCHITEST}file_webNavigation_frameClientRedirect.html': (200, HTML, b'''<!DOCTYPE HTML>

<html>
<body>

<iframe src="file_webNavigation_clientRedirect.html" width="200" height="200"></iframe>

<form>
</form>

</body>
</html>
'''),
    f'{MOCHITEST}file_webNavigation_frameRedirect.html': (200, HTML, b'''<!DOCTYPE HTML>

<html>
<body>

<iframe src="redirection.sjs" width="200" height="200"></iframe>

<form>
</form>

</body>
</html>
'''),
    f'{MOCHITEST}file_webNavigation_manualSubframe.html': (200, HTML, b'''<!DOCTYPE HTML>

<html>
<body>

<iframe src="file_webNavigation_manualSubframe_page1.html" width="200" height="200"></iframe>

<form>
</form>

</body>
</html>
'''),
    f'{MOCHITEST}file_webNavigation_manualSubframe_page1.html': (200, HTML, b'''<!DOCTYPE html>

<html>
  <body>
    <h1>page1</h1>
    <a href="file_webNavigation_manualSubframe_page2.html">page2</a>
  </body>
</html>
'''),
    f'{MOCHITEST}file_webNavigation_manualSubframe_page2.html': (200, HTML, b'''<!DOCTYPE html>

<html>
  <body>
    <h1>page2</h1>
  </body>
</html>
'''),
    f'{MOCHITEST}file_with_xorigin_frame.html': (200, HTML, b'''<!DOCTYPE HTML>
<meta charset="utf-8">

<img src="file_image_great.png"/>
Load a cross-origin iframe from example.net <p>
<iframe src="https://example.net/tests/toolkit/components/extensions/test/mochitest/file_sample.html"></iframe>
'''),
    f'{MOCHITEST}file_sample.html': (200, HTML, b'''<!DOCTYPE HTML>

<html>
<head>
<meta charset="utf-8">
<title>file sample</title>
</head>
<body>

<div id="test">Sample text</div>

</body>
</html>
'''),
}


def add_bookmark(test, parent_id, title, url=None):
    """PlacesUtils.bookmarks.insert(): a bookmark, or a folder without `url`,
    in the folder `parent_id`, for the length of the test; its ID."""
    def bookmarks_call(call):
        page = test.open_tab('chrome://bookmarks')
        try:
            return page.eval(f'chrome.bookmarks.{call}')
        finally:
            test.browser.close_target(page)

    details = {'parentId': parent_id, 'title': title}
    if url:
        details['url'] = url
    added = bookmarks_call(f'create({json.dumps(details)}).then(bookmark => bookmark.id)')
    test.addCleanup(bookmarks_call, f'removeTree({json.dumps(added)})')
    return added


class CreatedNavigationTargetTest(FirefoxTest):
    """A test file that opens links and windows from SOURCE_PAGE."""
    hosts = ('mochi.test',)
    routes = TARGET_ROUTES
    browser_args = (*FirefoxTest.browser_args, '--disable-popup-blocking')

    def run_created_navigation_target_test(self, extension, open_nav_target, source_tab_id,
                                           source_frame_id, url):
        """runCreatedNavigationTargetTest(), with expectedWebNavProps as the
        last arguments."""
        open_nav_target()

        web_nav_msg = extension.await_message('webNavOnCreated')
        created_tab_id = extension.await_message('tabsOnCreated')
        completed_nav_msg = extension.await_message('webNavOnCompleted')

        self.is_(web_nav_msg['tabId'], created_tab_id, 'Got the expected tabId property')
        self.is_(web_nav_msg['sourceTabId'], source_tab_id,
                 'Got the expected sourceTabId property')
        self.is_(web_nav_msg['sourceFrameId'], source_frame_id,
                 'Got the expected sourceFrameId property')
        self.is_(web_nav_msg['url'], url, 'Got the expected url property')

        self.is_(completed_nav_msg['tabId'], created_tab_id,
                 'Got the expected webNavigation.onCompleted tabId property')
        self.is_(completed_nav_msg['url'], url,
                 'Got the expected webNavigation.onCompleted url property')

    def click_link(self, page, selector, modifiers=(), frame_index=None):
        """BrowserTestUtils.synthesizeMouseAtCenter(): a real click on
        `selector` in `page`, or in its frame, with the keys of `modifiers`
        (Firefox's names) held."""
        contents = head.window_view(self, 'ContentsWebView')
        x, y = head.point(page, selector, frame_index)
        keys = [head.MODIFIERS[name] for name in modifiers]
        for key in keys:
            self.browser.xdotool('keydown', key)
        try:
            self.browser.xdotool('mousemove', str(contents.bounds['x'] + int(x)),
                                 str(contents.bounds['y'] + int(y)), 'click', '1')
        finally:
            for key in keys:
                self.browser.xdotool('keyup', key)

    def execute_content_script(self, extension, code):
        extension.send_message({'type': 'execute-contentscript', 'code': code})

    def click_browser_action(self):
        """clickBrowserAction(): a click on the add-on's button, which
        default_area "navbar" put in the toolbar. Browser.toolbar_button()
        would open a tab, which the add-on under test would see and close."""
        def button():
            return next((view for view in self.browser.views('ToolbarActionView')
                         if view.visible and any(isinstance(value, str)
                                                 and value.startswith('Generated extension')
                                                 for value in view.props.values())), None)
        self.browser.click_view(self.browser.wait_settled(button, what="the add-on's button"))

    def check_window_open_close_from_browser_action_popup(self, background):
        """The task test_window_open_close_from_browserAction_popup, which
        two of the files have."""
        tab1 = self.open_tab(SOURCE_PAGE)

        extension = self.load_extension(
            background=background,
            manifest={
                'browser_action': {
                    'default_popup': 'popup.html',
                    'default_area': 'navbar',
                },
                'permissions': ['webNavigation', 'tabs', '<all_urls>'],
            },
            files={
                'popup.html': '''<!DOCTYPE html>
        <html>
          <head>
            <meta charset="utf-8">
          </head>
          <body>
            <script src="popup.js"></script>
          </body>
        </html>
      ''',
                'popup.js': JS('''function popup() {
    window.open("", "_self").close();

    browser.test.sendMessage("browserAction_popup_executed");
  }'''),
            })

        extension.startup()

        expected_source_tab = extension.await_message('expectedSourceTab')

        self.click_browser_action()

        extension.await_message('browserAction_popup_executed')

        # open a url in a new tab from a window.open call
        self.run_created_navigation_target_test(
            extension,
            lambda: self.execute_content_script(
                extension, f'window.open("{OPENED_PAGE}#new-tab-from-window-open"); true;'),
            source_tab_id=expected_source_tab['sourceTabId'],
            source_frame_id=0,
            url=f'{OPENED_PAGE}#new-tab-from-window-open')

        self.browser.close_target(tab1)

        extension.unload()


class MochitestTest(FirefoxTest):
    """A mochitest that loads MOCHITEST_ROUTES: from http://mochi.test:8888,
    and from https://example.com and https://example.net, which mochitest's
    server answers too."""
    hosts = ('mochi.test',)
    routes = MOCHITEST_ROUTES

    @classmethod
    def setUpClass(cls):
        folder = Path(tempfile.mkdtemp(prefix='oganesson-webnavigation-'))
        cls.https = Server(MOCHITEST_ROUTES, tls=certificate(folder, 'example.com'))
        cls.host_rules = tuple(f'MAP {host}:443 127.0.0.1:{cls.https.port}'
                               for host in ('example.com', 'example.net'))
        cls.browser_args = (*cls.browser_args, '--ignore-certificate-errors')
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.https.stop()

    def run_in(self, page, script):
        """`script` runs in `page` once this has returned: it may take the
        page elsewhere, and an evaluation without its reply yet would fail."""
        page.eval(f'void setTimeout(() => {{ {script} }})')

    def set_location(self, page, url):
        """win.location = url."""
        self.run_in(page, f'window.location = {json.dumps(url)};')
