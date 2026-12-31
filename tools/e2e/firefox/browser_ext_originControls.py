"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_originControls.js.

Use the site access switches of chrome://extensions for the two
Firefox menus' permission changes. The test checks the events from those
changes and the add-on's submenu in both menus. Left out Firefox's own
attention dots, pin state, menu layout and localized labels, quarantine
dialog, and AddonManager's onPropertyChanged listener."""

from extension_test_utils import JS, FirefoxTest
from firefox import head
from firefox.head_contentscript import DUMMY, developer_private, set_site_access
from test_google_lens import png

BACKGROUND = JS('''async function () {
      browser.permissions.onAdded.addListener(({ origins }) => {
        browser.test.sendMessage("granted", origins.join());
      });
      browser.permissions.onRemoved.addListener(({ origins }) => {
        browser.test.sendMessage("revoked", origins.join());
      });

      browser.runtime.onInstalled.addListener(async () => {
        if (browser.menus) {
          let submenu = browser.menus.create({
            id: "parent",
            title: "submenu",
            contexts: ["action"],
          });
          browser.menus.create({
            id: "child1",
            title: "child1",
            parentId: submenu,
          });
          await new Promise(resolve => {
            browser.menus.create(
              {
                id: "child2",
                title: "child2",
                parentId: submenu,
              },
              resolve
            );
          });
        }

        browser.test.sendMessage("ready");
      });
    }''')
EXAMPLE = '*://example.com/*'


class OriginControlsTest(FirefoxTest):
    hosts = ('mochi.test', 'example.com')
    routes = {'/': DUMMY}

    def start(self, name, **permissions):
        extension = self.load_extension(
            manifest={
                'name': f'Test extension {name}',
                'manifest_version': 3,
                'browser_specific_settings': {'gecko': {'id': name}},
                'action': {'default_popup': 'popup.html', 'default_area': 'navbar'},
                'icons': {'16': 'red.png'},
                **permissions,
            },
            background=BACKGROUND,
            files={'red.png': png(16), 'popup.html': '<!DOCTYPE html><meta charset=utf-8>Test Popup'})
        extension.startup()
        extension.await_message('ready')
        return extension

    def test_all_sites(self):
        extension = self.start('ext4@test', host_permissions=['<all_urls>'],
                               optional_host_permissions=['<all_urls>'])
        tab = self.open_tab('http://mochi.test:8888/')
        set_site_access(self, extension, 'ON_CLICK')
        self.is_(extension.await_message('revoked', timeout=10), '<all_urls>', 'Revoked all sites')
        set_site_access(self, extension, 'ON_ALL_SITES')
        self.is_(extension.await_message('granted', timeout=10), '<all_urls>', 'Granted all sites')
        extension.unload()
        self.browser.close_target(tab)

    def test_grant_and_revoke(self):
        second = self.start('ext2@test', permissions=['activeTab'], host_permissions=[EXAMPLE])
        third = self.start('ext3@test', host_permissions=['<all_urls>'])
        for extension in (second, third):
            set_site_access(self, extension, 'ON_SPECIFIC_SITES')
        developer_private(self, 'addHostPermission', third.id, EXAMPLE)
        # Firefox grants the initial origins before startup.
        for extension in (second, third):
            extension.flush()
            extension.messages.clear()
        tab = self.open_tab('http://example.com/')
        developer_private(self, 'addHostPermission', second.id, EXAMPLE)
        self.is_(second.await_message('granted', timeout=10), EXAMPLE, 'Granted example.com')
        developer_private(self, 'removeHostPermission', third.id, EXAMPLE)
        self.is_(third.await_message('revoked', timeout=10), EXAMPLE, 'Revoked example.com')
        second.unload()
        third.unload()
        self.browser.close_target(tab)

    def test_submenus(self):
        extension = self.start('submenus@test', permissions=['menus'])
        tab = self.open_tab('about:blank')
        for pinned in (True, False):
            head.pin_to_toolbar(self, extension, pinned)
            if pinned:
                menu = head.open_action_context_menu(self, extension, 'browser')
            else:
                head.open_extensions_panel(self)
                menu = head.open_unified_extensions_context_menu(self, extension.manifest['name'])
            for _ in range(3):
                item, = menu.by_label('submenu')
                submenu = head.open_submenu(self, item)
                self.assertEqual([head.label_of(child) for child in submenu.items], ['child1', 'child2'])
                self.browser.key('Left')
                menu = head.first_menu(self)
            head.close_context_menu(self)
            if not pinned:
                head.close_extensions_panel(self)
        self.browser.close_target(tab)
        extension.unload()
