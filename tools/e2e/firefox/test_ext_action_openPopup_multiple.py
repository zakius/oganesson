"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_action_openPopup_multiple.html.

The add-ons' code is Firefox's, as it is. The mochitest runs in a page of
mochi.test, which is the active tab here too, from a local server, so that the
page action shows. AppTestDelegate.awaitExtensionPanel(), which an add-on asks
for before it opens its popup, is answered once the popup's page has loaded
and its bubble shows. An add-on out of the toolbar (`default_area:
"menupanel"`) is in the Extensions menu here.

Firefox's pref extensions.openPopupWithoutUserGesture.enabled is on by default
and has no equal here: openPopup() needs no user gesture. Its pref for the
event page's idle time, which the test sets to 300 seconds, is this browser's
--firefox-event-page-idle-time.
"""

from extension_test_utils import JS, FirefoxTest
from firefox import head_pageAction
from harness import Page

HTML = {'Content-Type': 'text/html'}
PAGE = '/tests/toolkit/components/extensions/test/mochitest/test_ext_action_openPopup_multiple.html'

BACKGROUND_HELPER_INIT_SCRIPT = JS('''
  function backgroundHelperInitScript() {
    class PopupPortWrapper {
      #port;
      #closedPromise;
      constructor(port) {
        this.#port = port;
        this.#closedPromise = new Promise(resolve => {
          port.onDisconnect.addListener(() => {
            this.#port = null;
            resolve();
          });
        });
      }

      async closePopup() {
        this.#port?.postMessage("close_popup");
        await this.#closedPromise;
      }
    }

    const resolvers = [];
    browser.runtime.onConnect.addListener(port => {
      browser.test.assertEq("popup_open", port.name, "Expected port name");
      if (!resolvers.length) {
        browser.test.fail("Popup opened while we were not expecting one!");
        return;
      }
      resolvers.shift().resolve(new PopupPortWrapper(port));
    });

    async function waitForNextPopup() {
      const prom = Promise.withResolvers();
      resolvers.push(prom);
      // When the popup loads, it will send a message and trigger onConnect.
      // In real world extensions that is good enough.
      // In unit tests, we quickly run some checks, but it is possible for
      // these checks to be run while the popup UI is still pending to be shown.
      // To avoid intermittent test failures, we explicitly use the
      // awaitExtensionPanel test helper to make sure that the panel is shown.
      await new Promise(resolve => {
        // Note: we might not get a reply if the test does not expect a popup.
        // In that case this promise never resolves.
        const randomId = Math.random();
        browser.test.onMessage.addListener(function listener(msg, reply) {
          if (msg === "awaitExtensionPanel:done" && randomId === reply) {
            browser.test.onMessage.removeListener(listener);
            resolve();
          }
        });
        browser.test.sendMessage("awaitExtensionPanel", randomId);
      });
      return prom.promise;
    }

    async function verifyPopupNotOpened(prom) {
      // Before ruling a popup as not opened. Wait a little bit to increase our
      // confidence that there is not a pending attempt to open the popup.
      for (let i = 0; i < 3; ++i) {
        // Perform a round trip to the parent (action API):
        await browser.action.isEnabled({});
        // eslint-disable-next-line mozilla/no-arbitrary-setTimeout
        await new Promise(r => setTimeout(r, 100));
      }

      let i = resolvers.find(p => p.promise === prom);
      if (i !== -1) {
        resolvers.splice(i, 1);
      } else {
        browser.test.fail("Popup was unexpectedly opened");
      }
    }

    async function verifyPopupOpened(prom) {
      browser.test.log("Verifying that popup has opened...");
      const popupWrapper = await prom;
      browser.test.log("Confirmed that popup had opened");
      return popupWrapper;
    }

    // These globals are used by other background scripts in this test file and
    // listed in the "globals" comment at the top of this script for eslint.
    globalThis.waitForNextPopup = waitForNextPopup;
    globalThis.verifyPopupNotOpened = verifyPopupNotOpened;
    globalThis.verifyPopupOpened = verifyPopupOpened;
  }
''')


class ActionOpenPopupMultipleTest(FirefoxTest):
    browser_args = (*FirefoxTest.browser_args, '--firefox-event-page-idle-time=300000')
    hosts = ('mochi.test',)
    routes = {PAGE: (200, HTML, b'<!DOCTYPE html><title>action.openPopup test</title>')}

    def setUp(self):
        super().setUp()
        page = self.open_tab(f'http://mochi.test:8888{PAGE}')
        self.addCleanup(self.browser.close_target, page)

    def load_popup_extension(self, extension_id, background, action_is_pinned=False,
                             has_page_action=False):
        """loadExtension()"""
        manifest = {
            'manifest_version': 3,
            'browser_specific_settings': {'gecko': {'id': extension_id}},
            'action': {
                'default_popup': 'popup.html',
                'default_area': 'navbar' if action_is_pinned else 'menupanel',
            },
            'background': {
                'scripts': ['background_helper_init_script.js', 'background_test.js'],
            },
        }
        if has_page_action:
            manifest['page_action'] = {
                'default_popup': 'popup.html',
                'show_matches': ['<all_urls>'],
            }
        extension = self.load_extension(
            manifest=manifest,
            use_addon_manager='temporary',
            files={
                'background_helper_init_script.js': BACKGROUND_HELPER_INIT_SCRIPT,
                'background_test.js': background,
                'popup.html': '<!DOCTYPE html><script src="popup.js"></script>',
                'popup.js': JS('''() => {
        window.onload = () => {
          let p = browser.runtime.connect({ name: "popup_open" });
          p.onMessage.addListener(msg => {
            browser.test.assertEq("close_popup", msg, "Expected msg to popup");
            window.close(); // will notify caller via port.onDisconnect.
          });
        };
      }'''),
            })
        # The add-on's requests for awaitExtensionPanel() that have no answer yet.
        extension.panel_requests = []
        extension.on_message('awaitExtensionPanel', extension.panel_requests.append)
        return extension

    def popup_is_shown(self, extension):
        targets = head_pageAction.popup_targets(self, extension)
        if not targets or not head_pageAction.popup_view(self):
            return False
        try:
            page = Page(targets[0])
            try:
                return page.eval('document.readyState == "complete"', gesture=False)
            finally:
                page.close()
        except (OSError, RuntimeError):
            return False  # The popup closed meanwhile.

    def await_done(self, extension, *others):
        """awaitMessage("done"), while awaitExtensionPanel()'s requests get
        their answers. An add-on that expects no popup asks too, and gets its
        answer with the next popup."""
        def done():
            for each in (extension, *others):
                if each.panel_requests and self.popup_is_shown(each):
                    requests = list(each.panel_requests)
                    each.panel_requests.clear()
                    for random_id in requests:
                        each.send_message('awaitExtensionPanel:done', random_id)
            return any(message[0] == 'done' for message in extension.messages)
        self.wait_reports(done, "the message 'done'", timeout=60)
        extension.await_message('done')

    def test_01_openPopup_reject_second_call(self):
        extension = self.load_popup_extension(
            extension_id='openPopup-once@tests.mozilla.org',
            background=JS('''async function background() {
      const prom = waitForNextPopup();
      await browser.action.openPopup();
      const popupWrapper = await verifyPopupOpened(prom);

      browser.test.log("When the popup is open, it cannot be opened again");
      const prom2 = waitForNextPopup();
      await browser.test.assertRejects(
        browser.action.openPopup(),
        "openPopup() cannot be called while another panel is open",
        "openPopup() should reject when the popup is still open"
      );

      await popupWrapper.closePopup();

      await verifyPopupNotOpened(prom2);

      browser.test.log("When the popup is closed, it can be opened again");
      const prom3 = waitForNextPopup();
      await browser.action.openPopup();
      const popupWrapper3 = await verifyPopupOpened(prom3);
      await popupWrapper3.closePopup();

      browser.test.sendMessage("done");
    }'''))
        extension.startup()
        self.await_done(extension)
        extension.unload()

    def test_02_openPopup_reject_while_page_action_is_shown(self):
        extension = self.load_popup_extension(
            extension_id='openPopup-with-pageAction@tests.mozilla.org',
            has_page_action=True,
            background=JS('''async function background() {
      const [tab] = await browser.tabs.query({
        active: true,
        currentWindow: true,
      });
      browser.test.assertTrue(
        await browser.pageAction.isShown({ tabId: tab.id }),
        "Sanity check: pageAction is shown in current tab (via show_matches)"
      );

      async function openPageAction() {
        return new Promise(resolve => {
          browser.test.withHandlingUserInput(() => {
            resolve(browser.pageAction.openPopup());
          });
        });
      }

      const prom = waitForNextPopup();
      await openPageAction();
      const pageActionPopupWrapper = await verifyPopupOpened(prom);

      const prom2 = waitForNextPopup();
      await browser.test.assertRejects(
        browser.action.openPopup(),
        "openPopup() cannot be called while another panel is open",
        "openPopup() should reject when pageAction popup is open"
      );
      await verifyPopupNotOpened(prom2);

      await pageActionPopupWrapper.closePopup();

      browser.test.log("action.openPopup() works after closing pageAction");
      const prom3 = waitForNextPopup();
      await browser.action.openPopup();
      const popupWrapper3 = await verifyPopupOpened(prom3);

      browser.test.log("pageAction.openPopup() rejects after action.openPopup");
      await browser.test.assertRejects(
        openPageAction(),
        "openPopup() cannot be called while another panel is open",
        "pageAction.openPopup() should reject when action popup is open"
      );

      await popupWrapper3.closePopup();

      browser.test.sendMessage("done");
    }'''))
        extension.startup()
        self.await_done(extension)
        extension.unload()

    def openPopup_multiple_extensions(self, is_own_action_button_pinned=False,
                                      is_other_action_button_pinned=False):
        other_extension = self.load_popup_extension(
            extension_id='openPopup@another-ext',
            action_is_pinned=is_other_action_button_pinned,
            background=JS('''function background() {
      const ERROR_POPUP_STILL_OPEN =
        "openPopup() cannot be called while another panel is open";
      browser.runtime.onMessageExternal.addListener(async msg => {
        if (msg === "open_fail") {
          await browser.test.assertRejects(
            browser.action.openPopup(),
            ERROR_POPUP_STILL_OPEN,
            "openPopup should fail if another extension popup is visible"
          );
        } else if (msg === "open_ok") {
          const prom = waitForNextPopup();
          // We close the popup with window.close(). But even after issuing the
          // close request, the popup may still be active. So if we cannot open
          // the popup due to it still being detected as open, retry again.
          //
          // This is not great, but it also matches what extensions have to do
          // in practice if they want to open a popup.
          //
          // The arbitrarily chosen retry amount and interval are arbitrarily
          // chosen, such that it is extremely likely for the popup to have
          // completed closing. It not closing within that time would be a true
          // bug. The 50 x 100ms matches TestUtils.waitForCondition and other
          // similar helpers that expect quick progress without a specific
          // event to wait for.
          for (let i = 1; i <= 50; ++i) {
            browser.test.log(`Calling openPopup, attempt ${i}`);
            try {
              await browser.action.openPopup();
              break;
            } catch (e) {
              if (e.message !== ERROR_POPUP_STILL_OPEN) {
                browser.test.fail(`Unexpected error from openPopup: ${e}`);
                break;
              }
              // eslint-disable-next-line mozilla/no-arbitrary-setTimeout
              await new Promise(r => setTimeout(r, 100));
            }
          }
          const popupWrapper = await verifyPopupOpened(prom);
          await popupWrapper.closePopup();
        } else {
          browser.test.fail(`Unexpected message: ${msg}`);
        }
      });
    }'''))
        other_extension.startup()

        extension = self.load_popup_extension(
            extension_id='openPopup-with-other-extensions@tests.mozilla.org',
            action_is_pinned=is_own_action_button_pinned,
            background=JS('''async function background() {
      const prom = waitForNextPopup();
      await browser.action.openPopup();
      const popupWrapper = await verifyPopupOpened(prom);

      browser.test.log("After openPopup(), another extension cannot open too");
      await browser.runtime.sendMessage("openPopup@another-ext", "open_fail");
      browser.test.assertEq(
        1,
        browser.extension.getViews({ type: "popup" }).length,
        "Popup is still open"
      );

      await popupWrapper.closePopup();

      browser.test.log("After closing popup, another extension can open popup");
      await browser.runtime.sendMessage("openPopup@another-ext", "open_ok");

      browser.test.sendMessage("done");
    }'''))
        extension.startup()
        self.await_done(extension, other_extension)
        extension.unload()
        other_extension.unload()

    def test_03_openPopup_multiple_extensions(self):
        self.openPopup_multiple_extensions()

    def test_04_openPopup_multiple_extensions_own_pinned(self):
        self.openPopup_multiple_extensions(is_own_action_button_pinned=True)

    def test_05_openPopup_multiple_extensions_other_pinned(self):
        self.openPopup_multiple_extensions(is_other_action_button_pinned=True)

    def test_06_openPopup_multiple_extensions_both_pinned(self):
        self.openPopup_multiple_extensions(is_own_action_button_pinned=True,
                                           is_other_action_button_pinned=True)
