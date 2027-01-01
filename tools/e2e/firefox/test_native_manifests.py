"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_native_manifests.js, as it
runs on Linux.

Firefox's test calls NativeManifests.lookupManifest() and parseManifest() with
a mock context. Here an add-on with the same ID connects to the application
"test", which answers with its arguments: the first is the path of the manifest
that the browser found (lookup_application()). Without an answer the port closes
with "No such native application test", where lookupManifest() gives null.

Firefox's test has Gecko look in folders of its own: these are the browser's
own home directory, its XDG_CONFIG_HOME and, for the system's folder, a
/usr/lib/mozilla of the test's own (harness.Browser.system_mozilla). The
manifest's path is a program of the test's in place of /bin/cat.

test_parse_good_manifest and test_parse_invalid_manifest give parseManifest() a
manifest without a file. Here the manifests are files, so they are
test_03_good_manifest and the tests of each manifest Firefox refuses. In
test_16 the browser quits, where Firefox's test triggers
AsyncShutdown.profileBeforeChange.

Left out, as Gecko internals: the messages in Gecko's console, and the
manifest that lookupManifest() returns. The tasks for Windows alone are left
out too: test_nonstring_registry_entry and
test_forward_slashes_instead_of_backslashes_in_registry."""

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

from extension_test_utils import JS
from firefox.test_ext_native_messaging import INFO_BODY, TYPE_SLUG, NativeMessagingBase
from firefox.test_ext_native_messaging_unresponsive import WONTDIE_BODY

ID = 'extension@tests.mozilla.org'
NOT_FOUND = 'No such native application test'


class NativeManifestsBase(NativeMessagingBase):
    """The folders, and the add-on that looks an application up."""

    @classmethod
    def setUpClass(cls):
        cls.xdg_dir = Path(tempfile.mkdtemp(prefix='oganesson-xdg-config-'))
        cls.browser_env = {'XDG_CONFIG_HOME': str(cls.xdg_dir)}
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(cls.xdg_dir)

    @classmethod
    def setup_hosts(cls):
        cls.program = cls.write_script(cls.browser.root / 'info.py', INFO_BODY)
        cls.template_manifest = {
            'name': 'test',
            'description': 'this is only a test',
            'path': str(cls.program),
            'type': 'stdio',
            'allowed_extensions': [ID],
        }
        cls.global_dir = cls.browser.root / 'global'
        cls.user_test_json = cls.browser.home / '.mozilla' / TYPE_SLUG / 'test.json'
        cls.global_test_json = cls.global_dir / TYPE_SLUG / 'test.json'
        cls.xdg_test_json = cls.xdg_dir / 'mozilla' / TYPE_SLUG / 'test.json'
        for manifest in (cls.user_test_json, cls.global_test_json, cls.xdg_test_json):
            manifest.parent.mkdir(parents=True)

    @staticmethod
    def write_script(path, body):
        path.write_text(f'#!{sys.executable} -u\n{body}')
        path.chmod(0o755)
        return path

    def setUp(self):
        super().setUp()
        for manifest in (self.user_test_json, self.global_test_json, self.xdg_test_json):
            manifest.unlink(missing_ok=True)

    def write_manifest(self, path, manifest):
        path.write_text(manifest if isinstance(manifest, str) else json.dumps(manifest))

    def use_global_dir(self):
        """The browser restarts with `global_dir` as /usr/lib/mozilla."""
        if not self.browser.system_mozilla:
            self.browser.system_mozilla = self.global_dir
            self.restart_browser()

    def lookup_application(self):
        """The path of the manifest that the browser finds for "test", or the
        error of the port."""
        extension = self.load_extension(
            background=JS('''function background() {
              let port = browser.runtime.connectNative("test");
              port.onMessage.addListener(msg => {
                port.disconnect();
                browser.test.sendMessage("result", msg.args[1]);
              });
              port.onDisconnect.addListener(() => {
                browser.test.sendMessage("result", port.error && port.error.message);
              });
            }'''),
            manifest={
                'browser_specific_settings': {'gecko': {'id': ID}},
                'permissions': ['nativeMessaging'],
            })
        extension.startup()
        result = extension.await_message('result')
        extension.unload()
        return result


class NativeManifestsTest(NativeManifestsBase):

    def test_01_unauthorized_manifest(self):
        self.write_manifest(self.user_test_json, {
            **self.template_manifest, 'allowed_extensions': ['unauthorized@tests.mozilla.org']})
        self.is_(self.lookup_application(), NOT_FOUND,
                 'This extension does not have permission to use native manifest')

    def test_02_nonexistent_manifest(self):
        self.is_(self.lookup_application(), NOT_FOUND,
                 'lookupApplication returns null for non-existent application')

    def test_03_good_manifest(self):
        self.write_manifest(self.user_test_json, self.template_manifest)
        self.is_(self.lookup_application(), str(self.user_test_json),
                 'lookupApplication returns the correct path')

    def test_04_manifest_with_utf8_byte_order_mark(self):
        manifest = {**self.template_manifest, 'description': 'had BOM at start'}
        self.user_test_json.write_bytes(b'\xef\xbb\xbf' + json.dumps(manifest).encode())
        self.is_(self.lookup_application(), str(self.user_test_json),
                 'lookupApplication finds a good manifest despite BOM')

    def test_05_manifest_with_invalid_utf_8(self):
        manifest = json.dumps({**self.template_manifest, 'description': 'bad bytes'}).encode()
        self.user_test_json.write_bytes(manifest.replace(b'bad bytes', b'bad byte\xff'))
        self.is_(self.lookup_application(), NOT_FOUND,
                 'lookupApplication should reject file with invalid UTF8')

    def test_06_invalid_json(self):
        self.write_manifest(self.user_test_json, 'this is not valid json')
        self.is_(self.lookup_application(), NOT_FOUND, 'lookupApplication ignores bad json')

    def test_07_invalid_name(self):
        self.write_manifest(self.user_test_json, {**self.template_manifest, 'name': '../test'})
        self.is_(self.lookup_application(), NOT_FOUND,
                 'lookupApplication ignores an invalid name')

    def test_08_name_mismatch(self):
        self.write_manifest(self.user_test_json, {**self.template_manifest, 'name': 'not test'})
        self.is_(self.lookup_application(), NOT_FOUND,
                 'lookupApplication ignores mistmatch between json filename and name property')

    def test_09_missing_props(self):
        for prop in ('name', 'description', 'path', 'type', 'allowed_extensions'):
            manifest = dict(self.template_manifest)
            del manifest[prop]
            self.write_manifest(self.user_test_json, manifest)
            self.is_(self.lookup_application(), NOT_FOUND,
                     f'lookupApplication ignores missing {prop}')

    def test_10_invalid_type(self):
        self.write_manifest(self.user_test_json, {**self.template_manifest, 'type': 'bogus'})
        self.is_(self.lookup_application(), NOT_FOUND, 'lookupApplication ignores invalid type')

    def test_11_no_allowed_extensions(self):
        self.write_manifest(self.user_test_json, {
            **self.template_manifest, 'allowed_extensions': []})
        self.is_(self.lookup_application(), NOT_FOUND,
                 'lookupApplication ignores manifest with no allowed_extensions')

    def test_12_good_manifest_system_dir(self):
        self.use_global_dir()
        self.write_manifest(self.global_test_json, self.template_manifest)
        self.is_(self.lookup_application(), f'/usr/lib/mozilla/{TYPE_SLUG}/test.json',
                 'lookupApplication returns path in the system-wide directory')

    def test_13_user_dir_precedence(self):
        self.use_global_dir()
        self.write_manifest(self.global_test_json, self.template_manifest)
        self.write_manifest(self.user_test_json, self.template_manifest)
        self.is_(self.lookup_application(), str(self.user_test_json),
                 'lookupApplication returns the user-specific path when user-specific and '
                 'system-wide entries both exist')

    def test_14_xdg_dir_precedence(self):
        self.use_global_dir()
        for manifest in (self.xdg_test_json, self.user_test_json, self.global_test_json):
            self.write_manifest(manifest, self.template_manifest)
        self.is_(self.lookup_application(), str(self.xdg_test_json),
                 'lookupApplication prefers $XDG_CONFIG_HOME/mozilla over ~/.mozilla and the '
                 'system-wide directory')

        self.xdg_test_json.unlink()
        self.is_(self.lookup_application(), str(self.user_test_json),
                 'lookupApplication falls back to ~/.mozilla without a manifest in '
                 '$XDG_CONFIG_HOME/mozilla')

    def test_15_xdg_config_home_default(self):
        default = self.browser.home / '.config/mozilla' / TYPE_SLUG / 'test.json'
        default.parent.mkdir(parents=True)
        self.write_manifest(default, self.template_manifest)
        try:
            for value, message in (
                    ('', 'An empty XDG_CONFIG_HOME falls back to ~/.config'),
                    (os.path.relpath(self.browser.root / 'relative'), 'A relative XDG_CONFIG_HOME is ignored')):
                self.browser.extra_env['XDG_CONFIG_HOME'] = value
                self.restart_browser()
                self.is_(self.lookup_application(), str(default), message)
        finally:
            default.unlink()
            self.browser.extra_env['XDG_CONFIG_HOME'] = str(self.xdg_dir)
            self.restart_browser()

    # Test shutdown handling in NativeApp
    def test_16_native_app_shutdown(self):
        script = self.write_script(self.user_test_json.with_name('wontdie.py'), WONTDIE_BODY)
        extension_id = 'native@tests.mozilla.org'
        self.write_manifest(self.user_test_json.with_name('wontdie.json'), {
            'name': 'wontdie',
            'description': 'test async shutdown of native apps',
            'path': str(script),
            'type': 'stdio',
            'allowed_extensions': [extension_id],
        })
        extension = self.load_extension(
            background=JS('''function background() {
              // send a message and wait for the reply to make sure the app is running
              let port = browser.runtime.connectNative("wontdie");
              port.onMessage.addListener(msg => {
                browser.test.assertEq("test", msg, "Received test message");
                port.disconnect();
                browser.test.sendMessage("disconnected");
              });
              port.postMessage("test");
            }'''),
            manifest={
                'browser_specific_settings': {'gecko': {'id': extension_id}},
                'permissions': ['nativeMessaging'],
            })
        extension.startup()
        extension.await_message('disconnected')
        self.restart_browser()
        # native process exited
        self.wait_for_subprocess_exit()
