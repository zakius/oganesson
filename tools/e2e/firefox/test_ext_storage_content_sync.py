"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_storage_content_sync.js.

The add-ons' code is Firefox's, as it is. Left out:
PromiseTestUtils.allowMatchingRejectionsGlobally(), which lets a rejection pass
in Firefox's test harness; it checks nothing. Of head_storage.js, see
head_storage.py."""

from firefox import head_storage
from extension_test_utils import FirefoxTest
from firefox.test_ext_storage_content_local import FILE_SAMPLE


class StorageContentSyncTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/data/file_sample.html': (200, {'Content-Type': 'text/html'}, FILE_SAMPLE)}

    def test_01_contentscript_storage_sync(self):
        head_storage.test_contentscript_storage(self, 'sync')

    def test_02_contentscript_bytes_in_use_sync(self):
        head_storage.test_contentscript_storage_sync_getBytesInUse(self, 'sync', True)
