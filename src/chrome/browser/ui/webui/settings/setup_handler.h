// Copyright 2026 The oganesson Authors
// You can use, redistribute, and/or modify this source code under
// the terms of the GPL-3.0 license that can be found in the LICENSE file.

#ifndef CHROME_BROWSER_UI_WEBUI_SETTINGS_SETUP_HANDLER_H_
#define CHROME_BROWSER_UI_WEBUI_SETTINGS_SETUP_HANDLER_H_

#include "base/memory/raw_ptr.h"
#include "base/values.h"
#include "chrome/browser/ui/webui/settings/settings_page_ui_handler.h"

class Profile;

namespace settings {

// Setup's end, chrome://settings/setup (setup_page.ts): "finishSetup" with how
// the user finished it. Until then dubna's browser_traffic holds every row.
class SetupHandler : public SettingsPageUIHandler {
 public:
  explicit SetupHandler(Profile* profile);
  ~SetupHandler() override;

  // SettingsPageUIHandler:
  void RegisterMessages() override;
  void OnJavascriptAllowed() override {}
  void OnJavascriptDisallowed() override {}

 private:
  void HandleFinishSetup(const base::ListValue& args);

  raw_ptr<Profile> profile_;
};

}  // namespace settings

#endif  // CHROME_BROWSER_UI_WEBUI_SETTINGS_SETUP_HANDLER_H_
