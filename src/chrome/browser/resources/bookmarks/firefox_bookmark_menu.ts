// Copyright 2026 The oganesson Authors
// You can use, redistribute, and/or modify this source code under
// the terms of the GPL-3.0 license that can be found in the LICENSE file.

// Firefox add-ons (dubna's webextensions/README.md): their bookmark items at
// the end of the context menu of a bookmark or a folder. The browser makes
// them (firefox_bookmark_manager_menu.h), and this shows them in the page's
// menu. The bookmarks side panel has its own file of this name: two WebUI
// pages can't share one.

import 'chrome://resources/cr_elements/cr_icon/cr_icon.js';
import 'chrome://resources/cr_elements/icons.html.js';

import {addWebUiListener, sendWithPromise} from 'chrome://resources/js/cr.js';
import type {CrLitElement, TemplateResult} from 'chrome://resources/lit/v3_0/lit.rollup.js';
import {html, nothing} from 'chrome://resources/lit/v3_0/lit.rollup.js';

import {MenuSource} from './constants.js';
import type {NodeMap} from './types.js';
import {getLegacyId} from './util.js';

// A separator has nothing else set.
interface FirefoxMenuItem {
  commandId: number;
  label: string;
  enabled: boolean;
  checked: boolean;
  separator: boolean;
}

// The element with the cr-action-menu that the items are in.
type MenuHost = CrLitElement&{closeCommandMenu(): void};

export class FirefoxBookmarkMenu {
  private host_: MenuHost;
  private items_: FirefoxMenuItem[] = [];
  // How many open() calls wait for their items.
  private opening_: number = 0;

  constructor(host: MenuHost) {
    this.host_ = host;
    addWebUiListener(
        'firefox-bookmark-menu-changed',
        (items: FirefoxMenuItem[]) => this.setItems_(items));
  }

  // Gets the items for a menu of the nodes `ids`, which shows once they are
  // in it. A menu of several has none: Firefox's is for one. Nor do the
  // toolbar's menu and the list's, which are for the open folder.
  async open(source: MenuSource, ids: Set<string>, nodes: NodeMap):
      Promise<void> {
    const forNode = ids.size === 1 &&
        (source === MenuSource.ITEM || source === MenuSource.TREE);
    if (forNode) {
      this.opening_++;
      const items = await sendWithPromise<FirefoxMenuItem[]>(
          'openFirefoxBookmarkMenu', getLegacyId(nodes[Array.from(ids)[0]!]));
      this.opening_--;
      this.setItems_(items);
    } else {
      // The last menu's close may come after this menu shows.
      chrome.send('closeFirefoxBookmarkMenu');
      this.setItems_([]);
    }
    await this.host_.updateComplete;
  }

  // The menu closed. With `reopened`, or while another open() waits, the
  // browser has the next menu by now, which ended this one.
  onClosed(reopened: boolean) {
    if (!reopened && this.opening_ === 0) {
      chrome.send('closeFirefoxBookmarkMenu');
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
    chrome.send(
        'executeFirefoxBookmarkMenuItem',
        [item.commandId, e.altKey, e.ctrlKey, e.metaKey, e.shiftKey]);
    this.host_.closeCommandMenu();
  }
}
