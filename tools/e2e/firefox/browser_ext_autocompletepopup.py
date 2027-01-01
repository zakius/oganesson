"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_autocompletepopup.js.

The options page is a webview in chrome://extensions. Wait for focus
and observe the datalist in the browser's own autofill popup. One click
opens it here, where Firefox takes two, so the second closes it. Left out the
focus of the Firefox add-on card's More Options button."""

import time

from extension_test_utils import JS, FirefoxTest
from firefox import head, head_browserAction, head_pageAction
from firefox.head_contentscript import DUMMY
from harness import wait_for


class AutocompletePopupTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/': DUMMY}

    def datalist(self, page):
        def shown():
            return any(v.visible for v in self.browser.views('PopupViewViews'))

        wait_for(lambda: page.eval('document.hasFocus()', gesture=False), what='focus in the add-on')
        page.click('#test-input')
        wait_for(shown, timeout=5, what='the datalist popup to open')
        time.sleep(0.2)  # Chromium passes over a click in the 100 ms after the one that opened it.
        page.click('#test-input')
        wait_for(lambda: not shown(), timeout=5, what='the datalist popup to close')

    def test_autocomplete_popup(self):
        tab = self.open_tab('http://example.com/')
        action = {'default_popup': 'page.html', 'browser_style': False}
        extension = self.load_extension(
            manifest={'browser_action': action, 'page_action': action, 'options_ui': {'page': 'page.html'}},
            background=JS('''async function () {
      let [tab] = await browser.tabs.query({
        active: true,
        currentWindow: true,
      });
      await browser.pageAction.show(tab.id);
      browser.test.sendMessage("ready");
    }'''),
            files={
                'page.html': '''<!DOCTYPE html>
        <html>
          <head><meta charset="utf-8"></head>
          <body>
          <div>
          <input placeholder="Test input" id="test-input" list="test-list" />
          <datalist id="test-list">
            <option value="aa">
            <option value="ab">
            <option value="ae">
            <option value="af">
            <option value="ak">
            <option value="am">
            <option value="an">
            <option value="ar">
          </datalist>
          </div>
          <script src="page.js"></script>
          </body>
        </html>''',
                'page.js': JS('''() => browser.test.sendMessage("page_loaded")'''),
            })
        extension.startup()
        extension.await_message('ready')
        for kind in ('page', 'browser'):
            with self.subTest(kind):
                if kind == 'page':
                    head.click_page_action(self, extension)
                else:
                    self.browser.click_view(self.browser.toolbar_button(extension.id))
                popup = head_pageAction.await_extension_panel(self, extension)
                extension.await_message('page_loaded')
                try:
                    self.datalist(popup)
                finally:
                    popup.close()
                    head_browserAction.close_browser_action(self, extension)
        window = head.open_new_browser_window(self)
        try:
            manager = self.browser.page('about:blank')
            self.assertEqual(head.window_of(self, manager), window)
            manager.call('Page.navigate', url=f'chrome://extensions/?options={extension.id}')
            extension.await_message('page_loaded')
            self.assertTrue(manager.eval('location.href').startswith('chrome://extensions/'))
            options = self.browser.page(f'chrome-extension://{extension.id}/page.html')
            self.assertEqual(options.eval('location.href'), f'moz-extension://{extension.id}/page.html')
            # The page is a guest of chrome://extensions, which has the focus.
            manager.eval("""(function focus(root) {
              for (const element of root.querySelectorAll('*')) {
                if (element.localName == 'extensionoptions') element.focus();
                if (element.shadowRoot) focus(element.shadowRoot);
              }
            })(document); 0""")
            # The dialog takes the page's size after it has loaded, which moves the field.
            def settled():
                size = 'JSON.stringify([innerWidth, innerHeight, document.querySelector("#test-input").getBoundingClientRect()])'
                before = options.eval(size, gesture=False)
                time.sleep(0.3)
                return options.eval(size, gesture=False) == before

            wait_for(settled, what='the size of the options dialog')
            self.datalist(options)
            options.close()
        finally:
            head.close_window(self, window)
        extension.unload()
        self.browser.close_target(tab)
