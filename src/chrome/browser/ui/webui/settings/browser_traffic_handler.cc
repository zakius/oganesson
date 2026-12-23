// Copyright 2026 The oganesson Authors
// You can use, redistribute, and/or modify this source code under
// the terms of the GPL-3.0 license that can be found in the LICENSE file.

#include "chrome/browser/ui/webui/settings/browser_traffic_handler.h"

#include <algorithm>
#include <optional>
#include <string>
#include <utility>

#include "base/functional/bind.h"
#include "base/time/time.h"
#include "chrome/browser/browser_process.h"
#include "chrome/browser/browser_traffic/browser_traffic_monitor.h"
#include "chrome/browser/extensions/firefox_amo_updater.h"
#include "chrome/browser/extensions/updater/extension_updater.h"
#include "chrome/browser/profiles/profile.h"
#include "chrome/browser/search_engines/template_url_service_factory.h"
#include "chrome/browser/spellchecker/spellcheck_factory.h"
#include "chrome/browser/spellchecker/spellcheck_hunspell_dictionary.h"
#include "chrome/browser/spellchecker/spellcheck_service.h"
#include "chrome/browser/ublock/ublock_service.h"
#include "chrome/grit/oganesson_strings.h"
#include "components/browser_traffic/browser_traffic.h"
#include "components/prefs/pref_service.h"
#include "components/search_engines/template_url_service.h"
#include "content/public/browser/web_ui.h"
#include "content/public/browser/web_ui_data_source.h"
#include "extensions/browser/updater/extension_downloader_types.h"
#include "ui/base/webui/web_ui_util.h"
#include "url/gurl.h"

