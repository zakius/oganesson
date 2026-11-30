// Copyright 2026 The oganesson Authors
// You can use, redistribute, and/or modify this source code under
// the terms of the GPL-3.0 license that can be found in the LICENSE file.

// Settings > Appearance > App icon (app-icon-settings.patch): a dropdown of
// the Og icon's variants, each option with its icon (images/app_icon_*.svg,
// which tools/branding_icons.py writes).

import '../rich_select.css.js';

import {PrefService} from '/shared/settings/prefs2/pref_service.js';
import {PrefServiceObserverMixin} from '/shared/settings/prefs2/pref_service_observer_mixin.js';
import {I18nMixin} from 'chrome://resources/cr_elements/i18n_mixin.js';
import {html, PolymerElement} from 'chrome://resources/polymer/v3_0/polymer/polymer_bundled.min.js';

const PREF = 'oganesson.app_icon';
// oganesson_app_icon::kVariants, the values of PREF. The first is the default.
const VARIANTS = [
  'orange', 'teal', 'crimson', 'black', 'white', 'clear_white', 'clear_black',
];

const AppIconSelectElementBase =
    I18nMixin(PrefServiceObserverMixin(PolymerElement));

export class AppIconSelectElement extends AppIconSelectElementBase {
  static get is() {
    return 'settings-app-icon-select';
  }

  static get template() {
    return html`
      <style include="rich-select">
        /* The glyph alone, white or black, shows on any background. */
        .clear {
          background-color: var(--google-grey-500);
          border-radius: 22%;
        }
        /* A white or black plate shows on a light or dark menu. */
        .edged {
          border-radius: 22%;
          outline: 1px solid var(--color-combobox-container-outline,
              var(--cr-fallback-color-neutral-outline));
        }
      </style>
      <select class="md-select rich-select"
          aria-label="[[i18n('appIcon')]]" on-change="onChange_">
        <button><selectedcontent></selectedcontent></button>
        <template is="dom-repeat" items="[[variants_]]">
          <option value="[[item]]" selected$="[[isEqual_(item, value_)]]">
            <img class$="rich-select-icon [[iconClass_(item)]]" alt=""
                src="[[iconUrl_(item)]]">
            [[name_(item)]]
          </option>
        </template>
      </select>
    `;
  }

  static get properties() {
    return {
      variants_: {type: Array, value: () => VARIANTS},
      value_: {type: String, value: VARIANTS[0]},
    };
  }

  declare private variants_: string[];
  declare private value_: string;

  override connectedCallback() {
    super.connectedCallback();
    this.addPrefObserver<string>(PREF, pref => {
      this.value_ = pref.value || VARIANTS[0];
    });
  }

  private isEqual_(a: string, b: string): boolean {
    return a === b;
  }

  private iconUrl_(variant: string): string {
    return `/images/app_icon_${variant}.svg`;
  }

  private iconClass_(variant: string): string {
    if (variant.startsWith('clear_')) {
      return 'clear';
    }
    return variant === 'white' || variant === 'black' ? 'edged' : '';
  }

  // appIconOrange, appIconClearWhite, ...
  private name_(variant: string): string {
    const words = variant.split('_').map(
        word => word.charAt(0).toUpperCase() + word.slice(1));
    return this.i18n('appIcon' + words.join(''));
  }

  private onChange_(e: Event) {
    PrefService.getInstance().setPrefValue(
        PREF, (e.target as HTMLSelectElement).value);
  }
}

declare global {
  interface HTMLElementTagNameMap {
    'settings-app-icon-select': AppIconSelectElement;
  }
}

customElements.define(AppIconSelectElement.is, AppIconSelectElement);
