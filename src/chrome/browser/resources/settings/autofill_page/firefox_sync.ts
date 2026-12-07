// Copyright 2026 The oganesson Authors
// You can use, redistribute, and/or modify this source code under
// the terms of the GPL-3.0 license that can be found in the LICENSE file.

// The Firefox Sync section, the people page's ("Sync") only one: the
// Mozilla account card, what syncs, the servers, and Import. Talks to
// FirefoxSyncHandler; the account's picture is the browser profile's, which
// FirefoxSyncService sets from the account. The servers' fields are an element
// of their own, settings-firefox-sync-servers, which setup's Firefox Sync step
// shows too.

import 'chrome://resources/cr_elements/cr_button/cr_button.js';
import 'chrome://resources/cr_elements/cr_collapse/cr_collapse.js';
import 'chrome://resources/cr_elements/cr_expand_button/cr_expand_button.js';
import 'chrome://resources/cr_elements/cr_input/cr_input.js';
import 'chrome://resources/cr_elements/cr_link_row/cr_link_row.js';
import 'chrome://resources/cr_elements/cr_toggle/cr_toggle.js';
import '/shared/settings/md_select.css.js';
import '../settings_page/settings_section.js';
import '../settings_shared.css.js';

import type {CrInputElement} from 'chrome://resources/cr_elements/cr_input/cr_input.js';
import type {CrToggleElement} from 'chrome://resources/cr_elements/cr_toggle/cr_toggle.js';
import {I18nMixin} from 'chrome://resources/cr_elements/i18n_mixin.js';
import {WebUiListenerMixin} from '/shared/settings/web_ui_listener_mixin.js';
import {sendWithPromise} from 'chrome://resources/js/cr.js';
import {OpenWindowProxyImpl} from 'chrome://resources/js/open_window_proxy.js';
import type {DomRepeatEvent} from 'chrome://resources/polymer/v3_0/polymer/polymer_bundled.min.js';
import {html, PolymerElement} from 'chrome://resources/polymer/v3_0/polymer/polymer_bundled.min.js';
import type {ProfileInfo} from '/shared/settings/people_page/profile_info_browser_proxy.js';

import {routes} from '../route.js';
import {Router} from '../router.js';
import {ProfileInfoBrowserProxyImpl} from '/shared/settings/people_page/profile_info_browser_proxy.js';

/** From FirefoxSyncHandler (oganesson). */
interface FirefoxSyncType {
  name: string;
  label: string;
  supported: boolean;
  enabled: boolean;
  // Off because the browser doesn't save this data (history).
  blocked?: boolean;
  count?: number;
  error?: string;
}

interface FirefoxSyncStatus {
  available: boolean;
  signedIn?: boolean;
  email?: string;
  name?: string;
  syncing?: boolean;
  signingIn?: boolean;
  lastSync?: number;
  count?: number;
  error?: string;
  needsSignIn?: boolean;
  server?: string;
  syncServer?: string;
  canSignIn?: boolean;
  // Minutes; 0 for only with each sync.
  receiveInterval?: number;
  // The connection to Mozilla's push server is on.
  instantTabs?: boolean;
  types?: FirefoxSyncType[];
}

const SettingsFirefoxSyncElementBase = I18nMixin(WebUiListenerMixin(PolymerElement));

export class SettingsFirefoxSyncElement extends SettingsFirefoxSyncElementBase {
  static get is() {
    return 'settings-firefox-sync';
  }

