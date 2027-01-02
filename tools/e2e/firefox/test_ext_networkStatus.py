"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_networkStatus.js.

An add-on that the browser loads from a folder stands for Firefox's temporary
one. Firefox writes the reason to the console; here it is the error of the load,
which chrome://extensions shows.

Left out: test_networkStatus, which calls the API. Firefox gives networkStatus
only to Mozilla's own add-ons (isPrivileged), and this browser has none."""

import json

from extension_test_utils import FirefoxTest


class NetworkStatusTest(FirefoxTest):
    def load_error(self, name, **manifest):
        folder = self.browser.root / name
        folder.mkdir()
        (folder / 'manifest.json').write_text(json.dumps({
            'manifest_version': 2, 'name': name, 'version': '1',
            'browser_specific_settings': {'gecko': {'id': f'{name}@tests.mozilla.org'}},
            **manifest}))
        try:
            loaded = self.browser.pipe_call('Extensions.loadUnpacked', path=str(folder))['id']
        except RuntimeError as error:
            return str(error)
        self.browser.pipe_call('Extensions.uninstall', id=loaded)
        return None

    def test_networkStatus_permission(self):
        self.assertIn(
            "Using the privileged permission 'networkStatus' requires a privileged add-on",
            self.load_error('networkstatus-permission', permissions=['networkStatus']) or '')

    def test_optional_permission(self):
        # Not in Firefox's test: in optional_permissions it is only unknown.
        self.assertIsNone(self.load_error('networkstatus-optional',
                                          optional_permissions=['networkStatus']))
