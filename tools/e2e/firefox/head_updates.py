"""For the ports whose add-on updates from its own server (update_url).

This browser updates only an add-on installed from a .xpi, and only over https
with AMO's signature. So the add-on, which Firefox's test installs with
useAddonManager "permanent", is signed by the tests' own root here and installed
as the user does, from a page of example.com, and that server and its update are
https, with an update that the same root signed."""

import json
import shutil
import tempfile
from pathlib import Path

from extension_test_utils import FirefoxTest
from harness import Server, amo_signed, gecko_id, signature_root_arg, zipped
from test_browser_traffic import certificate
from test_firefox_add_ons import gecko_extension_id

HOST = 'example.com'
XPI = {'Content-Type': 'application/x-xpinstall'}


class UpdateTest(FirefoxTest):

    @classmethod
    def setUpClass(cls):
        folder = Path(tempfile.mkdtemp(prefix='oganesson-updates-'))
        cls.addClassCleanup(shutil.rmtree, folder, ignore_errors=True)
        page = (200, {'Content-Type': 'text/html'}, b'<link rel="icon" href="data:,">add-ons')
        cls.updates = Server({'/': page}, tls=certificate(folder, HOST))
        cls.addClassCleanup(cls.updates.stop)
        # An add-on without an update_url asks AMO.
        cls.host_rules = (f'MAP {HOST}:443 127.0.0.1:{cls.updates.port}',
                          'MAP addons.mozilla.org ~NOTFOUND', *cls.host_rules)
        cls.browser_args = (*cls.browser_args, signature_root_arg(), '--ignore-certificate-errors')
        super().setUpClass()

    def serve_xpi(self, path, files):
        """createTempWebExtensionFile(), and the server's registerFile()."""
        found = gecko_id(json.loads(files['manifest.json']))
        self.updates.routes[path] = (200, XPI, zipped(amo_signed(files, found)))

    def install(self, extension):
        """extension.startup(), for an add-on that updates."""
        self.serve_xpi('/add-on.xpi', extension.files)
        page = self.browser.download(f'https://{HOST}/', '/add-on.xpi')
        self.browser.accept_install_prompt()
        extension.id = gecko_extension_id(gecko_id(extension.manifest))
        extension.permanent = True
        extension.state = 'running'
        self.extensions.append(extension)
        self.wait_reports(lambda: extension.ready, 'the background to load')
        self.browser.close_target(page)

    def version(self, extension):
        """extension.version: the add-on's version on chrome://extensions."""
        return self.browser.extension_info(extension.id)['version']

    def check_for_updates(self, extension):
        """promiseFindAddonUpdates() and promiseCompleteAllInstalls(): one of
        the browser's own checks, which the add-on asks for here. The Update
        button of chrome://extensions installs an update at once, without
        runtime.onUpdateAvailable."""
        background = self.browser.extension_background(extension.id)
        try:
            background.eval('chrome.runtime.requestUpdateCheck(() => {})', gesture=False)
        finally:
            background.close()
