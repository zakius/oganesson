// Copyright 2027 The oganesson Authors
// You can use, redistribute, and/or modify this source code under
// the terms of the GPL-3.0 license that can be found in the LICENSE file.

// Firefox add-ons (dubna's webextensions/README.md): the add-ons' items at the
// end of a page's own context menu, a cr-action-menu, with their icons and
// submenus. The bookmarks side panel and the bookmark manager have one
// (their firefox_bookmark_menu.ts). A submenu is a cr-action-menu too, beside
// the page's menu: inside it, the arrow keys would also go to the submenu's
// items.

import './cr_icon/cr_icon.js';
import './icons.html.js';

import {html, nothing} from '//resources/lit/v3_0/lit.rollup.js';
import type {TemplateResult} from '//resources/lit/v3_0/lit.rollup.js';

import type {CrActionMenuElement} from './cr_action_menu/cr_action_menu.js';
import {AnchorAlignment} from './cr_action_menu/cr_action_menu.js';

export interface FirefoxMenuItem {
  commandId: number;
  label: string;
  enabled: boolean;
  checked: boolean;
  // A separator has nothing else set.
  separator: boolean;
  // A picture's data: URL, or empty.
  icon: string;
  // A submenu's items, whose title this is.
  children: FirefoxMenuItem[];
}

interface OpenSubmenu {
  menu: CrActionMenuElement;
  // Its item, in `parent`.
  title: HTMLElement;
  parent: CrActionMenuElement;
  parentClosesOnFocusout: boolean;
}

function isInside(e: MouseEvent, element: HTMLElement): boolean {
  const rect = element.getBoundingClientRect();
  return e.clientX >= rect.left && e.clientX < rect.right &&
      e.clientY >= rect.top && e.clientY < rect.bottom;
}

// In the order of renderSubmenus().
function getSubmenuIds(items: FirefoxMenuItem[]): number[] {
  return items.filter(item => item.children.length)
      .flatMap(item => [item.commandId, ...getSubmenuIds(item.children)]);
}

export class FirefoxMenuItems {
  private items_: FirefoxMenuItem[] = [];
  private onClick_: (e: MouseEvent, item: FirefoxMenuItem) => void;
  private closeMenu_: () => void;
  // Each one's parent is the one before it, and the first one's the page's
  // menu.
  private openSubmenus_: OpenSubmenu[] = [];

  // `onClick` gets the clicks on items without a submenu. `closeMenu` closes
  // the page's menu.
  constructor(
      onClick: (e: MouseEvent, item: FirefoxMenuItem) => void,
      closeMenu: () => void) {
    this.onClick_ = onClick;
    this.closeMenu_ = closeMenu;
  }

  // The page renders them after this.
  setItems(items: FirefoxMenuItem[]) {
    // An add-on can change the items of an open menu. An open submenu's
    // element would then be another submenu's, or gone.
    if (getSubmenuIds(items).join() !== getSubmenuIds(this.items_).join()) {
      this.closeSubmenus_();
    }
    this.items_ = items;
  }

  // For the end of the page's menu.
  render(): TemplateResult {
    return html`
      ${this.items_.length ? html`<hr>` : ''}
      ${this.items_.map(item => this.renderItem_(item))}
    `;
  }

  // For beside the page's menu.
  renderSubmenus(items: FirefoxMenuItem[] = this.items_): TemplateResult {
    return html`${items.filter(item => item.children.length).map(item => html`
      <cr-action-menu data-firefox-submenu="${item.commandId}"
          @mousedown="${(e: MouseEvent) => this.onSubmenuMousedown_(e)}"
          @mousemove="${(e: MouseEvent) => this.onSubmenuMousemove_(e)}"
          @keydown="${(e: KeyboardEvent) => this.onSubmenuKeydown_(e)}"
          @focusout="${(e: FocusEvent) => this.onSubmenuFocusout_(e)}"
          @close="${(e: Event) => this.onSubmenuClose_(e)}">
        ${item.children.map(child => this.renderItem_(child))}
      </cr-action-menu>
      ${this.renderSubmenus(item.children)}
    `)}`;
  }

  private renderItem_(item: FirefoxMenuItem): TemplateResult {
    if (item.separator) {
      return html`<hr>`;
    }
    const hasSubmenu = item.children.length > 0;
    return html`
      <button class="dropdown-item firefox-item"
          role="${item.checked ? 'menuitemcheckbox' : 'menuitem'}"
          aria-checked="${item.checked ? 'true' : nothing}"
          aria-haspopup="${hasSubmenu ? 'menu' : nothing}"
          ?disabled="${!item.enabled}"
          @keydown="${(e: KeyboardEvent) => this.onItemKeydown_(e, item)}"
          @click="${(e: MouseEvent) => this.onItemClick_(e, item)}">
        ${item.icon ? html`<img src="${item.icon}" alt="">` : ''}
        ${item.label}
        ${item.checked ? html`<cr-icon icon="cr:check"></cr-icon>` : ''}
        ${hasSubmenu ? html`<cr-icon icon="cr:chevron-right"></cr-icon>` : ''}
      </button>
    `;
  }

