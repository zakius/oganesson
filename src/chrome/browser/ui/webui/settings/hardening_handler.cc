// Copyright 2026 The oganesson Authors
// You can use, redistribute, and/or modify this source code under
// the terms of the GPL-3.0 license that can be found in the LICENSE file.

#include "chrome/browser/ui/webui/settings/hardening_handler.h"

#include "base/functional/bind.h"
#include "chrome/browser/hardening/hardening.h"
#include "chrome/grit/oganesson_strings.h"
#include "content/public/browser/web_ui.h"
#include "content/public/browser/web_ui_data_source.h"
#include "ui/base/webui/web_ui_util.h"

namespace settings {

HardeningHandler::HardeningHandler(Profile* profile) : profile_(profile) {}

HardeningHandler::~HardeningHandler() = default;

// static
void HardeningHandler::AddStrings(content::WebUIDataSource* html_source) {
  static constexpr webui::LocalizedString kStrings[] = {
      {"hardeningTitle", IDS_HARDENING_TITLE},
      {"hardeningIntro", IDS_HARDENING_INTRO},
      {"hardeningRestartPending", IDS_HARDENING_RESTART_PENDING},
      {"hardeningRestart", IDS_HARDENING_RESTART},
  };
  html_source->AddLocalizedStrings(kStrings);
}

void HardeningHandler::RegisterMessages() {
  web_ui()->RegisterMessageCallback(
      "getHardening",
      base::BindRepeating(&HardeningHandler::HandleGetHardening,
                          base::Unretained(this)));
  web_ui()->RegisterMessageCallback(
      "setHardening",
      base::BindRepeating(&HardeningHandler::HandleSetHardening,
                          base::Unretained(this)));
}

void HardeningHandler::HandleGetHardening(const base::ListValue& args) {
  AllowJavascript();
  ResolveJavascriptCallback(args[0], Items());
}

void HardeningHandler::HandleSetHardening(const base::ListValue& args) {
  AllowJavascript();
  int id = args[1].GetInt();
  for (hardening::Item item : hardening::ShownItems()) {
    if (static_cast<int>(item) == id) {
      hardening::SetOn(item, args[2].GetBool(), profile_);
    }
  }
  ResolveJavascriptCallback(args[0], Items());
}

base::ListValue HardeningHandler::Items() const {
  base::ListValue items;
  for (hardening::Item item : hardening::ShownItems()) {
    items.Append(base::DictValue()
                     .Set("id", static_cast<int>(item))
                     .Set("title", hardening::Title(item))
                     .Set("description", hardening::Description(item))
                     .Set("on", hardening::IsOn(item, profile_))
                     .Set("restart", hardening::NeedsRestart(item)));
  }
  return items;
}

}  // namespace settings
