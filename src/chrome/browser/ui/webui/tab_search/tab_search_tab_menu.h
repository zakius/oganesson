// Copyright 2026 The oganesson Authors
// You can use, redistribute, and/or modify this source code under
// the terms of the GPL-3.0 license that can be found in the LICENSE file.

#ifndef CHROME_BROWSER_UI_WEBUI_TAB_SEARCH_TAB_SEARCH_TAB_MENU_H_
#define CHROME_BROWSER_UI_WEBUI_TAB_SEARCH_TAB_SEARCH_TAB_MENU_H_

#include <memory>

#include "base/callback_list.h"
#include "chrome/browser/ui/tabs/tab_strip_model.h"
#include "chrome/browser/ui/views/tabs/tab/tab_context_menu_controller.h"

namespace content {
class WebContents;
}

namespace gfx {
class Point;
}

namespace tabs {
class TabInterface;
}

// The tab strip's context menu, opened on a tab's row in Tab Search, as
// Firefox's list of all tabs has it. The tab may be in another window than
// Tab Search, so the menu belongs to Tab Search's widget and its commands go
// to the tab's own strip.
class TabSearchTabMenu : public TabContextMenuController::Delegate {
 public:
  // Opens the menu of `tab` at `point`, in `tab_search`'s coordinates.
  TabSearchTabMenu(content::WebContents& tab_search,
                   tabs::TabInterface& tab,
                   const gfx::Point& point);
  TabSearchTabMenu(const TabSearchTabMenu&) = delete;
  TabSearchTabMenu& operator=(const TabSearchTabMenu&) = delete;
  ~TabSearchTabMenu() override;

  // TabContextMenuController::Delegate:
  bool IsContextMenuCommandChecked(
      TabStripModel::ContextMenuCommand command_id) override;
  bool IsContextMenuCommandEnabled(
      tabs::TabInterface* tab,
      TabStripModel::ContextMenuCommand command_id) override;
  bool IsContextMenuCommandAlerted(
      TabStripModel::ContextMenuCommand command_id) override;
  void ExecuteContextMenuCommand(tabs::TabInterface* tab,
                                 TabStripModel::ContextMenuCommand command_id,
                                 int event_flags) override;
  bool GetContextMenuAccelerator(int command_id,
                                 ui::Accelerator* accelerator) override;

 private:
  // Null once the tab has left its window: the menu's model points to the
  // window's strip, which may go away before Tab Search does.
  std::unique_ptr<TabContextMenuController> controller_;
  base::CallbackListSubscription tab_will_detach_subscription_;
};

#endif  // CHROME_BROWSER_UI_WEBUI_TAB_SEARCH_TAB_SEARCH_TAB_MENU_H_
