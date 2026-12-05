// Copyright 2026 The oganesson Authors
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

#ifndef CHROME_BROWSER_BROWSER_TRAFFIC_PLATFORM_DRM_RESTART_NOTICE_H_
#define CHROME_BROWSER_BROWSER_TRAFFIC_PLATFORM_DRM_RESTART_NOTICE_H_

namespace browser_traffic {

// Linux loads Widevine only at startup: after its first install, dubna's
// browser traffic monitor asks for a restart, on the active tab of the last
// active window, most likely the one that asked for DRM.
void ShowDrmRestartNotice();

}  // namespace browser_traffic

#endif  // CHROME_BROWSER_BROWSER_TRAFFIC_PLATFORM_DRM_RESTART_NOTICE_H_
