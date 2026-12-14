"""Port of Firefox's
toolkit/components/extensions/test/browser/browser_ext_webNavigation_eventpage.js.

The add-on's code is Firefox's, as it is. Firefox turns on its pref
extensions.eventPages.enabled; this browser runs event pages without it.
terminateBackground() is the event page stopping when idle, quick with
EVENT_PAGE_ARGS. BrowserTestUtils.openNewBrowserWindow() is head's: a new
window with a blank tab, whose navigation wakes the event page.

Left out: assertPersistentListeners(), which reads Gecko's primed listeners."""

from extension_test_utils import EVENT_PAGE_ARGS, JS, FirefoxTest
from firefox import head


class WebNavigationEventPageTest(FirefoxTest):
    browser_args = (*FirefoxTest.browser_args, *EVENT_PAGE_ARGS)

    def test_01_webnav_test_eventpage(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['webNavigation', '*://mochi.test/*'],
                'background': {'persistent': False},
            },
            background=JS('''function background() {
      const EVENTS = [
        "onTabReplaced",
        "onBeforeNavigate",
        "onCommitted",
        "onDOMContentLoaded",
        "onCompleted",
        "onErrorOccurred",
        "onReferenceFragmentUpdated",
        "onHistoryStateUpdated",
      ];

      for (let event of EVENTS) {
        browser.webNavigation[event].addListener(() => {});
      }
      browser.test.sendMessage("ready");
    }'''))

        extension.startup()
        extension.await_message('ready')

        extension.terminate_background()

        # wake up the background, we don't really care which event does it,
        # we're just verifying the state after.
        new_win = head.open_new_browser_window(self)
        extension.await_message('ready')

        head.close_window(self, new_win)

        extension.unload()
