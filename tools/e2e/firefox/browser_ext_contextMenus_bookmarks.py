"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_contextMenus_bookmarks.js.

The bookmarks sidebar is, in this browser, the bookmarks side panel, as in
browser_ext_contextMenus.py, whose helpers this port takes: its context menu
is its page's own (a cr-action-menu), which the port right-clicks with
DevTools' input and reads by its buttons. Of Firefox's three root folders,
the side panel has a row for the bookmark bar's only (toolbar_____): it lists
Other bookmarks' children at its top, without a folder row, and this browser
has no bookmarks menu (menu________ is Other bookmarks too,
firefox_bookmark_ids.h). The side panel lists only folders with bookmarks,
where Firefox's lists empty roots too, so the port first adds a bookmark to
the bookmark bar.

Left out: test_bookmark_sidebar_contextmenu_legacy, which runs the sidebar
task on Firefox's old bookmarks sidebar; this browser has one bookmarks side
panel. test_bookmark_library_contextmenu, which checks that the Library's
virtual entries in its left tree (All Bookmarks, History, Downloads, Tags)
have no add-on item: the bookmark manager has no such entries, only folders.
"""

import json

from firefox import head
from firefox.browser_ext_contextMenus import (
    TOOLBAR_FOLDER_ROW,
    close_webui_context_menu,
    open_webui_context_menu,
)
from extension_test_utils import JS
from harness import wait_for


def bookmark_context_menu_extension(test):
    return test.load_extension(
        manifest={
            'permissions': ['contextMenus', 'bookmarks'],
        },
        background=JS('''async function background() {
          const CONTEXT_ENTRY_LABEL = "Test Context Entry ";

          browser.contextMenus.create(
            {
              title: CONTEXT_ENTRY_LABEL,
              contexts: ["bookmark"],
              onclick: info => {
                browser.test.sendMessage(`clicked`, info.bookmarkId);
              },
            },
            () => {
              browser.test.assertEq(
                browser.runtime.lastError,
                null,
                "Created context menu"
              );
              browser.test.sendMessage("created", CONTEXT_ENTRY_LABEL);
            }
          );
        }'''))


class ContextMenusBookmarksTest(head.ContextMenuTest):

    def bookmarks_call(self, call):
        """A bookmarks API call (JavaScript, `chrome.bookmarks.<call>`) on the
        bookmark manager's page, which stands for Firefox's PlacesUtils."""
        page = self.open_tab('chrome://bookmarks')
        try:
            return page.eval(f'chrome.bookmarks.{call}')
        finally:
            self.browser.close_target(page)

    def show_bookmarks_side_panel(self):
        """SidebarController.show("viewBookmarksSidebar"): the bookmarks side
        panel, from the app menu; its page, once it lists the bookmark bar's
        folder."""
        self.browser.click_view(self.browser.wait_view('BrowserAppMenuButton'))
        menus = head.open_menus(self)
        app_menu = head.Menu(self, [item for group in menus[0] for item in group])
        bookmarks = head.open_submenu(self, app_menu.by_label('Bookmarks')[0])
        self.browser.click_view(bookmarks.by_label('Show bookmarks in side panel')[0])
        page = self.browser.page('chrome://bookmarks-side-panel.top-chrome/')
        wait_for(lambda: page.eval(f'!!{TOOLBAR_FOLDER_ROW}'),
                 what='the side panel to list the bookmark bar')
        return page

    def hide_side_panel(self):
        """SidebarController.hide(): the side panel's close button."""
        def button():
            return next((v for v in self.browser.views('ImageButton')
                         if v.visible and v['TooltipText'] == 'Close side panel'), None)
        self.browser.click_view(self.browser.wait_settled(button, what="the side panel's close button"))
        wait_for(lambda: not any(v.visible for v in self.browser.views('SidePanel')),
                 what='the side panel to close')

    def test_bookmark_sidebar_contextmenu(self):
        # The side panel lists the bookmark bar's folder once it has a bookmark.
        added_bookmark = self.bookmarks_call(
            'create({parentId: "1", title: "Test", url: "https://example.com"}).then(b => b.id)')
        self.addCleanup(self.bookmarks_call, f'remove({json.dumps(added_bookmark)})')

        side_panel = self.show_bookmarks_side_panel()

        extension = bookmark_context_menu_extension(self)
        extension.startup()
        context_entry_label = extension.await_message('created')

        # Firefox's rootFolderGuids: the bookmark bar's folder, the side
        # panel's only root folder row.
        for guid, row in [('toolbar_____', TOOLBAR_FOLDER_ROW)]:
            labels = open_webui_context_menu(side_panel, row)
            self.assertIn(context_entry_label.strip(), labels,
                          f'Extension menu item is present for {guid}.')
            close_webui_context_menu(side_panel, context_entry_label.strip())

            actual_bookmark_id = extension.await_message('clicked')
            self.assertEqual(actual_bookmark_id, guid, 'bookmarkIDs match')

        extension.unload()
        self.hide_side_panel()
