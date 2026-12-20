// Copyright 2026 The oganesson Authors
// You can use, redistribute, and/or modify this source code under
// the terms of the GPL-3.0 license that can be found in the LICENSE file.

// Firefox add-ons (dubna's webextensions/README.md): their bookmark items at
// the end of the context menu of a bookmark or a folder. The browser makes
// them (firefox_bookmark_page_menu.h), and this shows them in the page's menu.

import '//resources/cr_elements/cr_icon/cr_icon.js';
import '//resources/cr_elements/icons.html.js';

import type {CrLitElement, TemplateResult} from '//resources/lit/v3_0/lit.rollup.js';
import {html, nothing} from '//resources/lit/v3_0/lit.rollup.js';

import type {BookmarksTreeNode, FirefoxMenuItem} from './bookmarks.mojom-webui.js';
import type {BookmarksApiProxy} from './bookmarks_api_proxy.js';
import {BookmarksApiProxyImpl} from './bookmarks_api_proxy.js';

// The element with the cr-action-menu that the items are in.
type MenuHost = CrLitElement&{close(): void};

export class FirefoxBookmarkMenu {
  private api_: BookmarksApiProxy = BookmarksApiProxyImpl.getInstance();
  private host_: MenuHost;
  private items_: FirefoxMenuItem[] = [];
  // How many open() calls wait for their items.
  private opening_: number = 0;

  constructor(host: MenuHost) {
    this.host_ = host;
    this.api_.pageCallbackRouter.onFirefoxMenuItemsChanged.addListener(
        (items: FirefoxMenuItem[]) => this.setItems_(items));
  }

  // Gets the items for a menu of `bookmarks`, which shows once they are in
  // it. A menu of several bookmarks has none: Firefox's is for one.
  async open(bookmarks: BookmarksTreeNode[]): Promise<void> {
    if (bookmarks.length !== 1) {
      // No openFirefoxMenu() ends the last menu in the browser, and its
      // close may come after this menu shows.
      this.api_.closeFirefoxMenu();
    }
    this.opening_++;
    const items = bookmarks.length === 1 ?
        (await this.api_.openFirefoxMenu(bookmarks[0]!.id)).items :
        [];
    this.opening_--;
    this.setItems_(items);
    await this.host_.updateComplete;
  }

  // The menu closed. With `reopened`, or while another open() waits, the
  // browser has the next menu by now, which ended this one.
  onClosed(reopened: boolean) {
    if (!reopened && this.opening_ === 0) {
      this.api_.closeFirefoxMenu();
    }
  }

  render(): TemplateResult {
    return html`
      ${this.items_.length ? html`<hr>` : ''}
      ${this.items_.map(item => item.separator ? html`<hr>` : html`
        <button class="dropdown-item"
            role="${item.checked ? 'menuitemcheckbox' : 'menuitem'}"
            aria-checked="${item.checked ? 'true' : nothing}"
            ?disabled="${!item.enabled}"
            @click="${(e: MouseEvent) => this.onItemClick_(e, item)}">
          ${item.label}
          ${item.checked ? html`<cr-icon icon="cr:check"></cr-icon>` : ''}
        </button>
      `)}
    `;
  }

  private setItems_(items: FirefoxMenuItem[]) {
    this.items_ = items;
    this.host_.requestUpdate();
  }

  private onItemClick_(e: MouseEvent, item: FirefoxMenuItem) {
    e.preventDefault();
    e.stopPropagation();
    this.api_.executeFirefoxMenuItem(item.commandId, {
      middleButton: false,
      altKey: e.altKey,
      ctrlKey: e.ctrlKey,
      metaKey: e.metaKey,
      shiftKey: e.shiftKey,
    });
    this.host_.close();
  }
}
