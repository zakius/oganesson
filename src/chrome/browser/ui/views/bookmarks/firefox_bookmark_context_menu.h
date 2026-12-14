// Copyright 2026 The oganesson Authors
// You can use, redistribute, and/or modify this source code under
// the terms of the GPL-3.0 license that can be found in the LICENSE file.

#ifndef CHROME_BROWSER_UI_VIEWS_BOOKMARKS_FIREFOX_BOOKMARK_CONTEXT_MENU_H_
#define CHROME_BROWSER_UI_VIEWS_BOOKMARKS_FIREFOX_BOOKMARK_CONTEXT_MENU_H_

#include <memory>
#include <vector>

#include "base/memory/raw_ptr.h"
#include "ui/base/models/menu_model_delegate.h"

class Profile;

namespace bookmarks {
class BookmarkNode;
}  // namespace bookmarks

namespace extensions {
class FirefoxBookmarkMenu;
}  // namespace extensions

namespace ui {
class SimpleMenuModel;
}  // namespace ui

namespace views {
class MenuItemView;
}  // namespace views

// Firefox add-ons (dubna's webextensions/README.md): their bookmark items in
// the context menu of a bookmark or a folder (BookmarkContextMenu: the
// bookmark bar's, its folders' and the app menu's bookmarks), at the menu's
// end, as in Firefox (dubna's firefox_bookmark_menus.h). A menu for several
// bookmarks has none: Firefox's is for one node. The menu passes its
// delegate's calls for the items' command IDs here, and says when it opens
// and closes. A menus.refresh() while the menu is open changes the model's
// items (ContextMenuMatcher::FirefoxRefresh()), and this, the model's
// delegate, builds their views again: BookmarkContextMenu builds its views by
// hand, without a delegate of its own.
class FirefoxBookmarkContextMenu : public ui::MenuModelDelegate {
 public:
  // Appends the items for `selection` to `model`, the model that the menu was
  // built from.
  FirefoxBookmarkContextMenu(
      Profile* profile,
      ui::SimpleMenuModel* model,
      const std::vector<raw_ptr<const bookmarks::BookmarkNode,
                                VectorExperimental>>& selection);
  FirefoxBookmarkContextMenu(const FirefoxBookmarkContextMenu&) = delete;
  FirefoxBookmarkContextMenu& operator=(const FirefoxBookmarkContextMenu&) =
      delete;
  ~FirefoxBookmarkContextMenu() override;

  // Appends the items, with their submenus, to `menu`, the menu's root.
  // BookmarkContextMenu builds the views of the model's items before they
  // are appended, and of only its own submenu.
  void AppendTo(views::MenuItemView* menu);

  // Whether `command_id` is an item's, which the calls below take.
  bool Handles(int command_id) const;
  bool IsItemChecked(int command_id) const;
  bool IsCommandEnabled(int command_id) const;
  bool IsCommandVisible(int command_id) const;
  void ExecuteCommand(int command_id, int event_flags);

  // The menu opened: menus.onShown. Closed: menus.onHidden.
  void Shown();
  void Hidden();

  // ui::MenuModelDelegate:
  void OnIconChanged(int command_id) override {}
  void OnMenuStructureChanged() override;

 private:
  raw_ptr<ui::SimpleMenuModel> model_;
  // The menu's root, and where the items' views start in its submenu.
  raw_ptr<views::MenuItemView> menu_ = nullptr;
  size_t first_view_ = 0;
  // Where the items start in `model_`.
  size_t start_ = 0;
  // Null in a menu for several bookmarks.
  std::unique_ptr<extensions::FirefoxBookmarkMenu> items_;
};

#endif  // CHROME_BROWSER_UI_VIEWS_BOOKMARKS_FIREFOX_BOOKMARK_CONTEXT_MENU_H_