namespace settings {

namespace {

PrefService& LocalState() {
  return *g_browser_process->local_state();
}

const char* PresetName(browser_traffic::Preset preset) {
  switch (preset) {
    case browser_traffic::Preset::kDirect:
      return "direct";
    case browser_traffic::Preset::kThroughServer:
      return "throughServer";
    case browser_traffic::Preset::kShutIn:
      return "shutIn";
    case browser_traffic::Preset::kCustom:
      return "custom";
  }
}

double JsTime(base::Time time) {
  return time.is_null() ? 0 : time.InMillisecondsFSinceUnixEpoch();
}

const char* BrowserUpdatesName(browser_traffic::BrowserUpdates updates) {
  switch (updates) {
    case browser_traffic::BrowserUpdates::kRow:
      return "row";
    case browser_traffic::BrowserUpdates::kManaged:
      return "managed";
    case browser_traffic::BrowserUpdates::kPackageManager:
      return "packageManager";
  }
}

}  // namespace

BrowserTrafficHandler::BrowserTrafficHandler(Profile* profile)
    : profile_(profile) {}

BrowserTrafficHandler::~BrowserTrafficHandler() = default;

// static
void BrowserTrafficHandler::AddStrings(content::WebUIDataSource* html_source) {
  static constexpr webui::LocalizedString kStrings[] = {
      {"browserTrafficTitle", IDS_BROWSER_TRAFFIC_TITLE},
      {"browserTrafficDescription", IDS_BROWSER_TRAFFIC_DESCRIPTION},
      {"browserTrafficServer", IDS_BROWSER_TRAFFIC_SERVER},
      {"browserTrafficServerDescription",
       IDS_BROWSER_TRAFFIC_SERVER_DESCRIPTION},
      {"browserTrafficServerNotSet", IDS_BROWSER_TRAFFIC_SERVER_NOT_SET},
      {"browserTrafficServerInvalid", IDS_BROWSER_TRAFFIC_SERVER_INVALID},
      {"browserTrafficPush", IDS_BROWSER_TRAFFIC_PUSH},
      {"browserTrafficPushDescription", IDS_BROWSER_TRAFFIC_PUSH_DESCRIPTION},
      {"browserTrafficPushServer", IDS_BROWSER_TRAFFIC_PUSH_SERVER},
      {"browserTrafficPushServerDescription",
       IDS_BROWSER_TRAFFIC_PUSH_SERVER_DESCRIPTION},
      {"browserTrafficPushServerInvalid",
       IDS_BROWSER_TRAFFIC_PUSH_SERVER_INVALID},
      {"browserTrafficTest", IDS_BROWSER_TRAFFIC_TEST},
      {"browserTrafficTesting", IDS_BROWSER_TRAFFIC_TESTING},
      {"browserTrafficServerAnswered", IDS_BROWSER_TRAFFIC_SERVER_ANSWERED},
      {"browserTrafficServerNoAnswer", IDS_BROWSER_TRAFFIC_SERVER_NO_ANSWER},
      {"browserTrafficTestToContinue", IDS_BROWSER_TRAFFIC_TEST_TO_CONTINUE},
      {"browserTrafficStatusReachable", IDS_BROWSER_TRAFFIC_STATUS_REACHABLE},
      {"browserTrafficStatusUnreachable",
       IDS_BROWSER_TRAFFIC_STATUS_UNREACHABLE},
      {"browserTrafficStatusNeverAnswered",
       IDS_BROWSER_TRAFFIC_STATUS_NEVER_ANSWERED},
      {"browserTrafficStatusUnchecked", IDS_BROWSER_TRAFFIC_STATUS_UNCHECKED},
      {"browserTrafficServerDownTitle", IDS_BROWSER_TRAFFIC_SERVER_DOWN_TITLE},
      {"browserTrafficServerDown", IDS_BROWSER_TRAFFIC_SERVER_DOWN},
      {"browserTrafficCheckNow", IDS_BROWSER_TRAFFIC_CHECK_NOW},
      {"browserTrafficHealthCheck", IDS_BROWSER_TRAFFIC_HEALTH_CHECK},
      {"browserTrafficHealthCheckDescription",
       IDS_BROWSER_TRAFFIC_HEALTH_CHECK_DESCRIPTION},
      {"browserTrafficPeriodically", IDS_BROWSER_TRAFFIC_PERIODICALLY},
      {"browserTrafficPreset", IDS_BROWSER_TRAFFIC_PRESET},
      {"browserTrafficPresetDirect", IDS_BROWSER_TRAFFIC_PRESET_DIRECT},
      {"browserTrafficPresetDirectDescription",
       IDS_BROWSER_TRAFFIC_PRESET_DIRECT_DESCRIPTION},
      {"browserTrafficPresetThroughServer", IDS_BROWSER_TRAFFIC_PRESET_SERVER},
      {"browserTrafficPresetShutIn", IDS_BROWSER_TRAFFIC_PRESET_SHUT_IN},
      {"browserTrafficPresetShutInDescription",
       IDS_BROWSER_TRAFFIC_PRESET_SHUT_IN_DESCRIPTION},
      {"browserTrafficPresetCustom", IDS_BROWSER_TRAFFIC_PRESET_CUSTOM},
      {"browserTrafficPresetCustomDescription",
       IDS_BROWSER_TRAFFIC_PRESET_CUSTOM_DESCRIPTION},
      {"browserTrafficWhat", IDS_BROWSER_TRAFFIC_WHAT},
      {"browserTrafficDownload", IDS_BROWSER_TRAFFIC_DOWNLOAD},
      {"browserTrafficRoute", IDS_BROWSER_TRAFFIC_ROUTE},
      {"browserTrafficAutomatic", IDS_BROWSER_TRAFFIC_AUTOMATIC},
      {"browserTrafficOnRequest", IDS_BROWSER_TRAFFIC_ON_REQUEST},
      {"browserTrafficDirect", IDS_BROWSER_TRAFFIC_DIRECT},
      {"browserTrafficProxy", IDS_BROWSER_TRAFFIC_PROXY},
      {"browserTrafficProxyOnly", IDS_BROWSER_TRAFFIC_PROXY_ONLY},
      {"browserTrafficDirectOnly", IDS_BROWSER_TRAFFIC_DIRECT_ONLY},
      {"browserTrafficNoDirectSource", IDS_BROWSER_TRAFFIC_NO_DIRECT_SOURCE},
      {"browserTrafficOffWithoutServer",
       IDS_BROWSER_TRAFFIC_OFF_WITHOUT_SERVER},
      {"browserTrafficServerCantServe", IDS_BROWSER_TRAFFIC_SERVER_CANT_SERVE},
      {"browserTrafficIdle", IDS_BROWSER_TRAFFIC_IDLE},
      {"browserTrafficFrom", IDS_BROWSER_TRAFFIC_FROM},
      {"browserTrafficFromListAuthors", IDS_BROWSER_TRAFFIC_FROM_LIST_AUTHORS},
      {"browserTrafficRow_certificates", IDS_BROWSER_TRAFFIC_CERTIFICATES},
      {"browserTrafficRowDescription_certificates",
       IDS_BROWSER_TRAFFIC_CERTIFICATES_DESCRIPTION},
      {"browserTrafficRow_drm", IDS_BROWSER_TRAFFIC_DRM},
      {"browserTrafficRowDescription_drm", IDS_BROWSER_TRAFFIC_DRM_DESCRIPTION},
      {"browserTrafficRow_extensions", IDS_BROWSER_TRAFFIC_CHROME_EXTENSIONS},
      {"browserTrafficRowDescription_extensions",
       IDS_BROWSER_TRAFFIC_EXTENSIONS_DESCRIPTION},
      {"browserTrafficRow_firefox_extensions",
       IDS_BROWSER_TRAFFIC_FIREFOX_EXTENSIONS},
      {"browserTrafficRowDescription_firefox_extensions",
       IDS_BROWSER_TRAFFIC_FIREFOX_EXTENSIONS_DESCRIPTION},
      {"browserTrafficRow_content_blocker",
       IDS_BROWSER_TRAFFIC_CONTENT_BLOCKER},
      {"browserTrafficRowDescription_content_blocker",
       IDS_BROWSER_TRAFFIC_CONTENT_BLOCKER_DESCRIPTION},
      {"browserTrafficRow_dictionaries", IDS_BROWSER_TRAFFIC_DICTIONARIES},
      {"browserTrafficRowDescription_dictionaries",
       IDS_BROWSER_TRAFFIC_DICTIONARIES_DESCRIPTION},
      {"browserTrafficRow_bangs", IDS_BROWSER_TRAFFIC_BANGS},
      {"browserTrafficRowDescription_bangs",
       IDS_BROWSER_TRAFFIC_BANGS_DESCRIPTION},
      {"browserTrafficRow_browser_updates",
       IDS_BROWSER_TRAFFIC_BROWSER_UPDATES},
      {"browserTrafficRowDescription_browser_updates",
       IDS_BROWSER_TRAFFIC_BROWSER_UPDATES_DESCRIPTION},
      {"browserTrafficBrowserUpdatesManaged",
       IDS_BROWSER_TRAFFIC_BROWSER_UPDATES_MANAGED},
      {"browserTrafficPackageManager", IDS_BROWSER_TRAFFIC_PACKAGE_MANAGER},
      {"browserTrafficUpdateNow", IDS_BROWSER_TRAFFIC_UPDATE_NOW},
      {"browserTrafficUpdateAll", IDS_BROWSER_TRAFFIC_UPDATE_ALL},
      {"browserTrafficUpdate_checking", IDS_BROWSER_TRAFFIC_UPDATE_CHECKING},
      {"browserTrafficUpdate_done", IDS_BROWSER_TRAFFIC_UPDATE_DONE},
      {"browserTrafficUpdate_failed", IDS_BROWSER_TRAFFIC_UPDATE_FAILED},
      {"browserTrafficUpdated", IDS_BROWSER_TRAFFIC_UPDATED},
      {"browserTrafficRevocationWarningTitle",
       IDS_BROWSER_TRAFFIC_REVOCATION_WARNING_TITLE},
      {"browserTrafficRevocationWarning",
       IDS_BROWSER_TRAFFIC_REVOCATION_WARNING},
      {"browserTrafficUpdate_requested", IDS_BROWSER_TRAFFIC_UPDATE_REQUESTED},
      {"browserTrafficBlockerOff", IDS_BROWSER_TRAFFIC_BLOCKER_OFF},
      {"browserTrafficHeldTitle", IDS_BROWSER_TRAFFIC_HELD_TITLE},
      {"browserTrafficHeld", IDS_BROWSER_TRAFFIC_HELD},
      {"browserTrafficFinishSetup", IDS_BROWSER_TRAFFIC_FINISH_SETUP},
  };
  html_source->AddLocalizedStrings(kStrings);
  // Browser updates, a row on a Windows per-user install, go only direct, as
  // Firefox add-ons do everywhere.
  html_source->AddLocalizedString(
      "browserTrafficPresetThroughServerDescription",
      browser_traffic::GetBrowserUpdates() ==
              browser_traffic::BrowserUpdates::kRow
          ? IDS_BROWSER_TRAFFIC_PRESET_SERVER_DESCRIPTION_UPDATES_DIRECT
          : IDS_BROWSER_TRAFFIC_PRESET_SERVER_DESCRIPTION);
}

void BrowserTrafficHandler::RegisterMessages() {
  web_ui()->RegisterMessageCallback(
      "getBrowserTraffic",
      base::BindRepeating(&BrowserTrafficHandler::HandleGetState,
                          base::Unretained(this)));
  web_ui()->RegisterMessageCallback(
      "setBrowserTrafficRow",
      base::BindRepeating(&BrowserTrafficHandler::HandleSetRow,
                          base::Unretained(this)));
  web_ui()->RegisterMessageCallback(
      "applyBrowserTrafficPreset",
      base::BindRepeating(&BrowserTrafficHandler::HandleApplyPreset,
                          base::Unretained(this)));
  web_ui()->RegisterMessageCallback(
      "setBrowserTrafficServer",
      base::BindRepeating(&BrowserTrafficHandler::HandleSetServer,
                          base::Unretained(this)));
  web_ui()->RegisterMessageCallback(
      "testBrowserTrafficServer",
      base::BindRepeating(&BrowserTrafficHandler::HandleTestServer,
                          base::Unretained(this)));
  web_ui()->RegisterMessageCallback(
      "setBrowserTrafficHealthCheck",
      base::BindRepeating(&BrowserTrafficHandler::HandleSetHealthCheck,
                          base::Unretained(this)));
  web_ui()->RegisterMessageCallback(
      "updateBrowserTrafficNow",
      base::BindRepeating(&BrowserTrafficHandler::HandleUpdateNow,
                          base::Unretained(this)));
}

void BrowserTrafficHandler::OnJavascriptAllowed() {
  registrar_.Init(&LocalState());
  const auto changed = base::BindRepeating(&BrowserTrafficHandler::OnChanged,
                                           base::Unretained(this));
  browser_traffic::AddObserver(registrar_, changed, changed);
}

void BrowserTrafficHandler::OnJavascriptDisallowed() {
  registrar_.RemoveAll();
  dictionaries_timer_.Stop();
  weak_factory_.InvalidateWeakPtrs();
}

void BrowserTrafficHandler::OnChanged() {
  FireWebUIListener("browser-traffic-changed", State());
}

base::DictValue BrowserTrafficHandler::State() const {
  using browser_traffic::Route;
  const PrefService& local_state = LocalState();
  const std::vector<browser_traffic::Row> rows = browser_traffic::ShownRows();
  base::ListValue row_list;
  for (browser_traffic::Row row : rows) {
    row_list.Append(
        base::DictValue()
            .Set("name", browser_traffic::RowName(row))
            .Set("automatic",
                 browser_traffic::GetDownload(local_state, row) ==
                     browser_traffic::Download::kAutomatic)
            .Set("proxy", browser_traffic::GetRoute(local_state, row) ==
                              Route::kProxy)
            .Set("hasDirect", browser_traffic::HasRoute(row, Route::kDirect))
            .Set("hasProxy", browser_traffic::HasRoute(row, Route::kProxy))
            .Set("idle", browser_traffic::IsIdle(local_state, row)));
  }
  const std::optional<GURL> server = browser_traffic::GetServer(local_state);
  return base::DictValue()
      .Set("rows", std::move(row_list))
      .Set("preset",
           PresetName(browser_traffic::GetPreset(local_state, rows)))
      .Set("server", server ? server->spec() : std::string())
      .Set("needsServer", browser_traffic::NeedsServer(local_state, rows))
      .Set("healthPeriodic", browser_traffic::GetHealthCheck(local_state) ==
                                 browser_traffic::HealthCheck::kPeriodically)
      .Set("serverAnswered",
           JsTime(browser_traffic::GetServerAnswered(local_state)))
      .Set("serverFailed",
           JsTime(browser_traffic::GetServerFailed(local_state)))
      .Set("certificatesUpdated",
           JsTime(browser_traffic::GetCertificatesUpdated(local_state)))
      .Set("browserUpdates",
           BrowserUpdatesName(browser_traffic::GetBrowserUpdates()))
      .Set("setupFinished", browser_traffic::SetupFinished(local_state))
      .Set("contentBlockerOn", ublock::IsOn(profile_));
}

void BrowserTrafficHandler::HandleGetState(const base::ListValue& args) {
  AllowJavascript();
  ResolveJavascriptCallback(args[0], State());
}

// args: the row's name, whether it is automatic, whether it goes through the
// server.
void BrowserTrafficHandler::HandleSetRow(const base::ListValue& args) {
  const std::optional<browser_traffic::Row> row =
      browser_traffic::RowFromName(args[0].GetString());
  if (!row) {
    return;
  }
  PrefService& local_state = LocalState();
  browser_traffic::SetDownload(local_state, *row,
                               args[1].GetBool()
                                   ? browser_traffic::Download::kAutomatic
                                   : browser_traffic::Download::kOnRequest);
  browser_traffic::SetRoute(local_state, *row,
                            args[2].GetBool()
                                ? browser_traffic::Route::kProxy
                                : browser_traffic::Route::kDirect);
}

void BrowserTrafficHandler::HandleApplyPreset(const base::ListValue& args) {
  const std::string& name = args[0].GetString();
  for (browser_traffic::Preset preset :
       {browser_traffic::Preset::kDirect,
        browser_traffic::Preset::kThroughServer,
        browser_traffic::Preset::kShutIn}) {
    if (name == PresetName(preset)) {
      browser_traffic::ApplyPreset(LocalState(), preset,
                                   browser_traffic::ShownRows());
    }
  }
}

// Saves an address the server may have, or none; resolves whether it saved.
void BrowserTrafficHandler::HandleSetServer(const base::ListValue& args) {
  AllowJavascript();
  const std::string& url = args[1].GetString();
  const std::optional<GURL> server = browser_traffic::ParseServer(url);
  if (server || url.empty()) {
    browser_traffic::SetServer(LocalState(),
                               server ? server->spec() : std::string());
  }
  ResolveJavascriptCallback(args[0], base::Value(server || url.empty()));
}

// Resolves whether the address answers, without saving it; with no address,
// asks the saved server.
void BrowserTrafficHandler::HandleTestServer(const base::ListValue& args) {
  AllowJavascript();
  const std::string& url = args[1].GetString();
  const std::optional<GURL> server =
      url.empty() ? browser_traffic::GetServer(LocalState())
                  : browser_traffic::ParseServer(url);
  if (!server) {
    ResolveJavascriptCallback(args[0], base::Value(false));
    return;
  }
  browser_traffic::CheckServer(
      *server, base::BindOnce(&BrowserTrafficHandler::OnServerTested,
                              weak_factory_.GetWeakPtr(), args[0].Clone()));
}

void BrowserTrafficHandler::OnServerTested(base::Value callback_id,
                                           bool answered) {
  ResolveJavascriptCallback(callback_id, base::Value(answered));
}

void BrowserTrafficHandler::HandleSetHealthCheck(const base::ListValue& args) {
  browser_traffic::SetHealthCheck(
      LocalState(), args[0].GetBool()
                        ? browser_traffic::HealthCheck::kPeriodically
                        : browser_traffic::HealthCheck::kOnRequest);
}

// Update now, on any row and whatever its Download setting; resolves whether
// it got the data. For uBO's lists, whether uBO took the request: it updates
// them in the background. Browser updates have none here: the page opens
// About, which checks.
void BrowserTrafficHandler::HandleUpdateNow(const base::ListValue& args) {
  AllowJavascript();
  base::OnceCallback<void(bool)> done =
      base::BindOnce(&BrowserTrafficHandler::OnUpdated,
                     weak_factory_.GetWeakPtr(), args[0].Clone());
  const std::optional<browser_traffic::Row> row =
      browser_traffic::RowFromName(args[1].GetString());
  if (!row) {
    std::move(done).Run(false);
    return;
  }
  switch (*row) {
    case browser_traffic::Row::kCertificates:
    case browser_traffic::Row::kDrm:
      browser_traffic::UpdateComponentsNow(*row, std::move(done));
      break;
    case browser_traffic::Row::kExtensions: {
      extensions::ExtensionUpdater::CheckParams params;
      params.fetch_priority = extensions::DownloadFetchPriority::kForeground;
      params.install_immediately = true;
      params.callback = base::BindOnce(std::move(done), true);
      extensions::ExtensionUpdater::Get(profile_)->CheckNow(std::move(params));
      break;
    }
    case browser_traffic::Row::kFirefoxExtensions:
      extensions::UpdateFirefoxAddOnsNow(profile_,
                                         base::BindOnce(std::move(done), true));
      break;
    case browser_traffic::Row::kDictionaries:
      UpdateDictionaries(std::move(done));
      break;
    case browser_traffic::Row::kBangs:
      if (TemplateURLService* service =
              TemplateURLServiceFactory::GetForProfile(profile_)) {
        service->RefreshBangs(std::move(done));
      } else {
        std::move(done).Run(false);
      }
      break;
    case browser_traffic::Row::kContentBlocker:
      if (ublock::IsOn(profile_)) {
        ublock::RequestListsUpdate(profile_);
        std::move(done).Run(true);
      } else {
        std::move(done).Run(false);
      }
      break;
    case browser_traffic::Row::kBrowserUpdates:
      std::move(done).Run(false);
      break;
  }
}

void BrowserTrafficHandler::OnUpdated(base::Value callback_id, bool done) {
  ResolveJavascriptCallback(callback_id, base::Value(done));
}

// Downloads the missing dictionaries, and watches them until none is
// downloading.
void BrowserTrafficHandler::UpdateDictionaries(
    base::OnceCallback<void(bool)> done) {
  SpellcheckService* service =
      SpellcheckServiceFactory::GetForContext(profile_);
  if (!service) {
    std::move(done).Run(false);
    return;
  }
  for (const auto& dictionary : service->GetHunspellDictionaries()) {
    if (!dictionary->IsReady() && !dictionary->IsDownloadInProgress()) {
      dictionary->RetryDownloadDictionary(profile_);
    }
  }
  dictionaries_done_ = std::move(done);
  dictionaries_timer_.Start(
      FROM_HERE, base::Milliseconds(250),
      base::BindRepeating(&BrowserTrafficHandler::CheckDictionaries,
                          base::Unretained(this)));
  CheckDictionaries();
}

void BrowserTrafficHandler::CheckDictionaries() {
  SpellcheckService* service =
      SpellcheckServiceFactory::GetForContext(profile_);
  if (service &&
      std::ranges::any_of(service->GetHunspellDictionaries(),
                          [](const auto& dictionary) {
                            return dictionary->IsDownloadInProgress();
                          })) {
    return;
  }
  dictionaries_timer_.Stop();
  std::move(dictionaries_done_)
      .Run(service && std::ranges::all_of(service->GetHunspellDictionaries(),
                                          [](const auto& dictionary) {
                                            return dictionary->IsReady();
                                          }));
}

}  // namespace settings
