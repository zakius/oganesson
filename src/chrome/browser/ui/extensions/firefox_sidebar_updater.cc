// Copyright 2026 The oganesson Authors
// You can use, redistribute, and/or modify this source code under
// the terms of the GPL-3.0 license that can be found in the LICENSE file.

#include "chrome/browser/ui/extensions/firefox_sidebar_updater.h"

#include <optional>
#include <utility>

#include "base/functional/bind.h"
#include "base/location.h"
#include "base/strings/utf_string_conversions.h"
#include "base/task/sequenced_task_runner.h"
#include "chrome/browser/extensions/api/side_panel/side_panel_service.h"
#include "chrome/browser/extensions/api/sidebar_action/firefox_sidebars.h"
#include "chrome/browser/extensions/extension_tab_util.h"
#include "chrome/browser/profiles/profile.h"
#include "chrome/browser/ui/browser_actions.h"
#include "chrome/browser/ui/browser_window/public/browser_window_interface.h"
#include "chrome/browser/ui/extensions/extension_side_panel_coordinator.h"
#include "chrome/browser/ui/extensions/firefox_sidebar_windows.h"
#include "chrome/browser/ui/side_panel/side_panel_entry.h"
#include "chrome/browser/ui/side_panel/side_panel_entry_key.h"
#include "chrome/browser/ui/side_panel/side_panel_enums.h"
#include "chrome/browser/ui/side_panel/side_panel_ui.h"
#include "chrome/common/extensions/api/side_panel.h"
#include "chrome/common/extensions/api/side_panel/side_panel_info.h"
#include "components/sessions/core/session_id.h"
#include "components/tabs/public/tab_interface.h"
#include "extensions/browser/extension_icon_placeholder.h"
#include "extensions/common/constants.h"
#include "extensions/common/extension.h"
#include "extensions/common/firefox_sidebar_icons.h"
#include "extensions/common/icons/extension_icon_set.h"
#include "extensions/common/manifest_handlers/icons_handler.h"
#include "ui/actions/actions.h"
#include "ui/base/accelerators/menu_label_accelerator_util.h"
#include "ui/base/models/image_model.h"
#include "ui/gfx/image/image_skia.h"

