"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_runtime_openOptionsPage_containers.js.

The add-on's code is Firefox's, as it is. about:home is this browser's new tab
page.

Left out: test_options_page_loads_in_new_tab_from_custom_container. This
browser opens the options page in the active new tab page whatever its
container, where Firefox leaves a container's tab alone."""

from extension_test_utils import JS, FirefoxTest
from harness import wait_for

OPTIONS_HTML = '''<!DOCTYPE html>
        <html>
          <head>
            <meta charset="utf-8">
            <script src="options.js" type="text/javascript"></script>
          </head>
        </html>'''

OPTIONS_SCRIPT = JS(r'''function () {
  window.onload = () => browser.test.sendMessage("options-page-opened");
}''')

BACKGROUND = JS(r'''async function () {
  browser.test.onMessage.addListener(async msg => {
    if (msg === "openOptionsPage") {
      await browser.runtime.openOptionsPage();
    }
  });
  browser.test.sendMessage("ready");
}''')


class RuntimeOpenOptionsPageContainersTest(FirefoxTest):

    # Test openOptionsPage() replaces blank default non-container tab
    def test_01_options_page_loads_in_blank_tab(self):
        tab = self.open_tab('chrome://newtab/')

        extension = self.load_extension(
            use_addon_manager='temporary',
            manifest={
                'browser_specific_settings': {
                    'gecko': {'id': 'custom_container@tests.mozilla.org'},
                },
                'options_ui': {
                    'page': 'options.html',
                    'open_in_tab': True,
                },
            },
            files={
                'options.html': OPTIONS_HTML,
                'options.js': OPTIONS_SCRIPT,
            },
            background=BACKGROUND)
        extension.startup()

        extension.await_message('ready')
        extension.send_message('openOptionsPage')

        extension.await_message('options-page-opened')

        options_url = f'chrome-extension://{extension.id}/options.html'
        self.is_([target['id'] for target in self.browser.targets()
                  if target['type'] == 'page' and target['url'] == options_url],
                 [tab.id], 'Tab navigated to options page')
        # The page that was hidden behind another tab wouldn't be visible.
        wait_for(lambda: tab.eval('document.visibilityState') == 'visible',
                 what='the tab to be active')

        self.browser.close_target(tab)
        extension.unload()
