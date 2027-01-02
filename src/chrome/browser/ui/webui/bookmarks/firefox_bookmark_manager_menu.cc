// Copyright 2026 The oganesson Authors
// You can use, redistribute, and/or modify this source code under
// the terms of the GPL-3.0 license that can be found in the LICENSE file.

#include "chrome/browser/ui/webui/bookmarks/firefox_bookmark_manager_menu.h"

#include <stdint.h>

#include <utility>

#include "base/check_op.h"
#include "base/functional/bind.h"
#include "base/strings/string_number_conversions.h"
#include "chrome/browser/bookmarks/bookmark_model_factory.h"
#include "chrome/browser/profiles/profile.h"
#include "chrome/browser/ui/webui/side_panel/bookmarks/firefox_bookmark_page_menu.h"
#include "components/bookmarks/browser/bookmark_model.h"
#include "components/bookmarks/browser/bookmark_utils.h"
#include "content/public/browser/web_ui.h"
#include "ui/base/mojom/window_open_disposition.mojom.h"

namespace {

base::ListValue ToList(const FirefoxBookmarkPageMenu::Items& items) {
  base::ListValue list;
  for (const auto& item : items) {
    list.Append(base::DictValue()
                    .Set("commandId", item->command_id)
                    .Set("label", item->label)
                    .Set("enabled", item->enabled)
                    .Set("checked", item->checked)
                    .Set("icon", item->icon)
                    .Set("children", ToList(item->children))
                    .Set("separator", item->separator));
  }
  return list;
}

}  // namespace

FirefoxBookmarkManagerMenu::FirefoxBookmarkManagerMenu() = default;

FirefoxBookmarkManagerMenu::~FirefoxBookmarkManagerMenu() = default;

void FirefoxBookmarkManagerMenu::RegisterMessages() {
  web_ui()->RegisterMessageCallback(
      "openFirefoxBookmarkMenu",
      base::BindRepeating(&FirefoxBookmarkManagerMenu::HandleOpen,
                          base::Unretained(this)));
  web_ui()->RegisterMessageCallback(
      "executeFirefoxBookmarkMenuItem",
      base::BindRepeating(&FirefoxBookmarkManagerMenu::HandleExecute,
                          base::Unretained(this)));
  web_ui()->RegisterMessageCallback(
      "closeFirefoxBookmarkMenu",
      base::BindRepeating(&FirefoxBookmarkManagerMenu::HandleClose,
                          base::Unretained(this)));
}

void FirefoxBookmarkManagerMenu::OnJavascriptDisallowed() {
  // The page went, and its menu with it.
  menu_.reset();
}

void FirefoxBookmarkManagerMenu::HandleOpen(const base::ListValue& args) {
  CHECK_EQ(2U, args.size());
  AllowJavascript();
  // The last menu's onHidden goes before this one's onShown.
  menu_.reset();

  Profile* profile = Profile::FromWebUI(web_ui());
  int64_t id;
  const bookmarks::BookmarkNode* node = nullptr;
  if (base::StringToInt64(args[1].GetString(), &id)) {
    node = bookmarks::GetBookmarkNodeByID(
        BookmarkModelFactory::GetForBrowserContext(profile), id);
  }
  // Another window may have removed it.
  if (!node) {
    ResolveJavascriptCallback(args[0], base::ListValue());
    return;
  }
  // This owns `menu_`, which goes before the page does.
  menu_ = std::make_unique<FirefoxBookmarkPageMenu>(
      profile, *node,
      base::BindRepeating(
          [](FirefoxBookmarkManagerMenu* self,
             FirefoxBookmarkPageMenu::Items items) {
            self->FireWebUIListener("firefox-bookmark-menu-changed",
                                    ToList(items));
          },
          base::Unretained(this)));
  ResolveJavascriptCallback(args[0], ToList(menu_->GetItems()));
}

void FirefoxBookmarkManagerMenu::HandleExecute(const base::ListValue& args) {
  CHECK_EQ(5U, args.size());
  if (!menu_) {
    return;
  }
  ui::mojom::ClickModifiers modifiers;
  modifiers.alt_key = args[1].GetBool();
  modifiers.ctrl_key = args[2].GetBool();
  modifiers.meta_key = args[3].GetBool();
  modifiers.shift_key = args[4].GetBool();
  menu_->Execute(args[0].GetInt(), modifiers);
}

void FirefoxBookmarkManagerMenu::HandleClose(const base::ListValue& args) {
  menu_.reset();
}
