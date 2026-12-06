// Copyright 2026 The oganesson Authors
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

#include "chrome/browser/browser_traffic/platform/drm_prompt.h"

#include <memory>
#include <string>
#include <utility>

#include "base/check_op.h"
#include "base/functional/callback.h"
#include "chrome/browser/infobars/confirm_infobar_creator.h"
#include "chrome/grit/oganesson_strings.h"
#include "components/infobars/content/content_infobar_manager.h"
#include "components/infobars/core/confirm_infobar_delegate.h"
#include "components/infobars/core/infobar.h"
#include "components/vector_icons/vector_icons.h"
#include "ui/base/l10n/l10n_util.h"

namespace browser_traffic {

namespace {

class DrmPromptInfoBarDelegate : public ConfirmInfoBarDelegate {
 public:
  explicit DrmPromptInfoBarDelegate(base::OnceClosure download)
      : download_(std::move(download)) {}

  InfoBarIdentifier GetIdentifier() const override {
    return OGANESSON_DRM_PROMPT_INFOBAR_DELEGATE;
  }

  const gfx::VectorIcon& GetVectorIcon() const override {
    return vector_icons::kSettingsIcon;
  }

  std::u16string GetMessageText() const override {
    return l10n_util::GetStringUTF16(IDS_BROWSER_TRAFFIC_DRM_PROMPT);
  }

  int GetButtons() const override { return BUTTON_OK; }

  std::u16string GetButtonLabel(InfoBarButton button) const override {
    CHECK_EQ(button, BUTTON_OK);
    return l10n_util::GetStringUTF16(IDS_BROWSER_TRAFFIC_DRM_PROMPT_BUTTON);
  }

  bool Accept() override {
    std::move(download_).Run();
    return true;
  }

 private:
  base::OnceClosure download_;
};

}  // namespace

void ShowDrmPrompt(content::WebContents* page, base::OnceClosure download) {
  auto* infobars = infobars::ContentInfoBarManager::FromWebContents(page);
  if (!infobars) {
    return;
  }
  for (infobars::InfoBar* infobar : infobars->infobars()) {
    if (infobar->delegate()->GetIdentifier() ==
        infobars::InfoBarDelegate::OGANESSON_DRM_PROMPT_INFOBAR_DELEGATE) {
      return;
    }
  }
  infobars->AddInfoBar(CreateConfirmInfoBar(
      std::make_unique<DrmPromptInfoBarDelegate>(std::move(download))));
}

}  // namespace browser_traffic
