// Copyright 2026 The oganesson Authors
// You can use, redistribute, and/or modify this source code under
// the terms of the GPL-3.0 license that can be found in the LICENSE file.

#include "components/translate/content/browser/frame_session_factory.h"

#include "base/no_destructor.h"

namespace translate {

FrameSessionFactory& GetFrameSessionFactory() {
  static base::NoDestructor<FrameSessionFactory> factory;
  return *factory;
}

}  // namespace translate
