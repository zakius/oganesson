// Copyright 2026 The oganesson Authors
// You can use, redistribute, and/or modify this source code under
// the terms of the GPL-3.0 license that can be found in the LICENSE file.

#include "chrome/browser/ui/views/bookmarks/firefox_bookmark_context_menu.h"

#include "chrome/browser/extensions/context_menu_matcher.h"
#include "chrome/browser/extensions/firefox_bookmark_menus.h"
#include "chrome/browser/profiles/profile.h"
#include "chrome/browser/ui/bookmarks/bookmark_context_menu_controller.h"
#include "components/bookmarks/browser/bookmark_node.h"
#include "ui/menus/simple_menu_model.h"
#include "ui/views/controls/menu/menu_item_view.h"
#include "ui/views/controls/menu/menu_model_adapter.h"
#include "ui/views/controls/menu/submenu_view.h"

namespace {

// The node that the menu is for, or null for several. A permanent folder
// that the account has too is its local and its account node.
const bookmarks::BookmarkNode* MenuNode(
    const std::vector<raw_ptr<const bookmarks::BookmarkNode,
                              VectorExperimental>>& selection) {
  if (selection.size() == 1 || IsSelectionPermanentBookmarkFolder(selection)) {
    return selection[0];
  }
  return nullptr;
}

// Appends the views of `model`'s entries from `start` to `menu`, and of
// their submenus' entries to theirs.
void AppendViews(ui::MenuModel* model,
                 size_t start,
                 views::MenuItemView* menu) {
  for (size_t i = start; i < model->GetItemCount(); ++i) {
    // A separator has no MenuItemView.
    views::MenuItemView* item = views::MenuModelAdapter::AppendMenuItemFromModel(
        model, i, menu, model->GetCommandIdAt(i));
    ui::MenuModel* submenu = model->GetSubmenuModelAt(i);
    if (item && submenu) {
      AppendViews(submenu, 0, item);
    }
  }
}

}  // namespace

FirefoxBookmarkContextMenu::FirefoxBookmarkContextMenu(
    Profile* profile,
    ui::SimpleMenuModel* model,
    const std::vector<raw_ptr<const bookmarks::BookmarkNode,
                              VectorExperimental>>& selection)
    : model_(model), start_(model->GetItemCount()) {
  const bookmarks::BookmarkNode* node = MenuNode(selection);
  if (node) {
    items_ = std::make_unique<extensions::FirefoxBookmarkMenu>(profile, model,
                                                               *node);
    model_->SetMenuModelDelegate(this);
  }
}

FirefoxBookmarkContextMenu::~FirefoxBookmarkContextMenu() {
  // The menu owns the model and this, which goes first.
  if (model_->menu_model_delegate() == this) {
    model_->SetMenuModelDelegate(nullptr);
  }
}

void FirefoxBookmarkContextMenu::AppendTo(views::MenuItemView* menu) {
  menu_ = menu;
  first_view_ = menu->HasSubmenu() ? menu->GetSubmenu()->children().size() : 0;
  AppendViews(model_, start_, menu);
}

void FirefoxBookmarkContextMenu::OnMenuStructureChanged() {
  if (!menu_ || !menu_->HasSubmenu()) {
    return;
  }
  // The items' views go and come again from the model's items, which
  // FirefoxRefresh() keeps after the menu's own.
  views::SubmenuView* submenu = menu_->GetSubmenu();
  while (submenu->children().size() > first_view_) {
    menu_->RemoveMenuItem(submenu->children().back());
  }
  AppendViews(model_, start_, menu_);
  menu_->ChildrenChanged();
}

bool FirefoxBookmarkContextMenu::Handles(int command_id) const {
  return items_ &&
         extensions::ContextMenuMatcher::IsExtensionsCustomCommandId(
             command_id);
}

bool FirefoxBookmarkContextMenu::IsItemChecked(int command_id) const {
  return items_->IsCommandIdChecked(command_id);
}

bool FirefoxBookmarkContextMenu::IsCommandEnabled(int command_id) const {
  return items_->IsCommandIdEnabled(command_id);
}

bool FirefoxBookmarkContextMenu::IsCommandVisible(int command_id) const {
  return items_->IsCommandIdVisible(command_id);
}

void FirefoxBookmarkContextMenu::ExecuteCommand(int command_id,
                                                int event_flags) {
  items_->ExecuteCommand(command_id, event_flags);
}

void FirefoxBookmarkContextMenu::Shown() {
  if (items_) {
    items_->Shown();
  }
}

void FirefoxBookmarkContextMenu::Hidden() {
  if (items_) {
    items_->Hidden();
  }
}
