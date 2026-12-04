// Copyright 2026 The oganesson Authors
// You can use, redistribute, and/or modify this source code under
// the terms of the GPL-3.0 license that can be found in the LICENSE file.

#include "components/component_updater/translate_kit_gate.h"

#include "base/no_destructor.h"

namespace component_updater::translate_kit {

base::flat_set<std::string>& RegisteredIds() {
  static base::NoDestructor<base::flat_set<std::string>> ids;
  return *ids;
}

}  // namespace component_updater::translate_kit
