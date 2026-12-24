"""The pages of mochi.test that the ports of Firefox's browser_ext_tabs_*.js load:
mochitest's index, and the pages in
browser/components/extensions/test/browser/. Only what a port runs is here."""

from extension_test_utils import JS
from firefox.head import DIR, FILE_DUMMY_HTML
from harness import Page

HTML = {'Content-Type': 'text/html'}

# The names of the servers whose pages the tests open over http.
HOSTS = ('mochi.test', 'example.com', 'example.net', 'example.org')

# mochitest lists the server's folder at /, with a link for each file.
INDEX_HTML = b'''<!DOCTYPE html>
<html>
<head><meta charset="utf-8"><title>mochitest index /</title></head>
<body><h1>mochitest index /</h1><ul><li><a href="/tests">tests/</a></li></ul></body>
</html>
'''

FILE_IFRAME_DOCUMENT_HTML = b'''<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title></title>
</head>
<body>
  <iframe src="/"></iframe>
  <iframe src="about:blank"></iframe>
</body>
</html>
'''

ROUTES = {
    '/': (200, HTML, INDEX_HTML),
    f'{DIR}file_dummy.html': (200, HTML, FILE_DUMMY_HTML),
    f'{DIR}file_iframe_document.html': (200, HTML, FILE_IFRAME_DOCUMENT_HTML),
}


def press_command_key(test, extension):
    """EventUtils.synthesizeKey("k", { altKey: true, shiftKey: true }), and
    the add-on's message that its command ran."""
    test.browser.key('alt+shift+k')
    extension.await_message('tabs-command-key-pressed')


def blank_first_tab(test):
    """Sends the browser's first tab to about:blank, which the first tab of
    Firefox's test window shows; its Page. Here it's the new tab page."""
    page = Page(next(target for target in test.browser.targets() if target['type'] == 'page'))
    test.load_url(page, 'about:blank')
    return page


def select_tab(page):
    """gBrowser.selectedTab = tab."""
    page.call('Page.bringToFront')


def body_colours(page):
    """The computed background and text colour of `page`'s body."""
    return page.eval('''(() => {
      let computedStyle = window.getComputedStyle(document.body);
      return [computedStyle.backgroundColor, computedStyle.color];
    })()''')


def check_has_permission(test, manifest, content_setup='() => Promise.resolve()',
                         setup=lambda extension: None, tear_down=lambda extension: None):
    """testHasPermission() of browser_ext_tabs_executeScript_good.js and
    test_ext_tabs_executeScript_good.html: after `setup(extension)`, an add-on
    with `manifest` may run a script in the active tab."""
    extension = test.load_extension(
        manifest=manifest,
        background=JS('''async function background(contentSetup) {
    browser.runtime.onMessage.addListener(msg => {
      browser.test.assertEq(msg, "script ran", "script ran");
      browser.test.notifyPass("executeScript");
    });

    browser.test.onMessage.addListener(msg => {
      browser.test.assertEq(msg, "execute-script");

      browser.tabs.executeScript({
        file: "script.js",
      });
    });

    await contentSetup();

    browser.test.sendMessage("ready");
  }''', content_setup),
        files={
            'panel.html': '''<!DOCTYPE html>
        <html>
          <head><meta charset="utf-8"></head>
          <body>
          </body>
        </html>''',
            'script.js': JS('''function () {
        browser.runtime.sendMessage("script ran");
      }'''),
        })

    extension.startup()
    extension.await_message('ready')

    setup(extension)

    extension.send_message('execute-script')

    extension.await_finish('executeScript')

    tear_down(extension)

    extension.unload()
