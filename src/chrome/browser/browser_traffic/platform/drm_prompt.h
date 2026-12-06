// Copyright 2026 The oganesson Authors
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

#ifndef CHROME_BROWSER_BROWSER_TRAFFIC_PLATFORM_DRM_PROMPT_H_
#define CHROME_BROWSER_BROWSER_TRAFFIC_PLATFORM_DRM_PROMPT_H_

#include "base/functional/callback_forward.h"

namespace content {
class WebContents;
}  // namespace content

namespace browser_traffic {

// While the DRM row is On request, a page that asks for Widevine, which is
// missing, gets an infobar that offers it: its Download runs `download`. One
// per tab.
void ShowDrmPrompt(content::WebContents* page, base::OnceClosure download);

}  // namespace browser_traffic

#endif  // CHROME_BROWSER_BROWSER_TRAFFIC_PLATFORM_DRM_PROMPT_H_