  static get template() {
    return html`
      <style include="cr-shared-style settings-shared md-select">
        #firefoxSync cr-button {
          margin-inline-start: 8px;
        }
        .cr-row > cr-toggle {
          margin-inline-start: 20px;
        }
        #avatar {
          border-radius: 50%;
          flex-shrink: 0;
          height: 40px;
          margin-inline-end: 16px;
          width: 40px;
        }
        #firefoxSync .name {
          font-weight: 500;
        }
        #firefoxSync .paused {
          color: var(--cr-fallback-color-error, var(--google-red-600));
        }
        /* As the appearance page's indented-toggles: the frame indents. */
        .list-frame {
          padding-inline-end: 0;
        }
        .list-frame .cr-row {
          padding-inline-start: 0;
        }
      </style>
      <settings-section page-title="[[i18n('firefoxSyncSectionTitle')]]"
          hidden="[[!firefoxSync_.available]]">
        <div id="firefoxSync" class="cr-row first">
          <img id="avatar" src="[[avatar_]]" alt=""
              hidden="[[!firefoxSync_.signedIn]]">
          <div class="flex cr-padded-text">
            <div class="name">[[firefoxSyncTitle_(firefoxSync_)]]</div>
            <div class$="secondary [[pausedClass_(firefoxSync_)]]"
                >[[firefoxSyncDetail_(firefoxSync_)]]</div>
            <div class="secondary" hidden="[[!showEmail_(firefoxSync_)]]"
                >[[firefoxSync_.email]]</div>
          </div>
          <cr-button class="action-button" on-click="onFirefoxSyncSignIn_"
              hidden="[[!showFirefoxSyncSignIn_(firefoxSync_)]]"
              disabled="[[!firefoxSync_.canSignIn]]">
            [[signInLabel_(firefoxSync_)]]
          </cr-button>
          <cr-button on-click="onFirefoxSyncNow_"
              hidden="[[!showSyncNow_(firefoxSync_)]]"
              disabled="[[firefoxSync_.syncing]]">
            [[i18n('firefoxSyncSyncNow')]]
          </cr-button>
          <cr-button id="firefoxSyncSignOut" on-click="onFirefoxSyncSignOut_"
              hidden="[[!firefoxSync_.signedIn]]">
            [[i18n('firefoxSyncSignOut')]]
          </cr-button>
        </div>
        <cr-link-row id="firefoxSyncTabs" class="hr" external
            label="[[i18n('firefoxSyncOtherDevicesTabs')]]"
            hidden="[[!showTabsLink_(firefoxSync_)]]"
            on-click="onFirefoxSyncTabs_">
        </cr-link-row>
        <div id="firefoxSyncInstantTabs" class="cr-row"
            hidden="[[!firefoxSync_.signedIn]]">
          <div class="flex cr-padded-text" aria-hidden="true">
            <div>[[i18n('firefoxSyncInstantTabs')]]</div>
            <div class="secondary">[[i18n('firefoxSyncInstantTabsDescription')]]</div>
          </div>
          <cr-toggle checked="[[firefoxSync_.instantTabs]]"
              aria-label="[[i18n('firefoxSyncInstantTabs')]]"
              on-change="onInstantTabsChange_">
          </cr-toggle>
        </div>
        <div id="firefoxSyncReceiveTabs" class="cr-row"
            hidden="[[!firefoxSync_.signedIn]]">
          <div class="flex cr-padded-text" aria-hidden="true">
            [[i18n('firefoxSyncReceiveTabs')]]
          </div>
          <select class="md-select" aria-label="[[i18n('firefoxSyncReceiveTabs')]]"
              on-change="onReceiveIntervalChange_">
            <template is="dom-repeat" items="[[receiveIntervals_]]">
              <option value="[[item]]"
                  selected="[[isReceiveInterval_(item, firefoxSync_)]]">
                [[receiveIntervalLabel_(item)]]
              </option>
            </template>
          </select>
        </div>
        <cr-expand-button id="firefoxSyncTypesButton" class="cr-row"
            expanded="{{typesExpanded_}}">
          <div>[[i18n('firefoxSyncManage')]]</div>
        </cr-expand-button>
        <cr-collapse opened="[[typesExpanded_]]">
          <div class="list-frame">
            <template is="dom-repeat" items="[[firefoxSync_.types]]">
              <div class="cr-row">
                <div class="flex cr-padded-text">
                  <div>[[item.label]]</div>
                  <div class="secondary">[[firefoxSyncTypeDetail_(item)]]</div>
                </div>
                <cr-toggle checked="[[item.enabled]]" aria-label="[[item.label]]"
                    disabled="[[!firefoxSyncTypeToggleable_(item, firefoxSync_)]]"
                    on-change="onFirefoxSyncTypeChange_">
                </cr-toggle>
              </div>
            </template>
          </div>
        </cr-collapse>
        <cr-expand-button id="firefoxSyncServersButton" class="cr-row"
            expanded="{{serversExpanded_}}">
          <div class="cr-padded-text">
            <div>[[i18n('firefoxSyncServers')]]</div>
            <div class="secondary">[[serversSummary_(firefoxSync_)]]</div>
          </div>
        </cr-expand-button>
        <cr-collapse opened="[[serversExpanded_]]">
          <div class="list-frame">
            <settings-firefox-sync-servers></settings-firefox-sync-servers>
          </div>
        </cr-collapse>
        <cr-link-row id="firefoxSyncImport" class="hr"
            label="[[i18n('importTitle')]]" on-click="onImport_">
        </cr-link-row>
      </settings-section>`;
  }

  static get properties() {
    return {
      firefoxSync_: {
        type: Object,
        value: () => ({available: false}),
      },

      avatar_: String,
      typesExpanded_: Boolean,
      serversExpanded_: Boolean,

      // The receive intervals the service takes, in minutes.
      receiveIntervals_: {
        type: Array,
        value: () => [15, 30, 60, 0],
      },
    };
  }

