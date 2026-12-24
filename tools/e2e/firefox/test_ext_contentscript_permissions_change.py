"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_contentscript_permissions_change.js.

The add-ons' code is Firefox's, as it is; runtime.id is the browser's ID of
the add-on. Firefox's test grants and revokes host permissions behind the
add-ons' back. Here the user does so in chrome://extensions, once the add-ons
have started, since a new add-on has all of them."""

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import data_routes, developer_private, set_site_access

HOSTS = ['http://example.com/*', 'http://example.net/*']


class ContentScriptPermissionsChangeTest(FirefoxTest):
    hosts = ('example.com', 'example.net')
    routes = data_routes('file_sample.html')

    def start_extension(self, gecko_id, granted, **manifest):
        extension = self.load_extension(
            manifest={
                'manifest_version': 3,
                'browser_specific_settings': {'gecko': {'id': gecko_id}},
                'permissions': ['scripting'],
                'host_permissions': HOSTS,
                **manifest,
            },
            files={'cs.js': JS('''() => {
        browser.test.log(`${browser.runtime.id} script on ${location.host}`);
        browser.test.sendMessage(`${browser.runtime.id}_on_${location.host}`);
      }''')},
            background=JS('''() => {
      browser.test.onMessage.addListener(async (msg, origins) => {
        browser.test.log(`${browser.runtime.id} registering content scripts`);
        await browser.scripting.registerContentScripts([
          {
            id: "cs1",
            persistAcrossSessions: false,
            matches: origins,
            js: ["cs.js"],
          },
        ]);
        browser.test.sendMessage("done");
      });
    }'''))
        extension.startup()
        set_site_access(self, extension, 'ON_SPECIFIC_SITES')
        for host in granted:
            developer_private(self, 'addHostPermission', extension.id, host)
        return extension

    def check_script_runs(self, extension, host):
        page = self.open_tab(f'http://{host}/data/file_sample.html')
        extension.await_message(f'{extension.id}_on_{host}')
        self.browser.close_target(page)

    def test_contentscript_mv3_permissions(self):
        """Content scripts in MV3 enforce origin permissions."""
        # Alpha lists content scripts in the manifest.
        alpha = self.start_extension('alpha@test', HOSTS,
                                     content_scripts=[{'matches': HOSTS, 'js': ['cs.js']}])
        beta = self.start_extension('beta@test', ['http://example.net/*'])

        # Beta registers same content scripts using the scripting api.
        beta.send_message('register', HOSTS)
        beta.await_message('done')

        # Only Alpha has origin permissions for example.com.
        self.check_script_runs(alpha, 'example.com')

        developer_private(self, 'removeHostPermission', alpha.id, 'http://example.net/*')

        # Now only Beta has origin permissions for example.net. A script that
        # runs without them leaves its message, which fails unload().
        self.check_script_runs(beta, 'example.net')

        beta.unload()
        alpha.unload()
