// Copyright 2026 The oganesson Authors
// You can use, redistribute, and/or modify this source code under
// the terms of the GPL-3.0 license that can be found in the LICENSE file.

#ifndef CHROME_BROWSER_UI_EXTENSIONS_FIREFOX_SIDEBAR_OPENER_H_
#define CHROME_BROWSER_UI_EXTENSIONS_FIREFOX_SIDEBAR_OPENER_H_

#include <optional>
#include <string>

#include "base/callback_list.h"
#include "base/memory/raw_ref.h"
#include "base/scoped_observation.h"
#include "extensions/browser/extension_registry.h"
#include "extensions/browser/extension_registry_observer.h"
#include "extensions/common/extension_id.h"

class BrowserWindowInterface;

namespace extensions {

class Extension;

// Opens a Firefox add-on's sidebar in a window when the add-on installs, as
// Firefox does, unless its sidebar_action.open_at_install is false. An update,
// a reload or a disabled add-on takes its open sidebar away; it opens again
// with the add-on, unless another panel took its place or the user had closed
// it. When the window closes, it notes which sidebar shows, for the browser's
// next start. Owned by the window's ExtensionSidePanelManager.
class FirefoxSidebarOpener : public ExtensionRegistryObserver {
 public:
  explicit FirefoxSidebarOpener(BrowserWindowInterface& window);
  FirefoxSidebarOpener(const FirefoxSidebarOpener&) = delete;
  FirefoxSidebarOpener& operator=(const FirefoxSidebarOpener&) = delete;
  ~FirefoxSidebarOpener() override;

  // ExtensionRegistryObserver:
  void OnExtensionWillBeInstalled(content::BrowserContext* browser_context,
                                  const Extension* extension,
                                  bool is_update,
                                  const std::string& old_name) override;
  void OnExtensionReady(content::BrowserContext* browser_context,
                        const Extension* extension) override;
  void OnExtensionUnloaded(content::BrowserContext* browser_context,
                           const Extension* extension,
                           UnloadedExtensionReason reason) override;

 private:
  void OpenWhenReady(const ExtensionId& extension_id);
  void OnSidePanelShown();

  const raw_ref<BrowserWindowInterface> window_;

  // The add-on whose sidebar opens once the add-on has started: Firefox's
  // SidebarController.lastOpenedId.
  std::optional<ExtensionId> to_open_;

  base::CallbackListSubscription shown_subscription_;
  base::CallbackListSubscription closed_subscription_;

  base::ScopedObservation<ExtensionRegistry, ExtensionRegistryObserver>
      registry_observation_{this};
};

}  // namespace extensions

#endif  // CHROME_BROWSER_UI_EXTENSIONS_FIREFOX_SIDEBAR_OPENER_H_