namespace extensions {

namespace {

// ExtensionTabUtil::GetWindowId() needs the window's extension window
// controller, which a window that opens makes after its side panels.
int GetWindowId(const BrowserWindowInterface& window) {
  return window.GetSessionID().id();
}

}  // namespace

FirefoxSidebarUpdater::FirefoxSidebarUpdater(
    ExtensionSidePanelCoordinator& coordinator,
    BrowserWindowInterface& window)
    : coordinator_(coordinator),
      window_(window),
      panel_(coordinator.extension()->ResolveExtensionURL(
          SidePanelInfo::GetDefaultPath(coordinator.extension()))) {
  const Extension& extension = *coordinator.extension();
  Profile* const profile = coordinator.profile();
  const ExtensionIconSet sidebar_icons = GetFirefoxSidebarIcons(extension);
  default_icon_ = std::make_unique<IconImage>(
      profile, &extension,
      sidebar_icons.empty() ? IconsInfo::GetIcons(&extension) : sidebar_icons,
      extension_misc::EXTENSION_ICON_BITTY,
      ExtensionIconPlaceholder::CreateImage(
          extension_misc::EXTENSION_ICON_BITTY, extension.name())
          .AsImageSkia(),
      /*observer=*/this);
  // As ExtensionSidePanelCoordinator::LoadExtensionIcon(): loads it now, not
  // when the panel first shows.
  default_icon_->image_skia().EnsureRepsForSupportedScales();

  // Both unretained callbacks end with the subscriptions this object owns.
  changed_subscription_ =
      FirefoxSidebars::Get(profile)->AddChangedCallback(base::BindRepeating(
          &FirefoxSidebarUpdater::OnChanged, base::Unretained(this)));
  active_tab_subscription_ =
      window.RegisterActiveTabDidChange(base::BindRepeating(
          &FirefoxSidebarUpdater::OnActiveTabChanged, base::Unretained(this)));
  other_profile_subscription_ =
      FirefoxSidebars::Get(profile)->AddOtherProfileCallback(
          base::BindRepeating(&FirefoxSidebarUpdater::OnOpenInOtherProfile,
                              base::Unretained(this)));
  Update();
}

FirefoxSidebarUpdater::~FirefoxSidebarUpdater() = default;

void FirefoxSidebarUpdater::OnReplaced() {
  // The side panel puts the page aside after this call.
  base::SequencedTaskRunner::GetCurrentDefault()->PostTask(
      FROM_HERE, base::BindOnce(&FirefoxSidebarUpdater::UnloadHiddenPage,
                                weak_factory_.GetWeakPtr()));
}

GURL FirefoxSidebarUpdater::TakePage(const GURL& panel_url) {
  const GURL page = std::exchange(other_profile_page_, GURL());
  return page.is_empty() ? panel_url : page;
}

void FirefoxSidebarUpdater::OnExtensionIconImageChanged(IconImage* image) {
  Update();
}

void FirefoxSidebarUpdater::OnChanged(const ExtensionId& extension_id) {
  if (extension_id == coordinator_->extension()->id()) {
    Update();
  }
}

void FirefoxSidebarUpdater::OnActiveTabChanged(BrowserWindowInterface* window) {
  Update();
}

void FirefoxSidebarUpdater::OnOpenInOtherProfile(
    const ExtensionId& extension_id,
    int window_id,
    const GURL& url) {
  if (extension_id != coordinator_->extension()->id() ||
      window_id != GetWindowId(*window_)) {
    return;
  }
  // The call comes from a navigation of the page that goes away.
  base::SequencedTaskRunner::GetCurrentDefault()->PostTask(
      FROM_HERE, base::BindOnce(&FirefoxSidebarUpdater::OpenAnew,
                                weak_factory_.GetWeakPtr(), url));
}

void FirefoxSidebarUpdater::OpenAnew(const GURL& url) {
  SidePanelUI* const side_panel = SidePanelUI::From(&*window_);
  if (!side_panel ||
      !side_panel->IsSidePanelEntryShowing(coordinator_->GetEntryKey())) {
    return;
  }
  // Closing deletes the page and its host, and showing makes them again.
  side_panel->Close(SidePanelEntryHideReason::kSidePanelClosed,
                    /*suppress_animations=*/true);
  other_profile_page_ = url;
  ShowFirefoxSidebar(*window_, coordinator_->extension()->id());
}

void FirefoxSidebarUpdater::UnloadHiddenPage() {
  SidePanelUI* const side_panel = SidePanelUI::From(&*window_);
  SidePanelEntry* const entry = coordinator_->GetEntry();
  if (entry && side_panel &&
      !side_panel->IsSidePanelEntryShowing(entry->key())) {
    entry->ClearCachedView();
  }
}

void FirefoxSidebarUpdater::Update() {
  const Extension& extension = *coordinator_->extension();
  // A window that opens or closes has no active tab.
  tabs::TabInterface* const tab = window_->GetActiveTabInterface();
  const FirefoxSidebars::Values values =
      FirefoxSidebars::Get(coordinator_->profile())
          ->GetValues(extension, GetWindowId(*window_),
                      tab ? ExtensionTabUtil::GetTabId(tab->GetContents())
                          : FirefoxSidebars::kGlobal);

  if (panel_ != *values.panel) {
    panel_ = *values.panel;
    api::side_panel::PanelOptions options;
    options.enabled = true;
    options.path = panel_.spec();
    // The window's panel only: SidePanelService::SetOptions() would change it
    // in every window.
    static_cast<SidePanelService::Observer&>(*coordinator_)
        .OnPanelOptionsChanged(extension.id(), options);
  }

  // The panel's header shows the title and icon of the window's action item.
  BrowserActions* const actions = BrowserActions::From(&*window_);
  const std::optional<actions::ActionId> action_id =
      actions::ActionIdMap::StringToActionId(
          coordinator_->GetEntryKey().ToString());
  actions::ActionItem* const item =
      actions && action_id ? actions::ActionManager::Get().FindAction(
                                 *action_id, actions->root_action_item())
                           : nullptr;
  if (!item) {
    return;
  }
  // The item takes an & for the mark of an access key.
  item->SetText(ui::EscapeMenuLabelAmpersands(base::UTF8ToUTF16(
      values.title->empty() ? extension.name() : *values.title)));
  item->SetImage(ui::ImageModel::FromImage(
      values.icon ? *values.icon : default_icon_->image()));
}

}  // namespace extensions
