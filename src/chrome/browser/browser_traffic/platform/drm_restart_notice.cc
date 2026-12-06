// Copyright 2026 The oganesson Authors
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

#include "chrome/browser/browser_traffic/platform/drm_restart_notice.h"

#include <memory>
#include <string>

#include "base/check_op.h"
#include "base/functional/bind.h"
#include "base/location.h"
#include "base/task/sequenced_task_runner.h"
#include "chrome/browser/infobars/confirm_infobar_creator.h"
#include "chrome/browser/lifetime/application_lifetime.h"
#include "chrome/browser/profiles/profile.h"
#include "chrome/browser/ui/browser_window/public/browser_window_interface.h"
#include "chrome/browser/ui/browser_window/public/browser_window_interface_iterator.h"
#include "chrome/grit/oganesson_strings.h"
#include "components/infobars/content/content_infobar_manager.h"
#include "components/infobars/core/confirm_infobar_delegate.h"
#include "components/infobars/core/infobar.h"
#include "components/tabs/public/tab_interface.h"
#include "components/vector_icons/vector_icons.h"
#include "ui/base/l10n/l10n_util.h"

namespace browser_traffic {

namespace {

bool IncognitoWindowOpen() {
  for (BrowserWindowInterface* window : GetAllBrowserWindowInterfaces()) {
    if (window->GetProfile()->IsOffTheRecord()) {
      return true;
    }
  }
  return false;
}

class DrmRestartInfoBarDelegate : public ConfirmInfoBarDelegate {
 public:
  explicit DrmRestartInfoBarDelegate(bool incognito) : incognito_(incognito) {}

  InfoBarIdentifier GetIdentifier() const override {
    return OGANESSON_DRM_RESTART_INFOBAR_DELEGATE;
  }

  const gfx::VectorIcon& GetVectorIcon() const override {
    return vector_icons::kSettingsIcon;
  }

  std::u16string GetMessageText() const override {
    return l10n_util::GetStringUTF16(incognito_
                                         ? IDS_BROWSER_TRAFFIC_DRM_RESTART_INCOGNITO
                                         : IDS_BROWSER_TRAFFIC_DRM_RESTART);
  }

  int GetButtons() const override { return BUTTON_OK; }

  std::u16string GetButtonLabel(InfoBarButton button) const override {
    CHECK_EQ(button, BUTTON_OK);
    return l10n_util::GetStringUTF16(IDS_BROWSER_TRAFFIC_DRM_RESTART_BUTTON);
  }

  // Restores the session, the asking tab with it, but not Incognito windows:
  // their tabs live only in this run, which a session restore can't reach,
  // and writing them anywhere it could would break what Incognito promises.
  // An Incognito window opened since the notice showed gets its warning
  // first, in a notice that replaces this one. The restart closes the
  // windows, so it runs after the infobar removes itself.
  bool Accept() override {
    if (!incognito_ && IncognitoWindowOpen()) {
      infobar()->owner()->AddInfoBar(CreateConfirmInfoBar(
          std::make_unique<DrmRestartInfoBarDelegate>(true)));
      return true;
    }
    base::SequencedTaskRunner::GetCurrentDefault()->PostTask(
        FROM_HERE, base::BindOnce(&chrome::AttemptRestart));
    return true;
  }

  // Shown once: it stays until the user restarts or closes it.
  bool ShouldExpire(const NavigationDetails& details) const override {
    return false;
  }

 private:
  // Whether an Incognito window is open, which the restart won't restore.
  const bool incognito_;
};

}  // namespace

void ShowDrmRestartNotice() {
  BrowserWindowInterface* browser =
      GetLastActiveBrowserWindowInterfaceWithAnyProfile();
  tabs::TabInterface* tab = browser ? browser->GetActiveTabInterface() : nullptr;
  infobars::ContentInfoBarManager* infobars =
      tab ? infobars::ContentInfoBarManager::FromWebContents(tab->GetContents())
          : nullptr;
  if (!infobars) {
    return;
  }
  infobars->AddInfoBar(CreateConfirmInfoBar(
      std::make_unique<DrmRestartInfoBarDelegate>(IncognitoWindowOpen())));
}

}  // namespace browser_traffic
