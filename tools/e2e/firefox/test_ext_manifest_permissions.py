"""Port of Firefox's
browser/components/extensions/test/xpcshell/test_ext_manifest_permissions.js.
"""

from extension_test_utils import JS, FirefoxTest


class ManifestPermissionsTest(FirefoxTest):

    def check_permission(self, namespace, manifest):
        for entry, expected in ((None, 'undefined'), (manifest, 'object')):
            extension = self.load_extension(manifest=entry, background=JS('''function background() {
      browser.test.sendMessage("typeof-namespace", {
        browser: typeof browser["%(namespace)s"],
        chrome: typeof chrome["%(namespace)s"],
      });
    }''' % {'namespace': namespace}))
            extension.startup()
            self.is_(extension.await_message('typeof-namespace'),
                     {'browser': expected, 'chrome': expected},
                     f'Type of {namespace} with the manifest {entry}')
            extension.unload()

    def test_01_action(self):
        self.check_permission('action', {'manifest_version': 3, 'action': {}})

    def test_02_browserAction(self):
        self.check_permission('browserAction', {'browser_action': {}})

    def test_03_pageAction(self):
        self.check_permission('pageAction', {'page_action': {}})
