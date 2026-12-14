// Copyright 2026 The oganesson Authors
// You can use, redistribute, and/or modify this source code under
// the terms of the GPL-3.0 license that can be found in the LICENSE file.

#include "chrome/browser/ui/toolbar/firefox_tools_menu_model.h"

#include "chrome/browser/extensions/firefox_tools_menu.h"
#include "chrome/browser/profiles/profile.h"
#include "chrome/browser/ui/browser_window/public/browser_window_interface.h"
#include "components/tabs/public/tab_interface.h"
#include "content/public/browser/web_contents.h"

FirefoxToolsMenuModel::FirefoxToolsMenuModel(
    ui::SimpleMenuModel::Delegate* delegate)
    : SimpleMenuModel(delegate) {}

FirefoxToolsMenuModel::~FirefoxToolsMenuModel() = default;

bool FirefoxToolsMenuModel::IsItemCheckedAt(size_t index) const {
  if (IsFirefoxItemAt(index)) {
    return firefox_items_->IsCommandIdChecked(GetCommandIdAt(index));
  }
  return SimpleMenuModel::IsItemCheckedAt(index);
}

bool FirefoxToolsMenuModel::IsEnabledAt(size_t index) const {
  if (IsFirefoxItemAt(index)) {
    return firefox_items_->IsCommandIdEnabled(GetCommandIdAt(index));
  }
  return SimpleMenuModel::IsEnabledAt(index);
}

bool FirefoxToolsMenuModel::IsVisibleAt(size_t index) const {
  if (IsFirefoxItemAt(index)) {
    return firefox_items_->IsCommandIdVisible(GetCommandIdAt(index));
  }
  return SimpleMenuModel::IsVisibleAt(index);
}

void FirefoxToolsMenuModel::ActivatedAt(size_t index) {
  ActivatedAt(index, 0);
}

void FirefoxToolsMenuModel::ActivatedAt(size_t index, int event_flags) {
  if (IsFirefoxItemAt(index)) {
    firefox_items_->ExecuteCommand(GetCommandIdAt(index), event_flags);
    return;
  }
  SimpleMenuModel::ActivatedAt(index, event_flags);
}

// Not SimpleMenuModel's, which tell the delegate: the app menu's delegate
// takes MenuClosed() for the whole app menu, which ends its in-product help
// highlight (HighlightingSimpleMenuModelDelegate).
void FirefoxToolsMenuModel::MenuWillShow() {
  if (firefox_items_) {
    firefox_items_->Shown();
  }
}

void FirefoxToolsMenuModel::MenuWillClose() {
  if (firefox_items_) {
    firefox_items_->Hidden();
  }
}

void FirefoxToolsMenuModel::AppendFirefoxItems(
    BrowserWindowInterface* browser) {
  content::WebContents* active_tab = nullptr;
  if (tabs::TabInterface* tab = browser->GetActiveTabInterface()) {
    active_tab = tab->GetContents();
  }
  firefox_items_ = std::make_unique<extensions::FirefoxToolsMenu>(
      browser->GetProfile(), active_tab, this);
}

bool FirefoxToolsMenuModel::IsFirefoxItemAt(size_t index) const {
  return firefox_items_ &&
         extensions::FirefoxToolsMenu::IsCommand(GetCommandIdAt(index));
}
