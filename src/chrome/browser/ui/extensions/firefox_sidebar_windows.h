// Copyright 2026 The oganesson Authors
// You can use, redistribute, and/or modify this source code under
// the terms of the GPL-3.0 license that can be found in the LICENSE file.

#ifndef CHROME_BROWSER_UI_EXTENSIONS_FIREFOX_SIDEBAR_WINDOWS_H_
#define CHROME_BROWSER_UI_EXTENSIONS_FIREFOX_SIDEBAR_WINDOWS_H_

#include "extensions/common/extension_id.h"

class BrowserWindowInterface;

namespace extensions {

// Shows the side panel of a Firefox add-on's sidebar_action in `window`, when
// the window has it: a private window has none of an add-on that isn't allowed
// there. The page keeps the keyboard focus, as no one asked for the panel
// (firefox-sidebar-action.patch, side_panel_coordinator.cc).
void ShowFirefoxSidebar(BrowserWindowInterface& window,
                        const ExtensionId& extension_id);

// `window` was opened from the window that was last active: by the user, or by
// a link. It shows the Firefox add-on's sidebar that this one shows, as in
// Firefox. A private window only follows another private window.
void ShowFirefoxSidebarOfLastWindow(BrowserWindowInterface& window);

// `window` has closed, and its side panel is still there: keeps which Firefox
// add-on's sidebar it shows, if any. The last window that closes counts. A
// private window leaves no trace.
void RememberFirefoxSidebar(BrowserWindowInterface& window);

// `window` opened with the browser: the profile's first one shows the sidebar
// that the last one had, as in Firefox.
void ShowFirefoxSidebarOfLastSession(BrowserWindowInterface& window);

}  // namespace extensions

#endif  // CHROME_BROWSER_UI_EXTENSIONS_FIREFOX_SIDEBAR_WINDOWS_H_
