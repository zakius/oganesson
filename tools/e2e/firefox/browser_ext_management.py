"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_management.js.

Use the two unsigned XPIs Firefox serves, with the SHA-256 of the
theme. Check its frame colour in the browser window. Left out Gecko's
AddonManager installTelemetryInfo. This browser installs unsigned themes
too, so it asks the user first: accept its install prompt."""

import hashlib
import json

from extension_test_utils import JS, FirefoxTest
from firefox.head import colors_page
from firefox.head_themes import wait_colors
from firefox.head_updates import XPI
from harness import zipped
from test_firefox_add_ons import gecko_extension_id


class ManagementInstallTest(FirefoxTest):
    hosts = ('localhost',)
    routes = {}

    def test_management_install(self):
        extension = self.load_extension(
            manifest={
                'browser_action': {'browser_style': False, 'default_area': 'navbar'},
                'permissions': ['management'],
            },
            background=JS('''function background() {
      let addons;
      browser.test.onMessage.addListener((msg, init) => {
        addons = init;
        browser.test.sendMessage("ready");
      });
      browser.browserAction.onClicked.addListener(async () => {
        try {
          let { url, hash } = addons.shift();
          browser.test.log(
            `Installing XPI from ${url} with hash ${hash || "missing"}`
          );
          let { id } = await browser.management.install({ url, hash });
          let { type } = await browser.management.get(id);
          browser.test.sendMessage("installed", { id, type });
        } catch (e) {
          browser.test.log(`management.install() throws ${e}`);
          browser.test.sendMessage("failed", e.message);
        }
      });
    }'''))
        theme_id = 'tiger@persona.beard'
        theme = zipped({'manifest.json': json.dumps({
            'manifest_version': 2,
            'name': 'Tigers Matter',
            'version': '1.0',
            'browser_specific_settings': {'gecko': {'id': theme_id}},
            'theme': {'colors': {'frame': 'orange'}},
        })})
        other = zipped({'manifest.json': json.dumps({
            'manifest_version': 2,
            'name': "Tigers Don't Matter",
            'version': '1.0',
            'browser_specific_settings': {'gecko': {'id': 'other@web.extension'}},
        })})
        self.routes['/install_theme-1.0-fx.xpi'] = (200, XPI, theme)
        self.routes['/install_other-1.0-fx.xpi'] = (200, XPI, other)
        extension.startup()
        extension.send_message('addons', [{
            'url': self.server.url('/install_theme-1.0-fx.xpi', 'localhost'),
            'hash': 'sha256:' + hashlib.sha256(theme).hexdigest(),
        }, {
            'url': self.server.url('/install_other-1.0-fx.xpi', 'localhost'),
        }])
        extension.await_message('ready')

        self.browser.click_view(self.browser.toolbar_button(extension.id))
        self.browser.accept_install_prompt('Add theme')
        self.wait_reports(lambda: extension.messages, 'theme installation result')
        result, info = extension.messages.pop(0)
        self.is_(result, 'installed', f'Static web extension theme installed ({info})')
        if result == 'installed':
            self.is_(info['id'], theme_id, 'Static web extension theme ID')
            self.is_(info['type'], 'theme', 'Extension type is correct')
            page = colors_page(self.browser)
            wait_colors(page, 'Background is the new black', frame_active='#ffa500')
            self.browser.close_target(page)
            theme_addon = self.load_extension()
            theme_addon.id = gecko_extension_id(theme_id)
            theme_addon.permanent = True
            theme_addon.state = 'running'
            self.extensions.append(theme_addon)
            theme_addon.unload()

        self.browser.click_view(self.browser.toolbar_button(extension.id))
        self.wait_reports(lambda: extension.messages, 'ordinary extension installation result')
        self.is_(extension.messages.pop(0), ['failed', 'Incompatible addon'],
                 'Standard web extension rejected')
        extension.unload()
