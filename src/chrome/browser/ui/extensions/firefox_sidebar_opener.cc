// Copyright 2026 The oganesson Authors
// You can use, redistribute, and/or modify this source code under
// the terms of the GPL-3.0 license that can be found in the LICENSE file.

#include "chrome/browser/ui/extensions/firefox_sidebar_opener.h"

#include "base/functional/bind.h"
#include "base/values.h"
#include "chrome/browser/profiles/profile.h"
#include "chrome/browser/ui/browser_window/public/browser_window_interface.h"
#include "chrome/browser/ui/extensions/firefox_sidebar_windows.h"
#include "chrome/browser/ui/side_panel/side_panel_entry_id.h"
#include "chrome/browser/ui/side_panel/side_panel_entry_key.h"
#include "chrome/browser/ui/side_panel/side_panel_ui.h"
#include "chrome/common/extensions/api/side_panel/firefox_sidebar_action.h"
#include "extensions/common/extension.h"
#include "extensions/common/firefox_add_on.h"
#include "extensions/common/manifest.h"
#include "extensions/common/mojom/manifest.mojom-shared.h"

namespace extensions {

namespace {

bool HasFirefoxSidebar(const Extension& extension) {
  return IsFirefoxAddOn(extension) && IsFirefoxSidebar(extension);
}

bool OpensAtInstall(const Extension& extension) {
  const base::DictValue* const sidebar =
      extension.manifest()->available_values().FindDict(kFirefoxSidebarAction);
  return sidebar && sidebar->FindBool("open_at_install").value_or(true);
}

}  // namespace

FirefoxSidebarOpener::FirefoxSidebarOpener(BrowserWindowInterface& window)
    : window_(window) {
  registry_observation_.Observe(ExtensionRegistry::Get(window.GetProfile()));
  closed_subscription_ = window.RegisterBrowserDidClose(base::BindRepeating(
      [](BrowserWindowInterface* closed) { RememberFirefoxSidebar(*closed); }));
}

FirefoxSidebarOpener::~FirefoxSidebarOpener() = default;

void FirefoxSidebarOpener::OnExtensionWillBeInstalled(
    content::BrowserContext* browser_context,
    const Extension* extension,
    bool is_update,
    const std::string& old_name) {
  // Each browser start reports the add-ons of --load-extension as new.
  if (!is_update &&
      extension->location() != mojom::ManifestLocation::kCommandLine &&
      HasFirefoxSidebar(*extension) &&
      OpensAtInstall(*extension)) {
    OpenWhenReady(extension->id());
  }
}

void FirefoxSidebarOpener::OnExtensionReady(
    content::BrowserContext* browser_context,
    const Extension* extension) {
  if (to_open_ != extension->id()) {
    return;
  }
  to_open_.reset();
  // An update can take the sidebar away.
  if (HasFirefoxSidebar(*extension)) {
    ShowFirefoxSidebar(*window_, extension->id());
  }
}

void FirefoxSidebarOpener::OnExtensionUnloaded(
    content::BrowserContext* browser_context,
    const Extension* extension,
    UnloadedExtensionReason reason) {
  SidePanelUI* const side_panel = SidePanelUI::From(&*window_);
  if (HasFirefoxSidebar(*extension) && side_panel &&
      side_panel->IsSidePanelEntryShowing(
          SidePanelEntryKey(SidePanelEntryId::kExtension, extension->id()))) {
    OpenWhenReady(extension->id());
  }
}

void FirefoxSidebarOpener::OpenWhenReady(const ExtensionId& extension_id) {
  to_open_ = extension_id;
  // Not in the constructor: the window makes its side panel after this object.
  SidePanelUI* const side_panel = SidePanelUI::From(&*window_);
  if (side_panel && !shown_subscription_) {
    shown_subscription_ =
        side_panel->RegisterSidePanelShown(base::BindRepeating(
            &FirefoxSidebarOpener::OnSidePanelShown, base::Unretained(this)));
  }
}

void FirefoxSidebarOpener::OnSidePanelShown() {
  to_open_.reset();
}

}  // namespace extensions
