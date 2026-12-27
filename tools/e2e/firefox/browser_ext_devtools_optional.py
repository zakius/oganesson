"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_devtools_optional.js.

checkEnabled() is left out: it reads the pref devtools.webextensions.*.enabled
of Firefox's DevTools options. Whether the toolbox runs the add-on's devtools
page stands for it, and for assertDevToolsExtensionEnabled(). The user clicks
Allow in the prompts, which Firefox's test turns off with a pref. When the
add-on asks for devtools again, no prompt shows: Chromium remembers what the
user granted."""

from extension_test_utils import JS, FirefoxTest
from firefox import head_devtools
from harness import wait_for

ORIGINS = {'permissions': [], 'origins': ['*://mochi.test/*']}
DEVTOOLS = {'permissions': ['devtools'], 'origins': []}


class DevToolsOptionalTest(FirefoxTest):
    hosts = ('mochi.test',)
    routes = head_devtools.ROUTES

    def test_devtools_optional_permission(self):
        tab = self.open_tab('http://mochi.test:8888/')

        extension = self.load_extension(
            background=JS('''function background() {
              browser.test.onMessage.addListener(async (msg, perm) => {
                if (msg === "request") {
                  let granted = await new Promise(resolve => {
                    browser.test.withHandlingUserInput(() => {
                      resolve(browser.permissions.request(perm));
                    });
                  });
                  browser.test.assertTrue(granted, "permission request succeeded");
                  browser.test.sendMessage("done");
                } else if (msg === "revoke") {
                  await browser.permissions.remove(perm);
                  browser.test.sendMessage("done");
                }
              });
            }'''),
            manifest={
                'optional_permissions': ['devtools', '*://mochi.test/*'],
                'devtools_page': 'devtools_page.html',
            },
            files={
                'devtools_page.html': head_devtools.create_page('devtools_page.js'),
                'devtools_page.js': JS('''function devtools_page() {
                  browser.test.sendMessage("devtools_page_loaded");
                }'''),
            })
        extension.startup()

        # Open the devtools first, then request permission.
        toolbox = head_devtools.open_toolbox_for_tab(self, tab)
        head_devtools.check_no_devtools_page(self, extension)

        # An unrelated permission doesn't start the devtools page.
        self.send_message_with_user_input(extension, 'done', 'request', ORIGINS)
        head_devtools.check_no_devtools_page(self, extension)

        # The devtools permission does.
        self.send_message_with_user_input(extension, 'done', 'request', DEVTOOLS)
        extension.await_message('devtools_page_loaded')
        self.is_(len(head_devtools.devtools_pages(self, extension)), 1, 'The devtools page runs')

        # It stays when the unrelated permission goes.
        extension.send_message('revoke', ORIGINS)
        extension.await_message('done')
        self.is_(len(head_devtools.devtools_pages(self, extension)), 1, 'The devtools page stays')

        # And goes with the devtools permission.
        extension.send_message('revoke', DEVTOOLS)
        extension.await_message('done')
        wait_for(lambda: not head_devtools.devtools_pages(self, extension),
                 what='the devtools page to go')
        self.assertTrue(toolbox.is_open())

        toolbox.close()

        self.send_message_with_user_input(extension, 'done', 'request', DEVTOOLS)

        toolbox = head_devtools.open_toolbox_for_tab(self, tab)
        extension.await_message('devtools_page_loaded')
        extension.unload()

        toolbox.close()
        self.browser.close_target(tab)
