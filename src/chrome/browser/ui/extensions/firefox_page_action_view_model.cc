// Copyright 2026 The oganesson Authors
// You can use, redistribute, and/or modify this source code under
// the terms of the GPL-3.0 license that can be found in the LICENSE file.

#include "chrome/browser/ui/extensions/firefox_page_action_view_model.h"

#include <memory>
#include <utility>

#include "base/functional/bind.h"
#include "base/functional/callback_helpers.h"
#include "base/memory/ptr_util.h"
#include "base/memory/scoped_refptr.h"
#include "chrome/browser/extensions/extension_action_dispatcher.h"
#include "chrome/browser/extensions/extension_action_runner.h"
#include "chrome/browser/extensions/firefox_action_click.h"
#include "chrome/browser/profiles/profile.h"
#include "chrome/browser/ui/browser_window/public/browser_window_interface.h"
#include "chrome/browser/ui/extensions/extension_action_delegate.h"
#include "chrome/browser/ui/extensions/extension_action_view_model.h"
#include "components/sessions/content/session_tab_helper.h"
#include "content/public/browser/web_contents.h"
#include "extensions/browser/extension_action_manager.h"
#include "extensions/browser/extension_registry.h"
#include "extensions/common/extension.h"

// static
std::unique_ptr<ExtensionActionViewModel>
ExtensionActionViewModel::CreateForFirefoxPageAction(
    const extensions::Extension& extension,
    extensions::ExtensionAction& action,
    BrowserWindowInterface* browser,
    std::unique_ptr<ExtensionActionDelegate> delegate) {
  // WrapUnique() because the constructor is private.
  return base::WrapUnique(new ExtensionActionViewModel(
      base::WrapRefCounted(&extension), browser, &action,
      extensions::ExtensionRegistry::Get(browser->GetProfile()),
      std::move(delegate)));
}

namespace {

// onClicked of `extension_id`'s page action in `web_contents`, once
// activeTab's grant took effect, as ExtensionActionRunner::RunAction() does.
void DispatchFirefoxPageActionClicked(
    base::WeakPtr<content::WebContents> web_contents,
    const extensions::ExtensionId& extension_id) {
  if (!web_contents) {
    return;
  }
  content::BrowserContext* context = web_contents->GetBrowserContext();
  const extensions::Extension* extension =
      extensions::ExtensionRegistry::Get(context)->enabled_extensions().GetByID(
          extension_id);
  if (!extension) {
    return;
  }
  extensions::ExtensionAction* action =
      extensions::ExtensionActionManager::Get(context)->GetFirefoxPageAction(
          *extension);
  if (!action) {
    return;
  }
  extensions::ExtensionActionDispatcher::Get(context)
      ->DispatchExtensionActionClicked(*action, web_contents.get(), extension);
}

}  // namespace

extensions::ExtensionAction::ShowAction RunFirefoxPageAction(
    extensions::ExtensionActionRunner& runner,
    const extensions::Extension& extension,
    const extensions::ExtensionAction& action,
    content::WebContents& web_contents) {
  const int tab_id = sessions::SessionTabHelper::IdForTab(&web_contents).id();
  auto show_action = extensions::ExtensionAction::ShowAction::kNone;
  base::OnceClosure dispatch_on_clicked = base::DoNothing();
  if (action.GetIsVisible(tab_id)) {
    // A middle click fires onClicked, popup or not, as in Firefox.
    if (action.HasPopup(tab_id) &&
        !extensions::IsFirefoxMiddleClickRunning(extension)) {
      show_action = extensions::ExtensionAction::ShowAction::kShowPopup;
    } else {
      dispatch_on_clicked = extensions::WithFirefoxActionClick(
          base::BindOnce(&DispatchFirefoxPageActionClicked,
                         web_contents.GetWeakPtr(), extension.id()));
    }
  }
  runner.GrantTabPermissions({&extension}, std::move(dispatch_on_clicked));
  return show_action;
}
