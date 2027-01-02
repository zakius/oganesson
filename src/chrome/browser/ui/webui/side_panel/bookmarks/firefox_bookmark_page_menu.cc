// Copyright 2026 The oganesson Authors
// You can use, redistribute, and/or modify this source code under
// the terms of the GPL-3.0 license that can be found in the LICENSE file.

#include "chrome/browser/ui/webui/side_panel/bookmarks/firefox_bookmark_page_menu.h"

#include <stddef.h>

#include <utility>

#include "base/strings/utf_string_conversions.h"
#include "ui/base/models/image_model.h"
#include "ui/base/webui/web_ui_util.h"
#include "ui/events/event_constants.h"
#include "ui/gfx/image/image.h"
#include "ui/gfx/image/image_skia.h"
#include "ui/gfx/image/image_skia_rep.h"
#include "ui/gfx/text_utils.h"

namespace {

using Items = FirefoxBookmarkPageMenu::Items;

Items VisibleItems(const ui::MenuModel& model,
                   const extensions::FirefoxBookmarkMenu& menu) {
  Items items;
  for (size_t i = 0; i < model.GetItemCount(); ++i) {
    auto item = side_panel::mojom::FirefoxMenuItem::New();
    if (model.GetTypeAt(i) == ui::MenuModel::TYPE_SEPARATOR) {
      // None at the start or after another one, which hidden items would leave.
      if (!items.empty() && !items.back()->separator) {
        item->separator = true;
        items.push_back(std::move(item));
      }
      continue;
    }
    int command_id = model.GetCommandIdAt(i);
    if (!menu.IsCommandIdVisible(command_id)) {
      continue;
    }
    item->command_id = command_id;
    // The page's menu has no access keys.
    item->label =
        base::UTF16ToUTF8(gfx::RemoveAccelerator(model.GetLabelAt(i)));
    item->enabled = menu.IsCommandIdEnabled(command_id);
    item->checked = menu.IsCommandIdChecked(command_id);
    if (const ui::ImageModel icon = model.GetIconAt(i); icon.IsImage()) {
      // Sharp on a screen of any scale up to 2.
      item->icon = webui::GetBitmapDataUrl(
          icon.GetImage().AsImageSkia().GetRepresentation(2.0f).GetBitmap());
    }
    if (const ui::MenuModel* submenu = model.GetSubmenuModelAt(i)) {
      item->children = VisibleItems(*submenu, menu);
      // Nothing opens, and the title isn't an item to click.
      item->enabled &= !item->children.empty();
    }
    items.push_back(std::move(item));
  }
  if (!items.empty() && items.back()->separator) {
    items.pop_back();
  }
  return items;
}

}  // namespace

FirefoxBookmarkPageMenu::FirefoxBookmarkPageMenu(
    content::BrowserContext* context,
    const bookmarks::BookmarkNode& node,
    base::RepeatingCallback<void(Items)> items_changed)
    : menu_(context, &model_, node), items_changed_(std::move(items_changed)) {
  model_.SetMenuModelDelegate(this);
  menu_.Shown();
}

FirefoxBookmarkPageMenu::~FirefoxBookmarkPageMenu() {
  menu_.Hidden();
}

FirefoxBookmarkPageMenu::Items FirefoxBookmarkPageMenu::GetItems() const {
  return VisibleItems(model_, menu_);
}

void FirefoxBookmarkPageMenu::Execute(
    int command_id,
    const ui::mojom::ClickModifiers& modifiers) {
  int event_flags = ui::EF_NONE;
  if (modifiers.middle_button) {
    event_flags |= ui::EF_MIDDLE_MOUSE_BUTTON;
  }
  if (modifiers.alt_key) {
    event_flags |= ui::EF_ALT_DOWN;
  }
  if (modifiers.ctrl_key) {
    event_flags |= ui::EF_CONTROL_DOWN;
  }
  if (modifiers.meta_key) {
    event_flags |= ui::EF_COMMAND_DOWN;
  }
  if (modifiers.shift_key) {
    event_flags |= ui::EF_SHIFT_DOWN;
  }
  menu_.ExecuteCommand(command_id, event_flags);
}

void FirefoxBookmarkPageMenu::OnIconChanged(int command_id) {
  items_changed_.Run(GetItems());
}

void FirefoxBookmarkPageMenu::OnMenuStructureChanged() {
  items_changed_.Run(GetItems());
}
