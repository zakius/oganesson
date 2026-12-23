// Copyright 2026 The oganesson Authors
// You can use, redistribute, and/or modify this source code under
// the terms of the GPL-3.0 license that can be found in the LICENSE file.

#ifndef CHROME_BROWSER_UI_WEBUI_SIDE_PANEL_BOOKMARKS_FIREFOX_BOOKMARK_PAGE_MENU_H_
#define CHROME_BROWSER_UI_WEBUI_SIDE_PANEL_BOOKMARKS_FIREFOX_BOOKMARK_PAGE_MENU_H_

#include <vector>

#include "base/functional/callback.h"
#include "chrome/browser/extensions/firefox_bookmark_menus.h"
#include "chrome/browser/ui/webui/side_panel/bookmarks/bookmarks.mojom.h"
#include "ui/base/models/menu_model_delegate.h"
#include "ui/base/mojom/window_open_disposition.mojom.h"
#include "ui/menus/simple_menu_model.h"

namespace bookmarks {
class BookmarkNode;
}  // namespace bookmarks

namespace content {
class BrowserContext;
}  // namespace content

// Firefox add-ons (dubna's webextensions/README.md): their bookmark items in
// a context menu that a page draws itself: the bookmarks side panel's and the
// bookmark manager's (firefox_bookmark_manager_menu.h). The page shows
// GetItems(), and sends the clicks back. One of these is one showing of the
// menu: menus.onShown fires as it is made, onHidden as it goes.
class FirefoxBookmarkPageMenu : public ui::MenuModelDelegate {
 public:
  using Items = std::vector<side_panel::mojom::FirefoxMenuItemPtr>;

  // `items_changed` gets the new items when an add-on's menus.refresh()
  // changes them. The page has to take them: the command IDs of its old ones
  // may now be other items'.
  FirefoxBookmarkPageMenu(content::BrowserContext* context,
                          const bookmarks::BookmarkNode& node,
                          base::RepeatingCallback<void(Items)> items_changed);
  FirefoxBookmarkPageMenu(const FirefoxBookmarkPageMenu&) = delete;
  FirefoxBookmarkPageMenu& operator=(const FirefoxBookmarkPageMenu&) = delete;
  ~FirefoxBookmarkPageMenu() override;

  // The visible items. The pages' menus have no submenus, so a submenu's
  // items follow its title, which is a disabled item.
  Items GetItems() const;

  void Execute(int command_id, const ui::mojom::ClickModifiers& modifiers);

 private:
  // ui::MenuModelDelegate:
  void OnIconChanged(int command_id) override {}
  void OnMenuStructureChanged() override;

  // Without a delegate: GetItems() asks `menu_`, which fills the model, for
  // the items' state.
  ui::SimpleMenuModel model_{nullptr};
  extensions::FirefoxBookmarkMenu menu_;
  base::RepeatingCallback<void(Items)> items_changed_;
};

#endif  // CHROME_BROWSER_UI_WEBUI_SIDE_PANEL_BOOKMARKS_FIREFOX_BOOKMARK_PAGE_MENU_H_
