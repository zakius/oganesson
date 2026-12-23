// Copyright 2026 The oganesson Authors
// You can use, redistribute, and/or modify this source code under
// the terms of the GPL-3.0 license that can be found in the LICENSE file.

#ifndef CHROME_BROWSER_UI_WEBUI_BOOKMARKS_FIREFOX_BOOKMARK_MANAGER_MENU_H_
#define CHROME_BROWSER_UI_WEBUI_BOOKMARKS_FIREFOX_BOOKMARK_MANAGER_MENU_H_

#include <memory>

#include "base/values.h"
#include "content/public/browser/web_ui_message_handler.h"

class FirefoxBookmarkPageMenu;

// Firefox add-ons (dubna's webextensions/README.md): their bookmark items in
// the bookmark manager's context menu, which its page draws itself
// (resources/bookmarks/firefox_bookmark_menu.ts). The page asks for the items
// as it opens the menu, sends the clicks back and says when the menu closed.
class FirefoxBookmarkManagerMenu : public content::WebUIMessageHandler {
 public:
  FirefoxBookmarkManagerMenu();
  FirefoxBookmarkManagerMenu(const FirefoxBookmarkManagerMenu&) = delete;
  FirefoxBookmarkManagerMenu& operator=(const FirefoxBookmarkManagerMenu&) =
      delete;
  ~FirefoxBookmarkManagerMenu() override;

 private:
  // content::WebUIMessageHandler:
  void RegisterMessages() override;
  void OnJavascriptDisallowed() override;

  // Its arguments: the promise, and the ID of the menu's bookmark or folder.
  void HandleOpen(const base::ListValue& args);
  // Its arguments: the item's command ID, and whether Alt, Ctrl, Meta and
  // Shift were held.
  void HandleExecute(const base::ListValue& args);
  void HandleClose(const base::ListValue& args);

  // Null while no menu of one bookmark or folder is open.
  std::unique_ptr<FirefoxBookmarkPageMenu> menu_;
};

#endif  // CHROME_BROWSER_UI_WEBUI_BOOKMARKS_FIREFOX_BOOKMARK_MANAGER_MENU_H_
