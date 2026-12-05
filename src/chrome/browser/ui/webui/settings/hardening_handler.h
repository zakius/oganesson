// Copyright 2026 The oganesson Authors
// You can use, redistribute, and/or modify this source code under
// the terms of the GPL-3.0 license that can be found in the LICENSE file.

#ifndef CHROME_BROWSER_UI_WEBUI_SETTINGS_HARDENING_HANDLER_H_
#define CHROME_BROWSER_UI_WEBUI_SETTINGS_HARDENING_HANDLER_H_

#include "base/memory/raw_ptr.h"
#include "base/values.h"
#include "chrome/browser/ui/webui/settings/settings_page_ui_handler.h"

class Profile;

namespace content {
class WebUIDataSource;
}

namespace settings {

// dubna's hardening opt-ins (chrome/browser/hardening) for settings-hardening
// (privacy_page/hardening.ts), on the Privacy page and in setup:
// "getHardening" gives the shown items, and "setHardening" [id, on] turns one
// on or off and gives them again. Each item is {id, title, description, on,
// restart}, where restart is whether its change waits for a relaunch.
class HardeningHandler : public SettingsPageUIHandler {
 public:
  explicit HardeningHandler(Profile* profile);
  ~HardeningHandler() override;

  static void AddStrings(content::WebUIDataSource* html_source);

  // SettingsPageUIHandler:
  void RegisterMessages() override;
  void OnJavascriptAllowed() override {}
  void OnJavascriptDisallowed() override {}

 private:
  void HandleGetHardening(const base::ListValue& args);
  void HandleSetHardening(const base::ListValue& args);
  base::ListValue Items() const;

  raw_ptr<Profile> profile_;
};

}  // namespace settings

#endif  // CHROME_BROWSER_UI_WEBUI_SETTINGS_HARDENING_HANDLER_H_
