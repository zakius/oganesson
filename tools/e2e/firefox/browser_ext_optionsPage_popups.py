"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_optionsPage_popups.js.

The add-ons' code is Firefox's, as it is. The context menu opens with a
real right click on the link, where Firefox's test dispatches a contextmenu
event. Firefox's items for opening the link in a tab and in a private window
and for copying it are this browser's items of the context menu. Left out: the
item for a container, which Firefox's test expects only with containers on.
"""

import time

from extension_test_utils import JS, FirefoxTest
from firefox import head
from firefox.head_options_ui import BACKGROUND, OPTIONS_HTML, OPTIONS_SCRIPT, options_page

LINK = 'http://mochi.test:8888/'

# Where the options page is in the chrome://extensions page: the first
# <extensionoptions>, in the dialog's shadow tree.
DIALOG_POINT = '''(() => {
  const find = root => {
    for (const element of root.querySelectorAll('*')) {
      const found = element.localName === 'extensionoptions' ? element :
          element.shadowRoot && find(element.shadowRoot);
      if (found) {
        return found;
      }
    }
    return null;
  };
  const rect = find(document).getBoundingClientRect();
  return [rect.left, rect.top];
})()'''


class OptionsPagePopupsTest(FirefoxTest):

    def open_context_menu(self, extensions_tab, page):
        """openContextMenuInOptionsPage()."""
        contents = head.window_view(self, 'ContentsWebView')
        # The dialog still moves and grows after its page has loaded.
        still_since, place = time.monotonic(), None
        while time.monotonic() - still_since < 0.5:
            now = extensions_tab.eval(DIALOG_POINT), head.point(page, 'a')
            if now != place:
                still_since, place = time.monotonic(), now
            time.sleep(0.05)
        (left, top), (x, y) = place
        self.browser.xdotool('mousemove', str(contents.bounds['x'] + int(left + x)),
                             str(contents.bounds['y'] + int(top + y)), 'click', '3')
        return head.first_menu(self)

    def test_01_tab_options_popups(self):
        extension = self.load_extension(
            use_addon_manager='temporary',
            manifest={
                'permissions': ['tabs', 'menus'],
                'options_ui': {
                    'page': 'options.html',
                },
            },
            files={
                'options.html': OPTIONS_HTML % LINK,
                'options.js': OPTIONS_SCRIPT,
            },
            background=JS('''async function backgroundScript() {
    browser.menus.onShown.addListener(info => {
      browser.test.sendMessage("extension-menus-onShown", info);
    });

    await browser.menus.create({
      id: "sidebaronly",
      title: "sidebaronly",
      viewTypes: ["sidebar"],
    });
    await browser.menus.create({
      id: "tabonly",
      title: "tabonly",
      viewTypes: ["tab"],
    });
    await browser.menus.create({ id: "anypage", title: "anypage" });

    browser.runtime.openOptionsPage();
  }'''))

        extensions_tab = self.open_tab('chrome://extensions')
        extension.startup()
        page_url = extension.await_message('options-page:loaded')

        page = options_page(self, extension)
        menu = self.open_context_menu(extensions_tab, page)
        labels = [head.label_of(item) for item in menu.items]
        for wanted in ('new tab', 'window', 'Copy link'):
            self.check(any(wanted.lower() in label.lower() for label in labels),
                       f'an item for the link ({wanted}) should not be hidden: {labels}')

        details = extension.await_message('extension-menus-onShown')
        self.check(details.pop('targetElementId', None) is not None,
                   'Got a targetElementId in the menu details')
        self.is_(details, {
            'menuIds': ['anypage'],
            'contexts': ['link', 'all'],
            'frameId': 0,
            'editable': False,
            'linkText': 'options page link',
            'linkUrl': LINK,
            'pageUrl': page_url,
        }, 'Got the expected menu details from menus.onShown')

        head.close_context_menu(self)
        page.close()
        self.browser.close_target(extensions_tab)
        extension.unload()

    def test_02_overrideContext_in_options_page(self):
        extension = self.load_extension(
            use_addon_manager='temporary',
            manifest={
                'permissions': ['tabs', 'menus', 'menus.overrideContext'],
                'options_ui': {
                    'page': 'options.html',
                },
            },
            files={
                'options.html': OPTIONS_HTML % LINK,
                'options.js': JS('''function optionsScript() {
    document.addEventListener(
      "contextmenu",
      () => {
        browser.menus.overrideContext({});
        browser.test.sendMessage("contextmenu-overridden");
      },
      { once: true }
    );
    browser.test.sendMessage("options-page:loaded");
  }'''),
            },
            background=JS('''async function background() {
      // Expected to match and be shown.
      await new Promise(resolve => {
        browser.menus.create({ id: "bg_1_1", title: "bg_1_1" });
        browser.menus.create({ id: "bg_1_2", title: "bg_1_2" });
        // Expected to not match and be hidden.
        browser.menus.create(
          {
            id: "bg_1_3",
            title: "bg_1_3",
            targetUrlPatterns: ["*://nomatch/*"],
          },
          // menus.create returns a number and gets a callback, the order
          // is deterministic and so we just need to wait for the last one.
          resolve
        );
      });
      browser.runtime.openOptionsPage();
    }'''))

        extensions_tab = self.open_tab('chrome://extensions')
        extension.startup()
        extension.await_message('options-page:loaded')

        page = options_page(self, extension)
        menu = self.open_context_menu(extensions_tab, page)
        extension.await_message('contextmenu-overridden')
        self.is_([head.label_of(item) for item in menu.items], ['bg_1_1', 'bg_1_2'],
                 'Expected only extension menu items')

        head.close_context_menu(self)
        page.close()
        self.browser.close_target(extensions_tab)
        extension.unload()