  declare private firefoxSync_: FirefoxSyncStatus;
  declare private avatar_: string;
  declare private typesExpanded_: boolean;
  declare private serversExpanded_: boolean;
  declare private receiveIntervals_: number[];

  override connectedCallback() {
    super.connectedCallback();
    const setFirefoxSync = (status: FirefoxSyncStatus) => {
      // Without a server there's no signing in: open the fields.
      if (!status.signedIn && status.available && !status.canSignIn) {
        this.serversExpanded_ = true;
      }
      this.firefoxSync_ = status;
    };
    sendWithPromise<FirefoxSyncStatus>('getFirefoxSyncStatus')
        .then(setFirefoxSync);
    this.addWebUiListener('firefox-sync-status-changed', setFirefoxSync);
    const setAvatar = (info: ProfileInfo) => {
      this.avatar_ = info.iconUrl;
    };
    ProfileInfoBrowserProxyImpl.getInstance().getProfileInfo().then(setAvatar);
    this.addWebUiListener('profile-info-changed', setAvatar);
  }

  private firefoxSyncTitle_(status: FirefoxSyncStatus): string {
    if (!status.signedIn) {
      return this.i18n('firefoxSyncTitle');
    }
    return status.name || status.email || '';
  }

  // The email goes under a display name; without one it is the title.
  private showEmail_(status: FirefoxSyncStatus): boolean {
    return !!status.signedIn && !!status.name && !!status.email;
  }

  private pausedClass_(status: FirefoxSyncStatus): string {
    return status.signedIn && status.needsSignIn ? 'paused' : '';
  }

  private firefoxSyncDetail_(status: FirefoxSyncStatus): string {
    if (status.syncing) {
      return this.i18n('firefoxSyncSyncing');
    }
    if (status.signingIn) {
      return this.i18n('firefoxSyncSigningIn');
    }
    if (status.signedIn && status.needsSignIn) {
      return this.i18n('firefoxSyncPaused');
    }
    if (status.error) {
      return status.error;
    }
    if (!status.signedIn && !status.canSignIn) {
      return this.i18n('firefoxSyncNeedsServer');
    }
    if (!status.signedIn) {
      return this.i18n('firefoxSyncSignInDescription');
    }
    if (!status.lastSync) {
      return this.i18n('firefoxSyncNotSynced');
    }
    return this.i18n(
        'firefoxSyncLastSynced', new Date(status.lastSync).toLocaleString());
  }

  private serversSummary_(status: FirefoxSyncStatus): string {
    if (!status.server) {
      return this.i18n('firefoxSyncNoServer');
    }
    const host = (url: string) => {
      try {
        return new URL(url).host;
      } catch {
        return url;
      }
    };
    return status.syncServer ?
        `${host(status.server)}, ${host(status.syncServer)}` :
        host(status.server);
  }

  private firefoxSyncTypeDetail_(type: FirefoxSyncType): string {
    if (!type.supported) {
      return this.i18n('firefoxSyncNotSupported');
    }
    if (type.blocked) {
      return this.i18n('firefoxSyncHistoryNotSaved');
    }
    if (type.error) {
      return type.error;
    }
    return type.count === undefined ?
        '' :
        this.i18n('firefoxSyncCount', type.count.toLocaleString());
  }

  private firefoxSyncTypeToggleable_(
      type: FirefoxSyncType, status: FirefoxSyncStatus): boolean {
    return type.supported && !type.blocked && !status.syncing;
  }

  private onFirefoxSyncTypeChange_(e: DomRepeatEvent<FirefoxSyncType>) {
    const toggle = e.target as CrToggleElement;
    chrome.send('setFirefoxSyncType', [e.model.item.name, toggle.checked]);
  }

  private showFirefoxSyncSignIn_(status: FirefoxSyncStatus): boolean {
    return !status.signedIn || !!status.needsSignIn;
  }

  private signInLabel_(status: FirefoxSyncStatus): string {
    return this.i18n(
        status.signedIn ? 'firefoxSyncSignInAgain' : 'firefoxSyncSignIn');
  }

  private showSyncNow_(status: FirefoxSyncStatus): boolean {
    return !!status.signedIn && !status.needsSignIn;
  }

  private showTabsLink_(status: FirefoxSyncStatus): boolean {
    return !!status.signedIn &&
        !!status.types?.some(type => type.name === 'tabs' && type.enabled);
  }

  // The people page's import dialog; its section is hidden.
  private onImport_() {
    Router.getInstance().navigateTo(routes.IMPORT_DATA);
  }

  private isReceiveInterval_(minutes: number, status: FirefoxSyncStatus):
      boolean {
    return status.receiveInterval === minutes;
  }

