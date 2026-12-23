"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_storage_session_on_crash.js.

The add-on's code is Firefox's, as it is. Firefox's crashExtensionBackground()
crashes the add-on's process: here, the renderer of its background page."""

import json

from extension_test_utils import JS, FirefoxTest

BACKGROUND = JS('''async function background() {
  let before = await browser.storage.session.get();

  browser.storage.session.set({ count: (before.count ?? 0) + 1 });

  // Roundtrip the data through the parent process.
  let after = await browser.storage.session.get();

  browser.test.sendMessage("data", { before, after });
}''')


class StorageSessionOnCrashTest(FirefoxTest):

    def storage_session_after_crash(self, persistent):
        extension = self.load_extension(
            manifest={
                'permissions': ['storage'],
                'background': {'persistent': persistent},
            },
            background=BACKGROUND)

        extension.startup()

        data = extension.await_message('data')
        self.assertEqual(json.dumps(data['before']), '{}', 'Initial before storage is empty.')
        self.assertEqual(data['after'].get('count'), 1, 'After storage counter is correct.')

        # Crashing the extension process.
        extension.crash_background()
        extension.wakeup_background()

        data = extension.await_message('data')
        self.assertEqual(data['before'].get('count'), 1, 'Before storage counter is correct.')
        self.assertEqual(data['after'].get('count'), 2, 'After storage counter is correct.')

        extension.unload()

    def test_01_storage_session_after_crash_persistent(self):
        self.storage_session_after_crash(persistent=True)

    def test_02_storage_session_after_crash_event_page(self):
        self.storage_session_after_crash(persistent=False)
