"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_request_permissions.js.

The hidden tab logs when the simulated gesture reaches it (dubna#486).
The other add-on code is Firefox's. The prompt is this browser's, which
stays Chromium's: the port checks that it shows, names each domain and answers
the add-on. Chromium shows the prompt of a page in a background tab over its
window at once, where Firefox waits until the tab is active, so the port
answers the two prompts of test_permissions_prompt in the order they show.

Left out: that order, the words and sections of Firefox's prompt, where its
panel is anchored, and the tasks of its data collection permissions, which
this browser's prompt doesn't have.
"""

from extension_test_utils import JS, FirefoxTest
from firefox.head_permissions import visible_buttons


class RequestPermissionsTest(FirefoxTest):

    def allow_until(self, extension, name):
        """The user clicks Allow until the add-on sends the message `name`;
        its value."""
        clicks = []

        def allowed():
            for button in visible_buttons(self, 'Allow')[:1]:
                clicks.append(button.center)
                self.browser.click_view(button)
            return any(message[0] == name for message in extension.messages)
        try:
            self.wait_reports(allowed, f'the message {name!r}')
        except AssertionError as error:
            raise AssertionError(f'{error}. Allow clicks: {len(clicks)} at {set(clicks)}') from None
        return extension.await_message(name)

    def test_01_permissions_prompt(self):
        extension = self.load_extension(
            manifest={'optional_permissions': ['history', 'bookmarks']},
            background=JS('''async () => {
      let hiddenTab = await browser.tabs.create({
        url: browser.runtime.getURL("hidden.html"),
        active: false,
      });

      await browser.tabs.create({
        url: browser.runtime.getURL("active.html"),
        active: true,
      });

      browser.test.onMessage.addListener(async msg => {
        if (msg === "activate-hiddenTab") {
          await browser.tabs.update(hiddenTab.id, { active: true });

          browser.test.sendMessage("activate-hiddenTab-ok");
        }
      });
    }'''),
            files={
                'active.html': '<!DOCTYPE html><script src="active.js"></script>',
                'active.js': JS('''async () => {
        browser.test.onMessage.addListener(async msg => {
          if (msg === "request-perms-activeTab") {
            let granted = await new Promise(resolve => {
              browser.test.withHandlingUserInput(() => {
                resolve(
                  browser.permissions.request({ permissions: ["history"] })
                );
              });
            });
            browser.test.assertTrue(granted, "permission request succeeded");

            browser.test.sendMessage("request-perms-activeTab-ok");
          }
        });

        browser.test.sendMessage("activeTab-ready");
      }'''),
                'hidden.html': '<!DOCTYPE html><script src="hidden.js"></script>',
                'hidden.js': JS('''async () => {
        let resolved = false;

        browser.test.onMessage.addListener(async msg => {
          if (msg === "request-perms-hiddenTab") {
            let granted = await new Promise(resolve => {
              browser.test.withHandlingUserInput(() => {
                console.log("Hidden tab received the gesture for bookmarks");
                resolve(
                  browser.permissions.request({ permissions: ["bookmarks"] })
                );
              });
            });
            browser.test.assertTrue(granted, "permission request succeeded");

            resolved = true;

            browser.test.sendMessage("request-perms-hiddenTab-ok");
          } else if (msg === "hiddenTab-read-state") {
            browser.test.sendMessage("hiddenTab-state-value", resolved);
          }
        });

        browser.test.sendMessage("hiddenTab-ready");
      }'''),
            })
        extension.startup()
        extension.await_message('activeTab-ready')
        extension.await_message('hiddenTab-ready')

        # Call request() on a hidden window.
        extension.send_message('request-perms-hiddenTab')
        self.allow_until(extension, 'request-perms-hiddenTab-ok')
        # Call request() in the current window.
        extension.send_message('request-perms-activeTab')
        self.allow_until(extension, 'request-perms-activeTab-ok')

        extension.send_message('hiddenTab-read-state')
        self.is_(extension.await_message('hiddenTab-state-value'), True,
                 'initial request is resolved')
        extension.unload()

    def test_02_optional_permissions_dialog_shows_full_domains_list(self):
        for id, optional_permissions, domains in (
                ('api-and-no-domains@test-ext', ['history'], 0),
                ('single-domain@test-ext', [], 1),
                ('api-and-single-domain@test-ext', ['history'], 1),
                ('multiple-domains@test-ext', [], 10),
                ('api-and-multiple-domains@test-ext', ['history'], 10)):
            with self.subTest(id):
                self.verify_domains(id, optional_permissions, domains)

    def verify_domains(self, id, optional_permissions, domains):
        extension = self.load_extension(
            manifest={
                'name': id,
                'version': '1.0',
                'browser_specific_settings': {
                    'gecko': {'id': id},
                },
                'optional_permissions': optional_permissions + [
                    f'*://examplehost{i}.com/*' for i in range(domains)],
            },
            files={
                'extpage.html': '<!DOCTYPE html><script src="extpage.js"></script>',
                'extpage.js': JS('''function extpage() {
          browser.test.onMessage.addListener(async msg => {
            if (msg !== "optional-origins:request") {
              browser.test.fail(`Got unexpected test message ${msg}`);
              return;
            }

            const { optional_permissions } = browser.runtime.getManifest();
            const permissions = optional_permissions.filter(
              p => !p.startsWith("*://")
            );
            const origins = optional_permissions.filter(p =>
              p.startsWith("*://")
            );
            browser.test.withHandlingUserInput(() => {
              browser.permissions.request({
                permissions,
                origins,
              });
              browser.test.sendMessage("optional-origins:requested");
            });
          });
          browser.test.sendMessage("extpage:loaded");
        }'''),
            })
        extension.startup()
        page = self.open_tab(f'chrome-extension://{extension.id}/extpage.html')
        extension.await_message('extpage:loaded')
        extension.send_message('optional-origins:request')
        extension.await_message('optional-origins:requested')

        self.browser.wait_view('MdTextButton', Text='Allow')
        if domains > 1:
            # The prompt shows the first few of a long list, and a link to all.
            self.browser.click_view(self.browser.wait_view('Link', Text='Show all'))
            self.browser.wait_view('Link', Text='Show less')
        text = '\n'.join(view['Text'] or '' for view in self.browser.views('Label'))
        shown = [i for i in range(10) if f'examplehost{i}.com' in text]
        self.is_(shown, list(range(domains)), 'Got the expected domains listed in the prompt')

        self.browser.close_target(page)
        extension.unload()

    # Regression test for bug 2068184: the prompt of a standalone extension
    # window stays open, and its answer reaches the add-on.
    def test_03_request_permissions_in_popup_window(self):
        extension = self.load_extension(
            manifest={'optional_permissions': ['history']},
            background=JS('''function background() {
      browser.test.onMessage.addListener(async msg => {
        if (msg === "open-popup-window") {
          await browser.windows.create({ url: "extpage.html", type: "popup" });
          browser.test.sendMessage("popup-window-opened");
        }
      });
    }'''),
            files={
                'extpage.html': '<!DOCTYPE html><script src="extpage.js"></script>',
                'extpage.js': JS('''function extpage() {
        browser.test.onMessage.addListener(async msg => {
          if (msg !== "request-perms") {
            return;
          }
          const granted = await new Promise(resolve => {
            browser.test.withHandlingUserInput(() => {
              resolve(
                browser.permissions.request({ permissions: ["history"] })
              );
            });
          });
          browser.test.sendMessage("perms-requested", granted);
        });
        browser.test.sendMessage("extpage:loaded");
      }'''),
            })
        extension.startup()
        extension.send_message('open-popup-window')
        extension.await_message('popup-window-opened')
        extension.await_message('extpage:loaded')

        extension.send_message('request-perms')
        self.is_(self.allow_until(extension, 'perms-requested'), True,
                 'Expected permissions.request() to resolve with true')
        extension.unload()
