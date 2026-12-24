"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_notifications_incognito.js.

The add-on's page is Firefox's, as it is. Firefox's mock of its alerts service
closes each notification at once. Here the browser shows it, and another page of
the add-on closes it.

Left out: the mock's own checks, among them the flag that tells a private
window's notification, and so the page in a private window. Chromium opens a
"spanning" add-on's pages in normal windows only.
"""

from extension_test_utils import TEST_API_FILE, JS, FirefoxTest
from harness import wait_for


class NotificationsIncognitoTest(FirefoxTest):

    def test_01_notification_private_browsing_flag(self):
        extension = self.load_extension(
            incognito_override='spanning',
            manifest={
                'permissions': ['notifications'],
            },
            files={
                'page.html': '<meta charset="utf-8"><script src="page.js"></script>',
                'page.js': JS('''async function () {
        let closedPromise = new Promise(resolve => {
          browser.notifications.onClosed.addListener(resolve);
        });
        let createdId = await browser.notifications.create("notifid", {
          type: "basic",
          title: "titl",
          message: "msg",
        });
        let closedId = await closedPromise;
        browser.test.assertEq(createdId, closedId, "ID of closed notification");
        browser.test.assertEq(
          "{}",
          JSON.stringify(await browser.notifications.getAll()),
          "no notifications left"
        );
        browser.test.sendMessage("notification_closed");
      }'''),
            })
        extension.startup()

        content_page = self.browser.new_tab(f'chrome-extension://{extension.id}/page.html')

        closer = self.browser.new_tab(f'chrome-extension://{extension.id}/{TEST_API_FILE}')
        closer.wait_loaded("the add-on's page")
        wait_for(lambda: closer.eval('browser.notifications.getAll().then(all => "notifid" in all)'),
                 what='the notification')
        closer.eval('browser.notifications.clear("notifid").then(() => 0)')

        extension.await_message('notification_closed')
        self.browser.close_target(closer)
        self.browser.close_target(content_page)
        extension.unload()
