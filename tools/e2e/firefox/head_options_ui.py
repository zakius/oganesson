"""What the ports of Firefox's options page tests share. Firefox shows an
add-on's options page inside about:addons; this browser shows it in a dialog of
chrome://extensions, whose page is a DevTools target of the type "webview"."""

from extension_test_utils import JS

BACKGROUND = JS('''async function backgroundScript() {
    browser.runtime.openOptionsPage();
  }''')

OPTIONS_SCRIPT = JS('''function optionsScript() {
    browser.test.sendMessage("options-page:loaded", document.documentURI);
  }''')

# The page of three of the tests; `%s` is its link's address.
OPTIONS_HTML = '''<!DOCTYPE html>
        <html>
          <head>
            <meta charset="utf-8">
            <script src="options.js" type="text/javascript"></script>
          </head>
          <body style="height: 100px;">
            <h1>Extensions Options</h1>
            <a href="%s">options page link</a>
          </body>
        </html>'''


def options_page(test, extension):
    """getInlineOptionsBrowser(): the options page in the dialog."""
    return test.browser.page(f'chrome-extension://{extension.id}/options.html')
