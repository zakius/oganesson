// Copyright 2026 The oganesson Authors
// You can use, redistribute, and/or modify this source code under
// the terms of the GPL-3.0 license that can be found in the LICENSE file.

#ifndef CHROME_BROWSER_UI_EXTENSIONS_FIREFOX_SIDEBAR_UPDATER_H_
#define CHROME_BROWSER_UI_EXTENSIONS_FIREFOX_SIDEBAR_UPDATER_H_

#include <memory>

#include "base/callback_list.h"
#include "base/memory/raw_ref.h"
#include "base/memory/weak_ptr.h"
#include "extensions/browser/extension_icon_image.h"
#include "extensions/common/extension_id.h"
#include "url/gurl.h"

class BrowserWindowInterface;

namespace extensions {

class ExtensionSidePanelCoordinator;

// Gives a window's side panel of a Firefox add-on the page, title and icon that
// sidebarAction set for the window's active tab, the window or everywhere
// (dubna's FirefoxSidebars holds them). Owned by the window's coordinator of
// that panel, and only made for an add-on with Firefox's sidebar_action
// (firefox_sidebar_action.h).
class FirefoxSidebarUpdater : public IconImage::Observer {
 public:
  FirefoxSidebarUpdater(ExtensionSidePanelCoordinator& coordinator,
                        BrowserWindowInterface& window);
  FirefoxSidebarUpdater(const FirefoxSidebarUpdater&) = delete;
  FirefoxSidebarUpdater& operator=(const FirefoxSidebarUpdater&) = delete;
  ~FirefoxSidebarUpdater() override;

  // Another panel takes this one's place. Its page unloads, as in Firefox;
  // Chromium would keep it for the panel's return.
  void OnReplaced();

  // The page that the panel, about to load `panel_url`, loads: another one when
  // it opens anew in a private window's other profile.
  GURL TakePage(const GURL& panel_url);

  // IconImage::Observer:
  void OnExtensionIconImageChanged(IconImage* image) override;

 private:
  void OnChanged(const ExtensionId& extension_id);
  void OnActiveTabChanged(BrowserWindowInterface* window);
  void OnOpenInOtherProfile(const ExtensionId& extension_id,
                            int window_id,
                            const GURL& url);

  void Update();
  void UnloadHiddenPage();
  void OpenAnew(const GURL& url);

  const raw_ref<ExtensionSidePanelCoordinator> coordinator_;
  const raw_ref<BrowserWindowInterface> window_;

  // The page the panel was last given. A page is only given when it changes, so
  // that a tab switch doesn't undo what the add-on's page navigated to.
  GURL panel_;

  // What TakePage() gives next, empty for the panel's own page.
  GURL other_profile_page_;

  // sidebar_action's default_icon, or the add-on's own icon without one. Its
  // file loads after the panel may have opened.
  std::unique_ptr<IconImage> default_icon_;

  base::CallbackListSubscription changed_subscription_;
  base::CallbackListSubscription active_tab_subscription_;
  base::CallbackListSubscription other_profile_subscription_;

  base::WeakPtrFactory<FirefoxSidebarUpdater> weak_factory_{this};
};

}  // namespace extensions

#endif  // CHROME_BROWSER_UI_EXTENSIONS_FIREFOX_SIDEBAR_UPDATER_H_
