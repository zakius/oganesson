// Copyright 2026 The oganesson Authors
// You can use, redistribute, and/or modify this source code under
// the terms of the GPL-3.0 license that can be found in the LICENSE file.

// Setup's privacy opt-ins, which the Privacy page shows too
// (privacy-opt-ins.patch), as tennessine's setup and Settings do: there with
// icons, as the page's other rows have, and without Do Not Track, which
// Network and security has. Use defaults puts them back to their defaults,
// and Paranoid mode turns them all on (SetupHandler). Third-party cookies are
// blocked from the start, Helium's default. WebRTC shows the local IP address
// as a .local name, as in Chromium: hiding it breaks WebRTC within a network.

import '../controls/settings_toggle_button.js';
import 'chrome://resources/cr_elements/cr_icon/cr_icon.js';
import 'chrome://resources/cr_elements/cr_toggle/cr_toggle.js';
import '../settings_shared.css.js';

import {PrefService} from '/shared/settings/prefs2/pref_service.js';
import {PrefServiceObserverMixin} from '/shared/settings/prefs2/pref_service_observer_mixin.js';
import {I18nMixin} from 'chrome://resources/cr_elements/i18n_mixin.js';
import {html, PolymerElement} from 'chrome://resources/polymer/v3_0/polymer/polymer_bundled.min.js';

// The opt-ins' prefs, which the template names too, for setup's Done.
//
// content_settings::CookieControlsMode: on is kBlockThirdParty; off writes
// kIncognitoOnly, Chromium's default, and kOff reads as off too.
export const COOKIES_PREF = 'profile.cookie_controls_mode';
export const COOKIES_BLOCKED = 1;
const COOKIES_ALLOWED = [2, 0];
// prefs::kWebRTCIPHandlingPolicy, and blink's kWebRTCIPHandling* values that
// show the local address.
export const WEBRTC_PREF = 'webrtc.ip_handling_policy';
export const WEBRTC_SHOWN = ['default', 'default_public_and_private_interfaces'];
const WEBRTC_HIDDEN = 'default_public_interface_only';
export const DO_NOT_TRACK_PREF = 'enable_do_not_track';
export const OUTSIDE_LINKS_PREF = 'oganesson.outside_links_in_incognito';

const SettingsPrivacyOptInsElementBase =
    I18nMixin(PrefServiceObserverMixin(PolymerElement));

export class SettingsPrivacyOptInsElement extends
    SettingsPrivacyOptInsElementBase {
  static get is() {
    return 'settings-privacy-opt-ins';
  }

  static get template() {
    return html`
      <style include="settings-shared">
        /* Their labels line up with the Privacy page's cr-link-rows. */
        settings-toggle-button {
          --cr-icon-button-margin-end: var(--cr-icon-button-margin-start);
        }
        /* #hideIp as a settings-toggle-button: a string pref. */
        #hideIp cr-icon {
          margin-inline-end: var(--cr-icon-button-margin-start);
        }
        #hideIp cr-toggle {
          margin-inline-start: 20px;
        }
        /* Right under setup's step title. */
        :host([setup]) #thirdPartyCookies {
          border-top: none;
        }
      </style>
      <settings-toggle-button id="thirdPartyCookies" class="hr"
          icon="[[icon_(setup, 'privacy:cookie')]]"
          pref-key="profile.cookie_controls_mode"
          numeric-checked-value="[[cookiesBlocked_]]"
          numeric-unchecked-values="[[cookiesAllowed_]]"
          label="[[i18n('privacyOptInCookies')]]"
          sub-label="[[i18n('privacyOptInCookiesDescription')]]">
      </settings-toggle-button>
      <div id="hideIp" class="cr-row">
        <cr-icon icon="settings20:router" hidden="[[setup]]"></cr-icon>
        <div class="flex cr-padded-text" aria-hidden="true">
          <div>[[i18n('privacyOptInWebrtc')]]</div>
          <div class="secondary">[[i18n('privacyOptInWebrtcDescription')]]</div>
        </div>
        <cr-toggle checked="[[hidesIp_(webrtcPref_.value)]]"
            aria-label$="[[i18n('privacyOptInWebrtc')]]"
            on-change="onHideIpChange_"></cr-toggle>
      </div>
      <settings-toggle-button id="doNotTrack" class="hr" hidden="[[!setup]]"
          pref-key="enable_do_not_track"
          label="[[i18n('privacyOptInDoNotTrack')]]"
          sub-label="[[i18n('privacyOptInDoNotTrackDescription')]]">
      </settings-toggle-button>
      <settings-toggle-button id="outsideLinksInIncognito" class="hr"
          icon="[[icon_(setup, 'settings20:incognito')]]"
          pref-key="oganesson.outside_links_in_incognito"
          label="[[i18n('privacyOptInOutsideLinks')]]"
          sub-label="[[i18n('privacyOptInOutsideLinksDescription')]]">
      </settings-toggle-button>`;
  }

  static get properties() {
    return {
      // In setup, whose own rows have no icons.
      setup: {type: Boolean, value: false},
      cookiesBlocked_: {type: Number, value: COOKIES_BLOCKED},
      cookiesAllowed_: {type: Array, value: () => COOKIES_ALLOWED},
      webrtcPref_: Object,
    };
  }

  declare setup: boolean;
  declare private cookiesBlocked_: number;
  declare private cookiesAllowed_: number[];
  declare private webrtcPref_: chrome.settingsPrivate.PrefObject<string>|undefined;

  override connectedCallback() {
    super.connectedCallback();
    this.mirrorPref(WEBRTC_PREF, 'webrtcPref_');
  }

  private icon_(setup: boolean, icon: string): string {
    return setup ? '' : icon;
  }

  private hidesIp_(policy: string|undefined): boolean {
    return policy !== undefined && !WEBRTC_SHOWN.includes(policy);
  }

  private onHideIpChange_(e: CustomEvent<boolean>) {
    PrefService.getInstance().setPrefValue(
        WEBRTC_PREF, e.detail ? WEBRTC_HIDDEN : WEBRTC_SHOWN[0]);
  }
}

declare global {
  interface HTMLElementTagNameMap {
    'settings-privacy-opt-ins': SettingsPrivacyOptInsElement;
  }
}

customElements.define(
    SettingsPrivacyOptInsElement.is, SettingsPrivacyOptInsElement);
