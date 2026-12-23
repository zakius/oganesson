"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_menus_events_after_context_destroy.js."""

from firefox import head
from extension_test_utils import JS


class MenusEventsAfterContextDestroyTest(head.ContextMenuTest):

    def test_subscribed_events_fired_after_context_destroy(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['menus'],
            },
            files={
                'page.html': '''<!DOCTYPE html>
                  <meta charset="utf-8"><script src="page.js"></script>
                  Extension Page
                ''',
                'page.js': JS('''async function () {
                  browser.menus.onShown.addListener(() => {
                    browser.test.sendMessage("menu-onShown");
                  });
                  browser.menus.onHidden.addListener(() => {
                    browser.test.sendMessage("menu-onHidden");
                  });
                  // Call an API method implemented in the parent process
                  // to ensure the menu listeners are subscribed in the
                  // parent process.
                  await browser.runtime.getBrowserInfo();
                  browser.test.sendMessage("page-loaded");
                }'''),
            })
        extension.startup()
        page_url = f'chrome-extension://{extension.id}/page.html'

        tab1 = self.open_tab(page_url)
        extension.await_message('page-loaded')
        tab2 = self.open_tab(page_url)
        extension.await_message('page-loaded')
        self.browser.close_target(tab1)

        head.open_context_menu(self, tab2, 'body')
        extension.await_message('menu-onShown')
        head.close_extension_context_menu(self)
        extension.await_message('menu-onHidden')

        self.browser.close_target(tab2)
        extension.unload()
