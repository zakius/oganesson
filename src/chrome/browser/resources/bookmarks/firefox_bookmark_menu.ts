// Copyright 2026 The oganesson Authors
// You can use, redistribute, and/or modify this source code under
// the terms of the GPL-3.0 license that can be found in the LICENSE file.

// Firefox add-ons (dubna's webextensions/README.md): their bookmark items at
// the end of the context menu of a bookmark or a folder. The browser makes
// them (firefox_bookmark_manager_menu.h), and this shows them in the page's
// menu. The bookmarks side panel has its own file of this name: two WebUI
// pages can't share one.

import {addWebUiListener, sendWithPromise} from 'chrome://resources/js/cr.js';
import type {FirefoxMenuItem} from 'chrome://resources/cr_elements/firefox_menu_items.js';
import {FirefoxMenuItems} from 'chrome://resources/cr_elements/firefox_menu_items.js';
import type {CrLitElement} from 'chrome://resources/lit/v3_0/lit.rollup.js';

import {MenuSource} from './constants.js';
import type {NodeMap} from './types.js';
import {getLegacyId} from './util.js';

// The element with the cr-action-menu that the items are in.
type MenuHost = CrLitElement&{closeCommandMenu(): void};

export class FirefoxBookmarkMenu {
  private host_: MenuHost;
  readonly view: FirefoxMenuItems;
  // How many open() calls wait for their items.
  private opening_: number = 0;

  constructor(host: MenuHost) {
    this.host_ = host;
    this.view = new FirefoxMenuItems(
        (e, item) => chrome.send(
            'executeFirefoxBookmarkMenuItem',
            [item.commandId, e.altKey, e.ctrlKey, e.metaKey, e.shiftKey]),
        () => host.closeCommandMenu());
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

  private setItems_(items: FirefoxMenuItem[]) {
    this.view.setItems(items);
    this.host_.requestUpdate();
  }
}
