// Copyright 2026 The oganesson Authors
// You can use, redistribute, and/or modify this source code under
// the terms of the GPL-3.0 license that can be found in the LICENSE file.

// dubna's hardening opt-ins (chrome/browser/hardening), all off by default:
// on the Privacy page in a card of their own (hardening-settings.patch), and
// as setup's hardening step, where Paranoid mode turns them all on and Use
// defaults off (SetupHandler). HardeningHandler gives their titles and
// descriptions. Most apply after a relaunch, which a button offers while one
// waits.

import 'chrome://resources/cr_elements/cr_button/cr_button.js';
import 'chrome://resources/cr_elements/cr_toggle/cr_toggle.js';
import '../settings_shared.css.js';

import {LifetimeBrowserProxyImpl} from '/shared/settings/lifetime_browser_proxy.js';
import {I18nMixin} from 'chrome://resources/cr_elements/i18n_mixin.js';
import {sendWithPromise} from 'chrome://resources/js/cr.js';
import {html, PolymerElement} from 'chrome://resources/polymer/v3_0/polymer/polymer_bundled.min.js';

export interface HardeningItem {
  id: number;
  title: string;
  description: string;
  on: boolean;
  restart: boolean;
}

export function getHardening(): Promise<HardeningItem[]> {
  return sendWithPromise('getHardening');
}

const SettingsHardeningElementBase = I18nMixin(PolymerElement);

export class SettingsHardeningElement extends SettingsHardeningElementBase {
  static get is() {
    return 'settings-hardening';
  }

  static get template() {
    return html`
      <style include="settings-shared">
        /* As settings-toggle-button's label and switch. */
        cr-toggle {
          margin-inline-start: 20px;
        }
      </style>
      <div class="cr-row first">
        <div class="cr-padded-text secondary">[[i18n('hardeningIntro')]]</div>
      </div>
      <template is="dom-repeat" items="[[items_]]">
        <div class="cr-row">
          <div class="flex cr-padded-text" aria-hidden="true">
            <div>[[item.title]]</div>
            <div class="secondary">[[item.description]]</div>
          </div>
          <cr-toggle checked="[[item.on]]" aria-label$="[[item.title]]"
              on-change="onChange_"></cr-toggle>
        </div>
      </template>
      <div id="restart" class="cr-row hr" hidden="[[!restart_(items_)]]">
        <div class="flex cr-padded-text">
          [[i18n('hardeningRestartPending')]]
        </div>
        <cr-button on-click="onRestart_">[[i18n('hardeningRestart')]]</cr-button>
      </div>`;
  }

  static get properties() {
    return {
      items_: {type: Array, value: () => []},
    };
  }

  declare private items_: HardeningItem[];

  override connectedCallback() {
    super.connectedCallback();
    getHardening().then(items => this.items_ = items);
  }

  private restart_(items: HardeningItem[]): boolean {
    return items.some(item => item.restart);
  }

  private onChange_(e: CustomEvent<boolean>&{model: {item: HardeningItem}}) {
    sendWithPromise<HardeningItem[]>(
        'setHardening', e.model.item.id, e.detail)
        .then(items => this.items_ = items);
  }

  private onRestart_() {
    LifetimeBrowserProxyImpl.getInstance().relaunch();
  }
}

declare global {
  interface HTMLElementTagNameMap {
    'settings-hardening': SettingsHardeningElement;
  }
}

customElements.define(SettingsHardeningElement.is, SettingsHardeningElement);
