// Copyright 2026 The oganesson Authors
// You can use, redistribute, and/or modify this source code under
// the terms of the GPL-3.0 license that can be found in the LICENSE file.

#include "chrome/browser/ui/webui/settings/setup_handler.h"

#include <string>

#include "base/functional/bind.h"
#include "chrome/browser/browser_process.h"
#include "chrome/browser/browser_traffic/browser_traffic_monitor.h"
#include "chrome/browser/content_settings/host_content_settings_map_factory.h"
#include "chrome/browser/hardening/hardening.h"
#include "chrome/browser/profiles/profile.h"
#include "chrome/common/oganesson_pref_names.h"
#include "chrome/common/pref_names.h"
#include "components/browser_traffic/browser_traffic.h"
#include "components/content_settings/core/browser/cookie_settings.h"
#include "components/content_settings/core/browser/host_content_settings_map.h"
#include "components/content_settings/core/common/pref_names.h"
#include "components/prefs/pref_service.h"
#include "content/public/browser/web_ui.h"
#include "third_party/blink/public/common/peerconnection/webrtc_ip_handling_policy.h"

namespace settings {

SetupHandler::SetupHandler(Profile* profile) : profile_(profile) {}

SetupHandler::~SetupHandler() = default;

void SetupHandler::RegisterMessages() {
  web_ui()->RegisterMessageCallback(
      "finishSetup", base::BindRepeating(&SetupHandler::HandleFinishSetup,
                                         base::Unretained(this)));
}

// args: "keep" (every page's Keep these choices and finish, and Done), which
// keeps every choice as it is; "defaults" (Use defaults), which puts browser
// traffic, the privacy opt-ins and the hardening opt-ins back to the browser's
// defaults; or "paranoid" (Paranoid mode), which picks Shut in and turns every
// opt-in on.
void SetupHandler::HandleFinishSetup(const base::ListValue& args) {
  const std::string& how = args[0].GetString();
  PrefService& local_state = *g_browser_process->local_state();
  PrefService& prefs = *profile_->GetPrefs();
  // Fingerprint noise's switch is its content setting's default
  // (generated_helium_noise_pref.h); its pref is an earlier switch, which
  // turns it on once read.
  HostContentSettingsMap& content_settings =
      *HostContentSettingsMapFactory::GetForProfile(profile_);
  if (how == "defaults") {
    browser_traffic::ApplyPreset(local_state, browser_traffic::Preset::kDirect,
                                 browser_traffic::ShownRows());
    for (const char* pref :
         {prefs::kCookieControlsMode, prefs::kWebRTCIPHandlingPolicy,
          prefs::kEnableDoNotTrack, prefs::kOutsideLinksInIncognito,
          prefs::kHeliumNoiseEnabled}) {
      prefs.ClearPref(pref);
    }
    content_settings.SetDefaultContentSetting(ContentSettingsType::HELIUM_NOISE,
                                              CONTENT_SETTING_DEFAULT);
    hardening::SetAll(false, profile_);
  } else if (how == "paranoid") {
    browser_traffic::ApplyPreset(local_state, browser_traffic::Preset::kShutIn,
                                 browser_traffic::ShownRows());
    prefs.SetInteger(
        prefs::kCookieControlsMode,
        static_cast<int>(content_settings::CookieControlsMode::kBlockThirdParty));
    prefs.SetString(prefs::kWebRTCIPHandlingPolicy,
                    blink::kWebRTCIPHandlingDefaultPublicInterfaceOnly);
    prefs.SetBoolean(prefs::kEnableDoNotTrack, true);
    prefs.SetBoolean(prefs::kOutsideLinksInIncognito, true);
    content_settings.SetDefaultContentSetting(ContentSettingsType::HELIUM_NOISE,
                                              CONTENT_SETTING_ALLOW);
    hardening::SetAll(true, profile_);
  }
  browser_traffic::FinishSetup(local_state);
}

}  // namespace settings
