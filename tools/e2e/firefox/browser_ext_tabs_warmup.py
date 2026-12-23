"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_warmup.js.

The add-on's code is Firefox's, as it is. http://example.net/ is a local
server. Left out: the checks of the tab's renderLayers before and after, which
are Gecko's; here warmup() only answers."""

from extension_test_utils import JS, FirefoxTest


class TabsWarmupTest(FirefoxTest):
    hosts = ('example.net',)
    routes = {'/': (200, {'Content-Type': 'text/html'}, b'<title>mochitest index /</title>')}

    def test_01_warmup_tab(self):
        tab1 = self.open_tab('http://example.net/')
        tab2 = self.open_tab('about:blank')
        extension = self.load_extension(
            manifest={'permissions': ['tabs']},
            background=JS('''async function () {
      let backgroundTab = (
        await browser.tabs.query({
          lastFocusedWindow: true,
          url: "http://example.net/",
          active: false,
        })
      )[0];
      await browser.tabs.warmup(backgroundTab.id);
      browser.test.notifyPass("tabs.warmup");
    }'''))
        extension.startup()
        extension.await_finish('tabs.warmup')
        self.browser.close_target(tab1)
        self.browser.close_target(tab2)
        extension.unload()