  private onItemClick_(e: MouseEvent, item: FirefoxMenuItem) {
    e.preventDefault();
    e.stopPropagation();
    if (item.children.length) {
      this.openSubmenu_(e.currentTarget as HTMLElement, item);
      return;
    }
    this.onClick_(e, item);
    this.closeSubmenus_();
    this.closeMenu_();
  }

  private onItemKeydown_(e: KeyboardEvent, item: FirefoxMenuItem) {
    const rtl = document.documentElement.dir === 'rtl';
    if (item.children.length &&
        e.key === (rtl ? 'ArrowLeft' : 'ArrowRight')) {
      e.preventDefault();
      e.stopPropagation();
      this.openSubmenu_(e.currentTarget as HTMLElement, item);
    }
  }

  private openSubmenu_(title: HTMLElement, item: FirefoxMenuItem) {
    const parent = title.closest('cr-action-menu')!;
    const menu =
        (title.getRootNode() as ShadowRoot)
            .querySelector<CrActionMenuElement>(
                `[data-firefox-submenu="${item.commandId}"]`)!;
    this.openSubmenus_.push({
      menu,
      title,
      parent,
      parentClosesOnFocusout: parent.autoCloseOnFocusout,
    });
    parent.autoCloseOnFocusout = false;
    menu.showAt(title, {
      anchorAlignmentX: AnchorAlignment.AFTER_END,
      anchorAlignmentY: AnchorAlignment.AFTER_START,
    });
  }

  private closeSubmenus_() {
    while (this.openSubmenus_.length) {
      this.closeLastSubmenu_();
    }
  }

  private closeLastSubmenu_() {
    const {menu, parent, parentClosesOnFocusout} = this.openSubmenus_.pop()!;
    menu.close();
    parent.autoCloseOnFocusout = parentClosesOnFocusout;
  }

  // A modal dialog gets the mouse events beside it too.
  private isBesideSubmenu_(e: MouseEvent): boolean {
    const dialog = (e.currentTarget as CrActionMenuElement).getDialog();
    return e.composedPath()[0] === dialog && !isInside(e, dialog);
  }

  // A click beside a submenu goes back to the menu under the pointer, or
  // closes them all.
  private onSubmenuMousedown_(e: MouseEvent) {
    e.stopPropagation();
    if (!this.isBesideSubmenu_(e)) {
      return;
    }
    while (this.openSubmenus_.length) {
      const {parent} = this.openSubmenus_.at(-1)!;
      this.closeLastSubmenu_();
      if (isInside(e, parent.getDialog())) {
        return;
      }
    }
    this.closeMenu_();
  }

  // The pointer on another item of the menu before it closes a submenu.
  private onSubmenuMousemove_(e: MouseEvent) {
    const last = this.openSubmenus_.at(-1);
    if (!last || !this.isBesideSubmenu_(e)) {
      return;
    }
    const items = last.parent.querySelectorAll<HTMLElement>('.dropdown-item');
    if (Array.from(items).some(
            item => item !== last.title && isInside(e, item))) {
      this.closeLastSubmenu_();
    }
  }

  private onSubmenuKeydown_(e: KeyboardEvent) {
    const rtl = document.documentElement.dir === 'rtl';
    if (e.key === (rtl ? 'ArrowRight' : 'ArrowLeft')) {
      e.preventDefault();
      this.closeLastSubmenu_();
    }
  }

  // The focus left the page: a menu that closes then closes with its submenus.
  private onSubmenuFocusout_(e: FocusEvent) {
    if (e.relatedTarget === null &&
        this.openSubmenus_.at(-1)?.menu === e.currentTarget &&
        this.openSubmenus_[0]!.parentClosesOnFocusout) {
      this.closeSubmenus_();
      this.closeMenu_();
    }
  }

  // Escape, Tab or a resized window closed it.
  private onSubmenuClose_(e: Event) {
    e.stopPropagation();
    if ((e.currentTarget as CrActionMenuElement).open) {
      return;
    }
    const index =
        this.openSubmenus_.findIndex(({menu}) => menu === e.currentTarget);
    while (index !== -1 && this.openSubmenus_.length > index) {
      this.closeLastSubmenu_();
    }
  }
}
