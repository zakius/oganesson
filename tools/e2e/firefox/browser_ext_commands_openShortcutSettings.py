"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_commands_openShortcutSettings.js.

The add-ons' code is Firefox's, with one change: Firefox's page for shortcuts,
a view of about:addons, is chrome://extensions/shortcuts here. The example.com
tab is a local server's. The page's view and parameter in about:addons are its
address here; it takes no add-on as a parameter, and shows every add-on's
shortcuts, so test_02 checks that it lists both add-ons.

Left out: the focus ring that about:addons draws around the add-on's card.
"""

from extension_test_utils import JS, FirefoxTest
from harness import Page, wait_for

SHORTCUTS = 'chrome://extensions/shortcuts'
EXAMPLE = 'http://example.com/'


def toggle_feature(key):
    return {
        'toggle-feature': {
            'suggested_key': {'default': key},
            'description': "Send a 'toggle-feature' event to the extension",
        },
    }


class CommandsOpenShortcutSettingsTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/': (200, {'Content-Type': 'text/html'},
                    b'<!DOCTYPE html><title>example.com</title>')}

    def load(self, extension_id, background, **manifest):
        """loadExtension()."""
        extension = self.load_extension(
            manifest={
                'permissions': ['tabs'],
                'browser_specific_settings': {'gecko': {'id': extension_id}},
                **manifest,
            },
            background=background)
        extension.startup()
        return extension

    def shortcuts_page(self):
        """The shortcuts page that the add-on opened, in the active tab."""
        target = wait_for(lambda: next((t for t in self.browser.targets()
                                        if t['type'] == 'page' and t['url'] == SHORTCUTS), None),
                          what=SHORTCUTS)
        page = Page(target)
        self.is_(page.eval('document.visibilityState', gesture=False), 'visible',
                 'AddonManager rendered shortcuts view')
        return page

    def test_01_shortcuts_tab(self):
        example_tab = self.open_tab(EXAMPLE)

        extension = self.load(
            'shortcuts@tests.mozilla.org',
            JS('''async function () {
      try {
        let [firstTab] = await browser.tabs.query({
          currentWindow: true,
          active: true,
        });

        browser.test.log("Open shortcuts page. Expect fresh load.");

        await browser.commands.openShortcutSettings();
        let [shortcutsTab] = await browser.tabs.query({
          currentWindow: true,
          active: true,
        });

        browser.test.assertTrue(
          shortcutsTab.id != firstTab.id,
          "Tab is a new tab"
        );
        browser.test.assertEq(
          "chrome://extensions/shortcuts",
          shortcutsTab.url,
          "Tab contains AddonManager"
        );

        browser.test.log("Switch tabs.");
        await browser.tabs.update(firstTab.id, { active: true });

        browser.test.log("Re-open shortcuts page. Expect tab re-selected.");
        await browser.commands.openShortcutSettings();
        let [reusedTab] = await browser.tabs.query({
          currentWindow: true,
          active: true,
        });

        browser.test.assertEq(
          shortcutsTab.id,
          reusedTab.id,
          "Tab is the same as the previous shortcuts tab"
        );
        browser.test.assertEq(
          "chrome://extensions/shortcuts",
          reusedTab.url,
          "Tab contains AddonManager"
        );

        browser.test.log("Remove shortcuts tab.");
        await browser.tabs.remove(reusedTab.id);

        browser.test.log("Re-open shortcuts page. Expect fresh load.");
        await browser.commands.openShortcutSettings();
        let [reopenedTab] = await browser.tabs.query({
          currentWindow: true,
          active: true,
        });

        browser.test.assertEq(
          "chrome://extensions/shortcuts",
          reopenedTab.url,
          "Tab contains AddonManager"
        );
        browser.test.assertTrue(
          reopenedTab.id != shortcutsTab.id,
          "Tab is a new tab"
        );

        await browser.tabs.remove(firstTab.id);
        await browser.tabs.remove(reopenedTab.id);
      } catch (error) {
        browser.test.fail(`Error: ${error} :: ${error.stack}`);
      }
      browser.test.sendMessage("background-done");
    }'''),
            commands=toggle_feature('F1'))

        extension.await_message('background-done')
        extension.unload()

    def test_02_shortcuts_view(self):
        example_tab = self.open_tab(EXAMPLE)

        extension1 = self.load(
            'extension1@tests.mozilla.org',
            JS('''function () {
      browser.test.sendMessage("background1-done");
    }'''),
            name='Extension 1', commands=toggle_feature('F1'))

        extension2 = self.load(
            'extension2@tests.mozilla.org',
            JS('''async function () {
      try {
        await browser.commands.openShortcutSettings();
      } catch (error) {
        browser.test.fail(`Error: ${error} :: ${error.stack}`);
      }
      browser.test.sendMessage("background2-done");
    }'''),
            name='Extension 2', commands=toggle_feature('F2'))

        extension1.await_message('background1-done')
        extension2.await_message('background2-done')

        page = self.shortcuts_page()
        cards = """(() => {
            const names = [];
            (function find(root) {
              for (const node of root.querySelectorAll('*')) {
                if (node.classList.contains('card-title')) names.push(node.textContent.trim());
                if (node.shadowRoot) find(node.shadowRoot);
              }
            })(document);
            return names;
          })()"""
        for name in ('Extension 1', 'Extension 2'):
            wait_for(lambda name=name: name in page.eval(cards, gesture=False),
                     what=f'the card of {name}')

        extension1.unload()
        extension2.unload()

        self.browser.close_target(page)
        self.browser.close_target(example_tab)

    def test_03_shortcuts_empty_commands(self):
        example_tab = self.open_tab(EXAMPLE)

        extension = self.load(
            'noshortcuts@tests.mozilla.org',
            JS('''async function () {
      try {
        await browser.commands.openShortcutSettings();
      } catch (error) {
        browser.test.fail(`Error: ${error} :: ${error.stack}`);
      }
      browser.test.sendMessage("background-done");
    }'''),
            commands={})

        extension.await_message('background-done')
        page = self.shortcuts_page()

        extension.unload()

        self.browser.close_target(page)
        self.browser.close_target(example_tab)

    def test_04_shortcuts_no_commands(self):
        example_tab = self.open_tab(EXAMPLE)

        extension = self.load(
            'noshortcuts@tests.mozilla.org',
            JS('''async function () {
      try {
        browser.test.assertTrue(
          !browser.commands?.openShortcutSettings,
          "openShortcutSettings not defined"
        );
      } catch (error) {
        browser.test.fail(`Error: ${error} :: ${error.stack}`);
      }
      browser.test.sendMessage("background-done");
    }'''))

        extension.await_message('background-done')
        extension.unload()

        self.browser.close_target(example_tab)
