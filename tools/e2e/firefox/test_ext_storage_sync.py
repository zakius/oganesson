"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_storage_sync.js.

The add-ons' code is Firefox's, as it is. Of head_storage.js, see
head_storage.py. test_sync_reloading_extensions_works reads the data again
after extension.unload(), which in Firefox stops the add-on and here removes
it with its data: here the user turns the add-on off and on.

Left out: test_storage_sync_requires_real_id, since an add-on without an ID of
its own gets one from its folder here, and keeps it; and
test_storage_sync_sanitizes_internal_error, which breaks Gecko's
storageSyncService from the inside."""

import json

from firefox import head_storage
from extension_test_utils import EVENT_PAGE_ARGS, JS, FirefoxTest


class StorageSyncTest(FirefoxTest):
    browser_args = (*FirefoxTest.browser_args, *EVENT_PAGE_ARGS)

    def test_01_sync_reloading_extensions_works(self):
        extension = self.load_extension(
            manifest={
                'browser_specific_settings': {'gecko': {'id': 'my-extension-id@1'}},
                'permissions': ['storage'],
            },
            background=JS(head_storage.AFTER_RELOAD_BACKGROUND, json.dumps('sync')))
        extension.startup()
        self.assertEqual(extension.await_message('initialItems'), {}, 'No stored items at first')
        extension.await_finish('set-works')

        extension.set_enabled(False)
        extension.set_enabled(True)
        self.assertEqual(extension.await_message('initialItems'), {'a': 'b'},
                         'Expect sync stored items to be available after restart')
        extension.await_finish('set-works')
        extension.unload()

    def test_02_storage_sync(self):
        head_storage.test_background_page_storage(self, 'sync')

    def test_03_bytes_in_use(self):
        head_storage.test_background_storage_area_with_bytes_in_use(self, 'sync', True)

    def test_04_storage_onChanged_event_page(self):
        head_storage.test_storage_change_event_page(self, 'sync')

    def test_05_storage_sync_getBytesInUse(self):
        head_storage.test_get_bytes_in_use(self, 'sync')
