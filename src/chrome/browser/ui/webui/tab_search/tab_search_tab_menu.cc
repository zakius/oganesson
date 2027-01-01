// Copyright 2026 The oganesson Authors
// You can use, redistribute, and/or modify this source code under
// the terms of the GPL-3.0 license that can be found in the LICENSE file.

#include "chrome/browser/ui/webui/tab_search/tab_search_tab_menu.h"

#include <utility>

#include "base/functional/bind.h"
#include "chrome/browser/ui/browser_window/public/browser_window_interface.h"
#include "chrome/browser/ui/tabs/tab_menu_model.h"
#include "chrome/browser/ui/tabs/tab_menu_model_delegate.h"
#include "components/tabs/public/tab_interface.h"
#include "content/public/browser/web_contents.h"
#include "ui/base/mojom/menu_source_type.mojom.h"
#include "ui/gfx/geometry/point.h"
#include "ui/gfx/geometry/rect.h"
#include "ui/views/widget/widget.h"

namespace {

TabStripModel* StripOf(tabs::TabInterface& tab) {
  return tab.GetBrowserWindowInterface()->GetTabStripModel();
}

}  // namespace

TabSearchTabMenu::TabSearchTabMenu(content::WebContents& tab_search,
                                   tabs::TabInterface& tab,
                                   const gfx::Point& point) {
  views::Widget* widget =
      views::Widget::GetTopLevelWidgetForNativeView(tab_search.GetNativeView());
  if (!widget) {
    return;  // Tab Search closed right after the click.
  }

  controller_ =
      std::make_unique<TabContextMenuController>(tab.GetHandle(), this);
  auto model = std::make_unique<TabMenuModel>(
      controller_.get(),
      TabMenuModelDelegate::From(tab.GetBrowserWindowInterface()), StripOf(tab),
      tab.GetHandle());
  TabMenuModel* tab_menu_model = model.get();
  controller_->LoadModel(std::move(model), tab_menu_model);

  // The menu's own Close runs this too, from inside `controller_`. The menu
  // code expects a command to delete its delegate, and the controller does
  // nothing after the command.
  tab_will_detach_subscription_ = tab.RegisterWillDetach(base::BindRepeating(
      [](TabSearchTabMenu* menu, tabs::TabInterface*,
         tabs::TabInterface::DetachReason) { menu->controller_.reset(); },
      base::Unretained(this)));

  controller_->RunMenuAt(
      point + tab_search.GetContainerBounds().OffsetFromOrigin(),
      ui::mojom::MenuSourceType::kMouse, widget);
}

TabSearchTabMenu::~TabSearchTabMenu() = default;

bool TabSearchTabMenu::IsContextMenuCommandChecked(
    TabStripModel::ContextMenuCommand command_id) {
  return false;
}

bool TabSearchTabMenu::IsContextMenuCommandEnabled(
    tabs::TabInterface* tab,
    TabStripModel::ContextMenuCommand command_id) {
  TabStripModel* strip = StripOf(*tab);
  return strip->IsContextMenuCommandEnabled(strip->GetIndexOfTab(tab),
                                            command_id);
}

bool TabSearchTabMenu::IsContextMenuCommandAlerted(
    TabStripModel::ContextMenuCommand command_id) {
  return false;
}

void TabSearchTabMenu::ExecuteContextMenuCommand(
    tabs::TabInterface* tab,
    TabStripModel::ContextMenuCommand command_id,
    int event_flags) {
  TabStripModel* strip = StripOf(*tab);
  strip->ExecuteContextMenuCommand(strip->GetIndexOfTab(tab), command_id);
}

bool TabSearchTabMenu::GetContextMenuAccelerator(int command_id,
                                                 ui::Accelerator* accelerator) {
  // The shortcuts act on the active tab, which is seldom the row's.
  return false;
}