  private receiveIntervalLabel_(minutes: number): string {
    if (minutes === 0) {
      return this.i18n('firefoxSyncReceiveTabsSyncOnly');
    }
    return minutes === 60 ?
        this.i18n('firefoxSyncReceiveTabsHour') :
        this.i18n('firefoxSyncReceiveTabsMinutes', minutes);
  }

  private onInstantTabsChange_(e: Event) {
    chrome.send('setFirefoxSyncInstantTabs',
                [(e.target as CrToggleElement).checked]);
  }

  private onReceiveIntervalChange_(e: Event) {
    chrome.send('setFirefoxSyncReceiveInterval',
                [Number((e.target as HTMLSelectElement).value)]);
  }

  private onFirefoxSyncTabs_() {
    OpenWindowProxyImpl.getInstance().openUrl('chrome://history/syncedTabs');
  }

  private onFirefoxSyncSignIn_() {
    chrome.send('firefoxSyncSignIn');
  }

  private onFirefoxSyncSignOut_() {
    chrome.send('firefoxSyncSignOut');
  }

  private onFirefoxSyncNow_() {
    chrome.send('firefoxSyncNow');
  }
}

const SettingsFirefoxSyncServersElementBase =
    I18nMixin(WebUiListenerMixin(PolymerElement));

// The servers to sign in with: the account server's and the sync server's
// fields, and Use Mozilla's servers. A change to either signs out.
export class SettingsFirefoxSyncServersElement extends
    SettingsFirefoxSyncServersElementBase {
  static get is() {
    return 'settings-firefox-sync-servers';
  }

  static get template() {
    return html`
      <style include="cr-shared-style settings-shared">
        :host {
          display: block;
        }
        /* The section indents it in a list-frame. The fields have no room
           below for an error they can't have, so the button lines up with
           the field below the label, and the rows pad top and bottom alike. */
        .cr-row {
          padding-block: 12px;
          padding-inline-start: 0;
        }
        cr-input {
          --cr-input-error-display: none;
        }
        #firefoxSyncServerRow cr-button {
          align-self: flex-end;
          margin-inline-start: 8px;
        }
      </style>
      <div id="firefoxSyncServerRow" class="cr-row first">
        <cr-input id="firefoxSyncServer" class="flex" label="[[i18n('firefoxSyncAccountServer')]]"
            placeholder="accounts.example.com" value="[[server_]]"
            on-change="onServerChange_">
        </cr-input>
        <cr-button on-click="onMozilla_">
          [[i18n('firefoxSyncUseMozilla')]]
        </cr-button>
      </div>
      <div class="cr-row">
        <cr-input id="firefoxSyncStorageServer" class="flex" label="[[i18n('firefoxSyncStorageServer')]]"
            placeholder="[[i18n('firefoxSyncStorageServerDefault')]]"
            value="[[syncServer_]]" on-change="onSyncServerChange_">
        </cr-input>
      </div>`;
  }

  static get properties() {
    return {
      // The fields' text, set only when the saved server changes, so status
      // updates during a sync keep what the user is typing.
      server_: String,
      syncServer_: String,
    };
  }

  declare private server_: string;
  declare private syncServer_: string;
  private status_: FirefoxSyncStatus = {available: false};

  override connectedCallback() {
    super.connectedCallback();
    const setStatus = (status: FirefoxSyncStatus) => {
      if (status.server !== this.status_.server) {
        this.server_ = status.server || '';
      }
      if (status.syncServer !== this.status_.syncServer) {
        this.syncServer_ = status.syncServer || '';
      }
      this.status_ = status;
    };
    sendWithPromise<FirefoxSyncStatus>('getFirefoxSyncStatus').then(setStatus);
    this.addWebUiListener('firefox-sync-status-changed', setStatus);
  }

  private onServerChange_(e: Event) {
    chrome.send(
        'setFirefoxSyncServer', [(e.target as CrInputElement).value, false]);
  }

  private onSyncServerChange_(e: Event) {
    chrome.send(
        'setFirefoxSyncServer', [(e.target as CrInputElement).value, true]);
  }

  private onMozilla_() {
    chrome.send('setFirefoxSyncServer', ['', true]);
    chrome.send('setFirefoxSyncServer', ['https://accounts.firefox.com', false]);
  }
}

declare global {
  interface HTMLElementTagNameMap {
    'settings-firefox-sync': SettingsFirefoxSyncElement;
    'settings-firefox-sync-servers': SettingsFirefoxSyncServersElement;
  }
}

customElements.define(SettingsFirefoxSyncElement.is, SettingsFirefoxSyncElement);
customElements.define(
    SettingsFirefoxSyncServersElement.is, SettingsFirefoxSyncServersElement);
