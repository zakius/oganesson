"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_notifications.html.

MockAlertsService is the browser's own notification here: clickNotifications()
is a click on its popup, which doesn't close it, as on macOS in Firefox, and
closeNotifications() is notifications.clear() from a page of the add-on.

Left out: assertPersistentListeners(), which reads Gecko's primed listeners, and
test_buttons_unsupported, since this browser shows a notification's buttons,
which Firefox refuses."""

import base64

from extension_test_utils import EVENT_PAGE_ARGS, JS, TEST_API_FILE, FirefoxTest
from harness import wait_for

# A 1x1 PNG image.
IMAGE = base64.b64decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABAQMAAAAl21bKAAAAA1BMVEUAA'
    'ACnej3aAAAAAXRSTlMAQObYZgAAAApJREFUCNdjYAAAAAIAAeIhvDMAAAAASUVORK5CYII=')


class NotificationsTest(FirefoxTest):
    browser_args = (*FirefoxTest.browser_args, *EVENT_PAGE_ARGS)

    def load_notifier(self, background, manifest=None, files=None):
        extension = self.load_extension(
            manifest={'permissions': ['notifications'], **(manifest or {})},
            background=JS(background), files=files)
        # Unloading the previous add-on starts the old popup's exit animation.
        # Its bounds can still look settled while the next popup waits to slide in.
        wait_for(lambda: not self.browser.views('MessagePopupView'),
                 what='the previous notification popup to close')
        extension.startup()
        return extension

    def click_notification(self):
        self.browser.click_view(self.browser.wait_view('MessagePopupView'))

    def close_notification(self, extension, notification_id):
        page = self.browser.new_tab(f'chrome-extension://{extension.id}/{TEST_API_FILE}')
        page.wait_loaded("the add-on's page")
        page.eval(f'chrome.notifications.clear({notification_id!r}); 0')
        self.browser.close_target(page)

    def test_01_notification(self):
        extension = self.load_notifier(r'''async function background() {
    let opts = {
      type: "basic",
      title: "Testing Notification",
      message: "Carry on",
    };

    let id = await browser.notifications.create(opts);

    browser.test.sendMessage("running", id);
    browser.test.notifyPass("background test passed");
  }''')
        self.assertEqual(extension.await_message('running'), '0')
        extension.await_finish()
        extension.unload()

    def test_02_notification_events(self):
        extension = self.load_notifier(r'''async function background() {
    let opts = {
      type: "basic",
      title: "Testing Notification",
      message: "Carry on",
      // The popup would close by itself before the port's clicks.
      requireInteraction: true,
    };

    let createdId = "98";

    // Test an ignored listener.
    browser.notifications.onButtonClicked.addListener(function() {});

    // We cannot test onClicked listener without a mock
    // but we can attempt to add a listener.
    browser.notifications.onClicked.addListener(async function(id) {
      browser.test.assertEq(createdId, id, "onClicked has the expected ID");
      browser.test.sendMessage("notification-event", "clicked");
    });

    browser.notifications.onShown.addListener(async function listener(id) {
      browser.test.assertEq(createdId, id, "onShown has the expected ID");
      browser.test.sendMessage("notification-event", "shown");
    });

    browser.test.onMessage.addListener(async function(msg, expectedCount) {
      if (msg === "create-again") {
        let newId = await browser.notifications.create(createdId, opts);
        browser.test.assertEq(createdId, newId, "create returned the expected id.");
        browser.test.sendMessage("notification-created-twice");
      } else if (msg === "check-count") {
        let notifications = await browser.notifications.getAll();
        let ids = Object.keys(notifications);
        browser.test.assertEq(expectedCount, ids.length, `getAll() = ${ids}`);
        browser.test.sendMessage("check-count-result");
      }
    });

    // Test onClosed listener.
    browser.notifications.onClosed.addListener(function listener(id) {
      browser.test.assertEq(createdId, id, "onClosed received the expected id.");
      browser.test.sendMessage("notification-event", "closed");
    });

    await browser.notifications.create(createdId, opts);

    browser.test.sendMessage("notification-created-once");
  }''')

        def wait_for_event(name):
            self.assertEqual(extension.await_message('notification-event'), name)

        def check_count(count):
            extension.send_message('check-count', count)
            extension.await_message('check-count-result')

        extension.await_message('notification-created-once')
        wait_for_event('shown')
        check_count(1)
        for _ in range(2):
            self.click_notification()
            wait_for_event('clicked')
            check_count(1)
        self.close_notification(extension, '98')
        wait_for_event('closed')
        check_count(0)

        extension.send_message('create-again')
        extension.await_message('notification-created-twice')
        wait_for_event('shown')
        check_count(1)
        self.close_notification(extension, '98')
        wait_for_event('closed')
        check_count(0)
        extension.unload()

    def test_03_notifications_events_in_event_page(self):
        extension = self.load_notifier(
            r'''function background() {
    browser.notifications.onClicked.addListener(id => {
      browser.test.sendMessage("onClicked", id);
    });
    browser.notifications.onShown.addListener(id => {
      browser.test.sendMessage("onShown", id);
    });
    browser.notifications.onClosed.addListener(id => {
      browser.test.sendMessage("onClosed", id);
    });
  }''',
            manifest={'manifest_version': 3},
            files={
                'page.js': JS(r'''async function tabScript() {
    let id = await browser.notifications.create({
      type: "basic",
      title: "Testing Notification",
      message: "Carry on",
      // The popup would close by itself before the event page has stopped.
      requireInteraction: true,
    });
    browser.test.sendMessage("created_notification", id);
  }'''),
                'page.html': '<!DOCTYPE html><script src="page.js"></script>',
            })
        extension.terminate_background()
        tab = self.open_tab(f'chrome-extension://{extension.id}/page.html')
        created = extension.await_message('created_notification')
        self.assertTrue(created)
        self.assertEqual(extension.await_message('onShown'), created)
        extension.terminate_background()
        self.click_notification()
        self.assertEqual(extension.await_message('onClicked'), created)
        extension.terminate_background()
        self.close_notification(extension, created)
        self.assertEqual(extension.await_message('onClosed'), created)
        self.browser.close_target(tab)
        extension.unload()

    def test_04_notification_clear(self):
        extension = self.load_notifier(r'''function background() {
    let opts = {
      type: "basic",
      title: "Testing Notification",
      message: "Carry on",
    };

    let createdId = "99";

    browser.notifications.onShown.addListener(async id => {
      browser.test.assertEq(createdId, id, "onShown received the expected id.");
      let wasCleared = await browser.notifications.clear(id);
      browser.test.assertTrue(wasCleared, "notifications.clear returned true.");
    });

    browser.notifications.onClosed.addListener(id => {
      browser.test.assertEq(createdId, id, "onClosed received the expected id.");
      browser.test.notifyPass("background test passed");
    });

    browser.notifications.create(createdId, opts);
  }''')
        extension.await_finish()
        extension.unload()

    def test_05_notification_clear_before_shown(self):
        extension = self.load_notifier(r'''function background() {
    let opts = {
      type: "image",
      title: "Testing Icon Notification",
      message: "Test",
      iconUrl: "https://example.com/foobar"
    };

    let createdId = "before_shown";

    browser.notifications.onShown.addListener(async () => {
      browser.test.assertTrue(false, "onShown should not happen");
    });

    browser.notifications.onClosed.addListener(id => {
      browser.test.assertEq(createdId, id, "onClosed received the expected id.");
      browser.test.notifyPass("background test passed");
    });

    browser.notifications.create(createdId, opts);
    browser.notifications.clear(createdId);
  }''')
        extension.await_finish()
        extension.unload()

    def test_06_notifications_empty_getAll(self):
        extension = self.load_notifier(r'''async function background() {
    let notifications = await browser.notifications.getAll();

    browser.test.assertEq("object", typeof notifications, "getAll() returned an object");
    browser.test.assertEq(0, Object.keys(notifications).length, "the object has no properties");
    browser.test.notifyPass("getAll empty");
  }''')
        extension.await_finish('getAll empty')
        extension.unload()

    def test_07_notifications_populated_getAll(self):
        extension = self.load_notifier(r'''async function background() {
    let opts = {
      type: "basic",
      iconUrl: "a.png",
      title: "Testing Notification",
      message: "Carry on",
    };

    await browser.notifications.create("p1", opts);
    await browser.notifications.create("p2", opts);
    let notifications = await browser.notifications.getAll();

    browser.test.assertEq("object", typeof notifications, "getAll() returned an object");
    browser.test.assertEq(2, Object.keys(notifications).length, "the object has 2 properties");

    for (let notificationId of ["p1", "p2"]) {
      for (let key of Object.keys(opts)) {
        browser.test.assertEq(
          opts[key],
          notifications[notificationId][key],
          `the notification has the expected value for option: ${key}`
        );
      }
    }

    browser.test.notifyPass("getAll populated");
  }''', files={'a.png': IMAGE})
        extension.await_finish('getAll populated')
        extension.unload()

    def test_08_notifications_different_contexts(self):
        extension = self.load_notifier(r'''async function background() {
    let opts = {
      type: "basic",
      title: "Testing Notification",
      message: "Carry on",
    };

    let id = await browser.notifications.create(opts);

    browser.runtime.onMessage.addListener(async (message, sender) => {
      await browser.tabs.remove(sender.tab.id);

      // We should be able to clear the notification after creating and
      // destroying the tab.html page.
      let wasCleared = await browser.notifications.clear(id);
      browser.test.assertTrue(wasCleared, "The notification was cleared.");
      browser.test.notifyPass("notifications");
    });

    browser.tabs.create({url: browser.runtime.getURL("/tab.html")});
  }''', files={
            'tab.js': JS(r'''async function tabScript() {
    // We should be able to see the notification created in the background page
    // in this page.
    let notifications = await browser.notifications.getAll();
    browser.test.assertEq(1, Object.keys(notifications).length,
                          "One notification found.");
    browser.runtime.sendMessage("continue-test");
  }'''),
            'tab.html': '<!DOCTYPE html><html><head><meta charset="utf-8">'
                        '<script src="tab.js"></script></head></html>',
        })
        extension.await_finish('notifications')
        extension.unload()
