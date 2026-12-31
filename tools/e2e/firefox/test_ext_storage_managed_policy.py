"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_storage_managed_policy.js.

Set the policy in the browser's private /etc before startup, with the
browser's ID and a schema for the managed key (head_storage_managed.py)."""

from extension_test_utils import JS, FirefoxTest
from firefox.head_storage_managed import managed_extension


class StorageManagedPolicyTest(FirefoxTest):

    def test_storage_managed_policy(self):
        extension = managed_extension(
            self, 'test-storage-managed-policy@mozilla.com', {'string': 'value'},
            {'string': {'type': 'string'}},
            background=JS('''async function () {
      let str = await browser.storage.managed.get("string");
      browser.test.sendMessage("results", str);
    }'''))
        self.assertEqual(extension.await_message('results'), {'string': 'value'})
        extension.unload()
