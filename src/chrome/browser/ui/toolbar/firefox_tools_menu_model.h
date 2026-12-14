// Copyright 2026 The oganesson Authors
// You can use, redistribute, and/or modify this source code under
// the terms of the GPL-3.0 license that can be found in the LICENSE file.

#ifndef CHROME_BROWSER_UI_TOOLBAR_FIREFOX_TOOLS_MENU_MODEL_H_
#define CHROME_BROWSER_UI_TOOLBAR_FIREFOX_TOOLS_MENU_MODEL_H_

#include <memory>

#include "ui/menus/simple_menu_model.h"

class BrowserWindowInterface;

namespace extensions {
class FirefoxToolsMenu;
}  // namespace extensions

// Firefox add-ons (dubna's webextensions/README.md): the app menu's More
// tools is Firefox's Tools menu, which ends with the add-ons' tools_menu
// items (dubna's firefox_tools_menu.h). ToolsMenuModel derives from this
// model, which answers for those items and leaves the others to
// SimpleMenuModel and the app menu's delegate. The app menu tells it when
// More tools shows and hides, and rebuilds More tools after an add-on's
// menus.refresh() (app_menu.cc).
class FirefoxToolsMenuModel : public ui::SimpleMenuModel {
 public:
  explicit FirefoxToolsMenuModel(ui::SimpleMenuModel::Delegate* delegate);
  FirefoxToolsMenuModel(const FirefoxToolsMenuModel&) = delete;
  FirefoxToolsMenuModel& operator=(const FirefoxToolsMenuModel&) = delete;
  ~FirefoxToolsMenuModel() override;

  // ui::SimpleMenuModel:
  bool IsItemCheckedAt(size_t index) const override;
  bool IsEnabledAt(size_t index) const override;
  bool IsVisibleAt(size_t index) const override;
  void ActivatedAt(size_t index) override;
  void ActivatedAt(size_t index, int event_flags) override;
  void MenuWillShow() override;
  void MenuWillClose() override;

 protected:
  // Appends the add-ons' items for the window of `browser`.
  void AppendFirefoxItems(BrowserWindowInterface* browser);

 private:
  // Whether the entry at `index` is an add-on's item or submenu.
  bool IsFirefoxItemAt(size_t index) const;

  std::unique_ptr<extensions::FirefoxToolsMenu> firefox_items_;
};

#endif  // CHROME_BROWSER_UI_TOOLBAR_FIREFOX_TOOLS_MENU_MODEL_H_
