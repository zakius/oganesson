// Copyright 2026 The oganesson Authors
// You can use, redistribute, and/or modify this source code under
// the terms of the GPL-3.0 license that can be found in the LICENSE file.

#include "chrome/browser/ui/extensions/firefox_sidebar_windows.h"

#include "chrome/browser/profiles/profile.h"
#include "chrome/browser/ui/browser_window/public/browser_window_interface.h"
#include "chrome/browser/ui/browser_window/public/browser_window_interface_iterator.h"
#include "chrome/browser/ui/side_panel/side_panel_entry_id.h"
#include "chrome/browser/ui/side_panel/side_panel_entry_key.h"
#include "chrome/browser/ui/side_panel/side_panel_enums.h"
#include "chrome/browser/ui/side_panel/side_panel_registry.h"
#include "chrome/browser/ui/side_panel/side_panel_ui.h"
#include "chrome/common/extensions/api/side_panel/firefox_sidebar_action.h"
#include "extensions/browser/extension_registry.h"
#include "extensions/common/extension.h"
#include "extensions/common/extension_set.h"
#include "extensions/common/firefox_add_on.h"

namespace extensions {

void ShowFirefoxSidebar(BrowserWindowInterface& window,
                        const ExtensionId& extension_id) {
  // A window of a web app or a popup has no sidebar in Firefox.
  if (window.GetType() != BrowserWindowInterface::TYPE_NORMAL) {
    return;
  }
  SidePanelUI* const side_panel = SidePanelUI::From(&window);
  SidePanelRegistry* const registry = SidePanelRegistry::From(&window);
  const SidePanelEntryKey key(SidePanelEntryId::kExtension, extension_id);
  if (side_panel && registry && registry->GetEntryForKey(key)) {
    side_panel->Show(key, SidePanelOpenTrigger::kExtensionEntryRegistered,
                     /*suppress_animations=*/true);
  }
}

void ShowFirefoxSidebarOfLastWindow(BrowserWindowInterface& window) {
  BrowserWindowInterface* last_window = nullptr;
  ForEachCurrentBrowserWindowInterfaceOrderedByActivation(
      [&](BrowserWindowInterface* other) {
        if (other == &window) {
          return true;
        }
        last_window = other;
        return false;
      });
  if (!last_window || last_window->GetProfile() != window.GetProfile()) {
    return;
  }
  SidePanelUI* const side_panel = SidePanelUI::From(last_window);
  if (!side_panel) {
    return;
  }
  for (const auto& extension :
       ExtensionRegistry::Get(window.GetProfile())->enabled_extensions()) {
    if (IsFirefoxAddOn(*extension) && IsFirefoxSidebar(*extension) &&
        side_panel->IsSidePanelEntryShowing(
            SidePanelEntryKey(SidePanelEntryId::kExtension, extension->id()))) {
      ShowFirefoxSidebar(window, extension->id());
      return;
    }
  }
}

}  // namespace extensions
