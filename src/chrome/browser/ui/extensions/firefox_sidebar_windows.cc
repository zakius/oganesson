// Copyright 2026 The oganesson Authors
// You can use, redistribute, and/or modify this source code under
// the terms of the GPL-3.0 license that can be found in the LICENSE file.

#include "chrome/browser/ui/extensions/firefox_sidebar_windows.h"

#include <optional>

#include "base/values.h"
#include "chrome/browser/profiles/profile.h"
#include "chrome/browser/ui/browser_window/public/browser_window_interface.h"
#include "chrome/browser/ui/browser_window/public/browser_window_interface_iterator.h"
#include "chrome/browser/ui/side_panel/side_panel_entry_id.h"
#include "chrome/browser/ui/side_panel/side_panel_entry_key.h"
#include "chrome/browser/ui/side_panel/side_panel_enums.h"
#include "chrome/browser/ui/side_panel/side_panel_registry.h"
#include "chrome/browser/ui/side_panel/side_panel_ui.h"
#include "chrome/common/extensions/api/side_panel/firefox_sidebar_action.h"
#include "extensions/browser/extension_prefs.h"
#include "extensions/browser/extension_registry.h"
#include "extensions/common/extension.h"
#include "extensions/common/extension_set.h"
#include "extensions/common/firefox_add_on.h"

namespace extensions {

namespace {

// In an add-on's ExtensionPrefs, true while its sidebar is the one to show at
// the browser's next start.
constexpr char kShowsAtStart[] = "firefox_sidebar_shows_at_start";

// The Firefox add-on whose sidebar `window` shows, or null.
const Extension* GetShownFirefoxSidebar(BrowserWindowInterface& window) {
  SidePanelUI* const side_panel = SidePanelUI::From(&window);
  if (!side_panel) {
    return nullptr;
  }
  for (const auto& extension :
       ExtensionRegistry::Get(window.GetProfile())->enabled_extensions()) {
    if (IsFirefoxAddOn(*extension) && IsFirefoxSidebar(*extension) &&
        side_panel->IsSidePanelEntryShowing(
            SidePanelEntryKey(SidePanelEntryId::kExtension, extension->id()))) {
      return extension.get();
    }
  }
  return nullptr;
}

}  // namespace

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
  if (const Extension* const shown = GetShownFirefoxSidebar(*last_window)) {
    ShowFirefoxSidebar(window, shown->id());
  }
}

void RememberFirefoxSidebar(BrowserWindowInterface& window) {
  Profile* const profile = window.GetProfile();
  if (window.GetType() != BrowserWindowInterface::TYPE_NORMAL ||
      profile->IsOffTheRecord()) {
    return;
  }
  const Extension* const shown = GetShownFirefoxSidebar(window);
  ExtensionPrefs* const prefs = ExtensionPrefs::Get(profile);
  for (const auto& extension :
       ExtensionRegistry::Get(profile)->enabled_extensions()) {
    if (!IsFirefoxAddOn(*extension) || !IsFirefoxSidebar(*extension)) {
      continue;
    }
    prefs->UpdateExtensionPref(extension->id(), kShowsAtStart,
                               extension.get() == shown
                                   ? std::make_optional(base::Value(true))
                                   : std::nullopt);
  }
}

void ShowFirefoxSidebarOfLastSession(BrowserWindowInterface& window) {
  Profile* const profile = window.GetProfile();
  bool is_first = true;
  ForEachCurrentBrowserWindowInterfaceOrderedByActivation(
      [&](BrowserWindowInterface* other) {
        is_first = other == &window || other->GetProfile() != profile ||
                   other->GetType() != BrowserWindowInterface::TYPE_NORMAL;
        return is_first;
      });
  if (!is_first || profile->IsOffTheRecord()) {
    return;
  }
  const ExtensionPrefs* const prefs = ExtensionPrefs::Get(profile);
  for (const auto& extension :
       ExtensionRegistry::Get(profile)->enabled_extensions()) {
    bool shows = false;
    if (IsFirefoxAddOn(*extension) && IsFirefoxSidebar(*extension) &&
        prefs->ReadPrefAsBoolean(extension->id(), kShowsAtStart, &shows) &&
        shows) {
      ShowFirefoxSidebar(window, extension->id());
      return;
    }
  }
}

}  // namespace extensions
