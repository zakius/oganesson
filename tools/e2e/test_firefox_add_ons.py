"""Firefox add-ons (dubna's webextensions/README.md): Firefox's WebExtensions
APIs that Chromium lacks, as an add-on from AMO calls them. One test per API,
each on the same small Manifest V2 add-on, as most of AMO's are. An add-on in
the profile's firefox_add_ons.named_firefox list is told it runs in Firefox."""

import gzip


import base64
import contextlib
import hashlib
import http.server
import itertools
import json
import os
import re
import shutil
import signal
import socket
import socketserver
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.parse
import zipfile
from pathlib import Path

from extension_test_utils import JS, FirefoxTest
from firefox import (head, head_browserAction, head_containers, head_contentscript, head_devtools,
                     head_dnr, head_mochitest, head_pageAction, head_page_overrides,
                     head_permissions, head_search, head_tabs, head_userScripts)
from firefox.browser_ext_contextMenus import (
    OPEN_MENU, TOOLBAR_FOLDER_ROW, ContextMenusTest, click_in, close_webui_context_menu, find,
    open_webui_context_menu, webui_menu_labels)
from firefox.head_omnibox import OmniboxTest, enter_keyword, type_text
from firefox.head_proxy import ProxyServer
from firefox.test_ext_dns_doh_settings import DohServer
from firefox.test_ext_webRequest_filterTypes import RESOURCE_TYPES
from harness import (BINARY, DEVELOPER_MODE, WAYLAND, BrowserTest, Page, Server, amo_signed,
                     extension_id, processes, signature_root_arg, signing_root, unpack_xpi,
                     wait_for, zipped)
from test_browser_traffic import certificate
from test_firefox_sync import FIND
from test_google_lens import png
from test_importer import png as colour_png
from test_tab_audio_indicator import tone

MENUS_PAGE = f'{head.BASE}context.html'

ADD_ON = {
    'manifest.json': json.dumps({
        'manifest_version': 2,
        'name': 'Firefox APIs test add-on',
        'version': '1',
        'browser_specific_settings': {'gecko': {'id': 'firefox-apis@oganesson.test'}},
        'background': {'scripts': ['background.js']},
        'permissions': ['menus', 'storage'],
    }),
    'background.js': '''
        browser.menus.create({id: 'firefox-item', title: 'Firefox menu item', contexts: ['page']});
        browser.menus.onClicked.addListener(info => { self.clicked = info.menuItemId; });
        self.started = true;
    ''',
}


class FirefoxAddOn(BrowserTest):
    """The browser with ADD_ON loaded; no tests of its own."""

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-add-on-'))
        xpi = cls.folder / 'add-on.xpi'
        with zipfile.ZipFile(xpi, 'w') as archive:
            for name, text in ADD_ON.items():
                archive.writestr(name, text)
        cls.unpacked = unpack_xpi(xpi, cls.folder / 'unpacked')
        cls.browser_args = (f'--load-extension={cls.unpacked}',)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(cls.folder)

    def background_eval(self, js):
        background = self.browser.extension_background(extension_id(self.unpacked))
        try:
            wait_for(lambda: background.eval('self.started === true'), what='the background script')
            return background.eval(js)
        finally:
            background.close()


class FirefoxAddOnsTest(FirefoxAddOn):

    def test_runtime_get_browser_info(self):
        # The promise form, and the callback form older add-ons use.
        info = self.background_eval('browser.runtime.getBrowserInfo()')
        same = self.background_eval('new Promise(done => chrome.runtime.getBrowserInfo(done))')
        self.assertEqual(info, same)
        self.assertEqual(sorted(info), ['buildID', 'name', 'vendor', 'version'])
        # The browser's own name: add-ons compare it with "Firefox" to work
        # around Firefox's bugs. Chromium's version, past every Firefox
        # version an add-on checks for.
        self.assertEqual(info['name'], 'oganesson')
        self.assertRegex(info['version'], r'^\d+\.\d+\.\d+\.\d+$')
        self.assertGreaterEqual(int(info['version'].split('.')[0]), 157)

    def test_managed_storage_without_data(self):
        result = self.background_eval('''(async () => {
            const managed = browser.storage.managed;
            return Promise.all([
                managed.get(), managed.getKeys(), managed.getBytesInUse(),
                managed.set({key: 1}), managed.remove('key'), managed.clear(),
            ].map(p => p.catch(error => error.message)));
        })()''')
        # Neither a policy nor a native manifest: Firefox's errors.
        missing = 'Managed storage manifest not found'
        readonly = 'storage.managed is read-only'
        self.assertEqual(result, [missing, missing, 0, readonly, readonly, readonly])

    def test_storage_session(self):
        # Firefox has storage.session in Manifest V2 too (Ghostery, KeePassXC):
        # the promise form and the callback form. setAccessLevel only has to
        # be there, as RoSeal looks for it; what it changes is Chromium's.
        result = self.background_eval('''(async () => {
            await browser.storage.session.set({key: 'value'});
            return {
                stored: await browser.storage.session.get('key'),
                callback: await new Promise(done => chrome.storage.session.get(['key'], done)),
                accessLevel: await browser.storage.session.setAccessLevel(
                    {accessLevel: 'TRUSTED_CONTEXTS'}).then(() => 'set', error => error.message),
            };
        })()''')
        self.assertEqual(result, {'stored': {'key': 'value'}, 'callback': {'key': 'value'},
                                  'accessLevel': 'set'})

    def click_page_menu_item(self):
        """Opens a page's context menu, clicks the add-on's item and returns
        the titles of the menu's items, without their access keys' &."""
        page = self.browser.new_tab('data:text/html,<body%20style=height:90vh>')
        try:
            wait_for(lambda: page.eval("location.protocol == 'data:' && document.readyState == 'complete'"),
                     what='the page')
            self.browser.click_element(page, 'body', button=3)
            item = wait_for(lambda: next((i for menu in self.browser.menus() for group in menu
                                          for i in group if i['Title'].replace('&', '') == 'Firefox menu item'), None),
                            what='the add-on\'s menu item')
            titles = [i['Title'].replace('&', '') for menu in self.browser.menus()
                      for group in menu for i in group]
            self.browser.click_view(item)
            wait_for(lambda: not self.browser.menus(), what='the menu to close')
            return titles
        finally:
            self.browser.close_target(page)

    def test_menus_is_context_menus(self):
        # The same object under both names, in browser and in chrome. An add-on
        # that reaches both, as DuckDuckGo Privacy Essentials does, stopped at
        # the second name.
        same = self.background_eval('''new Promise(done => {
            const same = browser.contextMenus === browser.menus &&
                chrome.contextMenus === chrome.menus && chrome.menus !== browser.menus;
            setTimeout(() => done(same), 0);
        })''')
        self.assertTrue(same)

    def test_menus_firefox_properties(self):
        # Firefox's item icons and the contexts this browser doesn't offer:
        # create and update take them, the item shows in its other contexts,
        # and an item with only such contexts shows in no page menu.
        errors = self.background_eval('''self.clicked = null; browser.menus.remove('tools-item').catch(() => {})
          .then(() => Promise.all([
            new Promise(done => browser.menus.create(
                {id: 'tools-item', title: 'Firefox Tools menu item',
                 contexts: ['tools_menu', 'bookmark'], icons: {16: 'icon.png'}},
                () => done(chrome.runtime.lastError ? chrome.runtime.lastError.message : null))),
            browser.menus.update('firefox-item', {contexts: ['page', 'password'],
                                                  icons: {16: 'icon.png', 32: 'icon.png'}})
                .then(() => null, error => error.message),
          ]))''')
        self.assertEqual(errors, [None, None])
        titles = self.click_page_menu_item()
        self.assertNotIn('Firefox Tools menu item', titles)
        self.assertEqual(self.background_eval('self.clicked'), 'firefox-item')


class FirefoxNamedTest(FirefoxAddOn):
    """The same add-on, listed by its Gecko ID in the profile's list of add-ons
    that are told they run in Firefox."""
    prefs = {'firefox_add_ons': {'named_firefox': ['firefox-apis@oganesson.test']}}

    def test_runtime_get_browser_info(self):
        info = self.background_eval('browser.runtime.getBrowserInfo()')
        self.assertEqual((info['name'], info['vendor']), ('Firefox', 'Mozilla'))
        self.assertGreaterEqual(int(info['version'].split('.')[0]), 157)


SIDEBAR_ADD_ON = {
    'manifest.json': json.dumps({
        'manifest_version': 2,
        'name': 'Firefox sidebar test add-on',
        'version': '1',
        'browser_specific_settings': {'gecko': {'id': 'firefox-sidebar@oganesson.test'}},
        'sidebar_action': {'default_panel': 'panel.html', 'default_title': 'Test sidebar',
                           'default_icon': 'sidebar.png'},
    }),
    'panel.html': '<!doctype html><title>Test sidebar</title><p>The sidebar panel</p>',
    'other.html': '<!doctype html><title>Other</title><p>The other panel</p>',
    'tab.html': '<!doctype html><title>Tab</title><p>The add-on in a tab</p>',
    'sidebar.png': colour_png((255, 0, 0)),
    'other.png': colour_png((0, 0, 160)),
}
SIDEBAR_IMAGES = {'sidebar.png': (255, 0, 0), 'other.png': (0, 0, 160)}


class FirefoxSidebarTest(BrowserTest):
    """sidebar_action: an add-on with only Firefox's sidebar, as Sidebery and
    Tree Style Tab have it, opens it as its side panel from its toolbar menu."""
    # The bundled uBlock Origin's button comes into the toolbar after the
    # start and moves the add-on's button: the right-click would hit uBlock's.
    wait_ubo = True

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-sidebar-'))
        xpi = cls.folder / 'add-on.xpi'
        with zipfile.ZipFile(xpi, 'w') as archive:
            for name, text in SIDEBAR_ADD_ON.items():
                archive.writestr(name, text)
        cls.unpacked = unpack_xpi(xpi, cls.folder / 'unpacked')
        cls.browser_args = (f'--load-extension={cls.unpacked}',)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(cls.folder)

    def test_sidebar_action(self):
        add_on = extension_id(self.unpacked)
        # The key is known: no "Unrecognized manifest key" warning.
        errors = self.browser.extension_errors(add_on)
        self.assertFalse([e for e in errors if 'sidebar_action' in e], errors)
        # The browser started with the add-on, which doesn't open its sidebar.
        self.assertFalse(head.sidebar_is_open(self))
        button = self.browser.toolbar_button(add_on)
        self.browser.click_view(button, button=3)
        item = wait_for(lambda: next((i for menu in self.browser.menus() for group in menu
                                      for i in group if i['Title'] == 'Open side panel'), None),
                        what='"Open side panel" in the add-on\'s menu')
        self.browser.click_view(item)
        panel = wait_for(lambda: next((t for t in self.browser.targets()
                                       if t['url'] == f'chrome-extension://{add_on}/panel.html'),
                                      None), what='the side panel')
        page = Page(panel)
        try:
            page.wait_loaded('the panel page')
            self.assertEqual(page.eval('document.body.innerText'), 'The sidebar panel')
        finally:
            page.close()

    def wait_sidebar(self, title, icon):
        """The side panel's header shows `title` and the image `icon`."""
        expected = {'title': title, 'icon': icon}
        found = {}

        def shown():
            found['state'] = head.sidebar_state(self, SIDEBAR_IMAGES)
            return found['state'] == expected
        try:
            wait_for(shown, interval=0.2, what='the header')
        except AssertionError:
            self.assertEqual(found.get('state'), expected)

    def wait_panel(self, name):
        """The side panel shows the add-on's page `name`."""
        wait_for(lambda: any(target['url'].endswith(f'/{name}') for target in self.browser.targets()),
                 what=f'{name} in the side panel')

    def test_sidebar_action_api(self):
        """sidebarAction opens and closes the panel from a click, and sets its
        page, title and icon for a tab, a window or everywhere."""
        address = f'chrome-extension://{extension_id(self.unpacked)}'
        tab = self.browser.new_tab(f'{address}/tab.html')
        # No gesture yet: one lasts a few seconds.
        tab.wait_loaded("the add-on's tab", gesture=False)
        for method in ('open', 'close', 'toggle'):
            self.assertEqual(
                tab.eval(f'browser.sidebarAction.{method}().then(() => null, e => e.message)',
                         gesture=False),
                f'sidebarAction.{method} may only be called from a user input handler')

        def call(source):
            return tab.eval(f'browser.sidebarAction.{source}')

        call('close()')
        self.assertFalse(call('isOpen({})'))
        call('open()')
        self.assertTrue(call('isOpen({})'))
        self.wait_panel('panel.html')
        self.wait_sidebar('Test sidebar', 'sidebar.png')
        call('toggle()')
        self.assertFalse(call('isOpen({})'))
        wait_for(lambda: not head.sidebar_is_open(self), what='the side panel to close')
        call('toggle()')
        self.assertTrue(call('isOpen({})'))

        # Everywhere, then for the active tab alone.
        tab_id = tab.eval('browser.tabs.getCurrent().then(({id}) => id)')
        call("setTitle({title: 'Fish & chips'})")
        call("setIcon({path: 'other.png'})")
        self.wait_sidebar('Fish & chips', 'other.png')
        call(f"setTitle({{title: 'This tab', tabId: {tab_id}}})")
        call(f"setIcon({{path: 'sidebar.png', tabId: {tab_id}}})")
        call(f"setPanel({{panel: 'other.html', tabId: {tab_id}}})")
        self.wait_sidebar('This tab', 'sidebar.png')
        self.wait_panel('other.html')
        panel_origin = f'moz-extension://{extension_id(self.unpacked)}'
        self.assertEqual(call(f'getPanel({{tabId: {tab_id}}})'), f'{panel_origin}/other.html')
        self.assertEqual(call('getPanel({})'), f'{panel_origin}/panel.html')

        # The sidebar follows the active tab.
        other = self.browser.new_tab('about:blank')
        self.wait_sidebar('Fish & chips', 'other.png')
        self.wait_panel('panel.html')
        self.browser.close_target(other)
        self.wait_sidebar('This tab', 'sidebar.png')
        self.wait_panel('other.html')

        # Null goes back to the global values, then to the manifest's.
        for target in (f', tabId: {tab_id}', ''):
            for method, key in (('setTitle', 'title'), ('setIcon', 'path'), ('setPanel', 'panel')):
                call(f'{method}({{{key}: null{target}}})')
        self.wait_sidebar('Test sidebar', 'sidebar.png')
        self.wait_panel('panel.html')
        call('close()')
        wait_for(lambda: not head.sidebar_is_open(self), what='the side panel to close')
        self.browser.close_target(tab)


def mv3_add_on(name, background, files):
    """A Firefox Manifest V3 add-on whose background is `background`."""
    manifest = {
        'manifest_version': 3,
        'name': f'Firefox MV3 {name} test add-on',
        'version': '1',
        'browser_specific_settings': {'gecko': {'id': f'firefox-mv3-{name}@oganesson.test'}},
        'background': background,
    }
    return {'manifest.json': json.dumps(manifest), **files}


MV3_ADD_ONS = {
    # Firefox's own: an event page from scripts, or from a page.
    'scripts': mv3_add_on('scripts', {'scripts': ['background.js']},
                          {'background.js': 'self.started = "page";'}),
    'page': mv3_add_on('page', {'page': 'background.html'},
                       {'background.html': '<!doctype html><script src="background.js"></script>',
                        'background.js': 'self.started = "page";'}),
    # For Firefox and Chromium both: Firefox runs the scripts, with a warning,
    # unless preferred_environment puts the worker first.
    'both': mv3_add_on('both', {'scripts': ['background.js'], 'service_worker': 'worker.js'},
                       {'background.js': 'self.started = "page";',
                        'worker.js': 'self.started = "worker";'}),
    'worker-first': mv3_add_on('worker-first', {'scripts': ['background.js'],
                                                'service_worker': 'worker.js',
                                                'preferred_environment': ['service_worker']},
                               {'background.js': 'self.started = "page";',
                                'worker.js': 'self.started = "worker";'}),
}


class FirefoxManifestV3Test(BrowserTest):
    """Firefox's Manifest V3 backgrounds: background.scripts and
    background.page run as a background page, and so do they in a manifest
    with a service worker too, as in Firefox, unless
    background.preferred_environment puts "service_worker" first."""

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-mv3-'))
        cls.unpacked = {}
        for name, files in MV3_ADD_ONS.items():
            xpi = cls.folder / f'{name}.xpi'
            with zipfile.ZipFile(xpi, 'w') as archive:
                for file, text in files.items():
                    archive.writestr(file, text)
            cls.unpacked[name] = unpack_xpi(xpi, cls.folder / name)
        cls.browser_args = ('--load-extension=' + ','.join(str(f) for f in cls.unpacked.values()),)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(cls.folder)

    def check_background(self, name, kind, started):
        add_on = extension_id(self.unpacked[name])
        background = self.browser.extension_background(add_on)
        try:
            wait_for(lambda: background.eval('self.started') == started, what=f'the {name} background')
        finally:
            background.close()
        prefix = f'chrome-extension://{add_on}/'
        self.assertEqual([t['type'] for t in self.browser.targets() if t['url'].startswith(prefix)],
                         [kind])
        errors = self.browser.extension_errors(add_on)
        self.assertFalse([e for e in errors if 'background' in e], errors)

    def test_background_scripts(self):
        self.check_background('scripts', 'background_page', 'page')

    def test_background_page(self):
        self.check_background('page', 'background_page', 'page')

    def test_service_worker_too(self):
        # Firefox's warning is checked by the port of
        # test_ext_background_script_and_service_worker.js: an add-on from
        # --load-extension shows none (harness's install_warnings()).
        self.check_background('both', 'background_page', 'page')

    def test_service_worker_first(self):
        self.check_background('worker-first', 'service_worker', 'worker')

    def test_get_contexts(self):
        # Duplicate Tabs Closer calls it at its start. Chromium, which has no
        # Manifest V3 background page, aborted on finding one.
        add_on = extension_id(self.unpacked['scripts'])
        background = self.browser.extension_background(add_on)
        try:
            wait_for(lambda: background.eval('self.started') == 'page', what='the background')
            contexts = background.eval('browser.runtime.getContexts({})')
        finally:
            background.close()
        self.assertEqual([(c['contextType'], c['documentUrl']) for c in contexts],
                         [('BACKGROUND', f'moz-extension://{add_on}/_generated_background_page.html')])


# Its module background imports another file.
MODULE_ADD_ON = {
    'manifest.json': json.dumps({
        'manifest_version': 3,
        'name': 'Firefox MV3 module test add-on',
        'version': '1',
        'browser_specific_settings': {'gecko': {'id': 'firefox-module-3@oganesson.test'}},
        'background': {'scripts': ['background.js'], 'type': 'module'},
    }),
    'background.js': "import {name} from './name.js'; self.started = name(import.meta.url);",
    'name.js': "export function name(url) { return url.split('/').pop(); }",
}


class FirefoxModuleBackgroundTest(BrowserTest):
    """A background with "type": "module" in Manifest V3: its scripts load as
    modules, so they can import and read import.meta. The port of
    test_ext_background_type_module.js has Manifest V2."""

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-module-'))
        xpi = cls.folder / 'add-on.xpi'
        with zipfile.ZipFile(xpi, 'w') as archive:
            for name, text in MODULE_ADD_ON.items():
                archive.writestr(name, text)
        cls.unpacked = unpack_xpi(xpi, cls.folder / 'unpacked')
        cls.browser_args = (f'--load-extension={cls.unpacked}',)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(cls.folder)

    def test_module(self):
        add_on = extension_id(self.unpacked)
        background = self.browser.extension_background(add_on)
        try:
            wait_for(lambda: background.eval('self.started') == 'background.js',
                     what='the module background')
        finally:
            background.close()
        errors = self.browser.extension_errors(add_on)
        self.assertFalse([e for e in errors if 'background' in e or 'module' in e], errors)


def versioned_add_on(name, version, version_name=None):
    """A Firefox add-on whose manifest has `version`, and `version_name` if
    given."""
    manifest = {
        'manifest_version': 2,
        'name': f'Firefox version {name} test add-on',
        'version': version,
        'browser_specific_settings': {'gecko': {'id': f'firefox-version-{name}@oganesson.test'}},
        'background': {'scripts': ['background.js']},
    }
    if version_name:
        manifest['version_name'] = version_name
    return {'manifest.json': json.dumps(manifest), 'background.js': 'self.started = true;'}


VERSIONED_ADD_ONS = {
    # Mozilla's re-signed builds, the most common suffix in the corpus.
    'resigned': versioned_add_on('resigned', '1.2resigned1'),
    # A suffix with more numbers after it, and the manifest's own version_name.
    'named': versioned_add_on('named', '1.3.4buildid20230720.091143', 'Release 1.3.4'),
}


class FirefoxVersionTest(BrowserTest):
    """Firefox's versions with a suffix: the add-on loads with the leading
    numbers as its version, the full string is its version name unless the
    manifest has one, and the add-on reads its manifest's version as it is."""

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-version-'))
        cls.unpacked = {}
        for name, files in VERSIONED_ADD_ONS.items():
            xpi = cls.folder / f'{name}.xpi'
            with zipfile.ZipFile(xpi, 'w') as archive:
                for file, text in files.items():
                    archive.writestr(file, text)
            cls.unpacked[name] = unpack_xpi(xpi, cls.folder / name)
        cls.browser_args = ('--load-extension=' + ','.join(str(f) for f in cls.unpacked.values()),)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(cls.folder)

    def check_version(self, name, manifest_version, version, version_name):
        add_on = extension_id(self.unpacked[name])
        background = self.browser.extension_background(add_on)
        try:
            wait_for(lambda: background.eval('self.started === true'), what=f'the {name} background')
            self.assertEqual(background.eval('browser.runtime.getManifest().version'), manifest_version)
            info = background.eval('browser.management.getSelf()')
        finally:
            background.close()
        self.assertEqual((info['version'], info['versionName']), (version, version_name))
        self.assertEqual(self.browser.extension_info(add_on)['version'], version_name)
        errors = self.browser.extension_errors(add_on)
        self.assertFalse([e for e in errors if 'version' in e], errors)

    def test_suffix(self):
        self.check_version('resigned', '1.2resigned1', '1.2', '1.2resigned1')

    def test_suffix_with_version_name(self):
        self.check_version('named', '1.3.4buildid20230720.091143', '1.3.4', 'Release 1.3.4')


LOCALE_ADD_ON = {
    'manifest.json': json.dumps({
        'manifest_version': 2,
        'name': 'Firefox locale test add-on',
        # A message the locale files don't have: Firefox keeps the text.
        'description': '__MSG_missing_description__',
        'version': '1',
        'default_locale': 'en',
        # Firefox localizes it, as Tab Rotator's.
        'homepage_url': '__MSG_homepage__',
        'browser_specific_settings': {'gecko': {'id': 'firefox-locale@oganesson.test'}},
        'background': {'scripts': ['background.js']},
    }),
    '_locales/en/messages.json': json.dumps({
        # A name with "-", as Tree Style Tab and Mozilla VPN have.
        'first-install-body': {'message': 'A dashed name'},
        # $HOST$ has no placeholder, as in User-Agent Switcher.
        'greeting': {'message': 'Hello $USER$ from $HOST$.',
                     'placeholders': {'user': {'content': 'you'}}},
        'homepage': {'message': 'https://example.org/firefox-locale'},
    }),
    'background.js': 'self.started = true;',
}


class FirefoxLocaleTest(BrowserTest):
    """Locale files as Firefox reads them: a message name with "-", a
    placeholder that the message doesn't define, an unknown message in the
    manifest, and a message in homepage_url. Chromium refuses to load such an
    add-on."""

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-locale-'))
        xpi = cls.folder / 'add-on.xpi'
        with zipfile.ZipFile(xpi, 'w') as archive:
            for name, text in LOCALE_ADD_ON.items():
                archive.writestr(name, text)
        cls.unpacked = unpack_xpi(xpi, cls.folder / 'unpacked')
        cls.browser_args = (f'--load-extension={cls.unpacked}',)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(cls.folder)

    def test_messages(self):
        background = self.browser.extension_background(extension_id(self.unpacked))
        try:
            wait_for(lambda: background.eval('self.started === true'), what='the background script')
            self.assertEqual(background.eval("browser.i18n.getMessage('first-install-body')"),
                             'A dashed name')
            self.assertEqual(background.eval("browser.i18n.getMessage('greeting')"), 'Hello you from .')
            self.assertEqual(background.eval('browser.runtime.getManifest().description'),
                             '__MSG_missing_description__')
        finally:
            background.close()

    def test_homepage_url(self):
        background = self.browser.extension_background(extension_id(self.unpacked))
        try:
            wait_for(lambda: background.eval('self.started === true'), what='the background script')
            self.assertEqual(background.eval('browser.runtime.getManifest().homepage_url'),
                             'https://example.org/firefox-locale')
        finally:
            background.close()



def locale_folder_add_on(name, locale):
    """An add-on whose only locale folder is _locales/`locale`, its default."""
    return {
        'manifest.json': json.dumps({
            'manifest_version': 2,
            'name': '__MSG_name__',
            'version': '1',
            'default_locale': locale,
            'browser_specific_settings': {'gecko': {'id': f'firefox-locale-{name}@oganesson.test'}},
            'background': {'scripts': ['background.js']},
        }),
        f'_locales/{locale}/messages.json': json.dumps({
            'name': {'message': f'Firefox {locale} test add-on'},
            'greeting': {'message': f'Hello from {locale}.'},
        }),
        'background.js': 'self.started = true;',
    }


class FirefoxSystemLanguageTest(FirefoxTest):
    """i18n.getPreferredSystemLanguages() with a locale that has a modifier
    (dubna#212), as Firefox 161 gave it for the same environment."""

    browser_env = {'LC_ALL': 'ca_ES.UTF-8@valencia'}

    def test_modifier(self):
        extension = self.load_extension(background=JS("""async function background() {
          browser.test.sendMessage(
            "languages", await browser.i18n.getPreferredSystemLanguages());
        }"""))
        extension.startup()
        self.assertEqual(extension.await_message('languages'), ['ca-ES-valencia'])
        extension.unload()


class FirefoxLocaleFolderTest(BrowserTest):
    """Locale folders as Firefox reads them (dubna#218): a default_locale
    folder named as its language tag, "en-US", where Chromium reads "en_US",
    and an unpacked add-on whose only folder is one that ICU doesn't know,
    "jp". Chromium loads the first without its messages and refuses the
    second."""

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-locale-folder-'))
        cls.unpacked = {}
        for name, locale in (('tag', 'en-US'), ('unknown', 'jp')):
            xpi = cls.folder / f'{name}.xpi'
            xpi.write_bytes(zipped(locale_folder_add_on(name, locale)))
            cls.unpacked[locale] = unpack_xpi(xpi, cls.folder / name)
        cls.browser_args = (f'--load-extension={",".join(map(str, cls.unpacked.values()))}',)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(cls.folder)

    def check_messages(self, locale):
        background = self.browser.extension_background(extension_id(self.unpacked[locale]))
        try:
            wait_for(lambda: background.eval('self.started === true'), what='the background script')
            self.assertEqual(background.eval("browser.i18n.getMessage('greeting')"),
                             f'Hello from {locale}.')
            self.assertEqual(background.eval('browser.runtime.getManifest().name'),
                             f'Firefox {locale} test add-on')
        finally:
            background.close()

    def test_language_tag_folder(self):
        self.check_messages('en-US')

    def test_unknown_locale_folder(self):
        self.check_messages('jp')


class FirefoxLocaleFolderPackTest(unittest.TestCase):
    """Pack extension of a folder with a gecko key (dubna#247): the .crx it
    makes is never a Firefox add-on, so its locales get Chromium's checks,
    which leave a folder named as its language tag, "pt-BR", unread. A broken
    messages.json there still packs, as in Chromium."""

    def setUp(self):
        if not BINARY.is_file():
            raise unittest.SkipTest(f'no browser binary at {BINARY!s}; run ./oganesson.py build --release')
        self.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-locale-pack-'))
        self.addCleanup(shutil.rmtree, self.folder)

    def test_pack_skips_language_tag_folder(self):
        source = self.folder / 'add-on'
        files = {**locale_folder_add_on('pack', 'en'), '_locales/pt-BR/messages.json': '{'}
        for name, text in files.items():
            (source / name).parent.mkdir(parents=True, exist_ok=True)
            (source / name).write_text(text)
        packed = subprocess.run([str(BINARY), f'--pack-extension={source}', '--no-message-box',
                                 '--lang=en-US', f'--user-data-dir={self.folder / "profile"}'],
                                capture_output=True, text=True, timeout=60)
        self.assertTrue((self.folder / 'add-on.crx').is_file(),
                        f'no .crx, exit {packed.returncode}: {packed.stdout}{packed.stderr}')


def tag_folders_add_on(name, default_locale, folders, gecko=True):
    """An add-on with a greeting in each of its `folders` {folder: text}."""
    manifest = {
        'manifest_version': 2,
        'name': '__MSG_name__',
        'version': '1',
        'default_locale': default_locale,
        'background': {'scripts': ['background.js']},
    }
    if gecko:
        manifest['browser_specific_settings'] = {
            'gecko': {'id': f'firefox-tag-folders-{name}@oganesson.test'}}
    return {
        'manifest.json': json.dumps(manifest),
        'background.js': 'self.started = true;',
        **{f'_locales/{folder}/messages.json': json.dumps(
            {'name': {'message': f'{name}: {text}'}, 'greeting': {'message': text}})
           for folder, text in folders.items()},
    }


class FirefoxLanguageTagFoldersTest(BrowserTest):
    """Locale folders of any locale named as their language tag, in a pt-BR
    browser (dubna#248): a Firefox add-on, unpacked or from a .xpi, with
    `_locales/pt-BR` or `pt-br` speaks Portuguese, and one whose
    default_locale has the other separator than its folder loads. Chromium
    ignores the first and refuses the second, and so does this browser for a
    Chrome extension."""

    ADD_ONS = {
        'tag': tag_folders_add_on('tag', 'en', {'en': 'Hello', 'pt-BR': 'Olá'}),
        'lower-case': tag_folders_add_on('lower-case', 'en', {'en': 'Hello', 'pt-br': 'Olá'}),
        'default-tag': tag_folders_add_on('default-tag', 'en_US', {'en-US': 'Hello'}),
        'default-icu': tag_folders_add_on('default-icu', 'en-US', {'en_US': 'Hello'}),
        'chrome': tag_folders_add_on('chrome', 'en', {'en': 'Hello', 'pt-BR': 'Olá'}, gecko=False),
    }
    # Refused, so not on the command line: the browser would start with its error.
    CHROME_DEFAULT = tag_folders_add_on('chrome-default', 'en_US', {'en-US': 'Hello'}, gecko=False)
    debugging_pipe = True

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-tag-folders-'))
        for name, files in {**cls.ADD_ONS, 'chrome-default': cls.CHROME_DEFAULT}.items():
            for file, text in files.items():
                (cls.folder / name / file).parent.mkdir(parents=True, exist_ok=True)
                (cls.folder / name / file).write_text(text, encoding='utf-8')
        folders = ','.join(str(cls.folder / name) for name in cls.ADD_ONS)
        cls.server = Server({
            '/': (200, {'Content-Type': 'text/html'}, b'<p>add-ons</p>'),
            '/add-on.xpi': (200, {'Content-Type': 'application/x-xpinstall'}, zipped(
                tag_folders_add_on('installed', 'en_GB', {'en-GB': 'Hello', 'pt-BR': 'Olá'}))),
        })
        cls.browser_args = ('--lang=pt-BR', f'--load-extension={folders}')
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.server.stop()
        shutil.rmtree(cls.folder)

    def check_greeting(self, name, add_on, greeting):
        background = self.browser.extension_background(add_on, timeout=30)
        try:
            wait_for(lambda: background.eval('self.started === true'), what=f'the {name} background')
            self.assertEqual(background.eval("[chrome.i18n.getMessage('greeting'), "
                                             'chrome.runtime.getManifest().name]'),
                             [greeting, f'{name}: {greeting}'])
        finally:
            background.close()

    def test_unpacked(self):
        for name, greeting in (('tag', 'Olá'), ('lower-case', 'Olá'), ('default-tag', 'Hello'),
                               ('default-icu', 'Hello'), ('chrome', 'Hello')):
            with self.subTest(name):
                self.check_greeting(name, extension_id(self.folder / name), greeting)

    def test_chrome_extension_refused(self):
        with self.assertRaisesRegex(RuntimeError, 'default_locale'):
            self.browser.pipe_call('Extensions.loadUnpacked',
                                   path=str(self.folder / 'chrome-default'))

    def test_installed(self):
        self.browser.download(self.server.url('/'), '/add-on.xpi')
        self.browser.accept_install_prompt()
        self.check_greeting('installed', gecko_extension_id(
            'firefox-tag-folders-installed@oganesson.test'), 'Olá')


SHORTCUTS_ADD_ON = {
    'manifest.json': json.dumps({
        'manifest_version': 2,
        'name': 'Firefox shortcuts test add-on',
        'version': '1',
        'browser_specific_settings': {'gecko': {'id': 'firefox-shortcuts@oganesson.test'}},
        'background': {'scripts': ['background.js']},
        # Five shortcuts, one more than Chromium takes, each of a kind that
        # Chromium refuses, as Tab Stash, Tree Style Tab, Tridactyl and
        # Multi-Account Containers have them.
        'commands': {
            'ctrl-alt': {'suggested_key': {'default': 'Ctrl+Alt+Y'}, 'description': 'Ctrl+Alt'},
            'function-key': {'suggested_key': {'default': 'F9'}, 'description': 'F9'},
            'shift-function-key': {'suggested_key': {'default': 'Shift+F9'},
                                   'description': 'Shift+F9'},
            'mac-ctrl': {'suggested_key': {'default': 'MacCtrl+Shift+Y'},
                         'description': 'MacCtrl'},
            'no-description': {'suggested_key': {'default': 'Alt+Shift+5'}},
            # A key for another platform only, and no key at all.
            'mac-only': {'suggested_key': {'mac': 'Alt+Shift+M'}, 'description': 'Mac only'},
            'no-key': {},
            # One of the browser's shortcuts, which the add-on takes, as in
            # Firefox, and one that Chromium reserves, which stays the
            # browser's (dubna#177).
            'browser-shortcut': {'suggested_key': {'default': 'Ctrl+Shift+D'},
                                 'description': 'Bookmark all tabs'},
            'reserved-shortcut': {'suggested_key': {'default': 'Ctrl+T'},
                                  'description': 'New tab'},
        },
    }),
    'background.js': '''
        self.commands = [];
        browser.commands.onCommand.addListener(name => self.commands.push(name));
        self.started = true;
    ''',
}


class FirefoxShortcutsTest(BrowserTest):
    """Shortcuts as Firefox reads them: Ctrl+Alt, F1 to F12 alone or with
    Shift, MacCtrl as Ctrl, more than four shortcuts, and commands without a
    description or without a key for this platform. Chromium refuses to load
    such an add-on. A command without a description has a null one, and a
    key that is one of the browser's shortcuts is the add-on's, unless
    Chromium reserves it."""

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-shortcuts-'))
        xpi = cls.folder / 'add-on.xpi'
        with zipfile.ZipFile(xpi, 'w') as archive:
            for name, text in SHORTCUTS_ADD_ON.items():
                archive.writestr(name, text)
        cls.unpacked = unpack_xpi(xpi, cls.folder / 'unpacked')
        cls.browser_args = (f'--load-extension={cls.unpacked}',)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(cls.folder)

    def test_shortcuts(self):
        background = self.browser.extension_background(extension_id(self.unpacked))
        try:
            wait_for(lambda: background.eval('self.started === true'), what='the background script')
            commands = background.eval(
                'browser.commands.getAll().then(all => all.map(c => [c.name, c.shortcut, c.description]))')
            self.assertEqual(sorted(commands), [
                ['browser-shortcut', 'Ctrl+Shift+D', 'Bookmark all tabs'],
                ['ctrl-alt', 'Ctrl+Alt+Y', 'Ctrl+Alt'],
                ['function-key', 'F9', 'F9'],
                ['mac-ctrl', 'Ctrl+Shift+Y', 'MacCtrl'],
                ['mac-only', '', 'Mac only'],
                ['no-description', 'Alt+Shift+5', None],
                ['no-key', '', None],
                ['reserved-shortcut', '', 'New tab'],
                ['shift-function-key', 'Shift+F9', 'Shift+F9'],
            ])
            for keys, name in (('F9', 'function-key'), ('shift+F9', 'shift-function-key'),
                               ('ctrl+alt+y', 'ctrl-alt'), ('ctrl+shift+y', 'mac-ctrl'),
                               ('ctrl+shift+d', 'browser-shortcut')):
                self.browser.key(keys)
                wait_for(lambda name=name: background.eval(f'self.commands.includes({name!r})'),
                         what=f'the {name} command from {keys}')
        finally:
            background.close()

    def test_shortcuts_page(self):
        """chrome://extensions/shortcuts takes F1 to F12 alone, and Ctrl+Alt."""
        page = self.browser.new_tab('chrome://extensions/shortcuts')
        try:
            for description, keys, shortcut in (('no-key', 'F2', 'F2'),
                                                ('Mac only', 'ctrl+alt+u', 'Ctrl+Alt+U')):
                field = f"""(function find(root) {{
                    for (const node of root.querySelectorAll('*')) {{
                        if (node.localName === 'cr-shortcut-input' &&
                            node.inputAriaLabel.includes({description!r})) {{
                            return node;
                        }}
                        const inner = node.shadowRoot && find(node.shadowRoot);
                        if (inner) return inner;
                    }}
                    return null;
                }})(document)"""
                wait_for(lambda field=field: page.eval(f'!!{field}'), what=f'the {description} input')
                self.browser.key('shift')  # gives the window the input focus
                page.eval(f"{field}.shadowRoot.querySelector('#edit').click()")
                wait_for(lambda field=field: page.eval(
                    f"document.hasFocus() && {field}.shadowRoot.activeElement?.id === 'input'"),
                    what=f'the {description} input to take the focus')
                # At a high load, about 1 run in 100 loses the keystroke: no
                # key event reaches the page, which has the focus and still
                # waits for a key. Until it takes one, pressing again is safe.
                for _ in range(5):
                    self.browser.xdotool('key', keys)
                    try:
                        wait_for(lambda field=field: page.eval(f'{field}.readonly_'), timeout=2,
                                 what=f'the {description} input to take {keys}')
                        break
                    except AssertionError:
                        pass
                wait_for(lambda description=description, shortcut=shortcut: self.shortcut_of(
                    description) == shortcut, what=f'{shortcut} for {description}')
        finally:
            page.close()

    def shortcut_of(self, label):
        """The shortcut of the command that the shortcuts page shows as
        `label`: its description, or its name when it has none."""
        background = self.browser.extension_background(extension_id(self.unpacked))
        try:
            return background.eval(
                'browser.commands.getAll().then(all => all.find('
                f'c => (c.description ?? c.name) == {label!r}).shortcut)')
        finally:
            background.close()


class FirefoxCommandsUpdateTest(FirefoxTest):
    """commands.update(), reset() and onChanged (dubna#69) where this browser
    has rules of its own: a shortcut has one owner, so an add-on can't take
    another extension's or one of the browser's reserved ones. Firefox's own
    tests are firefox/browser_ext_commands_*.py."""

    BACKGROUND = JS('''function background() {
      browser.commands.onCommand.addListener(name => browser.test.sendMessage("command", name));
      browser.commands.onChanged.addListener(change => browser.test.sendMessage("changed", change));
      browser.test.onMessage.addListener(async (method, argument) => {
        await browser.commands[method](argument);
        const all = await browser.commands.getAll();
        browser.test.sendMessage("commands", Object.fromEntries(all.map(c => [c.name, c.shortcut])));
      });
    }''')

    def load(self, commands, **manifest):
        extension = self.load_extension(manifest={
            'commands': {name: {'suggested_key': {'default': key}} if key else {}
                         for name, key in commands.items()}, **manifest},
            background=self.BACKGROUND)
        extension.startup()
        return extension

    def call(self, extension, method, argument):
        """The add-on's shortcuts once its call commands.`method`(`argument`)
        has ended."""
        extension.send_message(method, argument)
        return extension.await_message('commands')

    def test_shortcut_text(self):
        """getAll() gives a shortcut as update() takes it."""
        extension = self.load({'a': None})
        self.assertEqual(self.call(extension, 'update', {'name': 'a', 'shortcut': 'Alt+Shift+Period'}),
                         {'a': 'Alt+Shift+Period'})
        self.assertEqual(extension.await_message('changed'),
                         {'name': 'a', 'oldShortcut': '', 'newShortcut': 'Alt+Shift+Period'})
        self.browser.key('alt+shift+period')
        self.assertEqual(extension.await_message('command'), 'a')
        self.assertEqual(self.call(extension, 'reset', 'a'), {'a': ''})
        extension.unload()

    def test_swap(self):
        """An add-on moves its shortcuts between its own commands."""
        extension = self.load({'a': 'Alt+Shift+1', 'b': 'Alt+Shift+2'})
        self.assertEqual(self.call(extension, 'update', {'name': 'a', 'shortcut': 'Alt+Shift+2'}),
                         {'a': 'Alt+Shift+2', 'b': ''})
        self.assertEqual(self.call(extension, 'update', {'name': 'b', 'shortcut': 'Alt+Shift+1'}),
                         {'a': 'Alt+Shift+2', 'b': 'Alt+Shift+1'})
        self.browser.key('alt+shift+1')
        for _ in range(2):
            extension.await_message('changed')
        self.assertEqual(extension.await_message('command'), 'b')
        extension.unload()

    def test_not_the_add_ons_to_take(self):
        owner = self.load({'owned': 'Alt+Shift+3'})
        extension = self.load({'a': 'Alt+Shift+4', '_execute_browser_action': None},
                              browser_action={})
        for shortcut in ('Alt+Shift+3', 'Ctrl+T'):
            with self.subTest(shortcut):
                self.assertEqual(self.call(extension, 'update', {'name': 'a', 'shortcut': shortcut})['a'],
                                 '')
                self.assertEqual(self.call(extension, 'reset', 'a')['a'], 'Alt+Shift+4')
                extension.await_message('changed')
        # Chromium gives an action no media key.
        self.assertEqual(self.call(extension, 'update', {
            'name': '_execute_browser_action', 'shortcut': 'MediaStop'})['_execute_browser_action'], '')
        self.browser.key('alt+shift+3')
        self.assertEqual(owner.await_message('command'), 'owned')
        extension.unload()
        owner.unload()

    def test_shortcuts_page(self):
        """What the user sets on chrome://extensions/shortcuts fires
        onChanged too."""
        extension = self.load({'a': 'Alt+Shift+5'})
        page = self.open_tab('chrome://extensions/shortcuts')
        wait_for(lambda: page.eval('!!chrome.developerPrivate'), what='chrome://extensions')
        page.eval('chrome.developerPrivate.updateExtensionCommand('
                  f'{{extensionId: {json.dumps(extension.id)}, commandName: "a", '
                  'keybinding: "Alt+Shift+6"})')
        self.assertEqual(extension.await_message('changed'),
                         {'name': 'a', 'oldShortcut': 'Alt+Shift+5', 'newShortcut': 'Alt+Shift+6'})
        self.browser.close_target(page)
        extension.unload()


class FirefoxDownloadsQueryTest(FirefoxTest):
    """Queries of downloads.search() that Firefox's own test
    (firefox/test_ext_downloads_search.py) doesn't have (dubna#360)."""

    routes = {'/file.txt': (200, {'Content-Type': 'text/plain'}, b'file')}

    def test_queries(self):
        extension = self.load_extension(
            manifest={'permissions': ['downloads']},
            background=JS('''function background() {
              browser.test.onMessage.addListener(async url => {
                await browser.downloads.download({url});
                const found = [];
                const late = Date.now() * 1000;
                for (const query of [{}, {startedBefore: late}, {startedAfter: late},
                                     ["x"], {0: 1}, {0: 1, startedBefore: late}]) {
                  try {
                    found.push((await browser.downloads.search(query)).length);
                  } catch (error) {
                    found.push("refused");
                  }
                }
                browser.test.sendMessage("found", found);
              });
            }'''))
        extension.startup()
        extension.send_message(self.server.url('/file.txt'))
        # A time after the year 9999, then objects that are no query.
        self.assertEqual(extension.await_message('found'),
                         [1, 1, 0, 'refused', 'refused', 'refused'])
        extension.unload()


class FirefoxDownloadsUserAgentTest(FirefoxTest):
    """downloads.download() sends the add-on's User-Agent header, as in
    Firefox, and still refuses other headers of Chromium's list (dubna#430)."""

    received = []

    def file(headers):
        FirefoxDownloadsUserAgentTest.received.append(headers.get('User-Agent'))
        return 200, {'Content-Type': 'text/plain'}, b'file'

    routes = {'/user-agent.txt': file}

    def test_user_agent(self):
        extension = self.load_extension(
            manifest={'permissions': ['downloads']},
            background=JS('''function background() {
              browser.test.onMessage.addListener(async (url, name) => {
                try {
                  await browser.downloads.download({url, headers: [{name, value: "Test/1.0"}]});
                  browser.test.sendMessage("done", null);
                } catch (error) {
                  browser.test.sendMessage("done", error.message);
                }
              });
            }'''))
        extension.startup()
        url = self.server.url('/user-agent.txt')
        for name in ('User-Agent', 'user-agent'):
            self.received.clear()
            extension.send_message(url, name)
            self.assertIsNone(extension.await_message('done'))
            wait_for(lambda: self.received, what='the request')
            self.assertEqual(self.received, ['Test/1.0'])
        self.received.clear()
        for name in ('Host', 'Referer', 'Sec-Test'):
            extension.send_message(url, name)
            self.assertIsNotNone(extension.await_message('done'), name)
        self.assertEqual(self.received, [])
        extension.unload()


class FirefoxTimesAndTextsTest(FirefoxTest):
    """Small differences from Chromium's APIs that Firefox's own tests don't
    check (dubna#431): a closed tab's lastModified is in milliseconds, an
    omnibox description is plain text, and history takes a Date."""

    hosts = ('example.com',)
    routes = {'/': (200, {'Content-Type': 'text/html'}, b'<title>page</title>')}

    def test_times_and_texts(self):
        self.browser.close_target(self.open_tab('http://example.com/'))
        extension = self.load_extension(
            manifest={'permissions': ['sessions', 'history'], 'omnibox': {'keyword': 'fxt'}},
            background=JS("""async function background() {
              const [{lastModified}] = await browser.sessions.getRecentlyClosed();
              browser.test.assertTrue(Math.abs(Date.now() - lastModified) < 600_000,
                                      `lastModified is in milliseconds: ${lastModified}`);

              // As XML, this text is an error that the call throws.
              await browser.omnibox.setDefaultSuggestion({description: "Q&A <1>"});

              const visitTime = new Date(Date.now() - 60_000);
              const url = "http://example.com/added";
              await browser.history.addUrl({url, title: "added", visitTime});
              const found = await browser.history.search(
                  {text: "added", startTime: visitTime, endTime: visitTime.toISOString()});
              browser.test.assertDeepEq(
                  [[url, "added", visitTime.getTime()]],
                  found.map(item => [item.url, item.title, item.lastVisitTime]),
                  "the visit is there with its title and time");
              browser.test.notifyPass("times-and-texts");
            }"""))
        extension.startup()
        extension.await_finish('times-and-texts')
        extension.unload()


class FirefoxOmniboxWorkerTest(OmniboxTest):
    """Suggestions from a service worker (dubna#493): the text is plain, as from
    a page, a hole in the list is an error for the add-on and not for its
    process, and the events come although the manifest asks for Chromium's
    asynchronous listener registration."""

    def test_plain_text(self):
        extension = self.load_extension(
            manifest={'manifest_version': 3, 'omnibox': {'keyword': 'fxw'},
                      'background': {'service_worker': 'sw.js',
                                     'async_listener_registration': True}},
            files={'sw.js': JS("""function () {
              browser.omnibox.setDefaultSuggestion({description: "Q&A <1>"});
              browser.omnibox.onInputChanged.addListener((text, suggest) => {
                const holes = [{content: "a", description: "a"}];
                holes.length = 2;
                browser.test.assertThrows(() => suggest(holes), /./, "a hole throws");
                suggest([{content: "att", description: "AT&T <b>"}]);
              });
              browser.test.sendMessage("ready");
            }""")})
        extension.startup()
        extension.await_message('ready')
        self.open_debug_page()
        enter_keyword(self, 'fxw')
        type_text(self, 'x')
        wait_for(lambda: [match['contents'] for match in self.matches('fxw x') or []]
                 == ['Q&A <1>', 'AT&T <b>'], what='the suggestions')
        extension.unload()


class FirefoxSplitPrivateWindowTest(FirefoxTest):
    """windows.create() of a private window by an add-on with "split", which
    Chromium keeps from its other profile (dubna#493)."""

    def test_allowed_and_not(self):
        for allowed in (True, False):
            with self.subTest(allowed=allowed):
                extension = self.load_extension(
                    manifest={'incognito': 'split'},
                    incognito_override='spanning' if allowed else None,
                    background=JS("""async function () {
                      if (browser.extension.inIncognitoContext) {
                        return;
                      }
                      const error = await browser.windows.create({incognito: true})
                        .then(() => null, e => e.message);
                      browser.test.sendMessage("created", error);
                    }"""))
                before = {target['id'] for target in self.browser.targets()}
                extension.startup()
                self.is_(extension.await_message('created'), None if allowed else
                         'Extension does not have permission for incognito mode', 'the error')
                if allowed:
                    self.browser.close_window(next(
                        target['id'] for target in self.browser.targets()
                        if target['type'] == 'page' and target['id'] not in before))
                extension.unload()


class FirefoxSafeIntegerTest(FirefoxTest):
    """A Firefox add-on's integer over 32 bits counts as the nearest one that
    Chromium takes, and its message to a Chrome extension fails as if nobody
    listened (dubna#445). A Chrome extension keeps Chromium's errors."""

    def test_integers_and_a_message(self):
        chrome = self.load_extension(files={
            'manifest.json': {'manifest_version': 2, 'name': 'Chrome extension', 'version': '1',
                              'permissions': ['history'],
                              'background': {'scripts': ['background.js']}},
            'background.js': JS("""async () => {
                chrome.runtime.onMessageExternal.addListener((message, sender, reply) => reply(1));
                let error;
                try {
                    await chrome.history.search({text: "", maxResults: Number.MAX_SAFE_INTEGER});
                } catch (e) {
                    error = e.message;
                }
                chrome.test.sendMessage("chrome", error);
            }""")})
        chrome.startup()
        self.assertIn('maxResults', chrome.await_message('chrome'))
        extension = self.load_extension(
            manifest={'permissions': ['history']},
            background=JS("""async () => {
                const search = async value => {
                    try {
                        return Array.isArray(await browser.history.search({text: "", maxResults: value}));
                    } catch (error) {
                        return error.message;
                    }
                };
                const send = id => browser.runtime.sendMessage(id, "hello").catch(e => e.message);
                const port = browser.runtime.connect(%s);
                const portError = await new Promise(resolve => port.onDisconnect.addListener(
                    () => resolve(port.error?.message)));
                browser.test.sendMessage("results", [
                    await search(Number.MAX_SAFE_INTEGER), await search(2 ** 31),
                    typeof await search(1.5), typeof await search(2 ** 60),
                    await send(%s), portError]);
            }""" % (json.dumps(chrome.id), json.dumps(chrome.id))))
        extension.startup()
        nobody = 'Could not establish connection. Receiving end does not exist.'
        self.assertEqual(extension.await_message('results'),
                         [True, True, 'string', 'string', nobody, nobody])
        extension.unload()
        chrome.unload()


class FirefoxDownloadsAtOnceTest(FirefoxTest):
    """A Firefox add-on's download exists before the server answers, and
    follows what the add-on or the server then does (dubna#359)."""

    prefs = {'download': {'prompt_for_download': False}}
    # Lets the server answer a path.
    answers = {path: threading.Event() for path in ('/named', '/cancelled', '/erased', '/paused')}

    def slow(answer):
        def respond(headers):
            answer.wait()
            return 200, {'Content-Type': 'text/plain',
                         'Content-Disposition': 'attachment; filename="named by the server.txt"'
                         }, b'file'
        return respond

    routes = dict(zip(answers, map(slow, answers.values())))

    @classmethod
    def tearDownClass(cls):
        for answer in cls.answers.values():
            answer.set()
        super().tearDownClass()

    def setUp(self):
        super().setUp()
        self.extension = self.load_extension(
            manifest={'permissions': ['downloads']},
            background=JS('''function background() {
              const created = [];
              browser.downloads.onCreated.addListener(({id}) => created.push(id));
              browser.test.onMessage.addListener(async (name, arg) => {
                try {
                  const result = await browser.downloads[name](arg);
                  browser.test.sendMessage("result", {result, created});
                } catch (error) {
                  browser.test.sendMessage("result", {error: error.message});
                }
              });
              browser.test.sendMessage("ready");
            }'''))
        self.extension.startup()
        self.extension.await_message('ready')

    def call(self, name, arg):
        self.extension.send_message(name, arg)
        answer = self.extension.await_message('result')
        self.assertNotIn('error', answer)
        return answer

    def item(self, download_id):
        [item] = self.call('search', {'id': download_id})['result']
        return item

    def wait_state(self, download_id, state):
        return wait_for(lambda: (item := self.item(download_id))['state'] == state and item,
                        what=f'the download to be {state}')

    def start(self, path):
        """Starts the download of a path whose server doesn't answer yet."""
        answer = self.call('download', {'url': self.server.url(path)})
        self.assertIn(answer['result'], answer['created'])
        self.assertEqual(self.item(answer['result'])['state'], 'in_progress')
        wait_for(lambda: path in self.server.requests, what=f'the request for {path}')
        return answer['result']

    def files(self):
        return sorted(file.name for file in (self.browser.home / 'Downloads').iterdir())

    def test_name_from_the_answer(self):
        download_id = self.start('/named')
        self.answers['/named'].set()
        item = self.wait_state(download_id, 'complete')
        self.assertEqual(Path(item['filename']).name, 'named by the server.txt')
        self.assertEqual(Path(item['filename']).read_bytes(), b'file')
        Path(item['filename']).unlink()

    def test_cancel_and_erase_before_the_answer(self):
        before = self.files()
        cancelled = self.start('/cancelled')
        self.call('cancel', cancelled)
        erased = self.start('/erased')
        self.call('erase', {'id': erased})
        self.answers['/cancelled'].set()
        self.answers['/erased'].set()
        # The time a small download would take to be there.
        time.sleep(2)
        item = self.item(cancelled)
        self.assertEqual((item['state'], item['error']), ('interrupted', 'USER_CANCELED'))
        self.assertEqual(self.call('search', {'id': erased})['result'], [])
        self.assertEqual(self.files(), before)

    def test_pause_before_the_answer(self):
        download_id = self.start('/paused')
        self.call('pause', download_id)
        self.answers['/paused'].set()
        self.assertTrue(self.wait_state(download_id, 'interrupted')['paused'])
        self.call('resume', download_id)
        item = self.wait_state(download_id, 'complete')
        self.assertEqual(Path(item['filename']).read_bytes(), b'file')
        Path(item['filename']).unlink()

    def test_no_server(self):
        with socket.socket() as unused:
            unused.bind(('127.0.0.1', 0))
            answer = self.call('download', {
                'url': f'http://127.0.0.1:{unused.getsockname()[1]}/file.txt'})
            item = self.wait_state(answer['result'], 'interrupted')
        self.assertEqual((item['error'], item['paused']), ('NETWORK_FAILED', False))


WEB_REQUEST_ADD_ON = {
    'manifest.json': json.dumps({
        'manifest_version': 2,
        'name': 'Firefox webRequest event page test add-on',
        'version': '1',
        'browser_specific_settings': {'gecko': {'id': 'firefox-web-request@oganesson.test'}},
        # An event page with a blocking webRequest listener, as AdGuard and
        # Ghostery have it.
        'background': {'scripts': ['background.js'], 'persistent': False},
        'permissions': ['webRequest', 'webRequestBlocking', 'http://127.0.0.1/*'],
    }),
    'background.js': '''
        self.blocked = [];
        browser.webRequest.onBeforeRequest.addListener(details => {
            self.blocked.push(new URL(details.url).pathname);
            return {cancel: true};
        }, {urls: ['http://127.0.0.1/blocked*']}, ['blocking']);
        self.started = true;
    ''',
}


class FirefoxWebRequestEventPageTest(BrowserTest):
    """A Manifest V2 event page that asks for webRequest: Chromium refuses to
    load it, Firefox runs it, and its blocking listener blocks a request.
    It runs as a persistent background page."""

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-web-request-'))
        xpi = cls.folder / 'add-on.xpi'
        with zipfile.ZipFile(xpi, 'w') as archive:
            for name, text in WEB_REQUEST_ADD_ON.items():
                archive.writestr(name, text)
        cls.unpacked = unpack_xpi(xpi, cls.folder / 'unpacked')
        cls.server = Server({'/page': (200, {'Content-Type': 'text/html'}, b'<!doctype html><p>page'),
                             '/blocked': (200, {'Content-Type': 'text/plain'}, b'not blocked')})
        cls.browser_args = (f'--load-extension={cls.unpacked}',)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.server.stop()
        shutil.rmtree(cls.folder)

    def test_blocking_listener(self):
        add_on = extension_id(self.unpacked)
        background = self.browser.extension_background(add_on)
        page = self.browser.new_tab(self.server.url('/page'))
        try:
            wait_for(lambda: background.eval('self.started === true'), what='the background script')
            wait_for(lambda: page.eval("document.readyState == 'complete' && document.body.innerText"),
                     what='the page')
            result = page.eval("fetch('/blocked').then(r => r.text(), e => 'failed')")
            self.assertEqual(result, 'failed')
            self.assertEqual(background.eval('self.blocked'), ['/blocked'])
            self.assertNotIn('/blocked', self.server.requests)
        finally:
            background.close()
            self.browser.close_target(page)
        self.assertFalse(self.browser.extension_errors(add_on))


WEB_REQUEST_ERRORS_MANIFEST = {
    'manifest_version': 2,
    'name': 'webRequest errors test extension',
    'version': '1',
    'background': {'scripts': ['background.js']},
    'permissions': ['webRequest', 'webRequestBlocking', 'webNavigation', '<all_urls>'],
}
WEB_REQUEST_ERRORS_BACKGROUND = """
    self.errors = {};
    self.navigationErrors = {};
    chrome.webRequest.onErrorOccurred.addListener(details => {
        self.errors[details.url] = details.error;
    }, {urls: ['<all_urls>']});
    chrome.webNavigation.onErrorOccurred.addListener(details => {
        self.navigationErrors[details.url] = details.error;
    });
"""
# In the Firefox add-on alone: the Chrome extension hears of what it cancels.
WEB_REQUEST_ERRORS_CANCEL = """
    chrome.webRequest.onBeforeRequest.addListener(
        () => ({cancel: true}), {urls: ['*://*/blocked']}, ['blocking']);
"""


class FirefoxWebRequestErrorsTest(BrowserTest):
    """onErrorOccurred's error in webRequest: a Firefox add-on gets Gecko's
    name for it, or Gecko's sentence for a certificate, and a Chrome extension
    that hears of the same request gets Chromium's name. webNavigation's error
    is Gecko's number for the add-on."""

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-web-request-errors-'))
        gecko = {'browser_specific_settings': {'gecko': {'id': 'errors@oganesson.test'}}}
        cls.firefox, cls.chrome = cls.folder / 'firefox', cls.folder / 'chrome'
        for folder, manifest, background in (
                (cls.firefox, {**WEB_REQUEST_ERRORS_MANIFEST, **gecko},
                 WEB_REQUEST_ERRORS_BACKGROUND + WEB_REQUEST_ERRORS_CANCEL),
                (cls.chrome, WEB_REQUEST_ERRORS_MANIFEST, WEB_REQUEST_ERRORS_BACKGROUND)):
            folder.mkdir()
            (folder / 'manifest.json').write_text(json.dumps(manifest))
            (folder / 'background.js').write_text(background + 'self.started = true;')
        cls.aborted = threading.Event()

        def slow(_headers):
            def body():
                yield b'start'
                cls.aborted.wait(30)
            return 200, {'Content-Type': 'text/plain'}, body()

        cls.server = Server({'/page': (200, {'Content-Type': 'text/html'}, b'<!doctype html>page'),
                             '/slow': slow})
        cls.secure = Server({}, tls=certificate(cls.folder, 'localhost'))
        with socket.socket() as closed:
            closed.bind(('127.0.0.1', 0))
            cls.closed_port = closed.getsockname()[1]
        cls.browser_args = (f'--load-extension={cls.firefox},{cls.chrome}',
                            '--host-resolver-rules=MAP missing.test ~NOTFOUND')
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.aborted.set()
        cls.server.stop()
        cls.secure.stop()
        shutil.rmtree(cls.folder)

    def test_error_names(self):
        # url: (Gecko's, Chromium's). Chromium has two for a response that the
        # page aborts, whichever process notices first.
        expected = {
            self.server.url('/blocked'): ('NS_ERROR_ABORT', 'net::ERR_BLOCKED_BY_CLIENT'),
            self.server.url('/slow'): ('NS_BINDING_ABORTED', None),
            f'http://127.0.0.1:{self.closed_port}/': ('NS_ERROR_CONNECTION_REFUSED',
                                                      'net::ERR_CONNECTION_REFUSED'),
            'http://missing.test/': ('NS_ERROR_UNKNOWN_HOST', 'net::ERR_NAME_NOT_RESOLVED'),
            f'https://localhost:{self.secure.port}/': (
                'Peer\u2019s Certificate issuer is not recognized.',
                'net::ERR_CERT_AUTHORITY_INVALID'),
        }
        slow = self.server.url('/slow')
        backgrounds = [self.browser.extension_background(extension_id(folder))
                       for folder in (self.firefox, self.chrome)]

        def errors(background):
            return {url: error for url, error in background.eval('self.errors').items()
                    if url in expected}

        try:
            for background in backgrounds:
                wait_for(lambda: background.eval('self.started === true'),
                         what='the background script')
            page = self.browser.new_tab(self.server.url('/page'))
            wait_for(lambda: page.eval("document.body?.innerText == 'page'"), what='the page')
            page.eval(f"""
                self.controller = new AbortController();
                for (const url of {json.dumps(list(expected))}) {{
                    fetch(url, {{mode: 'no-cors', signal: controller.signal}})
                        .then(() => {{ self.responded = url; }}, () => {{}});
                }}
                0""")
            # The others fail by themselves, before the page aborts the last.
            wait_for(lambda: page.eval('self.responded') == slow
                     and set(errors(backgrounds[0])) == set(expected) - {slow},
                     what='the failed requests')
            page.eval('controller.abort(), 0')
            for background, names in zip(backgrounds, zip(*expected.values())):
                wait_for(lambda: set(errors(background)) == set(expected), what='the errors')
                found, wanted = errors(background), dict(zip(expected, names))
                if wanted[slow] is None:
                    self.assertIn(found[slow], ('net::ERR_ABORTED', 'net::ERR_FAILED'))
                    wanted[slow] = found[slow]
                self.assertEqual(found, wanted)

            refused = f'http://127.0.0.1:{self.closed_port}/navigation'
            page.eval(f'location.href = {json.dumps(refused)}, 0')
            # NS_ERROR_CONNECTION_REFUSED is 0x804B000D.
            for background, error in zip(backgrounds, (f'Error code {0x804B000D}',
                                                       'net::ERR_CONNECTION_REFUSED')):
                wait_for(lambda: background.eval(f'self.navigationErrors[{json.dumps(refused)}]'),
                         what='webNavigation.onErrorOccurred')
                self.assertEqual(
                    background.eval(f'self.navigationErrors[{json.dumps(refused)}]'), error)
        finally:
            for background in backgrounds:
                background.close()


SCRIPTING_ADD_ON = {
    'manifest.json': json.dumps({
        'manifest_version': 2,
        'name': 'Firefox scripting test add-on',
        'version': '1',
        'browser_specific_settings': {'gecko': {'id': 'firefox-scripting@oganesson.test'}},
        'background': {'scripts': ['background.js']},
        # Firefox gives scripting to Manifest V2 too (Privacy Badger, Ghostery).
        'permissions': ['scripting', 'http://127.0.0.1/*'],
    }),
    'background.js': 'self.started = true;',
    'content.js': 'document.documentElement.dataset.registered = "yes";',
}


class FirefoxScriptingTest(BrowserTest):
    """A Manifest V2 add-on with the scripting permission: Chromium leaves
    browser.scripting out, Firefox has it. The add-on runs a script in a page
    and registers a content script that runs on the next page."""

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-scripting-'))
        xpi = cls.folder / 'add-on.xpi'
        with zipfile.ZipFile(xpi, 'w') as archive:
            for name, text in SCRIPTING_ADD_ON.items():
                archive.writestr(name, text)
        cls.unpacked = unpack_xpi(xpi, cls.folder / 'unpacked')
        cls.server = Server({'/one': (200, {'Content-Type': 'text/html'}, b'<!doctype html><p>one'),
                             '/two': (200, {'Content-Type': 'text/html'}, b'<!doctype html><p>two')})
        cls.browser_args = (f'--load-extension={cls.unpacked}',)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.server.stop()
        shutil.rmtree(cls.folder)

    def test_scripting(self):
        add_on = extension_id(self.unpacked)
        background = self.browser.extension_background(add_on)
        one = self.browser.new_tab(self.server.url('/one'))
        two = None
        try:
            wait_for(lambda: background.eval('self.started === true'), what='the background script')
            # A new tab starts on about:blank: wait for the page itself.
            wait_for(lambda: one.eval("location.pathname == '/one' && document.readyState == 'complete'"),
                     what='the first page')
            result = background.eval('''(async () => {
                const [tab] = await browser.tabs.query({url: 'http://127.0.0.1/one'});
                const [injected] = await browser.scripting.executeScript(
                    {target: {tabId: tab.id}, func: () => document.body.innerText});
                await browser.scripting.registerContentScripts([{
                    id: 'registered', matches: ['http://127.0.0.1/two'], js: ['content.js'],
                    runAt: 'document_start'}]);
                const registered = await browser.scripting.getRegisteredContentScripts();
                return {injected: injected.result, registered: registered.map(script => script.id)};
            })()''')
            self.assertEqual(result, {'injected': 'one', 'registered': ['registered']})
            two = self.browser.new_tab(self.server.url('/two'))
            wait_for(lambda: two.eval("location.pathname == '/two' && document.readyState == 'complete'"),
                     what='the second page')
            self.assertEqual(two.eval('document.documentElement.dataset.registered'), 'yes')
            remaining = background.eval('''(async () => {
                await browser.scripting.unregisterContentScripts({ids: ['registered']});
                return (await browser.scripting.getRegisteredContentScripts()).length;
            })()''')
            self.assertEqual(remaining, 0)
        finally:
            background.close()
            self.browser.close_target(one)
            if two:
                self.browser.close_target(two)
        self.assertFalse(self.browser.extension_errors(add_on))

PAGE_ACTION_ADD_ON = {
    'manifest.json': json.dumps({
        'manifest_version': 2,
        'name': 'Firefox page action test add-on',
        'version': '1',
        'browser_specific_settings': {'gecko': {'id': 'firefox-page-action@oganesson.test'}},
        'background': {'scripts': ['background.js']},
        # Both actions, as Multi-Account Containers and Sidebery have them.
        'browser_action': {'default_title': 'Toolbar', 'default_popup': 'toolbar.html'},
        'page_action': {'default_title': 'Page', 'default_popup': 'page.html'},
        'permissions': ['menus'],
    }),
    'background.js': 'self.started = true;',
    'toolbar.html': '<!doctype html><p>toolbar',
    'page.html': '<!doctype html><p>page',
}

# Firefox's Manifest V3 has page actions; Chromium's doesn't.
PAGE_ACTION_V3_ADD_ON = {
    'manifest.json': json.dumps({
        'manifest_version': 3,
        'name': 'Firefox Manifest V3 page action test add-on',
        'version': '1',
        'browser_specific_settings': {'gecko': {'id': 'firefox-page-action-v3@oganesson.test'}},
        'background': {'scripts': ['background.js']},
        'page_action': {'default_title': 'Page V3'},
    }),
    'background.js': '''
        browser.pageAction.onClicked.addListener(tab => { self.clicked = tab.id; });
        self.started = true;
    ''',
}

# Each pageAction call on the active tab, then what each action holds.
PAGE_ACTION_CALLS = '''(async () => {
    const [tab] = await browser.tabs.query({active: true, lastFocusedWindow: true});
    const tabId = tab.id;
    const manifest = [await browser.pageAction.getTitle({tabId}),
                      await browser.pageAction.getPopup({tabId})];
    await browser.pageAction.show(tabId);
    await browser.pageAction.setTitle({tabId, title: 'Page for the tab'});
    await browser.pageAction.setPopup({tabId, popup: 'other.html'});
    await browser.pageAction.setIcon({tabId, imageData: new ImageData(16, 16)});
    await browser.pageAction.hide(tabId);
    return {
        manifest,
        page: [await browser.pageAction.getTitle({tabId}), await browser.pageAction.getPopup({tabId})],
        toolbar: [await browser.browserAction.getTitle({tabId}),
                  await browser.browserAction.getPopup({tabId})],
        onClicked: typeof browser.pageAction.onClicked.addListener,
    };
})()'''

PAGE_ACTION_TITLE = '''browser.tabs.query({active: true, lastFocusedWindow: true})
    .then(([tab]) => browser.pageAction.getTitle({tabId: tab.id}))'''

# pageAction.show() or hide() on the active tab, whose ID it gives.
PAGE_ACTION_SHOW = '''browser.tabs.query({active: true, lastFocusedWindow: true})
    .then(([tab]) => browser.pageAction.%s(tab.id).then(() => tab.id))'''


class FirefoxPageActionTest(BrowserTest):
    """page_action next to browser_action, which Chromium refuses to load, and
    page_action in Manifest V3: a second action that pageAction.* reaches, as
    in Firefox. What a tab sets is reset when the tab navigates. The page
    action's button in the location bar shows where it is shown."""
    # The bundled uBlock Origin's button comes into the toolbar after the
    # start and narrows the location bar: a click would miss the button.
    wait_ubo = True

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-page-action-'))
        cls.unpacked = []
        for name, files in (('v2', PAGE_ACTION_ADD_ON), ('v3', PAGE_ACTION_V3_ADD_ON)):
            xpi = cls.folder / f'{name}.xpi'
            with zipfile.ZipFile(xpi, 'w') as archive:
                for file, text in files.items():
                    archive.writestr(file, text)
            cls.unpacked.append(unpack_xpi(xpi, cls.folder / name))
        cls.server = Server({'/one': (200, {'Content-Type': 'text/html'}, b'<!doctype html><p>one'),
                             '/two': (200, {'Content-Type': 'text/html'}, b'<!doctype html><p>two')})
        cls.browser_args = (f'--load-extension={",".join(map(str, cls.unpacked))}',)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.server.stop()
        shutil.rmtree(cls.folder)

    def test_page_action(self):
        add_on = extension_id(self.unpacked[0])
        background = self.browser.extension_background(add_on)
        page = self.browser.new_tab(self.server.url('/one'))
        try:
            wait_for(lambda: background.eval('self.started === true'), what='the background script')
            wait_for(lambda: page.eval("document.readyState == 'complete' && document.body.innerText"),
                     what='the page')
            result = background.eval(PAGE_ACTION_CALLS)
            base = f'moz-extension://{add_on}/'
            self.assertEqual(result['manifest'], ['Page', base + 'page.html'])
            self.assertEqual(result['page'], ['Page for the tab', base + 'other.html'])
            self.assertEqual(result['toolbar'], ['Toolbar', base + 'toolbar.html'])
            self.assertEqual(result['onClicked'], 'function')
            page.eval(f"location.href = {json.dumps(self.server.url('/two'))}")
            wait_for(lambda: background.eval(PAGE_ACTION_TITLE) == 'Page',
                     what='the page action\'s title to reset')
        finally:
            background.close()
            self.browser.close_target(page)
        self.assertFalse(self.browser.extension_errors(add_on))

    def background_eval(self, add_on, js):
        background = self.browser.extension_background(add_on)
        try:
            wait_for(lambda: background.eval('self.started === true'), what='the background script')
            return background.eval(js)
        finally:
            background.close()

    def page_action_buttons(self, add_on):
        return [view for view in self.browser.views('FirefoxPageActionView', ExtensionId=add_on)
                if view.visible]

    def test_page_action_button(self):
        popup_add_on, clicked_add_on = (extension_id(unpacked) for unpacked in self.unpacked)
        page = self.browser.new_tab(self.server.url('/one'))
        try:
            wait_for(lambda: page.eval("document.readyState == 'complete' && document.body.innerText"),
                     what='the page')
            # Hidden until the add-on shows it on the tab.
            self.assertFalse(self.page_action_buttons(popup_add_on))
            self.background_eval(popup_add_on, PAGE_ACTION_SHOW % 'show')
            tab_id = self.background_eval(clicked_add_on, PAGE_ACTION_SHOW % 'show')

            # Without a popup, a real click fires pageAction.onClicked with the tab.
            button = self.browser.wait_view('FirefoxPageActionView', ExtensionId=clicked_add_on)
            self.assertEqual(button['TooltipText'], 'Page V3')
            self.browser.click_view(button)
            wait_for(lambda: self.background_eval(clicked_add_on, 'self.clicked') == tab_id,
                     what='pageAction.onClicked')

            # With a popup, the click opens it.
            button = self.browser.wait_view('FirefoxPageActionView', ExtensionId=popup_add_on)
            self.assertEqual(button['TooltipText'], 'Page')
            before = {target['id'] for target in self.browser.targets()}
            self.browser.click_view(button)
            url = f'chrome-extension://{popup_add_on}/page.html'
            target = wait_for(lambda: next((t for t in self.browser.targets()
                                            if t['id'] not in before and t['url'] == url), None),
                              what='the page action popup')
            popup = Page(target)
            try:
                wait_for(lambda: popup.eval('document.body?.innerText') == 'page',
                         what='the popup page')
            finally:
                popup.close()

            self.background_eval(popup_add_on, PAGE_ACTION_SHOW % 'hide')
            wait_for(lambda: not self.page_action_buttons(popup_add_on),
                     what="the hidden page action's button to go")
        finally:
            self.browser.close_target(page)

    def wait_page_popup(self, add_on, before):
        """Waits for `add_on`'s page action popup, a target that isn't in
        `before`, and closes it."""
        url = f'chrome-extension://{add_on}/page.html'
        target = wait_for(lambda: next((t for t in self.browser.targets()
                                        if t['id'] not in before and t['url'] == url), None),
                          what='the page action popup')
        popup = Page(target)
        try:
            wait_for(lambda: popup.eval('document.body?.innerText') == 'page',
                     what='the popup page')
        finally:
            popup.close()

    def test_open_popup(self):
        # pageAction.openPopup() runs the page action as a click on its
        # button does, from a user action only, as in Firefox (zakius/dubna#238).
        popup_add_on, clicked_add_on = (extension_id(unpacked) for unpacked in self.unpacked)
        open_popup = "browser.pageAction.openPopup().then(() => 'opened', error => error.message)"
        page = self.browser.new_tab(self.server.url('/one'))
        try:
            wait_for(lambda: page.eval("document.readyState == 'complete' && document.body.innerText"),
                     what='the page')
            background = self.browser.extension_background(clicked_add_on)
            try:
                # No user activation in the background page before this:
                # Chromium's lasts a few seconds after a user action (an
                # earlier test's evaluation).
                wait_for(lambda: background.eval(
                    'self.started === true && !navigator.userActivation.isActive',
                    gesture=False), what='the background script without a user activation')
                # Hidden in the tab, the page action does nothing: no
                # onClicked, and no menu in the button's place.
                self.assertEqual(background.eval(open_popup), 'opened')
                time.sleep(1)
                self.assertIsNone(background.eval('self.clicked', gesture=False))
                self.assertFalse(self.browser.menus())
                wait_for(lambda: background.eval('!navigator.userActivation.isActive',
                                                 gesture=False),
                         what='the user activation to end')
                tab_id = background.eval(PAGE_ACTION_SHOW % 'show', gesture=False)
                self.assertEqual(background.eval(open_popup, gesture=False),
                                 'pageAction.openPopup may only be called from a user input handler')
                self.assertEqual(background.eval(open_popup), 'opened')
                wait_for(lambda: background.eval('self.clicked') == tab_id,
                         what='pageAction.onClicked')
            finally:
                background.close()
            self.background_eval(popup_add_on, PAGE_ACTION_SHOW % 'show')
            before = {target['id'] for target in self.browser.targets()}
            self.assertEqual(self.background_eval(popup_add_on, open_popup), 'opened')
            self.wait_page_popup(popup_add_on, before)
        finally:
            self.browser.close_target(page)

    def test_page_action_menu_command(self):
        # A menus item with the command _execute_page_action runs the page
        # action, as its shortcut does (zakius/dubna#238).
        add_on = extension_id(self.unpacked[0])
        page = self.browser.new_tab(self.server.url('/one'))
        try:
            wait_for(lambda: page.eval("document.readyState == 'complete' && document.body.innerText"),
                     what='the page')
            self.background_eval(add_on, '''new Promise(done => browser.menus.create(
                {id: 'command', title: 'Page action command', contexts: ['page'],
                 command: '_execute_page_action'}, done))''')
            self.background_eval(add_on, PAGE_ACTION_SHOW % 'show')
            before = {target['id'] for target in self.browser.targets()}
            self.browser.click_element(page, 'p', button=3)
            item = wait_for(lambda: next((i for menu in self.browser.menus() for group in menu
                                          for i in group
                                          if i['Title'].replace('&', '') == 'Page action command'),
                                         None),
                            what="the add-on's menu item")
            self.browser.click_view(item)
            self.wait_page_popup(add_on, before)
        finally:
            self.background_eval(add_on, 'browser.menus.remove("command")')
            self.browser.close_target(page)

    def menu_titles(self, view):
        """The titles of the menu a right click on `view` opens; the menu is
        closed again."""
        self.browser.click_view(view, button=3)
        menus = wait_for(lambda: self.browser.menus(), what='the menu')
        titles = [item['Title'] for group in menus[0] for item in group]
        while self.browser.menus():
            self.browser.key('Escape')
            time.sleep(0.2)
        return titles

    def test_page_action_button_menu(self):
        # Each button's menu has its own action's items, as in Firefox: an
        # add-on with both actions has two buttons (zakius/dubna's
        # ScopedFirefoxMenuAction).
        add_on = extension_id(self.unpacked[0])
        page = self.browser.new_tab(self.server.url('/one'))
        try:
            wait_for(lambda: page.eval("document.readyState == 'complete' && document.body.innerText"),
                     what='the page')
            self.background_eval(add_on, '''(async () => {
                await new Promise(done => browser.menus.create(
                    {id: 'page', title: 'Page only', contexts: ['page_action']}, done));
                await new Promise(done => browser.menus.create(
                    {id: 'toolbar', title: 'Toolbar only', contexts: ['browser_action']}, done));
            })()''')
            self.background_eval(add_on, PAGE_ACTION_SHOW % 'show')
            button = self.browser.wait_view('FirefoxPageActionView', ExtensionId=add_on)
            titles = self.menu_titles(button)
            self.assertIn('Page only', titles)
            self.assertNotIn('Toolbar only', titles)
            titles = self.menu_titles(self.browser.toolbar_button(add_on, 'Toolbar'))
            self.assertIn('Toolbar only', titles)
            self.assertNotIn('Page only', titles)
        finally:
            self.browser.close_target(page)

    def test_manifest_v3_page_action(self):
        add_on = extension_id(self.unpacked[1])
        background = self.browser.extension_background(add_on)
        try:
            wait_for(lambda: background.eval('self.started === true'), what='the background script')
            self.assertEqual(background.eval(PAGE_ACTION_TITLE), 'Page V3')
        finally:
            background.close()
        self.assertFalse(self.browser.extension_errors(add_on))


BROWSER_SETTINGS_ADD_ON = {
    'manifest.json': json.dumps({
        'manifest_version': 2,
        'name': 'Firefox browserSettings test add-on',
        'version': '1',
        'browser_specific_settings': {'gecko': {'id': 'firefox-browser-settings@oganesson.test'}},
        'background': {'scripts': ['background.js']},
        'permissions': ['browserSettings'],
        # The new tab page that newTabPageOverride gives.
        'chrome_url_overrides': {'newtab': 'newtab.html'},
    }),
    'background.js': '''
        // As Tab Stash listens, at startup.
        browser.browserSettings.homepageOverride.onChange.addListener(() => {});
        self.started = true;
    ''',
    'newtab.html': '<!doctype html><title>New tab</title>',
}

# Each setting's get(), then a set() and a clear() as gesture and zoom add-ons
# call them, and the values after them.
BROWSER_SETTINGS_CALLS = '''(async () => {
    const settings = {};
    const read = async (object, prefix) => {
        for (const name of Object.keys(object).sort()) {
            if (typeof object[name]?.get === "function") {
                settings[prefix + name] = await object[name].get({});
            } else if (object[name] && typeof object[name] === "object") {
                await read(object[name], `${prefix}${name}.`);
            }
        }
    };
    await read(browser.browserSettings, '');
    const results = [
        await browser.browserSettings.contextMenuShowEvent.set({value: 'mouseup'}),
        // Firefox's older name for "auto".
        await browser.browserSettings.overrideContentColorScheme.set({value: 'system'}),
        // Another add-on's, or nobody's: not this one's to clear.
        await browser.browserSettings.zoomSiteSpecific.clear({}),
        // Read-only, as in Firefox.
        await browser.browserSettings.homepageOverride.set({value: 'https://example.com/'}),
        await browser.browserSettings.homepageOverride.clear({}),
    ];
    return {settings, results: results.map(String),
            after: (await browser.browserSettings.contextMenuShowEvent.get({})).value,
            colorScheme: await browser.browserSettings.overrideContentColorScheme.get({}),
            incognito: await browser.browserSettings.overrideContentColorScheme.get(
                {incognito: true})};
})()'''


class FirefoxBrowserSettingsTest(BrowserTest):
    """Firefox's browserSettings: get() gives each setting's value in this
    browser, from its pref where it has one, and who controls it; set() and
    clear() resolve true or false, as in Firefox. What they change is in
    FirefoxBrowserSettingsSetTest and FirefoxContextMenuShowEventTest."""
    prefs = {
        **DEVELOPER_MODE,
        'homepage': 'https://example.org/start',
        'homepage_is_newtabpage': False,
        'oganesson': {'tabs': {'link_position': 2}},  # At the end.
        'settings': {'a11y': {'animation_policy': 'once',
                              'requested_page_colors': 1}},  # Off.
        'profile': {'default_content_setting_values': {'notifications': 2}},  # Block.
    }

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-browser-settings-'))
        xpi = cls.folder / 'add-on.xpi'
        with zipfile.ZipFile(xpi, 'w') as archive:
            for name, text in BROWSER_SETTINGS_ADD_ON.items():
                archive.writestr(name, text)
        cls.unpacked = unpack_xpi(xpi, cls.folder / 'unpacked')
        cls.browser_args = (f'--load-extension={cls.unpacked}',)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(cls.folder)

    def test_browser_settings(self):
        add_on = extension_id(self.unpacked)
        background = self.browser.extension_background(add_on)
        try:
            wait_for(lambda: background.eval('self.started === true'), what='the background script')
            result = background.eval(BROWSER_SETTINGS_CALLS)
        finally:
            background.close()
        values = {name: setting['value'] for name, setting in result['settings'].items()}
        self.assertEqual(values, {
            # From the prefs.
            'homepageOverride': 'https://example.org/start',
            'newTabPageOverride': f'chrome-extension://{add_on}/newtab.html',
            'newTabPosition': 'atEnd',
            'imageAnimationBehavior': 'once',
            'overrideDocumentColors': 'never',
            'webNotificationsDisabled': True,
            'verticalTabs': False,
            # What Chromium always does, on Linux.
            'allowPopupsForUserEvents': True,
            'cacheEnabled': True,
            'closeTabsByDoubleClick': False,
            'colorManagement.mode': 'full',
            'colorManagement.useNativeSRGB': False,
            'colorManagement.useWebRenderCompositor': False,
            'contextMenuShowEvent': 'mousedown',
            'ftpProtocolEnabled': False,
            'openBookmarksInNewTabs': False,
            'openSearchResultsInNewTabs': False,
            'openUrlbarResultsInNewTabs': False,
            'overrideContentColorScheme': 'auto',
            'useDocumentFonts': True,
            'zoomFullPage': True,
            'zoomSiteSpecific': True,
        })
        read_only = {name for name, setting in result['settings'].items()
                     if setting['levelOfControl'] == 'not_controllable'}
        self.assertEqual(read_only, {'ftpProtocolEnabled', 'homepageOverride'})
        # The add-on's own page.
        controlled = {name for name, setting in result['settings'].items()
                      if setting['levelOfControl'] == 'controlled_by_this_extension'}
        self.assertEqual(controlled, {'newTabPageOverride'})
        self.assertEqual({setting['levelOfControl'] for name, setting in result['settings'].items()
                          if name not in read_only | controlled},
                         {'controllable_by_this_extension'})
        self.assertEqual(result['results'], ['true', 'true', 'false', 'false', 'false'])
        self.assertEqual(result['after'], 'mouseup')
        self.assertEqual(result['colorScheme'],
                         {'value': 'auto', 'levelOfControl': 'controlled_by_this_extension'})
        self.assertEqual(result['incognito'],
                         {'value': 'auto', 'levelOfControl': 'not_controllable'})
        # Firefox's warning.
        permissions = self.browser.extension_info(add_on)['permissions']
        self.assertIn('Read and modify browser settings',
                      [p['message'] for p in permissions['simplePermissions']])
        self.assertFalse(self.browser.extension_errors(add_on))


class FirefoxBrowserSettingsSetTest(FirefoxTest):
    """browserSettings.set(), clear() and onChange (dubna#149): an add-on's
    webNotificationsDisabled decides whether a page may ask for notifications,
    and its verticalTabs changes the layout, over the user's own choice. onChange fires
    once a change, also for newTabPosition, which is two prefs here, and gives
    another add-on the setting's level for it. clear(), and the add-on's
    removal, bring the user's settings back."""
    # New tabs next to the current one: "afterCurrent".
    prefs = {'helium': {'browser': {'new_tab_next_to_active': True}}}
    routes = {'/page': (200, {'Content-Type': 'text/html'}, b'<!doctype html><title>Page</title>')}
    BACKGROUND = JS("""function background() {
      const settings = browser.browserSettings;
      const changes = [];
      for (const name of ["newTabPosition", "verticalTabs", "zoomFullPage"]) {
        settings[name].onChange.addListener(details => changes.push([name, details]));
      }
      browser.test.onMessage.addListener(async (method, name, value) => {
        if (method == "changes") {
          browser.test.sendMessage(method, changes.splice(0));
          return;
        }
        const result = await settings[name][method](method == "set" ? {value} : {});
        browser.test.sendMessage(method, result);
      });
    }""")

    @staticmethod
    def call(extension, method, *args):
        extension.send_message(method, *args)
        return extension.await_message(method)

    def changes(self, extension):
        """The add-on's onChange events, once there is one."""
        return wait_for(lambda: self.call(extension, 'changes'), what='onChange')

    def notifications(self):
        """The page's permission for notifications. A page on this computer is
        secure without HTTPS; others would always be denied."""
        page = self.browser.new_tab(self.server.url('/page'))
        try:
            wait_for(lambda: title(page) == 'Page', what='the page')
            return page.eval("navigator.permissions.query({name: 'notifications'})"
                             '.then(status => status.state)')
        finally:
            self.browser.close_target(page)

    def layout(self):
        return self.browser.profile_prefs()['helium']['browser']['layout']['value']

    def test_set_and_clear(self):
        extension, other = (self.load_extension(manifest={'permissions': ['browserSettings']},
                                                background=self.BACKGROUND) for _ in range(2))
        # The one loaded last wins in Chromium, so `other`, which sets nothing,
        # sees what the first controls.
        extension.startup()
        other.startup()
        before = self.notifications()

        for disabled, permission in ((False, 'prompt'), (True, 'denied')):
            self.assertIs(self.call(extension, 'set', 'webNotificationsDisabled', disabled), True)
            self.assertEqual(self.notifications(), permission)
        self.assertIs(self.call(extension, 'clear', 'webNotificationsDisabled'), True)
        self.assertEqual(self.notifications(), before)
        self.assertIs(self.call(extension, 'clear', 'webNotificationsDisabled'), False)

        self.assertIs(self.call(extension, 'set', 'verticalTabs', True), True)
        self.assertEqual(self.layout(), 2)
        self.assertEqual(self.changes(extension), [['verticalTabs', {
            'value': True, 'levelOfControl': 'controlled_by_this_extension'}]])
        self.assertEqual(self.changes(other), [['verticalTabs', {
            'value': True, 'levelOfControl': 'controllable_by_this_extension'}]])

        self.assertIs(self.call(extension, 'set', 'newTabPosition', 'atEnd'), True)
        position = {'value': 'atEnd', 'levelOfControl': 'controlled_by_this_extension'}
        self.assertEqual(self.changes(extension), [['newTabPosition', position]])
        self.assertEqual(self.call(extension, 'get', 'newTabPosition'), position)

        # Stored without effect: get() and onChange give it back.
        self.assertIs(self.call(extension, 'set', 'zoomFullPage', False), True)
        zoom = {'value': False, 'levelOfControl': 'controlled_by_this_extension'}
        self.assertEqual(self.changes(extension), [['zoomFullPage', zoom]])
        self.assertEqual(self.call(extension, 'get', 'zoomFullPage'), zoom)

        self.assertIs(self.call(extension, 'clear', 'newTabPosition'), True)
        self.assertEqual(self.call(extension, 'get', 'newTabPosition'),
                         {'value': 'afterCurrent',
                          'levelOfControl': 'controllable_by_this_extension'})

        # The removal drops the rest.
        extension.unload()
        self.assertEqual(self.layout(), 0)
        for name, value in (('verticalTabs', False), ('zoomFullPage', True)):
            self.assertEqual(self.call(other, 'get', name), {
                'value': value, 'levelOfControl': 'controllable_by_this_extension'})
        other.unload()


class FirefoxBrowserSettingsTabsTest(FirefoxTest):
    """What an add-on's browserSettings do to tabs and pages (dubna#557): a
    page's color scheme, a tab that a double click closes, and bookmarks and
    address bar results that open in new tabs. clear() undoes each."""

    tab_view = 'Tab'
    routes = {f'/{name}': (200, {'Content-Type': 'text/html'},
                           f'<!doctype html><title>{name}</title>'.encode())
              for name in ('one', 'two')}
    BACKGROUND = JS("""function background() {
      browser.test.onMessage.addListener(async (name, value) => {
        if (name == "scheme") {
          browser.test.sendMessage("dark", matchMedia("(prefers-color-scheme: dark)").matches);
          return;
        }
        const setting = browser.browserSettings[name];
        browser.test.sendMessage("set", await (value === null ? setting.clear({})
                                                              : setting.set({value})));
      });
      browser.test.sendMessage("ready");
    }""")

    def setUp(self):
        super().setUp()
        self.extension = self.load_extension(
            manifest={'permissions': ['browserSettings', 'bookmarks']}, background=self.BACKGROUND)
        self.extension.startup()
        self.extension.await_message('ready')
        self.start_tabs = len(self.pages())
        self.page = self.open_tab(self.server.url('/one'))
        self.addCleanup(self.close_opened)

    def close_opened(self):
        for target in self.browser.targets():
            if target['type'] == 'page' and target['url'].startswith(self.server.url('/')):
                self.browser.close_target(Page(target))

    def set(self, name, value):
        self.extension.send_message(name, value)
        self.assertIs(self.extension.await_message('set'), True)

    def pages(self):
        return [t for t in self.browser.targets() if t['type'] == 'page']

    def paths(self):
        """The paths of the server's pages that are open."""
        base = self.server.url('/')
        return sorted(t['url'][len(base):] for t in self.pages() if t['url'].startswith(base))

    def wait_paths(self, *paths):
        wait_for(lambda: self.paths() == sorted(paths), what=f'the pages {paths}')
        # No other tab follows.
        time.sleep(0.5)
        self.assertEqual(self.paths(), sorted(paths))

    def test_color_scheme(self):
        def dark(page=self.page):
            return page.eval("matchMedia('(prefers-color-scheme: dark)').matches")
        before = dark()
        for scheme in ('dark', 'light', 'dark'):
            self.set('overrideContentColorScheme', scheme)
            wait_for(lambda scheme=scheme: dark() == (scheme == 'dark'), what=f'a {scheme} page')
        later = self.open_tab(self.server.url('/two'))
        self.assertTrue(dark(later))
        # An add-on's own page has it too.
        self.extension.send_message('scheme')
        self.assertIs(self.extension.await_message('dark'), True)
        # The browser's own pages keep the browser's scheme.
        self.set('overrideContentColorScheme', 'light' if before else 'dark')
        settings = self.open_tab('chrome://version')
        self.assertEqual(dark(settings), before)
        self.browser.close_target(settings)
        self.set('overrideContentColorScheme', None)
        wait_for(lambda: dark() == before, what="the browser's own color scheme")

    def double_click(self, index):
        """Double clicks the tab at `index` of the strip."""
        x, y = self.browser.wait_settled(
            lambda: sorted((v for v in self.browser.views(self.tab_view) if v.visible),
                           key=lambda v: (v.bounds['y'], v.bounds['x'])),
            what='the tabs')[index].center
        self.browser.xdotool('mousemove', str(x), str(y),
                             'click', '--repeat', '2', '--delay', '60', '1')

    def test_double_click_closes_tab(self):
        self.open_tab(self.server.url('/two'))
        self.double_click(-1)
        self.wait_paths('one', 'two')
        self.set('closeTabsByDoubleClick', True)
        # As in Firefox, the first click only selects a tab in the background.
        time.sleep(1)
        self.double_click(-2)
        self.wait_paths('one', 'two')
        time.sleep(1)
        self.double_click(-2)
        self.wait_paths('two')
        self.set('closeTabsByDoubleClick', None)
        time.sleep(1)
        self.double_click(-1)
        self.wait_paths('two')

    def test_bookmarks_in_new_tabs(self):
        manager = self.open_tab('chrome://bookmarks')
        script = "javascript:void(document.title = 'bookmarklet')"
        manager.eval(f"""Promise.all([['two', {json.dumps(self.server.url('/two'))}],
            ['script', {json.dumps(script)}]].map(([title, url]) =>
              chrome.bookmarks.create({{parentId: '1', title, url}})))""")
        self.browser.close_target(manager)
        head.toggle_bookmarks_toolbar(self, True)
        self.addCleanup(head.toggle_bookmarks_toolbar, self, False)

        def click(name):
            self.browser.click_view(self.browser.wait_settled(
                lambda: next((v for v in self.browser.views('BookmarkButton')
                              if v.visible and v['Text'] == name), None), what=f'the bookmark {name}'))

        self.set('openBookmarksInNewTabs', True)
        # A bookmarklet works on the page itself.
        click('script')
        wait_for(lambda: title(self.page) == 'bookmarklet', what='the bookmarklet')
        self.wait_paths('one')
        click('two')
        self.wait_paths('one', 'two')
        # In front, unlike a middle click's tab.
        two = Page(next(t for t in self.pages() if t['url'] == self.server.url('/two')))
        wait_for(lambda: two.eval('document.visibilityState') == 'visible', what='the new tab')
        # An empty tab takes the bookmark.
        self.browser.key('ctrl+t')
        wait_for(lambda: len(self.pages()) == self.start_tabs + 3, what='a new tab')
        click('two')
        self.wait_paths('one', 'two', 'two')
        self.assertEqual(len(self.pages()), self.start_tabs + 3)
        self.set('openBookmarksInNewTabs', None)
        click('two')
        self.wait_paths('one', 'two', 'two')

    def go(self, path, *keys):
        self.browser.key('ctrl+l')
        # The page gets the keys until the address bar has the focus.
        wait_for(lambda: not any(Page(t).eval('document.hasFocus()') for t in self.pages()),
                 what='the address bar')
        self.browser.xdotool('type', '--delay', '20', self.server.url(path))
        self.browser.xdotool('key', *keys)

    def test_address_bar_in_new_tabs(self):
        self.set('openUrlbarResultsInNewTabs', True)
        self.go('/two', 'Return')
        self.wait_paths('one', 'two')
        # Alt+Enter opens in the current tab then.
        self.go('/one', 'alt+Return')
        self.wait_paths('one', 'one')
        # An empty tab takes the result.
        self.browser.key('ctrl+t')
        wait_for(lambda: len(self.pages()) == self.start_tabs + 3, what='a new tab')
        self.go('/two', 'Return')
        self.wait_paths('one', 'one', 'two')
        self.assertEqual(len(self.pages()), self.start_tabs + 3)
        self.set('openUrlbarResultsInNewTabs', None)
        self.go('/one', 'Return')
        self.wait_paths('one', 'one', 'one')


class FirefoxBrowserSettingsVerticalTabsTest(FirefoxBrowserSettingsTabsTest):
    """The same with vertical tabs, whose views are others."""

    prefs = {'helium': {'browser': {'layout': 2}}}
    tab_view = 'TabView'


# Logs the right button's events in `seen`; the page leaves the context menu
# to the browser.
CONTEXT_MENU_PAGE = (b'<!doctype html><title>Context menu</title><body style="height:100vh">'
                     b'<script>self.seen = []; for (const t of ["mousedown", "mouseup",'
                     b' "contextmenu"]) addEventListener(t, e => e.button == 2 && seen.push(t),'
                     b' true); self.clicked = false; addEventListener("click", () => clicked = true);'
                     b'</script>')


class FirefoxBrowsingDataHostnamesTest(FirefoxTest):
    """browsingData.remove's hostnames (dubna#250) removes only the cookies
    whose domain is a listed host, as in Firefox: not the rest of its site,
    nor its subdomains' own cookies."""

    def test_hostnames_cookies(self):
        extension = self.load_extension(
            manifest={'permissions': ['browsingData', 'cookies', '<all_urls>']},
            background=JS('''async function background() {
              const set = (url, name, domain) =>
                browser.cookies.set({url, name, value: "1", domain});
              await set("https://a.example.com/", "host");
              await set("https://a.example.com/", "domain", "a.example.com");
              await set("https://example.com/", "site");
              await set("https://b.a.example.com/", "sub");
              await browser.browsingData.remove({hostnames: ["a.example.com"]}, {cookies: true});
              const left = await browser.cookies.getAll({});
              browser.test.sendMessage("left", left.map(c => c.name).sort());
            }'''))
        extension.startup()
        self.assertEqual(extension.await_message('left'), ['site', 'sub'])
        extension.unload()

    def test_hostnames_passwords(self):
        """Passwords can't go for some sites only. Firefox ignores the list
        and removes them all; this browser refuses."""
        extension = self.load_extension(
            manifest={'permissions': ['browsingData']},
            background=JS('''async function background() {
              const hostnames = ["a.example.com"];
              browser.test.sendMessage("errors", await Promise.all([
                browser.browsingData.remove({hostnames}, {passwords: true}),
                browser.browsingData.removePasswords({hostnames}),
              ].map(call => call.then(() => null, ({message}) => message))));
            }'''))
        extension.startup()
        self.assertEqual(extension.await_message('errors'),
                         ["Passwords can't be cleared for some sites only."] * 2)
        extension.unload()


class FirefoxDottedHostCookieTest(FirefoxTest):
    """cookies.set() with a URL whose host starts with a dot (dubna#211), as
    Yandex's add-ons call it: a cookie of the whole domain."""

    def test_domain_cookie(self):
        extension = self.load_extension(
            manifest={'permissions': ['cookies', '<all_urls>']},
            background=JS("""async function background() {
              const {name, value, domain, hostOnly} = await browser.cookies.set(
                {url: "http://.example.com/", name: "ys", value: "1"});
              const found = await browser.cookies.get({url: "http://a.example.com/", name: "ys"});
              browser.test.sendMessage("cookie", {name, value, domain, hostOnly,
                                                  found: found && found.value});
            }"""))
        extension.startup()
        self.assertEqual(extension.await_message('cookie'),
                         {'name': 'ys', 'value': '1', 'domain': '.example.com',
                          'hostOnly': False, 'found': '1'})
        extension.unload()


class FirefoxSearchTest(FirefoxTest):
    """search.get() and search.search() (dubna#72): the engines, the default
    among them, and a search with a named one. The add-on cancels the searches,
    so none reaches the network."""

    def test_search(self):
        extension = self.load_extension(
            manifest={'permissions': ['search', 'webRequest', 'webRequestBlocking', '<all_urls>']},
            background=JS("""async function background() {
              let searched;
              browser.webRequest.onBeforeRequest.addListener(({url, tabId}) => {
                if (url.includes("climbquery")) {
                  searched({host: new URL(url).hostname, tabId});
                  return {cancel: true};
                }
              }, {urls: ["<all_urls>"], types: ["main_frame"]}, ["blocking"]);
              const search = properties => new Promise((resolve, reject) => {
                searched = resolve;
                browser.search.search({query: "climbquery", ...properties}).catch(reject);
              });
              const error = properties => browser.search.search(
                {query: "climbquery", ...properties}).then(() => null, e => e.message);

              const engines = await browser.search.get();
              const byDefault = engines.find(engine => engine.isDefault);
              const other = engines.find(engine => !engine.isDefault);
              const tab = await browser.tabs.create({url: "about:blank"});
              browser.test.sendMessage("result", {
                engines,
                tab: tab.id,
                unnamed: await search({}),
                byDefault: await search({engine: byDefault.name}),
                other: await search({engine: other.name, tabId: tab.id}),
                unknown: await error({engine: "No such engine"}),
                both: await error({tabId: tab.id, disposition: "NEW_TAB"}),
              });
            }"""))
        extension.startup()
        result = extension.await_message('result')
        self.assertEqual([e['isDefault'] for e in result['engines']].count(True), 1)
        for engine in result['engines']:
            self.assertTrue(engine['name'])
            self.assertRegex(engine.get('favIconUrl', 'data:'), '^(data|https?):')
        self.assertEqual(result['unnamed']['host'], result['byDefault']['host'])
        self.assertNotEqual(result['unnamed']['tabId'], result['tab'])
        self.assertNotEqual(result['other']['host'], result['byDefault']['host'])
        self.assertEqual(result['other']['tabId'], result['tab'])
        self.assertEqual(result['unknown'], 'No such engine was not found')
        self.assertEqual(result['both'], "Cannot set both 'disposition' and 'tabId'")
        extension.unload()


class FirefoxSearchEngineTest(FirefoxTest):
    """An add-on's search engine, chrome_settings_overrides.search_provider
    (dubna#391): it is in the browser's list while the add-on is enabled, and
    becomes the default only if the user agrees (dubna#506). Firefox's own tests are in
    firefox/test_ext_settings_overrides_search.py and firefox/browser_ext_search*.py."""

    routes = {'/': (200, {'Content-Type': 'text/html'}, b'<title>Results</title>'),
              '/engine.png': (200, {'Content-Type': 'image/png'}, png(64)),
              '/other.png': (200, {'Content-Type': 'image/png'}, png(32)),
              '/cookie.html': (200, {'Content-Type': 'text/html', 'Set-Cookie': 'a=b'}, b'')}

    def provider(self, **changes):
        return {'name': 'Climb Search',
                'search_url': self.server.url('/', host='localhost'),
                'search_url_get_params': 'q={searchTerms}&from=climb', **changes}

    def set_enabled(self, extension, enabled):
        """The user turns the add-on off or on in chrome://extensions."""
        page = self.open_tab('chrome://extensions')
        try:
            page.eval(f'chrome.management.setEnabled({json.dumps(extension.id)}, '
                      f'{json.dumps(enabled)})')
        finally:
            self.browser.close_target(page)

    def test_engine(self):
        first = head_search.default_engine(self)
        extension = self.load_extension(
            manifest={'permissions': ['search', 'tabs'],
                      'chrome_settings_overrides': {
                          'homepage': 'https://example.com/home',
                          'startup_pages': ['https://example.com/start'],
                          'search_provider': self.provider(keyword=['@Climb', '@other'],
                                                           is_default=True)}},
            background=JS("""function background() {
              browser.tabs.onUpdated.addListener((id, {status}, {url}) => {
                if (status === "complete" && url.includes("climbquery")) {
                  browser.test.sendMessage("searched", url);
                }
              });
              browser.test.onMessage.addListener(async () => {
                browser.test.sendMessage("engines", await browser.search.get());
                await browser.search.search({query: "climbquery", engine: "Climb Search"});
              });
            }"""))
        extension.startup()
        head_search.search_prompt(self, False)
        engines = head_search.engines(self)
        self.assertEqual([name for name, engine in engines.items() if engine['default']], [first])
        engine = engines['Climb Search']
        self.assertEqual(engine['keyword'], '@climb')
        self.assertTrue(engine['canBeDefault'])
        # It would come back with the add-on's next start.
        self.assertFalse(engine['canBeRemoved'])

        if sys.platform == 'linux':
            # Firefox add-ons can set a home page on Linux (#449), but
            # Firefox has no startup_pages override.
            settings = self.open_tab('chrome://settings/onStartup')
            home = settings.eval("chrome.settingsPrivate.getPref('homepage')")
            self.assertEqual(home['extensionId'], extension.id)
            self.assertEqual(home['value'], 'https://example.com/home')
            startup = settings.eval("chrome.settingsPrivate.getPref('session.startup_urls')")
            self.assertNotIn('extensionId', startup)
            self.assertNotIn('example.com', json.dumps(startup))
            self.browser.close_target(settings)

        extension.send_message('search')
        self.assertIn({'name': 'Climb Search', 'isDefault': False, 'alias': '@climb'},
                      extension.await_message('engines'))
        self.assertEqual(extension.await_message('searched'),
                         self.server.url('/?q=climbquery&from=climb', host='localhost'))

        self.set_enabled(extension, False)
        wait_for(lambda: 'Climb Search' not in head_search.engines(self),
                 what="the disabled add-on's engine to go")
        self.set_enabled(extension, True)
        # Turning it on asks again, as in Firefox.
        head_search.search_prompt(self, True)
        wait_for(lambda: head_search.default_engine(self) == 'Climb Search',
                 what="the enabled add-on's engine as the default")
        # The user's own pick since then stays, unless the user agrees again.
        head_search.make_default(self, first)
        self.set_enabled(extension, False)
        self.set_enabled(extension, True)
        head_search.search_prompt(self, False)
        self.assertEqual(head_search.default_engine(self), first)
        extension.unload()
        self.assertNotIn('Climb Search', head_search.engines(self))
        self.assertEqual(head_search.default_engine(self), first)

    def test_post(self):
        """An engine that takes the search's words by POST gets them as from
        Firefox, as a form (dubna#555): from search.search() and query(), in a new
        tab and in an open one."""
        extension = self.load_extension(
            manifest={'permissions': ['search', 'tabs'], 'chrome_settings_overrides': {
                'search_provider': self.provider(
                    search_url_get_params='by=post',
                    search_url_post_params='q={searchTerms}&from=climb&list=a,b%2Cc=d&none')}},
            background=JS("""function background() {
              browser.test.onMessage.addListener(async (api, properties) => {
                browser.test.sendMessage("done", await browser.search[api](properties)
                  .then(() => null, e => e.message));
              });
            }"""))
        extension.startup()
        tab = self.open_tab('about:blank')
        before = {target['id'] for target in self.browser.targets()}

        def search(api, **properties):
            before = len(self.server.posts)
            extension.send_message(api, properties)
            self.assertIsNone(extension.await_message('done'))
            wait_for(lambda: len(self.server.posts) > before, what='the search')
            self.assertEqual(self.server.headers['/']['Content-Type'],
                             'application/x-www-form-urlencoded')
            self.assertEqual(
                urllib.parse.parse_qsl(self.server.posts[-1].decode(), keep_blank_values=True),
                [('q', 'ż & 100% =+'), ('from', 'climb'), ('list', 'a,b,c=d'), ('none', '')])

        words = 'ż & 100% =+'
        search('search', query=words, engine='Climb Search')
        search('search', query=words, engine='Climb Search', disposition='NEW_WINDOW')
        search('search', query=words, engine='Climb Search', disposition='CURRENT_TAB')
        head_search.make_default(self, 'Climb Search')
        search('search', query=words)
        search('query', text=words)
        search('query', text=words, disposition='NEW_TAB')
        for target in self.browser.targets():
            if target['type'] == 'page' and target['id'] not in before:
                self.browser.browser_call('Target.closeTarget', targetId=target['id'])
        self.browser.close_target(tab)
        extension.unload()

    def test_web_icon(self):
        """An icon at a web address is there before the first search, loaded
        without the site's cookies. An update can change it."""
        tab = self.open_tab(self.server.url('/cookie.html'))
        self.assertEqual(tab.eval('document.cookie'), 'a=b')
        self.browser.close_target(tab)
        options = dict(
            manifest={'permissions': ['search'], 'chrome_settings_overrides': {
                'search_provider': self.provider(favicon_url=self.server.url('/engine.png'))},
                'browser_specific_settings': {'gecko': {'id': 'web-icon@example.com'}}},
            background=JS("""function background() {
              browser.test.onMessage.addListener(async () => {
                const engines = await browser.search.get();
                browser.test.sendMessage(
                  "icon", engines.find(({name}) => name === "Climb Search").favIconUrl);
              });
            }"""))
        extension = self.load_extension(**options)
        extension.startup()

        def icon():
            extension.send_message('icon')
            return extension.await_message('icon')

        wait_for(lambda: icon().startswith('data:image/png;base64,'), what="the engine's icon")
        self.assertNotIn('Cookie', self.server.headers['/engine.png'])

        other = self.server.url('/other.png')
        options['manifest']['chrome_settings_overrides'] = {
            'search_provider': self.provider(favicon_url=other)}
        extension = self.load_extension(**options)
        extension.startup()
        self.assertEqual(head_search.engines(self)['Climb Search']['iconURL'], other)
        wait_for(lambda: icon().startswith('data:image/png;base64,'), what='the new icon')
        self.assertIn('/other.png', self.server.requests)
        extension.unload()

    def test_agreed_default(self):
        """The default that the user agreed to stays over a restart, without
        another question, and an update that no longer asks gives it back."""
        first = head_search.default_engine(self)
        manifest = {'browser_specific_settings': {'gecko': {'id': 'climb-search@example.com'}},
                    'chrome_settings_overrides': {'search_provider': self.provider(is_default=True)}}
        extension = self.load_extension(manifest=manifest, use_addon_manager='permanent')
        extension.startup()
        head_search.search_prompt(self, True)
        self.assertEqual(head_search.default_engine(self), 'Climb Search')
        self.restart_browser()
        self.assertEqual(head_search.default_engine(self), 'Climb Search')
        head_page_overrides.check_no_dialog(self, 'Yes', 'no question after a restart')

        path = extension.folder / 'manifest.json'
        update = json.loads(path.read_text())
        update['chrome_settings_overrides']['search_provider']['is_default'] = False
        path.write_text(json.dumps(update))
        page = self.open_tab('chrome://extensions')
        page.eval(f'chrome.developerPrivate.reload({json.dumps(extension.id)}, {{failQuietly: true}})')
        self.browser.close_target(page)
        wait_for(lambda: head_search.default_engine(self) == first, what="the browser's default")
        self.assertIn('Climb Search', head_search.engines(self))
        extension.unload()

    def test_default(self):
        first = head_search.default_engine(self)
        extension = self.load_extension(
            manifest={'chrome_settings_overrides': {'search_provider': self.provider()}},
            use_addon_manager='permanent')
        extension.startup()
        self.assertEqual(head_search.default_engine(self), first)

        # The user's pick stays over a restart.
        head_search.make_default(self, 'Climb Search')
        self.restart_browser()
        self.assertEqual(head_search.default_engine(self), 'Climb Search')

        # With the add-on off, the browser's own default is back, and stays.
        self.set_enabled(extension, False)
        wait_for(lambda: head_search.default_engine(self) == first, what="the browser's default")
        self.assertNotIn('Climb Search', head_search.engines(self))
        self.set_enabled(extension, True)
        wait_for(lambda: 'Climb Search' in head_search.engines(self), what="the add-on's engine")
        self.assertEqual(head_search.default_engine(self), first)

        # A removed add-on leaves nothing in the profile.
        head_search.make_default(self, 'Climb Search')
        extension.unload()
        for _ in range(2):
            self.assertNotIn('Climb Search', head_search.engines(self))
            self.assertEqual(head_search.default_engine(self), first)
            self.restart_browser()

    def test_gone_after_restart(self):
        """An add-on that isn't there any more as the browser starts: a
        temporary one, whose engine is still in the profile."""
        first = head_search.default_engine(self)
        self.load_extension(
            manifest={'chrome_settings_overrides': {'search_provider': self.provider()}}).startup()
        head_search.make_default(self, 'Climb Search')
        self.restart_browser()
        wait_for(lambda: head_search.default_engine(self) == first, what="the browser's default")
        self.assertNotIn('Climb Search', head_search.engines(self))

    def test_same_keyword(self):
        """Two engines with one keyword would hide each other in Settings."""
        extensions = [
            self.load_extension(manifest={'chrome_settings_overrides': {
                'search_provider': self.provider(name=name, keyword='climb')}})
            for name in ('Climb One', 'Climb Two')]
        for extension in extensions:
            extension.startup()
        engines = head_search.engines(self)
        self.assertEqual([engines['Climb One']['keyword'], engines['Climb Two']['keyword']],
                         ['climb', 'climb2'])
        for extension in extensions:
            extension.unload()

    @unittest.skipUnless(sys.platform == 'linux', 'Chromium adds the engine there')
    def test_chrome_extension(self):
        """Chromium has the key on Windows and macOS only."""
        extension = self.load_extension(files={'manifest.json': {
            'manifest_version': 3, 'name': 'Chrome extension', 'version': '1',
            'chrome_settings_overrides': {'search_provider': self.provider(
                keyword='climb', encoding='UTF-8', is_default=True,
                favicon_url='https://example.com/icon.png')}}})
        extension.startup()
        self.assertNotIn('Climb Search', head_search.engines(self))
        extension.unload()


def register_for_firefox(browser, name, program, allowed_extensions):
    """Registers the native application `name` for Firefox, in the browser's
    own home directory. Returns its manifest's path."""
    manifest = browser.home / '.mozilla/native-messaging-hosts' / f'{name}.json'
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(json.dumps({
        'name': name, 'description': name, 'path': str(program), 'type': 'stdio',
        'allowed_extensions': allowed_extensions}))
    return manifest


class FirefoxNativeMessagingErrorsTest(FirefoxTest):
    """Native messaging's errors (dubna#352, dubna#362) that Firefox's
    test_ext_native_messaging.js doesn't check: sendNativeMessage() to an
    application that exits without a reply, replies with too big a message or
    with something that isn't JSON, a name that Chromium doesn't take and
    Firefox does, one that neither takes, and an application registered for
    Firefox whose program is missing. The others are registered for
    Chromium, and allow the add-on's origin."""

    hosts = ('example.com',)
    routes = {'/page': (200, {'Content-Type': 'text/html'}, b'<title>page</title>')}
    APPS = {
        'exits': 'import sys; sys.exit(0)',
        'too_big': 'import struct, sys\n'
                   'sys.stdout.buffer.write(struct.pack("@I", 1024 * 1024 + 1))\n'
                   'sys.stdout.buffer.flush()\n'
                   'sys.stdin.read()',
        'not_json': 'import struct, sys\n'
                    'sys.stdout.buffer.write(struct.pack("@I", 5) + b"{oops")\n'
                    'sys.stdout.buffer.flush()\n'
                    'sys.stdin.read()',
    }

    def test_errors(self):
        extension = self.load_extension(
            manifest={'permissions': ['nativeMessaging'],
                      'browser_specific_settings': {'gecko': {'id': 'native@example.com'}}},
            background=JS("""function background() {
              browser.test.onMessage.addListener(async () => {
                const errors = {};
                for (const name of ["exits", "too_big", "not_json", "Not.Installed",
                                    "no_program"]) {
                  errors[name] = await browser.runtime.sendNativeMessage(name, {}).then(
                    () => null, error => error.message);
                }
                errors["not_json port"] = await new Promise(resolve =>
                  browser.runtime.connectNative("not_json").onDisconnect.addListener(
                    port => resolve(port.error?.message)));
                // Firefox's schema refuses it, so the call throws.
                for (const [call, ...args] of [["sendNativeMessage", "a b", {}],
                                               ["connectNative", "a b"]]) {
                  try {
                    browser.runtime[call](...args);
                    errors[call] = null;
                  } catch (error) {
                    errors[call] = error.message.includes(
                      'Type error for parameter application (String "a b" must match ');
                  }
                }
                browser.test.sendMessage("errors", errors);
              });
            }"""))
        extension.startup()
        folder = self.browser.profile / 'NativeMessagingHosts'
        for name, script in self.APPS.items():
            path = folder / f'{name}.py'
            path.write_text(f'#!{sys.executable}\n{script}\n')
            path.chmod(0o755)
            (folder / f'{name}.json').write_text(json.dumps(
                {'name': name, 'description': name, 'path': str(path), 'type': 'stdio',
                 'allowed_origins': [f'chrome-extension://{extension.id}/']}))
        register_for_firefox(self.browser, 'no_program', folder / 'no_program.py',
                             ['native@example.com'])
        extension.send_message('send')
        self.assertEqual(extension.await_message('errors'), {
            'exits': 'An unexpected error occurred',
            'too_big': 'Native application tried to send a message of 1048577 bytes, '
                       'which exceeds the limit of 1048576 bytes.',
            'not_json': 'An unexpected error occurred',
            'Not.Installed': 'No such native application Not.Installed',
            'no_program': 'An unexpected error occurred',
            'not_json port': 'An unexpected error occurred',
            'sendNativeMessage': True,
            'connectNative': True,
        })
        extension.unload()

    def test_content_script(self):
        # dubna#380: a content script has the function, which always fails.
        extension = self.load_extension(
            manifest={'permissions': ['nativeMessaging'],
                      'content_scripts': [{'matches': ['http://example.com/*'],
                                           'js': ['content.js']}]},
            files={'content.js': """
                browser.runtime.sendNativeMessage("any", {}).then(
                    () => null, error => error.message).then(promise =>
                  chrome.runtime.sendNativeMessage("any", {}, () =>
                    browser.test.sendMessage(
                      "errors", [promise, chrome.runtime.lastError?.message])));"""})
        extension.startup()
        page = self.open_tab('http://example.com/page')
        self.assertEqual(extension.await_message('errors'),
                         ['An unexpected error occurred'] * 2)
        self.browser.close_target(page)
        extension.unload()


class FirefoxNativeHostsTest(BrowserTest):
    """Who starts a native application registered for Firefox (dubna#362):
    an add-on that its manifest names, signed by AMO or loaded unpacked. An
    unsigned .xpi with the Gecko ID that the manifest names doesn't, since
    anyone can write one, nor does an add-on that it doesn't name, nor a
    Chrome extension. An application registered for Chromium still starts for
    the add-on whose origin it allows."""

    SIGNED = 'native-signed@oganesson.test'
    UNSIGNED = 'native-unsigned@oganesson.test'
    UNPACKED = 'native-unpacked@oganesson.test'
    BOTH = 'native-both@oganesson.test'
    UNNAMED = 'native-unnamed@oganesson.test'
    # Answers with its arguments.
    APP = f'''#!{sys.executable}
import json, struct, sys
message = json.dumps(sys.argv[1:]).encode()
sys.stdout.buffer.write(struct.pack("@I", len(message)) + message)
sys.stdout.buffer.flush()
sys.stdin.read()
'''
    prefs = DEVELOPER_MODE
    debugging_pipe = True

    @classmethod
    def setUpClass(cls):
        cls.server = Server({
            '/': (200, {'Content-Type': 'text/html'}, b'<p>add-ons</p>'),
            '/signed.xpi': (200, {'Content-Type': 'application/x-xpinstall'}, zipped(
                amo_signed(cls.add_on(cls.SIGNED), cls.SIGNED))),
            '/unsigned.xpi': (200, {'Content-Type': 'application/x-xpinstall'}, zipped(
                cls.add_on(cls.UNSIGNED))),
        })
        cls.browser_args = ('--enable-unsafe-extension-debugging', signature_root_arg())
        super().setUpClass()
        cls.program = cls.browser.root / 'app.py'
        cls.program.write_text(cls.APP)
        cls.program.chmod(0o755)
        cls.manifest = register_for_firefox(cls.browser, 'app', cls.program,
                                            [cls.SIGNED, cls.UNSIGNED, cls.UNPACKED])

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.server.stop()

    @staticmethod
    def add_on(gecko_id=None):
        """The files of an add-on, or of a Chrome extension without
        `gecko_id`. Its connect() gives an application's answer, or the error
        that closed the port."""
        manifest = {'manifest_version': 2, 'name': gecko_id or 'Chrome extension',
                    'version': '1', 'permissions': ['nativeMessaging'],
                    'background': {'scripts': ['background.js']}}
        if gecko_id:
            manifest['browser_specific_settings'] = {'gecko': {'id': gecko_id}}
        return {'manifest.json': json.dumps(manifest), 'background.js': '''
            self.connect = name => new Promise(resolve => {
              const port = chrome.runtime.connectNative(name);
              port.onMessage.addListener(message => {
                port.disconnect();
                resolve(message);
              });
              port.onDisconnect.addListener(
                () => resolve(port.error?.message ?? chrome.runtime.lastError?.message));
            });'''}

    def load_unpacked(self, name, files):
        folder = self.browser.root / name
        folder.mkdir()
        for file, content in files.items():
            (folder / file).write_text(content)
        return self.browser.pipe_call('Extensions.loadUnpacked', path=str(folder))['id']

    def install(self, path):
        self.browser.download(self.server.url('/'), path)
        self.browser.accept_install_prompt()

    def connect(self, add_on, name='app'):
        background = self.browser.extension_background(add_on, timeout=30)
        try:
            wait_for(lambda: background.eval('!!self.connect'), what='the background script')
            return background.eval(f'connect({json.dumps(name)})')
        finally:
            background.close()

    def test_signed(self):
        self.install('/signed.xpi')
        add_on = gecko_extension_id(self.SIGNED)
        self.assertEqual(self.connect(add_on), [str(self.manifest), self.SIGNED])
        # The profile keeps that it is signed.
        self.browser.quit()
        self.browser.start()
        self.assertEqual(self.connect(add_on), [str(self.manifest), self.SIGNED])

    def test_unsigned(self):
        self.install('/unsigned.xpi')
        add_on = gecko_extension_id(self.UNSIGNED)
        self.assertEqual(self.connect(add_on), 'No such native application app')
        # Chromium's own registration names this browser's ID of the add-on.
        folder = self.browser.profile / 'NativeMessagingHosts'
        folder.mkdir(exist_ok=True)
        origin = f'chrome-extension://{add_on}/'
        (folder / 'for_chromium.json').write_text(json.dumps({
            'name': 'for_chromium', 'description': 'for Chromium', 'type': 'stdio',
            'path': str(self.program), 'allowed_origins': [origin]}))
        self.assertEqual(self.connect(add_on, 'for_chromium'), [origin])

    def test_unpacked(self):
        add_on = self.load_unpacked('unpacked', self.add_on(self.UNPACKED))
        self.assertEqual(self.connect(add_on), [str(self.manifest), self.UNPACKED])

    def test_registered_for_both(self):
        # Firefox's registration comes first, as the add-on's application
        # expects Firefox's arguments.
        add_on = self.load_unpacked('both', self.add_on(self.BOTH))
        manifest = register_for_firefox(self.browser, 'both', self.program, [self.BOTH])
        folder = self.browser.profile / 'NativeMessagingHosts'
        folder.mkdir(exist_ok=True)
        (folder / 'both.json').write_text(json.dumps({
            'name': 'both', 'description': 'both', 'type': 'stdio', 'path': str(self.program),
            'allowed_origins': [f'chrome-extension://{add_on}/']}))
        self.assertEqual(self.connect(add_on, 'both'), [str(manifest), self.BOTH])

    def test_unnamed(self):
        add_on = self.load_unpacked('unnamed', self.add_on(self.UNNAMED))
        self.assertEqual(self.connect(add_on), 'No such native application app')

    def test_chrome_extension(self):
        add_on = self.load_unpacked('chrome', self.add_on())
        # Not even one whose ID the manifest names.
        register_for_firefox(self.browser, 'names_chrome', self.program, [add_on])
        for name in ('app', 'names_chrome'):
            self.assertEqual(self.connect(add_on, name),
                             'Specified native messaging host not found.')


class FirefoxOptionsPageInTabTest(FirefoxTest):
    """browser_style in options_ui (dubna#150) is for the options page inline
    in the add-ons page, as in Firefox: the same page opened in a tab gets
    no extension.css, though browser_style defaults to true there."""

    def test_options_page_in_tab(self):
        extension = self.load_extension(
            manifest={'options_ui': {'page': 'options.html'}},
            files={'options.html': '<!doctype html><body>Options</body>'})
        extension.startup()
        page = self.open_tab(f'chrome-extension://{extension.id}/options.html')
        try:
            wait_for(lambda: page.eval('document.readyState') == 'complete',
                     what='the options page')
            self.assertEqual(page.eval('getComputedStyle(document.body).display'), 'block')
        finally:
            self.browser.close_target(page)
        extension.unload()


class FirefoxContextMenuShowEventTest(FirefoxTest):
    """browserSettings.contextMenuShowEvent.set (dubna#94), as mouse gesture
    add-ons (Gesturefy, Foxy Gestures) call it: with "mouseup", a right button
    press in a page already open opens no context menu, and its release opens
    it. clear(), and the add-on's removal, give the menu back to the press,
    Chromium's default on Linux. The browser's own gestures are off, as for
    such an add-on, so the press reaches the page when it is made."""
    prefs = {'oganesson': {'mouse_gestures': {}}}
    hosts = ('example.com',)
    routes = {'/page': (200, {'Content-Type': 'text/html'}, CONTEXT_MENU_PAGE)}

    def button(self, action):
        """A real right button press or release ("mousedown", "mouseup") in
        the page, and the page's events once it has the button's own."""
        x, y = self.browser.wait_view('ContentsWebView').center
        self.browser.xdotool('mousemove', str(x), str(y), action, '3')

        # Blink sends contextmenu in the same task as the button's event, so
        # once that is in, so is a contextmenu that comes with it.
        def seen():
            events = self.page.eval('seen')
            return action in events and events
        return wait_for(seen, what=f'the {action} in the page')

    def menu_on_press(self):
        """A right button press opens the context menu."""
        self.page.eval('seen = []')
        self.assertEqual(self.button('mousedown'), ['mousedown', 'contextmenu'])
        head.open_menus(self)
        # The open menu would take the release.
        head.close_context_menu(self)
        self.browser.xdotool('mouseup', '3')

    def test_context_menu_show_event(self):
        self.page = self.open_tab('http://example.com/page')
        self.page.eval('new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))')
        # Left clicks until the page has one, as the gesture tests click
        # first: the first press on a new display never reaches the page,
        # and the checks below count each press.
        contents = self.browser.wait_view('ContentsWebView')

        def clicked():
            self.browser.click_view(contents)
            return self.page.eval('clicked')
        wait_for(clicked, what='a click in the page')
        extension = self.load_extension(
            manifest={'permissions': ['browserSettings']},
            background=JS('''function background() {
              const setting = browser.browserSettings.contextMenuShowEvent;
              browser.test.onMessage.addListener(async (msg, value) => {
                const result = msg == "set" ? await setting.set({value}) : await setting.clear({});
                browser.test.sendMessage(msg, {result: result ?? null, setting: await setting.get({})});
              });
            }'''))
        extension.startup()

        extension.send_message('set', 'mouseup')
        self.assertEqual(extension.await_message('set'), {
            'result': True,
            'setting': {'value': 'mouseup', 'levelOfControl': 'controlled_by_this_extension'}})
        self.assertEqual(self.button('mousedown'), ['mousedown'])
        self.assertEqual(self.browser.menus(), [])
        self.assertEqual(self.button('mouseup'), ['mousedown', 'mouseup', 'contextmenu'])
        head.open_menus(self)
        head.close_context_menu(self)

        extension.send_message('clear')
        self.assertEqual(extension.await_message('clear'), {
            'result': True,
            'setting': {'value': 'mousedown', 'levelOfControl': 'controllable_by_this_extension'}})
        self.menu_on_press()

        # The add-on's removal drops its value.
        extension.send_message('set', 'mouseup')
        self.assertEqual(extension.await_message('set')['setting']['value'], 'mouseup')
        extension.unload()
        self.menu_on_press()


class FirefoxBrowserSettingsNewTabHomeTest(FirefoxBrowserSettingsTest):
    """With the new tab page as the home page, Chromium's default,
    homepageOverride gives Firefox's about:newtab, not chrome://newtab/: that
    is the page of an add-on that overrides the new tab page, so one that
    opens the home page there (New Tab Homepage) opened itself forever."""
    prefs = {**DEVELOPER_MODE, 'homepage_is_newtabpage': True}

    test_browser_settings = None

    def test_new_tab_home_page(self):
        background = self.browser.extension_background(extension_id(self.unpacked))
        try:
            wait_for(lambda: background.eval('self.started === true'), what='the background script')
            home = background.eval(
                'browser.browserSettings.homepageOverride.get({}).then(setting => setting.value)')
        finally:
            background.close()
        self.assertEqual(home, 'about:newtab')



THEME_ADD_ON = {
    'manifest.json': json.dumps({
        'manifest_version': 2,
        'name': 'Firefox theme test add-on',
        'version': '1',
        'browser_specific_settings': {'gecko': {'id': 'firefox-theme@oganesson.test'}},
        'background': {'scripts': ['background.js']},
        # As in Firefox, reading the theme needs no permission.
    }),
    'background.js': '''
        // As Save Screenshot and Playback Speed listen, at startup.
        self.updates = [];
        browser.theme.onUpdated.addListener(info => self.updates.push(info));
        self.started = true;
    ''',
}

# Firefox's colour keys that the theme gives.
THEME_COLORS = {
    'frame', 'frame_inactive', 'tab_background_text', 'tab_background_separator',
    'tab_selected', 'tab_text', 'toolbar', 'toolbar_text', 'toolbar_top_separator', 'icons',
    'toolbar_field', 'toolbar_field_text', 'toolbar_field_border', 'popup', 'popup_text',
    'popup_highlight', 'popup_highlight_text', 'sidebar', 'ntp_background', 'ntp_text',
}


def brightness(color):
    """The brightness, 0 to 1, of a colour as #rrggbb."""
    red, green, blue = (int(color[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


class FirefoxThemeTest(BrowserTest):
    """Firefox's theme API without the theme permission, read-only:
    getCurrent() gives the colours of the browser's theme in Firefox's key names, for the last focused window or a
    given one, and onUpdated fires with the new colours when the browser
    switches from light to dark. Images and properties are null, as in
    Firefox's empty theme."""
    prefs = {**DEVELOPER_MODE, 'browser': {'theme': {'color_scheme2': 1}}}  # Light.

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-theme-'))
        xpi = cls.folder / 'add-on.xpi'
        with zipfile.ZipFile(xpi, 'w') as archive:
            for name, text in THEME_ADD_ON.items():
                archive.writestr(name, text)
        cls.unpacked = unpack_xpi(xpi, cls.folder / 'unpacked')
        cls.browser_args = (f'--load-extension={cls.unpacked}',)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(cls.folder)

    def open_settings(self):
        settings = self.browser.new_tab('chrome://settings/appearance')
        # The new tab starts on about:blank, where chrome://resources doesn't
        # load.
        wait_for(lambda: settings.eval('location.href.startsWith("chrome://settings/")'
                                       ' && document.readyState === "complete"'),
                 what='the settings page')
        return settings

    @staticmethod
    def set_color_scheme(settings, mode):
        """Sets the mode, kLight or kDark, as the settings page's menu does."""
        settings.eval('''(async () => {
            const {browserProxyFactory, ColorSchemeMode} = await import(
                'chrome://resources/cr_components/customize_color_scheme_mode/' +
                'customize_color_scheme_mode.mojom-webui.js');
            browserProxyFactory.getInstance().handler.setColorSchemeMode(
                ColorSchemeMode.%s);
        })()''' % mode)

    def set_dark(self, background, light_toolbar):
        """Switches the browser to dark, and waits for an onUpdated with
        another toolbar colour."""
        settings = self.open_settings()
        try:
            self.set_color_scheme(settings, 'kDark')
            wait_for(lambda: background.eval(
                f'self.updates.some(u => u.theme.colors.toolbar !== {json.dumps(light_toolbar)})'),
                what='theme.onUpdated with the dark theme')
        finally:
            self.browser.close_target(settings)

    def test_theme(self):
        add_on = extension_id(self.unpacked)
        background = self.browser.extension_background(add_on)
        try:
            wait_for(lambda: background.eval('self.started === true'), what='the background script')
            light = background.eval('''(async () => {
                const window = await browser.windows.getLastFocused();
                let error;
                await browser.theme.getCurrent(987654).catch(e => { error = e.message; });
                return {theme: await browser.theme.getCurrent(),
                        window: await browser.theme.getCurrent(window.id), error,
                        update: typeof browser.theme.update, reset: typeof browser.theme.reset,
                        // Throws for a permission this browser doesn't know.
                        permission: await browser.permissions.contains({permissions: ['theme']})};
            })()''')
            self.set_dark(background, light['theme']['colors']['toolbar'])
            dark = background.eval('''(async () => ({
                theme: await browser.theme.getCurrent(), updates: self.updates}))()''')
        finally:
            background.close()

        colors = light['theme']['colors']
        self.assertEqual(set(colors), THEME_COLORS)
        for name, color in colors.items():
            self.assertRegex(color, r'^(#[0-9a-f]{6}|rgba\(\d+, \d+, \d+, [0-9.]+\))$', name)
        self.assertIsNone(light['theme']['images'])
        self.assertIsNone(light['theme']['properties'])
        self.assertEqual(light['window'], light['theme'])
        self.assertIn('987654', light['error'])
        # The permission that theme.update() needs is known, not granted here.
        # FirefoxDataCollectionTest checks that it warns of nothing.
        self.assertFalse(light['permission'])
        self.assertEqual([light['update'], light['reset']], ['undefined', 'undefined'])
        self.assertGreater(brightness(colors['toolbar']), 0.6)
        self.assertLess(brightness(colors['toolbar_text']), 0.4)

        dark_colors = dark['theme']['colors']
        self.assertLess(brightness(dark_colors['toolbar']), 0.4)
        self.assertGreater(brightness(dark_colors['toolbar_text']), 0.6)
        self.assertLess(brightness(dark_colors['frame']), brightness(colors['frame']))
        # The last update carries the new theme, for no window in particular.
        # The session's first notice of the system's theme (a caret blink rate,
        # an accent colour) may give one with the light theme before it.
        self.assertEqual(dark['updates'][-1], {'theme': dark['theme']})
        for update in dark['updates'][:-1]:
            self.assertEqual(update, {'theme': light['theme']})
        self.assertFalse(self.browser.extension_errors(add_on))


class FirefoxThemeIncognitoTest(FirefoxThemeTest):
    """theme.onUpdated with an incognito window focused (dubna#98): an add-on
    that may see it gets the window's colours, which are dark whatever the
    browser's are, as its getCurrent() gives them. One that may not see it gets
    the regular window's."""

    test_theme = None

    def last_update(self, background):
        return background.eval('self.updates.length ? self.updates.at(-1).theme : null')

    def test_incognito(self):
        add_on = extension_id(self.unpacked)
        settings = self.open_settings()
        try:
            for allowed in (False, True):
                with self.subTest(allowed=allowed):
                    self.check_incognito(add_on, settings, allowed)
        finally:
            self.browser.close_target(settings)

    def check_incognito(self, add_on, settings, allowed):
        self.set_color_scheme(settings, 'kLight')
        if allowed:
            page = self.browser.new_tab('chrome://extensions')
            try:
                wait_for(lambda: page.eval('!!chrome.developerPrivate'), what='chrome://extensions')
                page.eval('chrome.developerPrivate.updateExtensionConfiguration('
                          f'{{extensionId: {json.dumps(add_on)}, incognitoAccess: true}})')
            finally:
                self.browser.close_target(page)
        background = self.browser.extension_background(add_on, timeout=30)
        user_window = None
        try:
            wait_for(lambda: background.eval('self.started === true'
                                             ' && browser.extension.isAllowedIncognitoAccess()')
                     == allowed, what='the background script')
            window = background.eval(
                '(async () => (await browser.windows.getLastFocused()).id)()')
            wait_for(lambda: background.eval('''browser.theme.getCurrent()
                .then(theme => theme.colors.toolbar)''') == background.eval(
                    f'browser.theme.getCurrent({window}).then(theme => theme.colors.toolbar)'),
                     what="the regular window's theme")
            if allowed:
                background.eval('browser.windows.create({incognito: true}).then(() => true)')
                wait_for(lambda: background.eval(
                    'browser.windows.getLastFocused().then(window => window.incognito)'),
                    what='the incognito window')
            else:
                # Its own windows.create() is refused: the user opens it.
                before = {target['id'] for target in self.browser.targets()}
                self.browser.key('ctrl+shift+n')
                user_window = wait_for(
                    lambda: next((target['id'] for target in self.browser.targets()
                                  if target['type'] == 'page' and target['id'] not in before), None),
                    what='the incognito window')
            background.eval('self.updates.length = 0')
            self.set_color_scheme(settings, 'kDark')
            regular = f'browser.theme.getCurrent({window})'
            wait_for(lambda: brightness(background.eval(regular)['colors']['toolbar']) < 0.4,
                     what='the dark theme')
            wait_for(lambda: self.last_update(background), what='theme.onUpdated')
            current = background.eval('browser.theme.getCurrent()')
            wait_for(lambda: self.last_update(background) == current,
                     what="onUpdated with getCurrent()'s theme")
            if not allowed:
                self.assertEqual(current, background.eval(regular))
        finally:
            background.eval('''browser.windows.getAll().then(windows => Promise.all(
                windows.filter(w => w.incognito).map(w => browser.windows.remove(w.id))))
                .then(() => true)''')
            background.close()
            if user_window:
                self.browser.close_window(user_window)


THEME_UPDATE_ADD_ON = {
    'manifest.json': json.dumps({
        'manifest_version': 2,
        'name': 'Firefox theme update test add-on',
        'version': '1',
        'browser_specific_settings': {'gecko': {'id': 'firefox-theme-update@oganesson.test'}},
        'background': {'scripts': ['background.js']},
        'permissions': ['theme'],
    }),
    'background.js': 'self.started = true;',
}
# Wider than the window: Firefox shows a frame image once, at the right top.
FRAME_IMAGE_SIZE = 2048
RED_SQUARE = 'data:image/png;base64,' + base64.b64encode(png(FRAME_IMAGE_SIZE)).decode()


def svg_url(*args, **kwargs):
    """svg() as a data: URL."""
    return 'data:image/svg+xml;base64,' + base64.b64encode(svg(*args, **kwargs).encode()).decode()


def frame_pixel(browser):
    """The screen's colour of the frame right of the tabs and the new tab
    button, where a theme's frame image shows."""
    tab = max((v.bounds for v in browser.views('Tab') if v.visible), key=lambda b: b['x'])
    return browser.pixel(tab['x'] + tab['width'] + 200, tab['y'] + tab['height'] // 2)


def view_shows(browser, view, color):
    """Whether the screen has `color`, or one close to it as in the edge of a
    letter, anywhere in `view`."""
    box = view.bounds
    pixels = subprocess.run(
        ['import', '-window', 'root', '-crop',
         f"{box['width']}x{box['height']}+{box['x']}+{box['y']}", '-depth', '8', 'rgb:-'],
        env=browser.env(), capture_output=True, check=True).stdout
    return any(all(abs(a - b) <= 40 for a, b in zip(pixels[i:i + 3], color))
               for i in range(0, len(pixels), 3))


class FirefoxThemeUpdateTest(BrowserTest):
    """theme.update() and theme.reset() of a Firefox add-on: the windows show
    the add-on's colours, dark or light and images, in all windows or one, and the browser's own theme is back after reset(), when the add-on is
    disabled and after a crash."""
    prefs = {**DEVELOPER_MODE, 'browser': {'theme': {'color_scheme2': 1}}}  # Light.

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-theme-update-'))
        for name, text in THEME_UPDATE_ADD_ON.items():
            (cls.folder / name).write_text(text)
        cls.add_on = extension_id(cls.folder)
        cls.browser_args = (f'--load-extension={cls.folder}',)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(cls.folder)

    def background(self):
        page = self.browser.extension_background(self.add_on)
        wait_for(lambda: page.eval('self.started === true'), what='the background script')
        return page

    def call(self, expression):
        """The result of `expression` in the add-on's background."""
        page = self.background()
        try:
            return page.eval(f'(async () => {{ return {expression}; }})()')
        finally:
            page.close()

    def wait_frame(self, page, color):
        wait_for(lambda: head.frame_color(page) == color, what=f'a frame in {color}')

    def toolbar_pixel(self):
        """The toolbar's colour on the screen, at its left edge, before the
        first button."""
        toolbar = self.browser.wait_view('ToolbarView').bounds
        return self.browser.pixel(toolbar['x'] + 1, toolbar['y'] + toolbar['height'] // 2)

    def wait_toolbar(self, color):
        wait_for(lambda: near(self.toolbar_pixel(), color), what=f'the toolbar in rgb{color}')

    def test_update_and_reset(self):
        first = head.colors_page(self.browser)
        own_frame, own_toolbar = head.frame_color(first), self.toolbar_pixel()
        theme = {'colors': {'frame': '#204060', 'toolbar': 'rgb(160, 40, 40)',
                            'tab_background_text': [255, 255, 255], 'bookmark_text': '#fff'}}
        self.call(f'browser.theme.update({json.dumps(theme)})')
        self.wait_frame(first, '#204060')
        self.wait_toolbar((160, 40, 40))
        self.assertEqual(self.call('browser.theme.getCurrent()'),
                         {**theme, 'images': None, 'properties': None})
        # The pages stay light, as nothing says that the theme is dark.
        dark = "matchMedia('(prefers-color-scheme: dark)').matches"
        self.assertFalse(first.eval(dark))

        # One window.
        window = self.call('(await browser.windows.getLastFocused()).id')
        second = head.colors_page(self.browser, new_window=True)
        self.wait_frame(second, '#204060')
        other = self.call('(await browser.windows.getAll()).map(w => w.id)'
                          f'.find(id => id !== {window})')
        self.call(f"browser.theme.update({other}, {{colors: {{frame: '#106010'}},"
                  " properties: {color_scheme: 'dark'}})")
        self.wait_frame(second, '#106010')
        wait_for(lambda: second.eval(dark), what='a dark page')
        self.assertEqual(head.frame_color(first), '#204060')
        self.assertFalse(first.eval(dark))
        self.call(f'browser.theme.reset({other})')
        self.wait_frame(second, '#204060')
        wait_for(lambda: not second.eval(dark), what='a light page')
        self.browser.close_window(second.id)

        self.call('browser.theme.reset()')
        self.wait_frame(first, own_frame)
        self.wait_toolbar(own_toolbar)
        self.assertFalse(self.browser.extension_errors(self.add_on))
        self.browser.close_target(first)

    def test_frame_image(self):
        green_square = svg_url((0, 160, 0), size=FRAME_IMAGE_SIZE)
        for image, color in (RED_SQUARE, (255, 0, 0)), (green_square, (0, 160, 0)):
            self.call(f"browser.theme.update({{images: {{theme_frame: '{image}'}},"
                      " colors: {frame: '#204060', tab_background_text: '#fff'}})")
            try:
                wait_for(lambda: near(frame_pixel(self.browser), color),
                         what=f'the frame image in rgb{color}')
            finally:
                self.call('browser.theme.reset()')

    def test_backgrounds(self):
        green, blue, frame = (0, 160, 0), (0, 0, 160), (32, 64, 96)
        tile = svg_url(blue, size=16)
        small = svg_url(green, size=16)
        large = svg_url(green, size=FRAME_IMAGE_SIZE)
        gradient = {'linear-gradient': 'to right, rgb(0, 160, 0), rgb(0, 160, 0)'}
        cases = (
            ('a tile', {'additional_backgrounds': [tile]},
             {'additional_backgrounds_tiling': ['repeat']}, blue),
            ('one image at the left', {'additional_backgrounds': [tile]},
             {'additional_backgrounds_alignment': ['left top']}, frame),
            ('a tile under a small theme_frame',
             {'theme_frame': small, 'additional_backgrounds': [tile]},
             {'additional_backgrounds_tiling': ['repeat'],
              'additional_backgrounds_alignment': ['left center']}, blue),
            ('a tile under a large theme_frame',
             {'theme_frame': large, 'additional_backgrounds': [tile]},
             {'additional_backgrounds_tiling': ['repeat']}, green),
            ('the first of two images', {'additional_backgrounds': [large, tile]},
             {'additional_backgrounds_tiling': ['repeat', 'repeat']}, green),
            ('a gradient', {'additional_backgrounds': [gradient]}, {}, green),
            ('an image as large as the window', {'additional_backgrounds': [tile]},
             {'additional_backgrounds_size': ['100% 100%']}, blue),
            ('an image that covers the window', {'additional_backgrounds': [tile]},
             {'additional_backgrounds_size': ['cover']}, blue),
            ('a small gradient', {'additional_backgrounds': [gradient]},
             {'additional_backgrounds_size': ['16px 16px']}, frame),
            # Four times as wide as high, so it is as wide as the window.
            ('an SVG with only a viewBox',
             {'theme_frame': svg_url(blue, view_box='0 0 64 16')}, {}, blue),
        )
        for what, images, properties, color in cases:
            theme = {'images': images, 'properties': properties,
                     'colors': {'frame': '#204060', 'tab_background_text': '#fff'}}
            # Another frame first, so that no case sees the last one's.
            self.call("browser.theme.update({colors: {frame: '#c0c000'}})")
            wait_for(lambda: near(frame_pixel(self.browser), (192, 192, 0)), what='a yellow frame')
            self.call(f'browser.theme.update({json.dumps(theme)})')
            try:
                wait_for(lambda: near(frame_pixel(self.browser), color), what=what)
            finally:
                self.call('browser.theme.reset()')

    def test_menu_and_panel_colors(self):
        page = head.colors_page(self.browser)
        panels = ('bubble-background', 'side-panel-content-background')

        def update(**colors):
            theme = {'colors': {'frame': '#204060', 'toolbar': '#304050', **colors}}
            self.call(f'browser.theme.update({json.dumps(theme)})')

        def shows(**colors):
            names = [name.replace('_', '-') for name in colors]
            wait_for(lambda: head.window_colors(page, *names) == list(colors.values()),
                     what=f'{colors}, not {head.window_colors(page, *names)}')

        update()
        shows(frame_active='#204060')
        own_panels = head.window_colors(page, *panels)

        update(popup='#102030', popup_text='#f0e0d0', popup_border='#405060', sidebar='#101010',
               tab_line='#ff0000', tab_loading='#00c000', toolbar_bottom_separator='#3366cc',
               toolbar_field='#ffffff', toolbar_field_text='#000000',
               toolbar_field_focus='#ffffe0', toolbar_field_highlight='#f89919',
               toolbar_field_highlight_text='#9400ff',
               popup_highlight='#8000ff', popup_highlight_text='#ffff00',
               ntp_background='#00008b', ntp_text='#add8e6', ntp_card_background='#000040')
        shows(menu_background='#102030', menu_item_foreground='#f0e0d0', menu_border='#405060',
              app_menu_block_button_background='#102030',
              app_menu_block_button_foreground='#f0e0d0',
              tab_outline='#ff0000', tab_throbber='#00c000',
              toolbar_content_area_separator='#3366cc',
              omnibox_results_background='#ffffe0',
              omnibox_selection_background='#f89919', omnibox_selection_foreground='#9400ff',
              omnibox_results_background_selected='#8000ff',
              omnibox_results_text_selected='#ffff00',
              new_tab_page_background='#00008b', new_tab_page_text='#add8e6',
              new_tab_page_most_visited_foreground='#add8e6',
              new_tab_page_most_visited_tile_background='#000040')
        # The browser is light, so its texts in panels are dark: dark panels
        # would hide them.
        self.assertEqual(head.window_colors(page, *panels), own_panels)

        update(popup='#f0fff0', popup_text='#203020', sidebar='#fff8f0', sidebar_text='#400040')
        shows(menu_background='#f0fff0', menu_item_foreground='#203020',
              bubble_background='#f0fff0', side_panel_content_background='#fff8f0',
              side_panel_card_primary_foreground='#400040')

        update()
        wait_for(lambda: head.window_colors(page, *panels) == own_panels, what="the browser's panels")
        self.call('browser.theme.reset()')
        self.browser.close_target(page)

    def test_field_in_use_and_find_bar(self):
        """The address bar has a text colour, a background and a border of its
        own while it is in use, and the find bar has the theme's colours."""
        white, red = (255, 255, 255), (255, 0, 0)
        dark, green, blue = (48, 0, 48), (0, 255, 0), (0, 0, 255)
        toolbar, toolbar_text = (240, 200, 80), (0, 80, 80)
        # The bookmarks page takes Ctrl+F for its own search field.
        page = self.browser.new_tab('data:text/html,qz')
        page.wait_loaded('the page to search')

        def css(color):
            return '#%02x%02x%02x' % color

        def wait_shows(cls, *colors):
            view = self.browser.wait_view(cls)
            for color in colors:
                wait_for(lambda color=color: view_shows(self.browser, view, color),
                         what=f'{color} in the {cls}')

        def hides(cls, *colors):
            view = self.browser.wait_view(cls)
            for color in colors:
                self.assertFalse(view_shows(self.browser, view, color), f'{color} in the {cls}')

        theme = {'colors': {
            'frame': '#204060', 'toolbar': css(toolbar), 'toolbar_text': css(toolbar_text),
            'toolbar_field': css(white), 'toolbar_field_text': css(red),
            'toolbar_field_focus': css(dark), 'toolbar_field_text_focus': css(green),
            'toolbar_field_border_focus': css(blue)}}
        self.call(f'browser.theme.update({json.dumps(theme)})')
        # The page's own address, in the theme's colours.
        wait_shows('LocationBarView', white, red)
        hides('LocationBarView', dark, green, blue)

        self.browser.key('ctrl+l')
        self.browser.key('End')  # Nothing is selected, so the text has its own colour.
        wait_shows('LocationBarView', dark, green, blue)
        hides('LocationBarView', red)

        self.browser.click_view(self.browser.wait_view('ContentsWebView'))
        wait_shows('LocationBarView', white, red)
        hides('LocationBarView', dark, green, blue)

        self.browser.key('ctrl+f')
        self.browser.key('q', 'z')
        wait_shows('FindBarView', toolbar, toolbar_text, white, red)
        self.browser.key('Escape')

        self.call('browser.theme.reset()')
        self.browser.close_target(page)

    def test_user_theme_after_disable_and_crash(self):
        page = head.colors_page(self.browser)
        own_frame = head.frame_color(page)
        update = "browser.theme.update({colors: {frame: '#204060'}})"
        self.call(update)
        self.wait_frame(page, '#204060')

        extensions = self.browser.new_tab('chrome://extensions')
        extensions.wait_loaded('chrome://extensions')
        extensions.eval(f"chrome.management.setEnabled('{self.add_on}', false)")
        self.wait_frame(page, own_frame)
        extensions.eval(f"chrome.management.setEnabled('{self.add_on}', true)")
        self.browser.close_target(extensions)

        self.call(update)
        self.wait_frame(page, '#204060')
        self.browser.proc.kill()
        self.browser.proc.wait(timeout=30)
        self.browser.start()
        self.background().close()
        page = head.colors_page(self.browser)
        self.assertEqual(head.frame_color(page), own_frame)
        self.browser.close_target(page)


class FirefoxStaticThemeTest(BrowserTest):
    """A Firefox static theme, with Firefox's keys and CSS colours: the
    browser shows its colours, frame image and dark pages, also after a
    restart, theme.update() and reset() of an add-on give way to it again, and
    the settings' button for the default theme ends it."""
    prefs = {**DEVELOPER_MODE, 'browser': {'theme': {'color_scheme2': 1}}}  # Light.

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-static-theme-'))
        theme, updater = cls.folder / 'theme', cls.folder / 'updater'
        theme.mkdir()
        updater.mkdir()
        (theme / 'manifest.json').write_text(json.dumps({
            'manifest_version': 2,
            'name': 'Firefox static theme test',
            'version': '1',
            'browser_specific_settings': {'gecko': {'id': 'static-theme@oganesson.test'}},
            'theme': {
                'images': {'theme_frame': 'frame.png'},
                'colors': {'frame': '#204060', 'tab_background_text': 'white',
                           'toolbar': 'rgba(160, 40, 40, 1)'},
                'properties': {'color_scheme': 'dark'},
            },
        }))
        (theme / 'frame.png').write_bytes(png(FRAME_IMAGE_SIZE))
        for name, text in THEME_UPDATE_ADD_ON.items():
            (updater / name).write_text(text)
        cls.updater = extension_id(updater)
        cls.browser_args = (f'--load-extension={theme},{updater}',)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(cls.folder)

    def check_theme(self):
        """The browser shows the theme. Returns the page that read it."""
        page = head.colors_page(self.browser)
        wait_for(lambda: head.frame_color(page) == '#204060', what="the theme's frame")
        wait_for(lambda: page.eval("matchMedia('(prefers-color-scheme: dark)').matches"),
                 what='a dark page')
        toolbar = self.browser.wait_view('ToolbarView').bounds
        x, y = toolbar['x'] + 1, toolbar['y'] + toolbar['height'] // 2
        wait_for(lambda: near(self.browser.pixel(x, y), (160, 40, 40)), what='the toolbar')
        wait_for(lambda: near(frame_pixel(self.browser), (255, 0, 0)), what='the frame image')
        return page

    def test_static_theme(self):
        self.check_theme()
        self.browser.quit()
        self.browser.start()
        page = self.check_theme()

        background = self.browser.extension_background(self.updater)
        try:
            wait_for(lambda: background.eval('self.started === true'), what='the background script')
            current = background.eval('browser.theme.getCurrent()')
            background.eval("browser.theme.update({colors: {frame: '#106010'}})")
            wait_for(lambda: head.frame_color(page) == '#106010', what="the add-on's frame")
            background.eval('browser.theme.reset()')
            wait_for(lambda: head.frame_color(page) == '#204060', what="the theme's frame again")
            self.assertEqual(background.eval('browser.theme.getCurrent()'), current)
        finally:
            background.close()
        self.assertEqual(current['colors'], {'frame': '#204060', 'tab_background_text': 'white',
                                             'toolbar': 'rgba(160, 40, 40, 1)'})
        self.assertRegex(current['images']['theme_frame'],
                         '^chrome-extension://[a-p]{32}/frame.png$')
        self.assertEqual(current['properties'], {'color_scheme': 'dark'})

        settings = self.browser.new_tab('chrome://settings/appearance')
        settings.wait_loaded('chrome://settings/appearance')
        settings.eval("chrome.send('useDefaultTheme')")
        self.browser.close_target(settings)
        wait_for(lambda: head.frame_color(page) != '#204060', what="the browser's own theme")


class FirefoxTranslucentThemeTest(FirefoxTest):
    """A theme's images behind its translucent toolbars and selected tab
    (oganesson#311), at the place that they have in the window."""

    prefs = {'browser': {'theme': {'color_scheme2': 1}}}  # Light.
    # At the right top of the window, as Firefox puts it. The red of a pixel is
    # how far down it is, and the green an eighth of how far from the right.
    IMAGE = """<svg xmlns="http://www.w3.org/2000/svg" width="2048" height="2048">
      <linearGradient id="down" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="0" y2="255">
        <stop stop-color="#000"/><stop offset="1" stop-color="#f00"/></linearGradient>
      <linearGradient id="left" gradientUnits="userSpaceOnUse" x1="2048" y1="0" x2="8" y2="0">
        <stop stop-color="#000"/><stop offset="1" stop-color="#0f0"/></linearGradient>
      <rect width="2048" height="2048" fill="url(#down)"/>
      <rect width="2048" height="2048" fill="url(#left)" style="mix-blend-mode: screen"/>
    </svg>"""
    COLORS = {'frame': '#204060', 'tab_background_text': '#fff', 'toolbar': 'rgba(0, 0, 255, 0.5)',
              'toolbar_text': '#fff', 'tab_selected': 'transparent', 'tab_text': '#fff'}

    def spots(self):
        """A place without text or icons in each part of the window: a point on
        the screen, and the part's own blue over the image, from 0 to 1."""
        tab = self.browser.wait_view('Tab').bounds
        toolbar = self.browser.wait_view('ToolbarView').bounds
        bookmarks = self.browser.wait_view('BookmarkBarView').bounds
        return {
            'tab': ((tab['x'] + tab['width'] // 2, tab['y'] + tab['height'] - 5), 0),
            'toolbar': ((toolbar['x'] + 1, toolbar['y'] + toolbar['height'] // 2), 0.5),
            'bookmarks': ((bookmarks['x'] + bookmarks['width'] - 20,
                           bookmarks['y'] + bookmarks['height'] // 2), 0.5)}

    def wait_images(self, what):
        def wrong():
            window = self.browser.wait_view('BrowserView').bounds
            found = {}
            for part, ((x, y), own) in self.spots().items():
                red = y - window['y']
                green = (window['x'] + window['width'] - x) / 8
                expected = (red * (1 - own), green * (1 - own), 255 * own)
                color = self.browser.pixel(x, y)
                if not near(color, expected):
                    found[part] = (color, expected)
            return found
        try:
            wait_for(lambda: not wrong())
        except AssertionError:
            raise AssertionError(f'{what}: {wrong()}') from None

    def resize(self, page, **bounds):
        window_id = head.window_of(self, page)
        self.browser.browser_call('Browser.setWindowBounds', windowId=window_id,
                                  bounds={'windowState': 'normal'})
        self.browser.browser_call('Browser.setWindowBounds', windowId=window_id, bounds=bounds)

    def check_window(self, page):
        self.wait_images('the theme')
        self.resize(page, width=900, height=600)
        self.wait_images('a smaller window')
        self.resize(page, width=1200, height=700)
        self.wait_images('a larger window')

    def test_images(self):
        head.toggle_bookmarks_toolbar(self)
        tabs = [target for target in self.browser.targets() if target['type'] == 'page']
        page = Page(tabs[0])
        theme = {'images': {'theme_frame': 'image.svg'}, 'colors': self.COLORS}
        static = self.load_extension(manifest={'theme': theme}, files={'image.svg': self.IMAGE})
        static.startup()
        self.check_window(page)

        url = 'data:image/svg+xml;base64,' + base64.b64encode(self.IMAGE.encode()).decode()
        dynamic = self.load_extension(
            manifest={'permissions': ['theme']},
            background=JS("""theme => browser.test.onMessage.addListener(async colors => {
              await browser.theme.update({...theme, colors});
              browser.test.sendMessage("updated");
            })""", json.dumps({'images': {'theme_frame': url}})))
        dynamic.startup()
        static.unload()

        def update(colors):
            dynamic.send_message(colors)
            dynamic.await_message('updated')
        update(self.COLORS)
        self.check_window(page)

        # Without the theme's own text colours, the plain colour over the frame's.
        update({name: color for name, color in self.COLORS.items()
                if name not in ('tab_background_text', 'toolbar_text', 'tab_text')})
        x, y = self.spots()['toolbar'][0]
        wait_for(lambda: near(self.browser.pixel(x, y), (16, 32, 175)), what='the plain toolbar')
        dynamic.unload()


class FirefoxDarkThemeTest(BrowserTest):
    """A static theme's `dark_theme` shows in its place while the browser is
    dark, changes with it, and theme.getCurrent() keeps giving `theme`."""
    prefs = {**DEVELOPER_MODE, 'browser': {'theme': {'color_scheme2': 1}}}  # Light.

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-dark-theme-'))
        theme, reader = cls.folder / 'theme', cls.folder / 'reader'
        theme.mkdir()
        reader.mkdir()
        (theme / 'manifest.json').write_text(json.dumps({
            'manifest_version': 2,
            'name': 'Firefox dark theme test',
            'version': '1',
            'browser_specific_settings': {'gecko': {'id': 'dark-theme@oganesson.test'}},
            'theme': {'colors': {'frame': '#a0c0e0'}},
            'dark_theme': {'colors': {'frame': '#204060'}, 'images': {'theme_frame': 'dark.png'}},
        }))
        (theme / 'dark.png').write_bytes(png(FRAME_IMAGE_SIZE))
        for name, text in THEME_UPDATE_ADD_ON.items():
            (reader / name).write_text(text)
        cls.reader = extension_id(reader)
        cls.browser_args = (f'--load-extension={theme},{reader}',)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(cls.folder)

    def set_mode(self, mode):
        """The mode of the browser: 1 is light and 2 dark."""
        settings = self.browser.new_tab('chrome://settings/appearance')
        page = f"({FIND})('settings-appearance-page')"
        wait_for(lambda: settings.eval(f'!!{page}'), what='the appearance page')
        settings.eval(f'{page}.colorSchemeModeBrowserProxy_.handler.setColorSchemeMode({mode})')
        self.browser.close_target(settings)

    def current(self):
        background = self.browser.extension_background(self.reader)
        try:
            wait_for(lambda: background.eval('self.started === true'), what='the background script')
            return background.eval('browser.theme.getCurrent()')
        finally:
            background.close()

    def test_dark_theme(self):
        page = head.colors_page(self.browser)
        light = {'colors': {'frame': '#a0c0e0'}, 'images': None, 'properties': None}
        wait_for(lambda: head.frame_color(page) == '#a0c0e0', what='the theme')
        self.assertEqual(self.current(), light)

        self.set_mode(2)
        wait_for(lambda: head.frame_color(page) == '#204060', what='the dark theme')
        wait_for(lambda: near(frame_pixel(self.browser), (255, 0, 0)), what="the dark theme's image")
        self.assertEqual(self.current(), light)

        self.browser.quit()
        self.browser.start()
        page = head.colors_page(self.browser)
        wait_for(lambda: head.frame_color(page) == '#204060', what='the dark theme after a restart')

        self.set_mode(1)
        wait_for(lambda: head.frame_color(page) == '#a0c0e0', what='the theme again')
        wait_for(lambda: near(frame_pixel(self.browser), (160, 192, 224)), what='no image')


BADGE_TEXT_COLOR_ADD_ON = {
    'manifest.json': json.dumps({
        'manifest_version': 2,
        'name': 'Firefox badge text colour test add-on',
        'version': '1',
        'browser_specific_settings': {'gecko': {'id': 'firefox-badge-text-color@oganesson.test'}},
        'background': {'scripts': ['background.js']},
        'browser_action': {'default_title': 'Badge'},
    }),
    # As Mino and Ahrefs do when they start.
    'background.js': '''
        browser.browserAction.setBadgeText({text: "3"});
        browser.browserAction.setBadgeTextColor({color: "#ffffff"});
        self.started = true;
    ''',
}


class FirefoxBadgeTextColorTest(BrowserTest):
    """A Manifest V2 add-on sets and reads its badge's text colour, for every
    tab and for one, and reads whether its button is on the toolbar: Firefox's
    browserAction has the functions that Chromium gives only to action."""

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-badge-'))
        xpi = cls.folder / 'add-on.xpi'
        with zipfile.ZipFile(xpi, 'w') as archive:
            for name, text in BADGE_TEXT_COLOR_ADD_ON.items():
                archive.writestr(name, text)
        cls.unpacked = unpack_xpi(xpi, cls.folder / 'unpacked')
        cls.browser_args = (f'--load-extension={cls.unpacked}',)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(cls.folder)

    def test_badge_text_color(self):
        add_on = extension_id(self.unpacked)
        background = self.browser.extension_background(add_on)
        try:
            wait_for(lambda: background.eval('self.started === true'), what='the background script')
            result = background.eval('''(async () => {
                const [tab] = await browser.tabs.query({active: true, lastFocusedWindow: true});
                const all = await browser.browserAction.getBadgeTextColor({});
                await browser.browserAction.setBadgeTextColor({color: [0, 0, 255, 255], tabId: tab.id});
                const still = await browser.browserAction.getBadgeTextColor({});
                await browser.browserAction.setBadgeTextColor({color: [0, 0, 0, 0]});
                return {all, tab: await browser.browserAction.getBadgeTextColor({tabId: tab.id}),
                        still, transparent: await browser.browserAction.getBadgeTextColor({}),
                        settings: await browser.browserAction.getUserSettings()};
            })()''')
        finally:
            background.close()
        self.assertEqual(result['all'], [255, 255, 255, 255])
        self.assertEqual(result['tab'], [0, 0, 255, 255])
        self.assertEqual(result['still'], [255, 255, 255, 255])
        # Chromium refuses a transparent colour; Firefox takes it.
        self.assertEqual(result['transparent'], [0, 0, 0, 0])
        # An unpacked add-on starts off the toolbar, in its menu.
        self.assertEqual(result['settings'], {'isOnToolbar': False})
        self.assertFalse(self.browser.extension_errors(add_on))


PEER_CONNECTION_ADD_ON = {
    'manifest.json': json.dumps({
        'manifest_version': 2,
        'name': 'Firefox peerConnectionEnabled test add-on',
        'version': '1',
        'browser_specific_settings': {'gecko': {'id': 'firefox-peer-connection@oganesson.test'}},
        'background': {'scripts': ['background.js']},
        'permissions': ['privacy'],
    }),
    'background.js': '''
        // As Happy Bonobo Disable WebRTC does, at startup.
        (async () => {
            try {
                self.setResult = await browser.privacy.network.peerConnectionEnabled.set({value: false});
            } catch (error) {
                self.error = error.message;
            }
            self.started = true;
        })();
    ''',
}


class FirefoxPeerConnectionTest(BrowserTest):
    """Firefox's privacy.network.peerConnectionEnabled (dubna#203): while an
    add-on has it off, pages load without RTCPeerConnection, also in frames
    that a page adds, and in private windows. clear() and turning the add-on
    off bring it back. Only a page that was open keeps what it had."""

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-peer-connection-'))
        xpi = cls.folder / 'add-on.xpi'
        with zipfile.ZipFile(xpi, 'w') as archive:
            for name, text in PEER_CONNECTION_ADD_ON.items():
                archive.writestr(name, text)
        cls.unpacked = unpack_xpi(xpi, cls.folder / 'unpacked')
        cls.browser_args = (f'--load-extension={cls.unpacked}',)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(cls.folder)

    # In the page, in a frame that it has just added, before that loads
    # anything, and under WebKit's old name.
    IN_PAGE = '''(() => {
        const frame = document.body.appendChild(document.createElement("iframe"));
        return [window, frame.contentWindow].map(
            w => [typeof w.RTCPeerConnection, typeof w.webkitRTCPeerConnection]);
    })()'''
    ON = [['function', 'function']] * 2
    OFF = [['undefined', 'undefined']] * 2

    def in_new_page(self):
        page = self.browser.new_tab('data:text/html,<body>page')
        try:
            wait_for(lambda: page.eval('document.body?.textContent') == 'page', what='the page')
            return page.eval(self.IN_PAGE)
        finally:
            self.browser.close_target(page)

    def test_peer_connection_enabled(self):
        add_on = extension_id(self.unpacked)
        call = '''(async () => {
            const setting = browser.privacy.network.peerConnectionEnabled;
            return {result: await setting.%s, get: await setting.get({})};
        })()'''
        on = {'value': True, 'levelOfControl': 'controllable_by_this_extension'}
        off = {'value': False, 'levelOfControl': 'controlled_by_this_extension'}
        background = self.browser.extension_background(add_on)
        try:
            wait_for(lambda: background.eval('self.started === true'), what='the background script')
            self.assertEqual(background.eval('[self.error ?? null, self.setResult]'), [None, True])
            self.assertEqual(background.eval(call % 'get({})')['get'], off)
            self.assertEqual(self.in_new_page(), self.OFF)

            open_page = self.browser.new_tab('data:text/html,<body>page')
            try:
                self.assertEqual(background.eval(call % 'clear({})'), {'result': True, 'get': on})
                wait_for(lambda: self.in_new_page() == self.ON, what='WebRTC in new pages')
                self.assertEqual(open_page.eval('typeof RTCPeerConnection'), 'undefined')
            finally:
                self.browser.close_target(open_page)

            self.assertEqual(background.eval(call % 'set({value: false})'),
                             {'result': True, 'get': off})
            wait_for(lambda: self.in_new_page() == self.OFF, what='no WebRTC in new pages')
        finally:
            background.close()
        self.assertFalse(self.browser.extension_errors(add_on))

        page = self.browser.new_tab('chrome://extensions')
        try:
            wait_for(lambda: page.eval('!!chrome.developerPrivate'), what='chrome://extensions')
            page.eval(f'chrome.management.setEnabled({json.dumps(add_on)}, false)')
            wait_for(lambda: self.in_new_page() == self.ON, what='WebRTC without the add-on')
        finally:
            page.eval(f'chrome.management.setEnabled({json.dumps(add_on)}, true)')
            self.browser.close_target(page)


class FirefoxPrivacySettingsTest(FirefoxTest):
    """Firefox's other privacy settings (dubna#204): an add-on's cookieConfig
    changes this browser's cookie settings until its clear() or removal, and
    the settings that Firefox or this browser doesn't let an add-on change
    are read-only, with the value that describes this browser."""
    routes = {'/page': (200, {'Content-Type': 'text/html'}, b'<!doctype html><title>Page</title>')}
    BACKGROUND = JS("""function background() {
      const changes = [];
      browser.privacy.websites.cookieConfig.onChange.addListener(
        details => changes.push(details));
      browser.test.onMessage.addListener(async (method, name, value) => {
        if (method == "changes") {
          browser.test.sendMessage(method, changes.splice(0));
          return;
        }
        const setting = name.split(".").reduce((object, key) => object[key], browser.privacy);
        const result = await setting[method](method == "set" ? {value} : {})
          .catch(error => error.message);
        browser.test.sendMessage(method, result);
      });
    }""")

    def setUp(self):
        super().setUp()
        self.extension = self.load_extension(manifest={'permissions': ['privacy']},
                                             background=self.BACKGROUND)
        self.extension.startup()

    def call(self, method, *args):
        self.extension.send_message(method, *args)
        return self.extension.await_message(method)

    def cookie(self):
        """What a page keeps of a cookie that it sets."""
        page = self.browser.new_tab(self.server.url('/page'))
        try:
            wait_for(lambda: title(page) == 'Page', what='the page')
            return page.eval("document.cookie = 'kept=1', document.cookie")
        finally:
            self.browser.close_target(page)

    def third_party_mode(self):
        return self.browser.profile_prefs()['profile']['cookie_controls_mode']['value']

    def test_cookie_config(self):
        def config(behavior, level):
            return {'value': {'behavior': behavior, 'nonPersistentCookies': False},
                    'levelOfControl': level}

        name = 'websites.cookieConfig'
        user = config('reject_third_party', 'controllable_by_this_extension')
        self.assertEqual(self.call('get', name), user)
        self.assertEqual(self.cookie(), 'kept=1')
        # Chromium's modes: 0 allows third-party cookies, 1 blocks them. The
        # last two block only some of them in Firefox.
        for behavior, mode, cookie in (('allow_all', 0, 'kept=1'), ('reject_all', 1, ''),
                                       ('allow_visited', 1, 'kept=1'),
                                       ('reject_trackers', 1, 'kept=1')):
            self.assertIs(self.call('set', name, {'behavior': behavior}), True)
            now = config(behavior, 'controlled_by_this_extension')
            # One event a set(), though it is up to three prefs.
            self.assertEqual(wait_for(lambda: self.call('changes'), what='onChange'), [now])
            self.assertEqual(self.call('get', name), now)
            self.assertEqual(self.third_party_mode(), mode)
            self.assertEqual(self.cookie(), cookie)
        # As in Firefox, a set() that changes nothing fires onChange too.
        self.assertIs(self.call('set', name, {'behavior': behavior}), True)
        self.assertEqual(wait_for(lambda: self.call('changes'), what='onChange'), [now])
        self.assertIs(self.call('clear', name), True)
        self.assertEqual(self.call('get', name), user)

        self.assertIs(self.call('set', name, {'behavior': 'reject_all'}), True)
        self.extension.unload()
        self.assertEqual(self.cookie(), 'kept=1')

    def test_read_only(self):
        for name, value in (('network.globalPrivacyControl', False),
                            # Chromium warns before HTTP in private windows.
                            ('network.httpsOnlyMode', 'private_browsing'),
                            ('websites.firstPartyIsolate', False),
                            ('websites.resistFingerprinting', False),
                            ('websites.trackingProtectionMode', 'never')):
            expected = {'value': value, 'levelOfControl': 'not_controllable'}
            self.assertEqual(self.call('get', name), expected)
            other = {'never': 'always', 'private_browsing': 'never', False: True}[value]
            self.assertIs(self.call('set', name, other), False)
            self.assertIs(self.call('clear', name), False)
            self.assertEqual(self.call('get', name), expected)
        for method in ('get', 'set', 'clear'):
            self.assertEqual(self.call(method, 'network.tlsVersionRestriction', {}),
                             'tlsVersionRestriction can be set by privileged extensions only.')
        # The user's changes in Settings.
        head_containers.set_pref(self, 'helium.global_privacy_control', True)
        self.assertIs(self.call('get', 'network.globalPrivacyControl')['value'], True)
        head_containers.set_pref(self, 'https_only_mode_enabled', True)
        self.assertEqual(self.call('get', 'network.httpsOnlyMode')['value'], 'always')
        self.extension.unload()


WEBRTC_PROXY_ONLY_ADD_ON = {
    'manifest.json': json.dumps({
        'manifest_version': 2,
        'name': 'Firefox webRTCIPHandlingPolicy test add-on',
        'version': '1',
        'browser_specific_settings': {'gecko': {'id': 'firefox-webrtc-proxy-only@oganesson.test'}},
        'background': {'scripts': ['background.js']},
        'permissions': ['privacy'],
    }),
    'background.js': 'self.started = true;',
}

# The ICE candidates a new peer connection in the page gathers, with no
# STUN or TURN server: only the host's own addresses can come.
GATHER_CANDIDATES = '''(async () => {
    const pc = new RTCPeerConnection();
    pc.createDataChannel("x");
    const found = [];
    pc.onicecandidate = event => event.candidate?.candidate && found.push(event.candidate.candidate);
    const done = new Promise(resolve => {
        pc.onicegatheringstatechange = () => pc.iceGatheringState === "complete" && resolve();
        setTimeout(resolve, 10000);
    });
    await pc.setLocalDescription(await pc.createOffer());
    await done;
    pc.close();
    return found;
})()'''


class FirefoxWebRtcProxyOnlyTest(BrowserTest):
    """Firefox's webRTCIPHandlingPolicy proxy_only (zakius/dubna#202): get()
    gives it back, and a page without a proxy gathers no candidate at all,
    where Chromium's default policy, which an unknown value falls back to,
    gathers the host candidates. Without a STUN server this doesn't tell
    disable_non_proxied_udp from default_public_interface_only, which a profile
    may have from the privacy opt-in, so the add-on sets "default" first."""

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-webrtc-'))
        xpi = cls.folder / 'add-on.xpi'
        with zipfile.ZipFile(xpi, 'w') as archive:
            for name, text in WEBRTC_PROXY_ONLY_ADD_ON.items():
                archive.writestr(name, text)
        cls.unpacked = unpack_xpi(xpi, cls.folder / 'unpacked')
        cls.browser_args = (f'--load-extension={cls.unpacked}',)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(cls.folder)

    def candidates(self):
        page = self.browser.new_tab('about:blank')
        try:
            return page.eval(GATHER_CANDIDATES)
        finally:
            self.browser.close_target(page)

    def set_policy(self, value):
        """The add-on sets the policy, and gives get()'s value back."""
        background = self.browser.extension_background(extension_id(self.unpacked))
        try:
            wait_for(lambda: background.eval('self.started === true'), what='the background script')
            return background.eval(f'''(async () => {{
                const setting = browser.privacy.network.webRTCIPHandlingPolicy;
                await setting.set({{value: {json.dumps(value)}}});
                return (await setting.get({{}})).value;
            }})()''')
        finally:
            background.close()

    def test_proxy_only(self):
        self.assertEqual(self.set_policy('default'), 'default')
        self.assertTrue(self.candidates(), 'the default policy gathers host candidates')
        self.assertEqual(self.set_policy('proxy_only'), 'proxy_only')
        self.assertEqual(self.candidates(), [])


CONTENT_SCRIPTS_ADD_ON = {
    'manifest.json': json.dumps({
        'manifest_version': 2,
        'name': 'Firefox contentScripts test add-on',
        'version': '1',
        'browser_specific_settings': {'gecko': {'id': 'firefox-content-scripts@oganesson.test'}},
        'background': {'scripts': ['background.js']},
        'permissions': ['scripting', 'http://127.0.0.1/*'],
    }),
    'background.js': 'self.started = true;',
    'content.js': 'document.documentElement.dataset.file = "yes";',
    'scripting.js': 'document.documentElement.dataset.scripting = "yes";',
    # A page in a folder: its files are relative to it, as in Firefox.
    'pages/page.html': '<!doctype html><title>Firefox contentScripts test page</title>',
    'pages/mark.js': 'document.documentElement.dataset.page = "yes";',
}

# What a page shows of each script: its marks, and the colour the CSS gives.
MARKS = '''({file: document.documentElement.dataset.file ?? null,
            code: document.documentElement.dataset.code ?? null,
            main: window.mainWorld ?? null,
            page: document.documentElement.dataset.page ?? null,
            color: getComputedStyle(document.body).color})'''
NO_MARKS = {'file': None, 'code': None, 'main': None, 'page': None, 'color': 'rgb(0, 0, 0)'}


class FirefoxContentScriptsTest(BrowserTest):
    """Firefox's contentScripts.register(): files (relative to the page that
    registers them) and code, JavaScript and CSS, in the isolated and the main
    world, until the object it resolves to is unregistered, or the page that
    registered them closes. The scripting API neither lists nor removes them,
    and updates its own scripts next to them."""

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-content-scripts-'))
        xpi = cls.folder / 'add-on.xpi'
        with zipfile.ZipFile(xpi, 'w') as archive:
            for name, text in CONTENT_SCRIPTS_ADD_ON.items():
                archive.writestr(name, text)
        cls.unpacked = unpack_xpi(xpi, cls.folder / 'unpacked')
        page = (200, {'Content-Type': 'text/html'}, b'<!doctype html><body>page')
        cls.server = Server({'/page': page, '/excluded': page})
        cls.browser_args = (f'--load-extension={cls.unpacked}',)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.server.stop()
        shutil.rmtree(cls.folder)

    def marks(self, path):
        """Loads `path` in a new tab and returns its marks."""
        tab = self.browser.new_tab(self.server.url(path))
        try:
            wait_for(lambda: tab.eval(f"location.pathname == '{path}' && "
                                      "document.readyState == 'complete'"), what=path)
            return tab.eval(MARKS)
        finally:
            self.browser.close_target(tab)

    def test_register_and_unregister(self):
        add_on = extension_id(self.unpacked)
        background = self.browser.extension_background(add_on)
        try:
            wait_for(lambda: background.eval('self.started === true'), what='the background script')
            result = background.eval('''(async () => {
                self.isolated = await browser.contentScripts.register({
                    matches: ['http://127.0.0.1/*'], excludeMatches: ['http://127.0.0.1/excluded'],
                    js: [{file: 'content.js'},
                         {code: 'document.documentElement.dataset.code = "yes";'}],
                    css: [{code: 'body { color: rgb(0, 128, 0); }'}], runAt: 'document_start'});
                self.main = await browser.contentScripts.register({
                    matches: ['http://127.0.0.1/*'], js: [{code: 'window.mainWorld = "yes";'}],
                    world: 'MAIN'});
                await browser.scripting.registerContentScripts([{
                    id: 'scripting', matches: ['http://127.0.0.1/*'], js: ['scripting.js']}]);
                // It describes every script it has, contentScripts' code too.
                await browser.scripting.updateContentScripts([{
                    id: 'scripting', runAt: 'document_end'}]);
                const listed = (await browser.scripting.getRegisteredContentScripts())
                    .map(script => script.id);
                // Without IDs: all of the scripting API's, none of contentScripts'.
                await browser.scripting.unregisterContentScripts();
                // Firefox's error for a container that doesn't exist.
                const container = await browser.contentScripts.register({
                    matches: ['http://127.0.0.1/*'], js: [{code: 'self.container = true;'}],
                    cookieStoreId: 'firefox-container-99'}).then(() => null, error => error.message);
                return {unregister: typeof self.isolated.unregister, listed, container,
                        left: (await browser.scripting.getRegisteredContentScripts()).length};
            })()''')
            self.assertEqual(result, {'unregister': 'function', 'listed': ['scripting'],
                                      'container': 'Invalid cookieStoreId', 'left': 0})
            self.assertEqual(self.marks('/page'), {**NO_MARKS, 'file': 'yes', 'code': 'yes',
                                                   'main': 'yes', 'color': 'rgb(0, 128, 0)'})
            self.assertEqual(self.marks('/excluded'), {**NO_MARKS, 'main': 'yes'})
            result = background.eval('''(async () => {
                await self.isolated.unregister();
                await self.main.unregister();
                return await self.isolated.unregister().then(() => null, error => error.message);
            })()''')
            # Firefox's message for an object unregistered twice.
            self.assertEqual(result, 'Content script already unregistered')
            self.assertEqual(self.marks('/page'), NO_MARKS)
        finally:
            background.close()
        self.assertFalse(self.browser.extension_errors(add_on))

    def test_closed_page_unregisters(self):
        add_on = extension_id(self.unpacked)
        page = self.browser.new_tab(f'chrome-extension://{add_on}/pages/page.html')
        try:
            # A new tab starts on about:blank: wait for the page itself.
            wait_for(lambda: page.eval("location.pathname == '/pages/page.html' && "
                                       "document.readyState == 'complete'"), what='the add-on page')
            # pages/mark.js: the file is relative to the page.
            page.eval('''browser.contentScripts.register({
                matches: ['http://127.0.0.1/*'], js: [{file: 'mark.js'}]}).then(() => true)''')
            self.assertEqual(self.marks('/page'), {**NO_MARKS, 'page': 'yes'})
        finally:
            self.browser.close_target(page)
        # Firefox unregisters a page's scripts when the page closes.
        wait_for(lambda: self.marks('/page') == NO_MARKS, what='the scripts to go with the page')
        self.assertFalse(self.browser.extension_errors(add_on))


USER_SCRIPTS_ADD_ON = {
    'manifest.json': json.dumps({
        'manifest_version': 2,
        'name': 'Firefox userScripts test add-on',
        'version': '1',
        'browser_specific_settings': {'gecko': {'id': 'firefox-user-scripts@oganesson.test'}},
        'background': {'scripts': ['background.js']},
        'permissions': ['storage', 'http://127.0.0.1/*'],
        'user_scripts': {'api_script': 'api.js'},
    }),
    'background.js': 'self.started = true;',
    # As Tampermonkey's: page.js hands its function over through a setter on
    # its global, and gets an object of functions back.
    'api.js': """
        browser.userScripts.onBeforeScript.addListener(script => {
            const {global, metadata} = script;
            const evaluate = global.eval;
            Object.defineProperty(global, 'pagejs', {
                configurable: true,
                set: script.export(run => {
                    delete global.pagejs;
                    run(script.export(Object.assign(Object.create(null), {
                        unsafeWindow: global,
                        name: metadata.name,
                        source: `${run}`,
                        getURL: path => browser.runtime.getURL(path),
                        later(callback, node) {
                            browser.storage.local.get({stored: 1}).then(
                                value => callback(script.export(value), node));
                        },
                        // Not strict, so its caller property would name it.
                        callNow: callback => callback(),
                        kind: value => Object.prototype.toString.call(value),
                        keys: value => Object.keys(value).join(),
                        isGlobal: value => value === global,
                    })));
                    evaluate('document.documentElement.dataset.evaluated = "yes"');
                }),
            });
            script.defineGlobals({add: (a, b) => a + b});
        });
    """,
    'page.js': """
        pagejs = api => {
            const result = {
                unsafeWindow: api.unsafeWindow === globalThis && window !== globalThis &&
                    api.isGlobal(globalThis) && !api.isGlobal(window),
                name: api.name,
                source: api.source.startsWith('api =>'),
                url: api.getURL('x'),
                sum: add(1, 2),
                handedOver: typeof pagejs,
                // Neither the add-on's APIs nor the page's globals, also not
                // through a function that the api_script gave.
                browser: typeof browser,
                escaped: [add, api.getURL, api.later].map(
                    f => f.constructor('return typeof browser')()),
                page: typeof pageGlobal,
                // Also not through the page of a frame of the same origin.
                caller: (() => {
                    const frame = document.createElement('iframe');
                    document.documentElement.append(frame);
                    const caller = api.callNow(frame.contentWindow.Function(
                        'return arguments.callee.caller'));
                    frame.remove();
                    return caller === null;
                })(),
                blob: api.kind(new Blob(['x'])),
                keys: api.keys(Object.assign(function() {}, {own: 1})),
            };
            api.later((value, node) => {
                document.documentElement.dataset.result = JSON.stringify({
                    ...result, stored: value.stored, node: node === document.documentElement});
            }, document.documentElement);
        };
    """,
}


class FirefoxUserScriptsTest(BrowserTest):
    """Firefox's Manifest V2 userScripts.register() and the user_scripts key's
    api_script, as Tampermonkey uses them: the user script runs in a world of
    its own, without the add-on's APIs, and calls what the api_script gave
    it, until the object that register() resolves to is unregistered."""

    debugging_pipe = True

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-user-scripts-'))
        xpi = cls.folder / 'add-on.xpi'
        with zipfile.ZipFile(xpi, 'w') as archive:
            for name, text in USER_SCRIPTS_ADD_ON.items():
                archive.writestr(name, text)
        cls.unpacked = unpack_xpi(xpi, cls.folder / 'unpacked')
        cls.server = Server({'/page': (200, {'Content-Type': 'text/html'},
                                       b'<!doctype html><body><script>pageGlobal = 1</script>page')})
        cls.browser_args = (f'--load-extension={cls.unpacked}',
                            '--enable-unsafe-extension-debugging')
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.server.stop()
        shutil.rmtree(cls.folder)

    def test_api_script_and_unregister(self):
        add_on = extension_id(self.unpacked)
        background = self.browser.extension_background(add_on)
        try:
            wait_for(lambda: background.eval('self.started === true'), what='the background script')
            self.assertEqual(background.eval("""(async () => {
                self.script = await browser.userScripts.register({
                    js: [{file: 'page.js'}], matches: ['http://127.0.0.1/*'],
                    scriptMetadata: {name: 'Test script'}, runAt: 'document_start',
                    allFrames: true});
                return typeof self.script.unregister;
            })()"""), 'function')

            tab = self.browser.new_tab(self.server.url('/page'))
            try:
                result = wait_for(lambda: tab.eval('document.documentElement?.dataset.result'),
                                  what="the user script's result")
                self.assertEqual(json.loads(result), {
                    'unsafeWindow': True, 'name': 'Test script', 'source': True,
                    'url': f'moz-extension://{add_on}/x', 'sum': 3, 'handedOver': 'undefined',
                    'browser': 'undefined', 'escaped': ['undefined'] * 3, 'page': 'undefined',
                    'caller': True, 'blob': '[object Blob]', 'keys': 'own',
                    'stored': 1, 'node': True})
                self.assertEqual(tab.eval('[document.documentElement.dataset.evaluated, '
                                          'typeof add, typeof pagejs]'),
                                 ['yes', 'undefined', 'undefined'])
            finally:
                self.browser.close_target(tab)

            # Another add-on's start updates the APIs of every context there is.
            other = self.folder / 'other'
            other.mkdir()
            (other / 'manifest.json').write_text(json.dumps(
                {'manifest_version': 3, 'name': 'Another extension', 'version': '1'}))
            self.browser.pipe_call('Extensions.loadUnpacked', path=str(other))
            self.browser.close_target(self.browser.new_tab(self.server.url('/page')))
            self.assertEqual(background.eval('typeof browser.userScripts?.register'), 'function')

            # Firefox's message for an object unregistered twice.
            self.assertEqual(background.eval("""(async () => {
                await self.script.unregister();
                return await self.script.unregister().then(() => null, error => error.message);
            })()"""), 'User script already unregistered')
            tab = self.browser.new_tab(self.server.url('/page'))
            try:
                wait_for(lambda: tab.eval("location.pathname == '/page' && "
                                          "document.readyState == 'complete'"), what='the page')
                self.assertIsNone(tab.eval('document.documentElement.dataset.evaluated ?? null'))
            finally:
                self.browser.close_target(tab)
        finally:
            background.close()
        self.assertFalse(self.browser.extension_errors(add_on))


DNR_ADD_ON = {
    'manifest.json': json.dumps({
        'manifest_version': 3,
        'name': 'Firefox declarative_net_request test add-on',
        'version': '1',
        'browser_specific_settings': {'gecko': {'id': 'firefox-dnr@oganesson.test'}},
        'background': {'scripts': ['background.js']},
        # Rules, but neither declarativeNetRequest permission, as DeepL and
        # Trend Micro's toolbar have them.
        'permissions': ['webRequest', 'webRequestBlocking'],
        'host_permissions': ['http://127.0.0.1/*'],
        'declarative_net_request': {
            'rule_resources': [{'id': 'rules', 'enabled': True, 'path': 'rules.json'}]},
    }),
    'rules.json': json.dumps([{'id': 1, 'priority': 1, 'action': {'type': 'block'},
                               'condition': {'urlFilter': '/blocked'}}]),
    'background.js': 'self.started = true;',
}


class FirefoxDeclarativeNetRequestTest(BrowserTest):
    """A Manifest V3 add-on with declarative_net_request rules and no
    declarativeNetRequest permission: Chromium refuses to load it, Firefox
    loads it without its rules."""

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-dnr-'))
        xpi = cls.folder / 'add-on.xpi'
        with zipfile.ZipFile(xpi, 'w') as archive:
            for name, text in DNR_ADD_ON.items():
                archive.writestr(name, text)
        cls.unpacked = unpack_xpi(xpi, cls.folder / 'unpacked')
        cls.server = Server({'/page': (200, {'Content-Type': 'text/html'}, b'<!doctype html><p>page'),
                             '/blocked': (200, {'Content-Type': 'text/plain'}, b'not blocked')})
        cls.browser_args = (f'--load-extension={cls.unpacked}',)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.server.stop()
        shutil.rmtree(cls.folder)

    def test_rules_without_permission(self):
        add_on = extension_id(self.unpacked)
        background = self.browser.extension_background(add_on)
        page = self.browser.new_tab(self.server.url('/page'))
        try:
            wait_for(lambda: background.eval('self.started === true'), what='the background script')
            self.assertIsNone(background.eval('browser.declarativeNetRequest ?? null'))
            wait_for(lambda: page.eval("document.readyState == 'complete' && document.body.innerText"),
                     what='the page')
            result = page.eval("fetch('/blocked').then(r => r.text(), e => 'failed')")
            self.assertEqual(result, 'not blocked')
        finally:
            background.close()
            self.browser.close_target(page)
        self.assertFalse(self.browser.extension_errors(add_on))


def loading_tab_add_on(gecko_id):
    """An add-on that records the URL of each activated tab, as ColorfulTabs
    reads it; a Chrome Web Store extension without `gecko_id`."""
    manifest = {
        'manifest_version': 2,
        'name': f'Loading tab test add-on {gecko_id}',
        'version': '1',
        'background': {'scripts': ['background.js']},
        'permissions': ['tabs'],
    }
    if gecko_id:
        manifest['browser_specific_settings'] = {'gecko': {'id': gecko_id}}
    return {
        'manifest.json': json.dumps(manifest),
        'background.js': '''
            self.urls = [];
            browser.tabs.onActivated.addListener(async ({tabId}) => {
                self.urls.push((await chrome.tabs.get(tabId)).url);
            });
            self.started = true;
        ''',
    }


class FirefoxLoadingTabTest(BrowserTest):
    """A tab that hasn't committed its first navigation has the URL
    about:blank for a Firefox add-on, as in Firefox. Chromium gives it "",
    which new URL() refuses, and still does to a Chrome Web Store
    extension."""

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-loading-tab-'))
        cls.unpacked = {}
        for name, gecko_id in (('firefox', 'firefox-loading-tab@oganesson.test'), ('chrome', None)):
            xpi = cls.folder / f'{name}.xpi'
            with zipfile.ZipFile(xpi, 'w') as archive:
                for file, text in loading_tab_add_on(gecko_id).items():
                    archive.writestr(file, text)
            cls.unpacked[name] = unpack_xpi(xpi, cls.folder / name)
        cls.answer = threading.Event()

        def slow(_headers):
            cls.answer.wait(15)
            return 200, {'Content-Type': 'text/html'}, b'<!doctype html><p>slow'

        cls.server = Server({'/slow': slow})
        cls.browser_args = ('--load-extension=' + ','.join(str(f) for f in cls.unpacked.values()),)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        cls.answer.set()
        super().tearDownClass()
        cls.server.stop()
        shutil.rmtree(cls.folder)

    def test_loading_tab_url(self):
        firefox = self.browser.extension_background(extension_id(self.unpacked['firefox']))
        chrome = self.browser.extension_background(extension_id(self.unpacked['chrome']))
        slow = self.server.url('/slow')
        try:
            for background in (firefox, chrome):
                wait_for(lambda b=background: b.eval('self.started === true'),
                         what='the background script')
            # The server holds the page, so the tab stays on its first navigation.
            created = firefox.eval(f'''browser.tabs.create({{url: '{slow}'}})
                .then(tab => [tab.url, tab.pendingUrl, new URL(tab.url).href])''')
            for background in (firefox, chrome):
                wait_for(lambda b=background: b.eval('self.urls.length') > 0,
                         what='tabs.onActivated')
            self.assertEqual(created, ['about:blank', slow, 'about:blank'])
            self.assertEqual(firefox.eval('self.urls'), ['about:blank'])
            self.assertEqual(chrome.eval('self.urls'), [''])
            self.answer.set()
            wait_for(lambda: firefox.eval(f'''browser.tabs.query({{url: '{slow}'}})
                .then(tabs => tabs.length)''') == 1, what='the page')
        finally:
            self.answer.set()
            firefox.close()
            chrome.close()
        self.assertFalse(self.browser.extension_errors(extension_id(self.unpacked['firefox'])))


def window_action_add_on(manifest_version, firefox=True):
    """An add-on that sets its action's values per window, as Save Screenshot
    (browserAction, Manifest V2) and Cookie Auto Decline (action, Manifest V3)
    do; with `firefox` false, a Chrome extension: no gecko key."""
    key = 'browser_action' if manifest_version == 2 else 'action'
    manifest = {
        'manifest_version': manifest_version,
        'name': f'Firefox window action test add-on {manifest_version}',
        'version': '1',
        'background': {'scripts': ['background.js']},
        key: {'default_title': 'Default'},
    }
    if firefox:
        manifest['browser_specific_settings'] = {
            'gecko': {'id': f'firefox-window-action-{manifest_version}@oganesson.test'}}
    return {
        'manifest.json': json.dumps(manifest),
        'background.js': 'self.started = true;',
        'page.html': '<!doctype html><p>A page',
        'icon.png': png(16),
    }


WINDOW_ACTION_ADD_ONS = {'mv2': window_action_add_on(2), 'mv3': window_action_add_on(3),
                         'chrome': window_action_add_on(2, firefox=False)}

# Two tabs of one window, one with its own title, and a tab of another window.
WINDOW_ACTION_CALLS = '''(async () => {
    const api = browser.browserAction || browser.action;
    const window1 = await browser.windows.getLastFocused();
    const [tab1] = await browser.tabs.query({active: true, windowId: window1.id});
    const own = await browser.tabs.create({windowId: window1.id, url: 'about:blank', active: false});
    const window2 = await browser.windows.create({url: 'about:blank'});
    const tab2 = window2.tabs[0];
    await api.setTitle({title: 'Global'});
    await api.setTitle({title: 'Window', windowId: window1.id});
    await api.setTitle({title: 'Own', tabId: own.id});
    await api.setBadgeText({text: 'W', windowId: window1.id});
    await api.setIcon({imageData: new ImageData(16, 16), windowId: window1.id});
    await api.setIcon({path: 'icon.png', windowId: window1.id});
    // setIcon goes through a binding of its own, which must pass windowId on,
    // and reject on the browser's error, as in Firefox, with imageData or a
    // path; a callback gets the error as runtime.lastError.
    const chromeApi = chrome.browserAction || chrome.action;
    const iconCallbackError = details => new Promise(resolve => chromeApi.setIcon(
        details, () => resolve(chrome.runtime.lastError?.message ?? null)));
    const failure = promise => promise.then(() => null, e => e.message);
    const wrong = [{tabId: tab1.id, windowId: window1.id}, {windowId: 2147483647}];
    const errors = [];
    for (const details of wrong) {
        errors.push(await failure(api.setTitle({title: 'Wrong', ...details})));
    }
    for (const details of wrong) {
        errors.push(await failure(api.setIcon({imageData: new ImageData(16, 16), ...details})));
    }
    for (const details of wrong) {
        errors.push(await failure(api.setIcon({path: 'icon.png', ...details})));
    }
    for (const details of wrong) {
        errors.push(await iconCallbackError({imageData: new ImageData(16, 16), ...details}));
    }
    for (const details of wrong) {
        errors.push(await iconCallbackError({path: 'icon.png', ...details}));
    }
    const title = details => api.getTitle(details);
    const badge = details => api.getBadgeText(details);
    const result = {
        titles: [await title({tabId: tab1.id}), await title({tabId: own.id}),
                 await title({tabId: tab2.id}), await title({windowId: window1.id}),
                 await title({windowId: window2.id}), await title({})],
        badges: [await badge({tabId: tab1.id}), await badge({tabId: tab2.id})],
        errors,
    };
    // A navigation resets a tab's own values, not its window's.
    const loaded = new Promise(resolve => browser.tabs.onUpdated.addListener(
        function done(id, change) {
            if (id === own.id && change.status === 'complete') {
                browser.tabs.onUpdated.removeListener(done);
                resolve();
            }
        }));
    await browser.tabs.update(own.id, {url: browser.runtime.getURL('page.html')});
    await loaded;
    result.navigated = await title({tabId: own.id});
    // windows.WINDOW_ID_CURRENT: the last focused window, for a background page.
    await api.setTitle({title: 'Current', windowId: browser.windows.WINDOW_ID_CURRENT});
    const current = await browser.windows.getCurrent();
    result.current = [await title({windowId: current.id}),
                      await title({windowId: browser.windows.WINDOW_ID_CURRENT}), await title({})];
    await browser.windows.remove(window2.id);
    await browser.tabs.remove(own.id);
    return result;
})()'''


class FirefoxWindowActionTest(BrowserTest):
    """browserAction's and action's setters and getters take Firefox's
    windowId: a value for the tabs of one window, under a tab's own value
    and over the global one. Chromium's schemas refused the key."""

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-window-action-'))
        cls.unpacked = {}
        for name, files in WINDOW_ACTION_ADD_ONS.items():
            xpi = cls.folder / f'{name}.xpi'
            with zipfile.ZipFile(xpi, 'w') as archive:
                for file, text in files.items():
                    archive.writestr(file, text)
            cls.unpacked[name] = unpack_xpi(xpi, cls.folder / name)
        cls.browser_args = ('--load-extension=' + ','.join(str(f) for f in cls.unpacked.values()),)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(cls.folder)

    def check(self, name):
        add_on = extension_id(self.unpacked[name])
        background = self.browser.extension_background(add_on)
        try:
            wait_for(lambda: background.eval('self.started === true'), what='the background script')
            result = background.eval(WINDOW_ACTION_CALLS)
        finally:
            background.close()
        self.assertEqual(result['titles'], ['Window', 'Own', 'Global', 'Window', 'Global', 'Global'])
        self.assertEqual(result['badges'], ['W', ''])
        self.assertEqual(result['errors'], ['Only one of tabId and windowId can be specified.',
                                            'Invalid window ID: 2147483647'] * 5)
        self.assertEqual(result['navigated'], 'Window')
        self.assertEqual(result['current'], ['Current', 'Current', 'Global'])
        self.assertFalse(self.browser.extension_errors(add_on))

    def test_browser_action(self):
        self.check('mv2')

    def test_action(self):
        self.check('mv3')

    def test_chrome_extension(self):
        """A Chrome extension keeps Chromium's setIcon: its promise resolves
        on the browser's error, which a callback gets as runtime.lastError.
        Firefox's windowId isn't in its schema, so it calls with a tab."""
        background = self.browser.extension_background(extension_id(self.unpacked['chrome']))
        try:
            wait_for(lambda: background.eval('self.started === true'), what='the background script')
            result = background.eval('''(async () => {
                const details = {path: 'icon.png', tabId: 2147483647};
                return [
                    await chrome.browserAction.setIcon(details).then(() => 'resolved', e => e.message),
                    await new Promise(resolve => chrome.browserAction.setIcon(
                        details, () => resolve(chrome.runtime.lastError?.message ?? null))),
                ];
            })()''')
        finally:
            background.close()
        self.assertEqual(result, ['resolved', 'No tab with id: 2147483647.'])


def active_tab_add_on(name, gecko):
    """An add-on with activeTab alone, whose toolbar popup reads the active
    tab's url and whose background page keeps the urls that tabs.onUpdated
    gives it in `seen`; a Firefox add-on with `gecko`, else a Chrome
    extension."""
    manifest = {'manifest_version': 2, 'name': name, 'version': '1',
                'permissions': ['activeTab'],
                'background': {'scripts': ['background.js']},
                'browser_action': {'default_title': name, 'default_popup': 'popup.html'}}
    if gecko:
        manifest['browser_specific_settings'] = {'gecko': {'id': gecko}}
    return {'manifest.json': json.dumps(manifest),
            'background.js': 'globalThis.seen = [];\n'
                             'chrome.tabs.onUpdated.addListener((id, change, tab) => seen.push('
                             '{status: change.status ?? null, url: change.url ?? null,'
                             ' tabUrl: tab.url ?? null}));\n',
            'popup.html': '<!DOCTYPE html><meta charset="utf-8"><p>popup</p>'}


class FirefoxActiveTabUrlTest(BrowserTest):
    """A toolbar popup opened on the new tab page gets that tab's url with
    activeTab, as in Firefox: Cookie Auto Decline's popup reads it at once
    (zakius/oganesson#192). Since Chromium 159 a tab's url needs a grant for
    its origin, which a grant on such a page doesn't hold, so a Chrome
    extension gets the tab without it."""

    ADD_ONS = {'firefox': ('Firefox activeTab test', 'firefox-active-tab@oganesson.test'),
               'chrome': ('Chrome activeTab test', None)}

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-active-tab-'))
        cls.unpacked = {}
        for key, (name, gecko) in cls.ADD_ONS.items():
            folder = cls.folder / key
            folder.mkdir()
            for file, text in active_tab_add_on(name, gecko).items():
                (folder / file).write_text(text)
            cls.unpacked[key] = folder
        cls.browser_args = ('--load-extension=' + ','.join(str(f) for f in cls.unpacked.values()),)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(cls.folder)

    def popup_url(self, key, next_url=None):
        """The url that the add-on's popup, opened by a real click on its
        button over a new tab page, reads of the active tab. With `next_url`,
        the tab then goes there, and this returns what tabs.onUpdated gave the
        add-on's background page from then until the page loaded."""
        name = self.ADD_ONS[key][0]
        add_on = extension_id(self.unpacked[key])
        settings = self.browser.new_tab('chrome://extensions')
        wait_for(lambda: settings.eval('!!chrome.developerPrivate'), what='chrome://extensions')
        settings.eval('chrome.developerPrivate.updateExtensionConfiguration('
                      f'{{extensionId: {json.dumps(add_on)}, pinnedToToolbar: true}})')
        self.browser.close_target(settings)
        new_tab = self.browser.new_tab('chrome://newtab/')
        new_tab.wait_loaded('the new tab page')
        button = self.browser.wait_view('ToolbarActionView', match=lambda v: (
            v['TooltipText'] or '').startswith(name))
        self.browser.click_view(button)
        target = wait_for(lambda: next((t for t in self.browser.targets()
                                        if t['url'] == f'chrome-extension://{add_on}/popup.html'),
                                       None), what='the popup')
        popup = Page(target)
        try:
            # The target has the popup's url before its page commits, and an
            # eval while the blank page is replaced fails.
            def popup_ready():
                try:
                    return popup.eval('!!globalThis.chrome?.tabs')
                except RuntimeError:
                    return False
            wait_for(popup_ready, what="the popup's page")
            url = popup.eval('chrome.tabs.query({active: true, currentWindow: true})'
                             '.then(tabs => tabs.map(tab => tab.url ?? null))', gesture=False)
            if next_url is None:
                return url
            popup.close()
            popup = None
            self.browser.key('Escape')
            background = Page(next(t for t in self.browser.targets() if t['url'] ==
                                   f'chrome-extension://{add_on}/_generated_background_page.html'))
            background.eval('seen = []', gesture=False)
            new_tab.call('Page.navigate', url=next_url)

            def loaded():
                seen = background.eval('seen', gesture=False)
                return seen if any(event['status'] == 'complete' for event in seen) else None
            return wait_for(loaded, what='the next page to load')
        finally:
            if popup:
                popup.close()
                self.browser.key('Escape')
            self.browser.close_target(new_tab)

    def test_active_tab_url_on_new_tab_page(self):
        self.assertEqual(self.popup_url('firefox'), ['about:newtab'])

    def test_active_tab_url_chrome_extension(self):
        self.assertEqual(self.popup_url('chrome'), [None])

    def test_active_tab_url_not_of_next_page(self):
        """Firefox drops activeTab at the next navigation, and so does the
        url: tabs.onUpdated doesn't name the page the tab goes to next, also
        at its commit, before Chromium clears the grant."""
        seen = self.popup_url('firefox', next_url='chrome://version/')
        urls = {event['url'] for event in seen} | {event['tabUrl'] for event in seen}
        self.assertNotIn('chrome://version/', urls)


CONTEXTUAL_IDENTITIES_ADD_ON = {
    'manifest.json': json.dumps({
        'manifest_version': 2,
        'name': 'Firefox contextualIdentities test add-on',
        'version': '1',
        'browser_specific_settings': {'gecko': {'id': 'firefox-identities@oganesson.test'}},
        'background': {'scripts': ['background.js']},
        'permissions': ['contextualIdentities', 'cookies', 'tabs', 'http://127.0.0.1/*'],
    }),
    'background.js': '''
        self.events = [];
        for (const name of ['onCreated', 'onUpdated', 'onRemoved']) {
            browser.contextualIdentities[name].addListener(
                ({contextualIdentity: c}) => self.events.push([name, c.cookieStoreId, c.name]));
        }
        self.siteEvents = [];
        browser.contextualIdentities.onSiteAssociationChanged.addListener(
            change => self.siteEvents.push(change));
        self.started = true;
    ''',
}

CONTEXTUAL_IDENTITIES_CALLS = '''(async () => {
    const error = p => p.then(() => null, e => e.message);
    return {
        all: await browser.contextualIdentities.query({}),
        named: await browser.contextualIdentities.query({name: 'Work'}),
        work: await browser.contextualIdentities.get('firefox-container-2'),
        errors: [await error(browser.contextualIdentities.get('firefox-container-none')),
                 await error(browser.contextualIdentities.get('firefox-default'))],
        // The cookies API takes Firefox's IDs of its two stores.
        cookies: [await error(browser.cookies.getAll({storeId: 'firefox-default'})),
                  await error(browser.cookies.getAll({storeId: 'firefox-private'}))],
    };
})()'''


class FirefoxContextualIdentitiesTest(BrowserTest):
    """Firefox's contextualIdentities: query() and get() give the browser's
    containers in Firefox's shape, the events follow the user's list, tabs
    carry Firefox's cookieStoreId, and site associations are Traffic Control's
    rules for one site."""

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-identities-'))
        xpi = cls.folder / 'add-on.xpi'
        with zipfile.ZipFile(xpi, 'w') as archive:
            for name, text in CONTEXTUAL_IDENTITIES_ADD_ON.items():
                archive.writestr(name, text)
        cls.unpacked = unpack_xpi(xpi, cls.folder / 'unpacked')
        cls.browser_args = (f'--load-extension={cls.unpacked}',)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(cls.folder)

    def background_eval(self, js):
        background = self.browser.extension_background(extension_id(self.unpacked))
        try:
            wait_for(lambda: background.eval('self.started === true'), what='the background script')
            return background.eval(js)
        finally:
            background.close()

    def settings_eval(self, js):
        page = self.browser.new_tab('chrome://settings/containers')
        try:
            wait_for(lambda: page.eval('!!chrome.settingsPrivate'), what='Settings')
            return page.eval(js)
        finally:
            self.browser.close_target(page)

    def set_pref(self, name, value):
        self.settings_eval(f'chrome.settingsPrivate.setPref({json.dumps(name)}, {json.dumps(value)})')

    def test_query_get_and_events(self):
        result = self.background_eval(CONTEXTUAL_IDENTITIES_CALLS)
        self.assertEqual([c['cookieStoreId'] for c in result['all']],
                         ['firefox-container-1', 'firefox-container-2',
                          'firefox-container-3', 'firefox-container-4'])
        self.assertEqual(result['all'][0], {
            'name': 'Personal', 'icon': 'fingerprint',
            'iconUrl': 'resource://usercontext-content/fingerprint.svg',
            'color': 'blue', 'colorCode': '#455fe7',
            'cookieStoreId': 'firefox-container-1'})
        self.assertEqual(result['named'], [result['work']])
        self.assertEqual(result['work']['colorCode'], '#f4682c')
        self.assertEqual(result['errors'], ['Invalid contextual identity: firefox-container-none',
                                            'Invalid contextual identity: firefox-default'])
        # The add-on may not reach incognito windows, so Firefox's private
        # store refuses it.
        self.assertEqual(result['cookies'],
                         [None, 'Extension disallowed access to the private cookies storeId.'])

        original = self.settings_eval(
            "chrome.settingsPrivate.getPref('containers.list').then(p => p.value)")
        changed = [dict(c, name='Job') if c['id'] == 'work' else c
                   for c in original if c['id'] != 'shopping']
        # Its cookieStoreId's number is a hash of 'test' (dubna's
        # FirefoxContainerStoreId()).
        changed.append({'id': 'test', 'name': 'Test', 'icon': 'tree', 'color': 'green'})
        self.set_pref('containers.list', changed)
        try:
            events = wait_for(lambda: (lambda e: len(e) >= 3 and e)(
                self.background_eval('self.events')), what='the three events')
            self.assertEqual(self.background_eval(
                "browser.contextualIdentities.get('firefox-container-605072156').then(c => c.colorCode)"),
                '#008865')
        finally:
            self.set_pref('containers.list', original)
        # Putting the list back gives the three events the other way round,
        # and none fires twice.
        events = wait_for(lambda: (lambda e: len(e) >= 6 and e)(
            self.background_eval('self.events')), what='the events of putting the list back')
        self.assertEqual(sorted(events[:3]), [['onCreated', 'firefox-container-605072156', 'Test'],
                                              ['onRemoved', 'firefox-container-4', 'Shopping'],
                                              ['onUpdated', 'firefox-container-2', 'Job']])
        self.assertEqual(sorted(events[3:]), [['onCreated', 'firefox-container-4', 'Shopping'],
                                              ['onRemoved', 'firefox-container-605072156', 'Test'],
                                              ['onUpdated', 'firefox-container-2', 'Work']])
        self.assertFalse(self.browser.extension_errors(extension_id(self.unpacked)))

    def test_site_associations(self):
        """An add-on's site association is a rule in Traffic Control's list,
        which Settings shows, and a rule for one host that the user adds there
        is an association the add-on hears of (dubna#113)."""
        def rules():
            return self.settings_eval(
                "chrome.settingsPrivate.getPref('containers.traffic_control').then(p => p.value)")

        original = rules()
        try:
            self.background_eval(
                "browser.contextualIdentities.setSiteAssociation("
                "{site: 'Shop.Example', cookieStoreId: 'firefox-container-4'})")
            self.assertIn({'url_filter': '.shop.example', 'container': 'shopping', 'enabled': True},
                          rules())
            # As the user adds rules in Settings: one for a host alone, an
            # association, and one for a site and its subdomains, which isn't.
            self.set_pref('containers.traffic_control', rules() + [
                {'url_filter': '.mail.example', 'container': 'work', 'enabled': True},
                {'url_filter': 'news.example', 'container': 'work', 'enabled': True}])
            events = wait_for(lambda: (lambda e: len(e) >= 2 and e)(
                self.background_eval('self.siteEvents')), what='the two association events')
            shop = {'site': 'shop.example', 'cookieStoreId': 'firefox-container-4',
                    'includeSubdomains': False}
            mail = {'site': 'mail.example', 'cookieStoreId': 'firefox-container-2',
                    'includeSubdomains': False}
            self.assertEqual(events, [shop, mail])
            self.assertEqual(
                self.background_eval('browser.contextualIdentities.querySiteAssociations({})'),
                [mail, shop])
            self.assertIsNone(self.background_eval(
                "browser.contextualIdentities.getSiteAssociation({site: 'x.mail.example'})"))
            self.assertEqual(self.background_eval('''(async () => {
                const api = browser.contextualIdentities;
                const site = 'mail.example';
                await api.setSiteAssociation({site, cookieStoreId: 'firefox-container-2',
                                              includeSubdomains: true});
                await api.setSiteAssociation({site, cookieStoreId: 'firefox-container-1'});
                return api.getSiteAssociation({site: 'x.mail.example'});
            })()'''), {**mail, 'cookieStoreId': 'firefox-container-1', 'includeSubdomains': True})
            for suffix in ('com', 'co.uk', 'github.io'):
                result = self.background_eval(f'''browser.contextualIdentities.setSiteAssociation({{
                    site: '{suffix}', cookieStoreId: 'firefox-container-2', includeSubdomains: true
                }}).then(() => null, error => error.message)''')
                self.assertEqual(result, f'Site cannot include subdomains: {suffix}')
        finally:
            self.set_pref('containers.traffic_control', original)
        self.assertFalse(self.browser.extension_errors(extension_id(self.unpacked)))

    def test_tab_cookie_store_id(self):
        tabs = 'browser.tabs.query({}).then(t => t.map(t => [t.id, t.cookieStoreId]))'
        before = dict(self.background_eval(tabs))
        self.set_pref('containers.new_tab', 'work')
        try:
            self.browser.key('ctrl+t')
            after = wait_for(lambda: (lambda t: len(t) > len(before) and t)(
                dict(self.background_eval(tabs))), what='the new tab')
        finally:
            self.set_pref('containers.new_tab', '')
        self.assertEqual(set(before.values()), {'firefox-default'})
        self.assertEqual({store for tab, store in after.items() if tab not in before},
                         {'firefox-container-2'})



# In a new incognito window: its tab's cookieStoreId, a cookie set in
# firefox-private and read back from it but not from firefox-default, and an
# ID that is no store, which has no cookies, as in Firefox.
PRIVATE_STORE_CALLS = '''(async () => {
    if (!await browser.extension.isAllowedIncognitoAccess()) {
        return null;
    }
    const error = p => p.then(() => null, e => e.message);
    const window = await browser.windows.create({incognito: true, url: 'about:blank'});
    const [tab] = await browser.tabs.query({windowId: window.id});
    const result = {
        store: tab.cookieStoreId,
        cookies: [await error(browser.cookies.set({url: 'http://127.0.0.1/', name: 'private',
                                                   value: '1', storeId: 'firefox-private'})),
                  (await browser.cookies.getAll({storeId: 'firefox-private'}))
                      .map(c => [c.name, c.storeId]),
                  (await browser.cookies.getAll({storeId: 'firefox-default'})).map(c => c.name),
                  await browser.cookies.getAll({storeId: 'firefox-none'}).then(c => c, e => e.message)],
    };
    await browser.windows.remove(window.id);
    return result;
})()'''


class FirefoxPrivateCookieStoreTest(BrowserTest):
    """With access to incognito windows, which the profile gives it from the
    start, an incognito tab's cookieStoreId is Firefox's firefox-private, and
    the cookies API takes it as Chromium's incognito store."""

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-private-store-'))
        xpi = cls.folder / 'add-on.xpi'
        with zipfile.ZipFile(xpi, 'w') as archive:
            for name, text in CONTEXTUAL_IDENTITIES_ADD_ON.items():
                archive.writestr(name, text)
        cls.unpacked = unpack_xpi(xpi, cls.folder / 'unpacked')
        cls.browser_args = (f'--load-extension={cls.unpacked}',)
        cls.prefs = {'extensions': {'settings': {extension_id(cls.unpacked): {'incognito': True}}}}
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(cls.folder)

    def test_private_store(self):
        background = self.browser.extension_background(extension_id(self.unpacked))
        try:
            wait_for(lambda: background.eval('self.started === true'), what='the background script')
            result = background.eval(PRIVATE_STORE_CALLS)
        finally:
            background.close()
        self.assertEqual(result, {'store': 'firefox-private',
                                  'cookies': [None, [['private', 'firefox-private']], [], []]})


UPDATE_FILTER_ADD_ON = {
    'manifest.json': json.dumps({
        'manifest_version': 2,
        'name': 'Firefox tabs.onUpdated filter test add-on',
        'version': '1',
        'browser_specific_settings': {'gecko': {'id': 'firefox-update-filter@oganesson.test'}},
        'background': {'scripts': ['background.js']},
        'permissions': ['tabs', 'http://127.0.0.1/*'],
    }),
    # Each listener records the updates it gets: the tab's id and the changes.
    'background.js': '''
        self.calls = {};
        self.listen = (name, filter) => {
            self.calls[name] = [];
            const listener = (id, change) => self.calls[name].push([id, Object.keys(change)]);
            browser.tabs.onUpdated.addListener(listener, filter);
            return listener;
        };
        // A listener that removes one whose filter refuses every update, the
        // first time it runs: that one must not run for that update either.
        browser.tabs.onUpdated.addListener(function remover() {
            browser.tabs.onUpdated.removeListener(self.never);
            browser.tabs.onUpdated.removeListener(remover);
        });
        self.never = listen('never', {tabId: 2147483647});
        listen('all');
        listen('null', null);
        listen('nullParts', {properties: ['status'], windowId: null, urls: null});
        listen('status', {properties: ['status']});
        listen('title', {properties: ['title']});
        listen('hidden', {properties: ['hidden']});
        listen('urls', {urls: ['http://127.0.0.1/filtered*']});
        listen('default', {cookieStoreId: 'firefox-default'});
        listen('container', {cookieStoreId: 'firefox-container-2'});
        listen('noWindow', {windowId: 2147483647});
        listen('current', {windowId: browser.windows.WINDOW_ID_CURRENT});
        // Patterns that don't parse throw nothing, as in Firefox, and match no
        // URL: those with a scheme that add-ons can't name among them.
        listen('badPatterns', {urls: ['not a pattern', 'resource://*/*']});
        listen('ownPages', {urls: ['moz-extension://*/*']});
        browser.tabs.onUpdated.removeListener(listen('removed', {properties: ['status']}));
        self.errors = [];
        // A getter that throws: its exception reaches the caller, and no
        // listener is registered.
        const throwing = {get tabId() { throw new Error('getter'); }};
        for (const [event, filter] of [[browser.tabs.onUpdated, 'filter'],
                                       [browser.tabs.onUpdated, []],
                                       [browser.tabs.onCreated, {}],
                                       [browser.tabs.onUpdated, {colour: 'red'}],
                                       [browser.tabs.onUpdated, {urls: 'http://127.0.0.1/*'}],
                                       [browser.tabs.onUpdated, {urls: []}],
                                       [browser.tabs.onUpdated, {urls: [1]}],
                                       [browser.tabs.onUpdated, {properties: ['colour']}],
                                       [browser.tabs.onUpdated, {tabId: '1'}],
                                       [browser.tabs.onUpdated, {cookieStoreId: 1}],
                                       [browser.tabs.onUpdated, throwing]]) {
            try {
                event.addListener(() => { self.refusedRan = true; }, filter);
                self.errors.push(null);
            } catch (e) {
                self.errors.push(e.message);
            }
        }
        self.started = true;
    ''',
    # An add-on page in a tab, which filters on the current window too.
    'page.html': '<!doctype html><script src="page.js"></script>',
    'page.js': '''
        self.tabs = [];
        browser.tabs.onUpdated.addListener(id => self.tabs.push(id),
                                           {windowId: browser.windows.WINDOW_ID_CURRENT});
        self.started = true;
    ''',
}

# Opens a tab on `url`, with a listener for its id alone, and waits until it
# has loaded with its title.
UPDATE_FILTER_OPEN = '''(async url => {
    const tab = await browser.tabs.create({url: 'about:blank', active: false});
    self.listen('tab' + tab.id, {tabId: tab.id});
    const done = new Promise(resolve => browser.tabs.onUpdated.addListener(
        function loaded(id, change, updated) {
            if (id === tab.id && updated.status === 'complete' && updated.title === 'Titled') {
                browser.tabs.onUpdated.removeListener(loaded);
                resolve();
            }
        }));
    await browser.tabs.update(tab.id, {url});
    await done;
    return tab.id;
})'''


# Opens a tab on `url` in a window, in the background, and waits until it
# has loaded with its title.
UPDATE_FILTER_OPEN_IN = '''(async (windowId, url) => {
    const tab = await browser.tabs.create({windowId, url: 'about:blank', active: false});
    const done = new Promise(resolve => browser.tabs.onUpdated.addListener(
        function loaded(id, change, updated) {
            if (id === tab.id && updated.status === 'complete' && updated.title === 'Titled') {
                browser.tabs.onUpdated.removeListener(loaded);
                resolve();
            }
        }));
    await browser.tabs.update(tab.id, {url});
    await done;
    return tab.id;
})'''


class FirefoxUpdateFilterTest(BrowserTest):
    """Firefox's filter of tabs.onUpdated: a listener runs only for the
    updates that match its urls, properties, tabId, windowId and
    cookieStoreId. Chromium threw "This event does not support filters".
    With `properties`, its changeInfo has only those properties; a windowId
    of WINDOW_ID_CURRENT is the last focused window, for the background page
    and an add-on page alike, so a tab in another window doesn't reach it;
    and a Work tab that DevTools sends to
    about:blank stays in Work, with its cookieStoreId."""

    @classmethod
    def setUpClass(cls):
        page = (200, {'Content-Type': 'text/html'}, b'<!doctype html><title>Titled</title><p>page')
        cls.server = Server({'/filtered': page, '/other': page})
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-update-filter-'))
        xpi = cls.folder / 'add-on.xpi'
        with zipfile.ZipFile(xpi, 'w') as archive:
            for name, text in UPDATE_FILTER_ADD_ON.items():
                archive.writestr(name, text)
        cls.unpacked = unpack_xpi(xpi, cls.folder / 'unpacked')
        cls.browser_args = (f'--load-extension={cls.unpacked}',)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.server.stop()
        shutil.rmtree(cls.folder)

    def test_filters(self):
        add_on = extension_id(self.unpacked)
        page = self.browser.new_tab(f'chrome-extension://{add_on}/page.html')
        wait_for(lambda: page.eval('self.started === true'), what='the add-on page')
        background = self.browser.extension_background(add_on)
        try:
            wait_for(lambda: background.eval('self.started === true'), what='the background script')
            window = background.eval('browser.windows.getLastFocused().then(w => w.id)')
            background.eval(f"self.listen('window', {{windowId: {window}}})")
            urls = [json.dumps(self.server.url(path)) for path in ('/filtered', '/other')]
            filtered = background.eval(f'{UPDATE_FILTER_OPEN}({urls[0]})')
            other = background.eval(f'{UPDATE_FILTER_OPEN}({urls[1]})')
        finally:
            background.close()
        work, blank_stores = self.container_tab(add_on)
        page_tabs = set(page.eval('self.tabs'))
        self.browser.close_target(page)
        background = self.browser.extension_background(add_on)
        try:
            calls = background.eval('self.calls')
            errors = background.eval('self.errors')
            refused_ran = background.eval('self.refusedRan === true')
            background.eval(f'browser.tabs.remove([{filtered}, {other}, {work}])')
        finally:
            background.close()

        def tabs(name):
            return {tab for tab, _ in calls[name]}

        def with_key(key):
            return [call for call in calls['all'] if key in call[1]]

        def refused(detail):
            return f'Type error for parameter filter ({detail}) for tabs.onUpdated.'

        self.assertEqual(errors, [
            'Incorrect argument types for tabs.onUpdated.',
            'Incorrect argument types for tabs.onUpdated.',
            'This event does not support filters',
            refused('Unexpected property "colour"'),
            refused('Error processing urls: Expected array'),
            refused('Error processing urls: Array requires at least 1 items; you have 0'),
            refused('Error processing urls.0: Expected string'),
            refused('Error processing properties.0: Invalid enumeration value "colour"'),
            refused('Error processing tabId: Expected integer'),
            refused('Error processing cookieStoreId: Expected string'),
            'getter'])
        self.assertFalse(refused_ran)
        self.assertTrue({filtered, other, work} <= tabs('all'))
        self.assertEqual(calls['null'], calls['all'])
        self.assertEqual(calls['nullParts'], calls['status'])
        self.assertTrue({filtered, other, work} <= tabs('window'))
        self.assertEqual(tabs('container'), {work})
        self.assertNotIn(work, tabs('default'))
        self.assertEqual(calls['default'], [c for c in calls['all'] if c[0] != work])
        self.assertTrue(with_key('status'))
        self.assertEqual(calls['status'], [[tab, ['status']] for tab, _ in with_key('status')])
        self.assertTrue(with_key('title'))
        self.assertEqual(calls['title'], [[tab, ['title']] for tab, _ in with_key('title')])
        # One window: the current one has every tab that changed since.
        ours = {filtered, other, work}
        self.assertEqual([c for c in calls['current'] if c[0] in ours],
                         [c for c in calls['all'] if c[0] in ours])
        self.assertTrue(ours <= page_tabs)
        self.assertEqual(blank_stores, ['firefox-container-2'] * 2)
        self.assertEqual(tabs('urls'), {filtered})
        # The add-on's own page, not the web pages.
        self.assertEqual(len(tabs('ownPages')), 1)
        self.assertFalse(tabs('ownPages') & ours)
        self.assertEqual(tabs(f'tab{filtered}'), {filtered})
        self.assertEqual(tabs(f'tab{other}'), {other})
        for name in ['hidden', 'removed', 'never', 'noWindow', 'badPatterns']:
            self.assertEqual(calls[name], [], name)
        self.assertFalse(self.browser.extension_errors(add_on))

    def test_current_window_follows_focus(self):
        """WINDOW_ID_CURRENT is the last focused window at each update: with a
        second window focused, a tab that loads in the first one doesn't
        reach the listener, and one in the second does."""
        add_on = extension_id(self.unpacked)
        background = self.browser.extension_background(add_on)
        try:
            wait_for(lambda: background.eval('self.started === true'), what='the background script')
            first = background.eval('browser.windows.getLastFocused().then(w => w.id)')
            background.eval("self.listen('current2', {windowId: browser.windows.WINDOW_ID_CURRENT})")
            background.eval("self.listen('all2')")
            second = background.eval(
                "browser.windows.create({url: 'about:blank', focused: true}).then(w => w.id)")
            wait_for(lambda: background.eval(
                'browser.windows.getLastFocused().then(w => w.id)') == second,
                what='the second window to have the focus')
            url = json.dumps(self.server.url('/other?unfocused'))
            in_first = background.eval(f'{UPDATE_FILTER_OPEN_IN}({first}, {url})')
            url = json.dumps(self.server.url('/other?focused'))
            in_second = background.eval(f'{UPDATE_FILTER_OPEN_IN}({second}, {url})')
            calls = background.eval('self.calls')
            background.eval(f'browser.tabs.remove({in_first}).then(() => browser.windows.remove({second}))')
        finally:
            background.close()
        all_tabs = {tab for tab, _ in calls['all2']}
        current_tabs = {tab for tab, _ in calls['current2']}
        self.assertTrue({in_first, in_second} <= all_tabs)
        self.assertIn(in_second, current_tabs)
        self.assertNotIn(in_first, current_tabs)

    def container_tab(self, add_on):
        """Opens a tab in the Work container, as the user does, loads a page
        in it from the add-on, and returns its id, with its cookieStoreId
        after DevTools sends it to about:blank and after it loads a page
        again."""
        def set_new_tab(container):
            page = self.browser.new_tab('chrome://settings/containers')
            try:
                wait_for(lambda: page.eval('!!chrome.settingsPrivate'), what='Settings')
                page.eval(f"chrome.settingsPrivate.setPref('containers.new_tab', '{container}')")
            finally:
                self.browser.close_target(page)

        background = self.browser.extension_background(add_on)
        try:
            before = set(background.eval('browser.tabs.query({}).then(t => t.map(t => t.id))'))
            set_new_tab('work')
            try:
                self.browser.key('ctrl+t')
                work = wait_for(lambda: next(iter(set(background.eval(
                    'browser.tabs.query({}).then(t => t.map(t => t.id))')) - before), None),
                    what='the new tab')
            finally:
                set_new_tab('')
            url = json.dumps(self.server.url('/other?work'))
            background.eval(f'''new Promise(resolve => {{
                browser.tabs.onUpdated.addListener(function loaded(id, change, tab) {{
                    if (id === {work} && tab.status === 'complete' && tab.title === 'Titled') {{
                        browser.tabs.onUpdated.removeListener(loaded);
                        resolve();
                    }}
                }});
                browser.tabs.update({work}, {{url: {url}}});
            }})''')
            # Navigations without an initiator, as Firefox's test makes.
            tab = self.browser.page('/other?work')
            stores = []
            try:
                for next_url in ('about:blank?2', self.server.url('/other?work2')):
                    tab.call('Page.navigate', url=next_url)
                    wait_for(lambda: tab.eval('location.href + document.readyState', gesture=False)
                             == next_url + 'complete', what=f'{next_url} to load')
                    stores.append(background.eval(
                        f'browser.tabs.get({work}).then(t => t.cookieStoreId)'))
            finally:
                tab.close()
            return work, stores
        finally:
            background.close()


PROXY_ADD_ON = {
    'manifest.json': json.dumps({
        'manifest_version': 2,
        'name': 'Firefox proxy test add-on',
        'version': '1',
        'browser_specific_settings': {'gecko': {'id': 'firefox-proxy@oganesson.test'}},
        'background': {'scripts': ['background.js']},
        # In Firefox, * covers ws: and wss: too.
        'permissions': ['proxy', '*://*/*'],
    }),
    # self.port is the test's proxy. Each host stands for one kind of answer.
    'background.js': '''
        self.seen = [];
        self.filtered = [];
        self.typed = [];
        self.errors = [];
        self.refused = [];
        self.answer = details => {
            self.seen.push(details);
            const proxy = {type: 'http', host: '127.0.0.1', port: self.port};
            switch (new URL(details.url).hostname) {
                case 'proxied.test': return proxy;
                case 'promised.test': return Promise.resolve([{...proxy, port: String(self.port)}]);
                case 'refused.test': return {type: 'gopher', host: '127.0.0.1', port: self.port};
                case 'rejected.test': return Promise.reject(new Error('no proxy today'));
                case 'string.test': return 'DIRECT';
                case 'socket.test': return proxy;
                case 'kept.test': return proxy;
                case 'nulled.test': return proxy;
                case 'later.test': return proxy;
                case 'ended.test': return [proxy, null, {type: 'gopher'}];
                case 'bypassed.test': return proxy;
                default: return {type: 'direct'};
            }
        };
        self.onlyPromised = details => { self.filtered.push(details.url); };
        // Asked after self.answer, and builds on its answer, as in Firefox:
        // a proxy replaces it, direct keeps it, null is a direct connection,
        // and one Firefox refuses changes nothing.
        self.last = details => {
            switch (new URL(details.url).hostname) {
                case 'last.test': return {type: 'http', host: '127.0.0.1', port: self.port};
                case 'kept.test': return {type: 'direct'};
                case 'nulled.test': return null;
                case 'later.test': return {type: 'gopher'};
            }
        };
        self.typedListener = details => { self.typed.push(details.url); };
        // No request comes from a tab or a window with these IDs.
        self.elsewhere = [];
        self.elsewhereListener = details => { self.elsewhere.push(details.url); };
        browser.proxy.onRequest.addListener(self.answer, {urls: ['*://*/*']}, ['requestHeaders']);
        browser.proxy.onRequest.addListener(self.onlyPromised, {urls: ['http://promised.test/*']});
        browser.proxy.onRequest.addListener(self.last, {urls: ['<all_urls>']});
        browser.proxy.onRequest.addListener(
            self.typedListener, {urls: ['<all_urls>'], types: ['main_frame']});
        browser.proxy.onRequest.addListener(
            self.elsewhereListener, {urls: ['<all_urls>'], tabId: 0});
        browser.proxy.onRequest.addListener(
            self.elsewhereListener, {urls: ['<all_urls>'], windowId: 0});
        for (const filter of [{}, {urls: []}, {urls: ['<all_urls>'], properties: ['title']},
                              {urls: ['<all_urls>'], incognito: 'no'},
                              {urls: ['<all_urls>'], types: ['page']}]) {
            try {
                browser.proxy.onRequest.addListener(() => {}, filter);
                self.refused.push(null);
            } catch (error) {
                self.refused.push(error.message);
            }
        }
        browser.proxy.onError.addListener(
            error => self.errors.push([error instanceof Error, error.message]));
        self.started = true;
    ''',
}

# What a fetch from the background gets: the page's text, or that it failed.
PROXY_FETCH = "(url => fetch(url).then(r => r.text(), error => 'failed: ' + error.name))"


def title(page):
    """The page's title, or None while it navigates."""
    try:
        return page.eval('document.title')
    except Exception:  # pylint: disable=broad-except
        return None


class FirefoxProxyTest(BrowserTest):
    """Firefox's proxy.onRequest and proxy.onError: listeners' answers, a
    ProxyInfo, a list of them, null or a promise of these, decide the proxy of
    a request, as far as their filters' URLs reach. Each answer builds on the
    one before, as in Firefox. An answer Firefox refuses, or a promise that
    rejects, goes to proxy.onError as an Error and changes nothing.
    WebSockets are asked about too, and a filter's types, tabId and windowId
    keep a listener to their requests. Without listeners, nothing is asked."""

    @classmethod
    def setUpClass(cls):
        # The proxy: the browser asks it for http://<host>/page, which it
        # answers by the path.
        cls.proxy = Server({
            '/page': (200, {'Content-Type': 'text/html'},
                      b'<!doctype html><title>Through the proxy</title>proxied'),
        })
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-proxy-'))
        xpi = cls.folder / 'add-on.xpi'
        with zipfile.ZipFile(xpi, 'w') as archive:
            for name, text in PROXY_ADD_ON.items():
                archive.writestr(name, text)
        cls.unpacked = unpack_xpi(xpi, cls.folder / 'unpacked')
        cls.browser_args = (f'--load-extension={cls.unpacked}',)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.proxy.stop()
        shutil.rmtree(cls.folder)

    def test_on_request(self):
        add_on = extension_id(self.unpacked)
        background = self.browser.extension_background(add_on)
        try:
            wait_for(lambda: background.eval('self.started === true'), what='the background script')
            background.eval(f'self.port = {self.proxy.port}')
            # A page in a tab.
            page = self.browser.new_tab('http://proxied.test/page')
            try:
                wait_for(lambda: title(page) == 'Through the proxy', timeout=30,
                         what='the page through the proxy')
            finally:
                self.browser.close_target(page)
            proxied_host = self.proxy.headers['/page']['Host']
            promised = background.eval(f'{PROXY_FETCH}("http://promised.test/page")')
            refused = background.eval(f'{PROXY_FETCH}("http://refused.test/page")')
            rejected = background.eval(f'{PROXY_FETCH}("http://rejected.test/page")')
            string = background.eval(f'{PROXY_FETCH}("http://string.test/page")')
            last = background.eval(f'{PROXY_FETCH}("http://last.test/page")')
            kept = background.eval(f'{PROXY_FETCH}("http://kept.test/page")')
            nulled = background.eval(f'{PROXY_FETCH}("http://nulled.test/page")')
            later = background.eval(f'{PROXY_FETCH}("http://later.test/page")')
            # A null in a list ends it: what follows isn't read.
            ended = background.eval(f'{PROXY_FETCH}("http://ended.test/page")')
            # The proxy doesn't speak WebSocket: only the question counts.
            background.eval('''new Promise(done => {
                const socket = new WebSocket('ws://socket.test/chat');
                socket.onerror = socket.onclose = () => done();
            })''')
            wait_for(lambda: len(background.eval('self.errors')) == 4, what='proxy.onError')
            seen = background.eval('self.seen')
            filtered = background.eval('self.filtered')
            errors = background.eval('self.errors')
            refused_filters = background.eval('self.refused')
            # The tab's favicon goes through the proxy too, whenever it loads.
            pages = self.proxy.requests.count('/page')
            # Without listeners, nothing is asked, and the request goes direct,
            # where .test names don't resolve.
            typed = background.eval('self.typed')
            elsewhere = background.eval('self.elsewhere')
            background.eval('''
                browser.proxy.onRequest.removeListener(self.answer);
                browser.proxy.onRequest.removeListener(self.onlyPromised);
                browser.proxy.onRequest.removeListener(self.last);
                browser.proxy.onRequest.removeListener(self.typedListener);
                browser.proxy.onRequest.removeListener(self.elsewhereListener);''')
            after = background.eval(f'{PROXY_FETCH}("http://proxied.test/page")')
            seen_after = background.eval('self.seen.length')
        finally:
            background.close()

        self.assertEqual(proxied_host, 'proxied.test')
        self.assertTrue(promised.endswith('</title>proxied'), promised)
        for text in (last, kept, later, ended):
            self.assertTrue(text.endswith('</title>proxied'), text)
        self.assertTrue(nulled.startswith('failed'), nulled)
        self.assertEqual(self.proxy.headers['/page']['Host'], 'ended.test')
        self.assertEqual(pages, 6)
        self.assertTrue(refused.startswith('failed'), refused)
        self.assertTrue(rejected.startswith('failed'), rejected)
        self.assertTrue(string.startswith('failed'), string)
        self.assertEqual(errors, [
            [True, 'ProxyInfoData: Invalid proxy server type: "gopher"'],
            [True, 'no proxy today'],
            [True, 'ProxyInfoData: proxyData must be an object or array of objects'],
            [True, 'ProxyInfoData: Invalid proxy server type: "gopher"']])
        self.assertIn('ws://socket.test/chat', [d['url'] for d in seen])
        self.assertEqual(typed, ['http://proxied.test/page'])
        self.assertEqual(elsewhere, [])
        self.assertEqual(filtered, ['http://promised.test/page'])
        first = next(d for d in seen if d['url'] == 'http://proxied.test/page')
        self.assertIsInstance(first.pop('requestId'), str)
        self.assertIsInstance(first.pop('timeStamp'), (int, float))
        self.assertGreater(first.pop('tabId'), 0)
        self.assertEqual(first, {'url': 'http://proxied.test/page', 'type': 'main_frame',
                                 'method': 'GET', 'frameId': 0, 'parentFrameId': -1,
                                 'incognito': False, 'thirdParty': False, 'fromCache': False,
                                 'urlClassification': {'firstParty': [], 'thirdParty': []},
                                 'cookieStoreId': 'firefox-default'})
        self.assertEqual(refused_filters, [
            'Type error for parameter filter (Property "urls" is required) for proxy.onRequest.',
            'Type error for parameter filter (Error processing urls: Array requires at least 1 '
            'items; you have 0) for proxy.onRequest.',
            'Type error for parameter filter (Unexpected property "properties") for '
            'proxy.onRequest.',
            'Type error for parameter filter (Error processing incognito: Expected boolean) for '
            'proxy.onRequest.',
            'Type error for parameter filter (Error processing types.0: Invalid enumeration value '
            '"page") for proxy.onRequest.'])
        self.assertTrue(after.startswith('failed'), after)
        self.assertEqual(seen_after, len(seen))
        self.assertEqual(self.proxy.requests.count('/page'), pages)
        self.assertFalse(self.browser.extension_errors(add_on))


class FirefoxProxySettingsTest(FirefoxTest):
    """Firefox's proxy.settings (dubna#140): an add-on's manual proxy takes the
    pages, but not the hosts of its passthrough, a domain with its subdomains.
    onChange fires once, with Firefox's value. A PAC script at a blob: URL,
    which PAC add-ons (ZeroOmega) make and revoke, decides too, and a set() or
    clear() right after it wins. clear() gives the settings back."""
    hosts = ('example.com', 'example.org', 'www.example.org')
    host_rules = ('MAP far.test ~NOTFOUND',)
    routes = {'/page': (200, {'Content-Type': 'text/html'},
                        b'<!doctype html><title>Direct</title>')}

    @classmethod
    def setUpClass(cls):
        cls.proxy = ProxyServer(answer=(200, {'Content-Type': 'text/html'},
                                        b'<!doctype html><title>Proxied</title>'))
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.proxy.stop()

    def way(self, host):
        """How the browser loads a page of `host`: "Direct" or "Proxied"."""
        page = self.browser.new_tab(f'http://{host}/page')
        try:
            return wait_for(lambda: title(page) in ('Direct', 'Proxied') and title(page),
                            what=f'the page of {host}')
        finally:
            self.browser.close_target(page)

    def test_proxy_settings(self):
        extension = self.load_extension(
            incognito_override='spanning',
            manifest={'permissions': ['proxy']},
            background=JS("""function background(port) {
              const settings = browser.proxy.settings;
              const changes = [];
              settings.onChange.addListener(details => changes.push(details));
              const pac = () => {
                const script = `function FindProxyForURL(url, host) {
                  return host == "example.com" ? "PROXY 127.0.0.1:${port}" : "DIRECT";
                }`;
                return URL.createObjectURL(
                  new Blob([script], {type: "application/x-ns-proxy-autoconfig"}));
              };
              const steps = {
                get: () => settings.get({}),
                manual: () => settings.set({value: {
                  proxyType: "manual", http: `127.0.0.1:${port}`, passthrough: "example.org"}}),
                changes: () => changes.splice(0),
                pac: () => {
                  const autoConfigUrl = pac();
                  const set = settings.set({value: {proxyType: "autoConfig", autoConfigUrl}});
                  URL.revokeObjectURL(autoConfigUrl);
                  return set;
                },
                pacThenNone: async () => {
                  settings.set({value: {proxyType: "autoConfig", autoConfigUrl: pac()}});
                  await settings.set({value: {proxyType: "none"}});
                  return (await settings.get({})).value.proxyType;
                },
                clear: () => settings.clear({}),
              };
              browser.test.onMessage.addListener(
                async step => browser.test.sendMessage(step, await steps[step]()));
            }""", str(self.proxy.port)))
        extension.startup()

        def run(step):
            extension.send_message(step)
            return extension.await_message(step)
        before = run('get')
        self.assertEqual(before['levelOfControl'], 'controllable_by_this_extension')
        self.assertEqual(before['value']['proxyType'], 'system')
        self.assertEqual(self.way('example.com'), 'Direct')

        self.assertIs(run('manual'), True)
        self.assertEqual(self.way('example.com'), 'Proxied')
        self.assertEqual(self.way('example.org'), 'Direct')
        self.assertEqual(self.way('www.example.org'), 'Direct')
        manual = run('get')
        self.assertEqual(manual, {
            'levelOfControl': 'controlled_by_this_extension',
            'value': {'proxyType': 'manual', 'http': f'127.0.0.1:{self.proxy.port}', 'ssl': '',
                      'socks': '', 'socksVersion': 5, 'proxyDNS': True, 'httpProxyAll': False,
                      'passthrough': 'example.org', 'autoConfigUrl': '', 'autoLogin': False}})
        self.assertEqual(run('changes'), [manual])

        self.assertIs(run('pac'), True)
        self.assertEqual(self.way('example.com'), 'Proxied')
        self.assertEqual(self.way('example.org'), 'Direct')
        self.assertTrue(run('get')['value']['autoConfigUrl'].startswith('blob:'))

        self.assertEqual(run('pacThenNone'), 'none')
        self.assertEqual(self.way('example.com'), 'Direct')

        self.assertIs(run('clear'), True)
        self.assertEqual(run('get'), before)
        self.assertIs(run('clear'), False)
        extension.unload()

    def test_chromium_value(self):
        """An add-on that takes this browser for Chrome by its extension URLs, as
        FoxyProxy does, sets Chromium's value. It needs no access to private
        windows for that, where Firefox's value does."""
        extension = self.load_extension(
            manifest={'permissions': ['proxy']},
            background=JS("""function background(port) {
              const settings = browser.proxy.settings;
              const values = {
                chromium: {mode: "fixed_servers", rules: {
                  singleProxy: {scheme: "http", host: "127.0.0.1", port}}},
                system: {mode: "system"},
                firefox: {proxyType: "none"},
              };
              browser.test.onMessage.addListener(async name => {
                const set = settings.set({value: values[name], scope: "regular"});
                browser.test.sendMessage(
                  "set", await set.then(() => "set", error => error.message));
              });
            }""", str(self.proxy.port)))
        extension.startup()
        for name, result, way in (
                ('chromium', 'set', 'Proxied'), ('system', 'set', 'Direct'),
                ('firefox', 'proxy.settings requires private browsing permission.', 'Direct')):
            with self.subTest(name):
                extension.send_message(name)
                self.assertEqual(extension.await_message('set'), result)
                self.assertEqual(self.way('example.com'), way)
        extension.unload()

    def test_proxy_dns(self):
        """proxyDNS says who looks up the host for a SOCKS proxy: the proxy
        gets the host's name or, from the browser, its address. By default a
        SOCKS 5 proxy looks it up and a SOCKS 4 one doesn't. webRequest's
        proxyInfo says the same."""
        extension = self.load_extension(
            incognito_override='spanning',
            manifest={'permissions': ['proxy', 'webRequest', '<all_urls>']},
            background=JS("""function background(port) {
              browser.webRequest.onBeforeRequest.addListener(
                ({proxyInfo}) => browser.test.sendMessage("proxyDNS", proxyInfo.proxyDNS),
                {urls: ["http://*/*"], types: ["main_frame"]});
              browser.test.onMessage.addListener(async value => {
                await browser.proxy.settings.set({value: {
                  proxyType: "manual", socks: `127.0.0.1:${port}`, ...value}});
                browser.test.sendMessage("set");
              });
            }""", str(self.proxy.port)))
        extension.startup()
        # example.com is 127.0.0.1 in this browser, and far.test nowhere.
        for value, remote in (({'socksVersion': 4}, False),
                              ({'socksVersion': 4, 'proxyDNS': True}, True),
                              ({'socksVersion': 5}, True),
                              ({'socksVersion': 5, 'proxyDNS': False}, False)):
            with self.subTest(value):
                extension.send_message(value)
                extension.await_message('set')
                host = 'far.test' if remote else 'example.com'
                del self.proxy.requests[:]
                page = self.browser.new_tab(f'http://{host}/page')
                self.assertIs(extension.await_message('proxyDNS'), remote)
                # The browser's own requests go through the proxy too.
                kind = 'socks' if value['socksVersion'] == 5 else 'socks4'
                target = 'far.test:80' if remote else '127.0.0.1:80'
                wait_for(lambda: (kind, target) in [r[:2] for r in self.proxy.requests],
                         what=f'a request for {target} at the {kind} proxy')
                self.browser.close_target(page)
        extension.unload()

    def test_proxy_dns_of_pac_script(self):
        """With an add-on's PAC script, Firefox has a SOCKS 5 proxy look up the
        host whatever proxyDNS says, and a SOCKS 4 one unless it is false."""
        extension = self.load_extension(
            incognito_override='spanning',
            manifest={'permissions': ['proxy']},
            background=JS("""function background(port) {
              browser.test.onMessage.addListener(async (type, value) => {
                const script =
                  `function FindProxyForURL() { return "${type} 127.0.0.1:${port}"; }`;
                await browser.proxy.settings.set({value: {
                  proxyType: "autoConfig",
                  autoConfigUrl: "data:application/x-ns-proxy-autoconfig," +
                    encodeURIComponent(script),
                  ...value}});
                browser.test.sendMessage("set");
              });
            }""", str(self.proxy.port)))
        extension.startup()
        # "SOCKS" is SOCKS 4 in a PAC script.
        for name, value, request in (
                ('SOCKS', {}, ('socks4', 'far.test:80')),
                ('SOCKS', {'proxyDNS': False}, ('socks4', '127.0.0.1:80')),
                ('SOCKS5', {'proxyDNS': False}, ('socks', 'far.test:80'))):
            with self.subTest(name, **value):
                extension.send_message(name, value)
                extension.await_message('set')
                host = 'far.test' if request[1] == 'far.test:80' else 'example.com'
                del self.proxy.requests[:]
                page = self.browser.new_tab(f'http://{host}/page')
                wait_for(lambda: request in [r[:2] for r in self.proxy.requests],
                         what=f'the request {request} at the proxy')
                self.browser.close_target(page)
        extension.unload()


class FirefoxProxyAutoLoginTest(FirefoxTest):
    """The autoLogin of Firefox's proxy.settings: a proxy that asks for a login
    gets the saved one without the dialog. Without autoLogin, or once the proxy
    refused that login, the dialog shows."""
    host_rules = ('MAP *.test ~NOTFOUND',)
    prefs = {'https_only_mode_enabled': False}  # The proxy speaks plain HTTP.

    @classmethod
    def setUpClass(cls):
        cls.logins = []
        cls.accepts = 'user:pass'

        def answer(headers):
            given = headers.get('proxy-authorization')
            login = given and base64.b64decode(given.split()[1]).decode()
            cls.logins.append((headers.get('host'), login))
            if login == cls.accepts:
                return (200, {'Content-Type': 'text/html', 'Connection': 'close'},
                        b'<!doctype html><link rel="icon" href="data:,"><title>Proxied</title>')
            return (407, {'Content-Type': 'text/html', 'Connection': 'close',
                          'Proxy-Authenticate': 'Basic realm="office"'}, b'')

        cls.proxy = ProxyServer(answer=answer)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.proxy.stop()

    def save_login(self):
        """Saves user:pass for the proxy, as its dialog would."""
        passwords = self.browser.new_tab('chrome://password-manager')
        wait_for(lambda: passwords.eval('!!chrome.passwordsPrivate'),
                 what='chrome://password-manager')
        passwords.eval("chrome.passwordsPrivate.addPassword({url: 'https://proxy.example/', "
                       "username: 'user', password: 'pass', note: '', useAccountStore: false})")
        self.browser.quit()
        with sqlite3.connect(self.browser.profile / 'Default/Login Data') as db:
            changed = db.execute(
                "UPDATE logins SET scheme = 1, signon_realm = ?, origin_url = ? "  # 1: Basic
                "WHERE username_value = 'user'",
                (f'127.0.0.1:{self.proxy.port}/office', f'http://127.0.0.1:{self.proxy.port}/'))
            self.assertEqual(changed.rowcount, 1)
        self.browser.start()

    def test_auto_login(self):
        self.save_login()
        extension = self.load_extension(
            incognito_override='spanning',
            manifest={'permissions': ['proxy']},
            background=JS("""function background(port) {
              browser.test.onMessage.addListener(async autoLogin => {
                await browser.proxy.settings.set({value: {
                  proxyType: "manual", http: `127.0.0.1:${port}`, autoLogin}});
                browser.test.sendMessage("set");
              });
            }""", str(self.proxy.port)))
        extension.startup()

        def set_auto_login(value):
            extension.send_message(value)
            extension.await_message('set')

        def asked(host):
            """The logins the proxy gets for a page before the dialog shows."""
            page = self.browser.new_tab(f'http://{host}/')
            self.browser.wait_view('LoginView')
            self.browser.close_target(page)
            wait_for(lambda: not self.browser.views('LoginView'), what='the dialog to go')
            return [login for asked_host, login in self.logins if asked_host == host and login]

        set_auto_login(False)
        self.assertEqual(asked('off.test'), [])

        set_auto_login(True)
        page = self.browser.new_tab('http://on.test/')
        wait_for(lambda: title(page) == 'Proxied', what='the page through the proxy')
        self.assertEqual(self.browser.views('LoginView'), [])
        self.assertIn(('on.test', 'user:pass'), self.logins)
        self.browser.close_target(page)

        # The saved login isn't sent over and over.
        type(self).accepts = None
        self.assertLessEqual(len(asked('refused.test')), 3)
        extension.unload()


PROXY_DETAILS_ADD_ON = {
    'manifest.json': json.dumps({
        'manifest_version': 2,
        'name': 'Firefox proxy details test add-on',
        'version': '1',
        'browser_specific_settings': {'gecko': {'id': 'firefox-proxy-details@oganesson.test'}},
        'background': {'scripts': ['background.js']},
        'permissions': ['proxy', 'cookies', 'tabs', '<all_urls>'],
    }),
    'background.js': '''
        self.seen = [];
        self.images = [];
        browser.proxy.onRequest.addListener(details => {
            self.seen.push(details);
            return {type: 'http', host: '127.0.0.1', port: self.port};
        }, {urls: ['<all_urls>']});
        browser.proxy.onRequest.addListener(
            details => { self.images.push(details.url); },
            {urls: ['<all_urls>'], types: ['image']});
        self.started = true;
    ''',
}


class FirefoxProxyDetailsTest(BrowserTest):
    """The details of Firefox's proxy.onRequest: the tab, the frame, the type,
    the method and the full URL of a request, and its container, by which
    add-ons such as Multi-Account Containers and Container Proxy pick a proxy.
    The proxy is resolved in the network service, which knows none of them."""

    @classmethod
    def setUpClass(cls):
        cls.proxy = Server({
            '/page': (200, {'Content-Type': 'text/html'}, b'''<!doctype html>
                <title>In a container</title><img src="http://image.test/image">
                <script>
                    new WebSocket('ws://socket.test/chat');
                    fetch('https://secure.test/path?query', {method: 'POST', mode: 'no-cors'})
                        .catch(() => {});
                </script>'''),
            '/image': (200, {'Content-Type': 'image/svg+xml'},
                       b'<svg xmlns="http://www.w3.org/2000/svg"/>'),
        })
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-proxy-details-'))
        xpi = cls.folder / 'add-on.xpi'
        with zipfile.ZipFile(xpi, 'w') as archive:
            for name, text in PROXY_DETAILS_ADD_ON.items():
                archive.writestr(name, text)
        cls.unpacked = unpack_xpi(xpi, cls.folder / 'unpacked')
        cls.browser_args = (f'--load-extension={cls.unpacked}',)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.proxy.stop()
        shutil.rmtree(cls.folder)

    def test_details_in_a_container(self):
        background = self.browser.extension_background(extension_id(self.unpacked))
        urls = {'http://page.test/page': ('main_frame', 'GET', False),
                'http://image.test/image': ('image', 'GET', True),
                'ws://socket.test/chat': ('websocket', 'GET', True),
                'https://secure.test/path?query': ('xmlhttprequest', 'POST', True)}
        try:
            wait_for(lambda: background.eval('self.started === true'), what='the background script')
            background.eval(f'self.port = {self.proxy.port}')
            tab = background.eval("""browser.tabs.create({
                url: 'http://page.test/page', cookieStoreId: 'firefox-container-2',
            }).then(tab => tab.id)""")
            wait_for(lambda: set(urls) <= {d['url'] for d in background.eval('self.seen')},
                     what='the page\'s requests to ask the add-on')
            seen = background.eval('self.seen')
            images = background.eval('self.images')
            background.eval(f'browser.tabs.remove({tab})')
        finally:
            background.close()

        for url, (kind, method, third_party) in urls.items():
            # Before each request, uBlock Origin's DNS lookup asks for its
            # proxy, which has no more than the URL and the container.
            details = next(d for d in seen if d['url'] == url and d['type'] != 'speculative')
            with self.subTest(url=url):
                self.assertEqual(details['type'], kind)
                self.assertEqual(details['method'], method)
                self.assertEqual(details['thirdParty'], third_party)
                self.assertEqual(details['urlClassification'], {'firstParty': [], 'thirdParty': []})
                self.assertEqual(details['tabId'], tab)
                self.assertEqual(details['frameId'], 0)
                self.assertEqual(details['cookieStoreId'], 'firefox-container-2')
        # Every request to these hosts names the container, a connection opened
        # ahead of a request and uBlock Origin's lookups among them: a host of
        # a container's proxy must not go to the local DNS.
        ours = [d for d in seen if re.match(r'\w+://(page|image|socket|secure)\.test/', d['url'])]
        self.assertEqual({d['cookieStoreId'] for d in ours}, {'firefox-container-2'})
        self.assertIn('http://image.test/image', images)
        self.assertNotIn('http://page.test/page', images)


class FirefoxProxyBypassTest(BrowserTest):
    """Firefox's proxy.onRequest for a request to a host on the browser's
    proxy exceptions (the bypass list of a fixed proxy, Firefox's
    network.proxy.no_proxies_on): the add-on is asked, as in Firefox, and the
    request goes direct whatever it answers. A host off the list takes the
    add-on's proxy, as without exceptions."""

    @classmethod
    def setUpClass(cls):
        page = (200, {'Content-Type': 'text/html'}, b'<!doctype html><title>Direct</title>direct')
        cls.server = Server({'/page': page})
        cls.proxy = Server({'/page': (200, {'Content-Type': 'text/html'},
                                      b'<!doctype html><title>Through the proxy</title>proxied')})
        # The browser's fixed proxy, which nothing reaches.
        with socket.socket() as closed:
            closed.bind(('127.0.0.1', 0))
            port = closed.getsockname()[1]
        cls.prefs = {'proxy': {'mode': 'fixed_servers', 'server': f'127.0.0.1:{port}',
                               'bypass_list': 'bypassed.test'}}
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-proxy-bypass-'))
        xpi = cls.folder / 'add-on.xpi'
        with zipfile.ZipFile(xpi, 'w') as archive:
            for name, text in PROXY_ADD_ON.items():
                archive.writestr(name, text)
        cls.unpacked = unpack_xpi(xpi, cls.folder / 'unpacked')
        cls.browser_args = (f'--load-extension={cls.unpacked}',
                            f'--host-resolver-rules=MAP bypassed.test 127.0.0.1:{cls.server.port}')
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.server.stop()
        cls.proxy.stop()
        shutil.rmtree(cls.folder)

    def test_bypassed_host(self):
        background = self.browser.extension_background(extension_id(self.unpacked))
        try:
            wait_for(lambda: background.eval('self.started === true'), what='the background script')
            background.eval(f'self.port = {self.proxy.port}')
            bypassed = background.eval(f'{PROXY_FETCH}("http://bypassed.test/page")')
            # The request doesn't wait for the add-on's answer.
            wait_for(lambda: background.eval(
                'self.seen.some(d => d.url === "http://bypassed.test/page")'),
                what='proxy.onRequest for the bypassed host')
            proxied = background.eval(f'{PROXY_FETCH}("http://proxied.test/page")')
        finally:
            background.close()
        self.assertTrue(bypassed.endswith('</title>direct'), bypassed)
        self.assertEqual(self.server.requests, ['/page'])
        self.assertTrue(proxied.endswith('</title>proxied'), proxied)
        self.assertEqual(self.proxy.headers['/page']['Host'], 'proxied.test')
        self.assertEqual(self.proxy.requests, ['/page'])



PROXY_INFO_ADD_ON = {
    'manifest.json': json.dumps({
        'manifest_version': 2,
        'name': 'Firefox proxyInfo test add-on',
        'version': '1',
        'browser_specific_settings': {'gecko': {'id': 'firefox-proxy-info@oganesson.test'}},
        'background': {'scripts': ['background.js']},
        'permissions': ['proxy', 'webRequest', 'webRequestBlocking', '<all_urls>'],
    }),
    # self.port is the test's proxy, and self.closedPort a port that
    # nothing listens on.
    'background.js': """
        self.asked = [];
        self.events = [];
        browser.proxy.onRequest.addListener(details => {
            self.asked.push(details.url);
            switch (new URL(details.url).hostname) {
                case 'direct.test': return {type: 'direct'};
                case 'closed.test': return {type: 'http', host: '127.0.0.1', port: self.closedPort};
                default: return {type: 'http', host: '127.0.0.1', port: self.port};
            }
        }, {urls: ['<all_urls>']});
        for (const name of ['onBeforeRequest', 'onBeforeSendHeaders', 'onSendHeaders',
                            'onHeadersReceived', 'onResponseStarted', 'onCompleted',
                            'onErrorOccurred']) {
            browser.webRequest[name].addListener(details => {
                self.events.push({name, url: details.url, proxyInfo: details.proxyInfo});
            }, {urls: ['<all_urls>']});
        }
        browser.webRequest.onBeforeRequest.addListener(
            () => ({redirectUrl: 'http://proxied.test/page?redirected'}),
            {urls: ['http://redirected.test/*']}, ['blocking']);
        self.started = true;
    """,
}


class FirefoxProxyInfoTest(BrowserTest):
    """proxyInfo in webRequest's events before the response: as in Firefox,
    the proxy is asked of proxy.onRequest, once, before onBeforeRequest."""

    @classmethod
    def setUpClass(cls):
        cls.proxy = Server({
            '/page': (200, {'Content-Type': 'text/html', 'Access-Control-Allow-Origin': '*'},
                      b'<!doctype html>proxied'),
        })
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-proxy-info-'))
        xpi = cls.folder / 'add-on.xpi'
        with zipfile.ZipFile(xpi, 'w') as archive:
            for name, text in PROXY_INFO_ADD_ON.items():
                archive.writestr(name, text)
        cls.unpacked = unpack_xpi(xpi, cls.folder / 'unpacked')
        cls.browser_args = (f'--load-extension={cls.unpacked}',)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.proxy.stop()
        shutil.rmtree(cls.folder)

    def test_events(self):
        with socket.socket() as unused:
            unused.bind(('127.0.0.1', 0))
            closed = unused.getsockname()[1]
        background = self.browser.extension_background(extension_id(self.unpacked))
        self.addCleanup(background.close)
        wait_for(lambda: background.eval('self.started === true'), what='the background script')
        background.eval(f'self.port = {self.proxy.port}; self.closedPort = {closed}')

        def events(url, last):
            """The proxy's port in each event of the request to `url`, up to
            the event `last`: None for a direct connection, and 'missing' in an
            event without proxyInfo."""
            def ours():
                return [e for e in background.eval('self.events') if e['url'] == url]
            wait_for(lambda: any(e['name'] == last for e in ours()), what=f'{last} for {url}')
            return {e['name']: e['proxyInfo'] and e['proxyInfo']['port']
                    if 'proxyInfo' in e else 'missing' for e in ours()}

        background.eval(f'{PROXY_FETCH}("http://proxied.test/page")')
        self.assertEqual(events('http://proxied.test/page', 'onCompleted'), {
            name: self.proxy.port
            for name in ('onBeforeRequest', 'onBeforeSendHeaders', 'onSendHeaders',
                         'onHeadersReceived', 'onResponseStarted', 'onCompleted')})
        # The network service's question took the answer of the first one.
        self.assertEqual(background.eval('self.asked').count('http://proxied.test/page'), 1)

        # .test names don't resolve.
        background.eval(f'{PROXY_FETCH}("http://direct.test/page").catch(() => {{}})')
        seen = events('http://direct.test/page', 'onErrorOccurred')
        self.assertEqual((seen['onBeforeRequest'], seen['onErrorOccurred']), (None, None))

        background.eval(f'{PROXY_FETCH}("http://closed.test/page").catch(() => {{}})')
        seen = events('http://closed.test/page', 'onErrorOccurred')
        self.assertEqual((seen['onBeforeRequest'], seen['onErrorOccurred']), (closed, closed))

        # A redirect has another URL, whose proxy is asked too.
        background.eval(f'{PROXY_FETCH}("http://redirected.test/page")')
        seen = events('http://proxied.test/page?redirected', 'onCompleted')
        self.assertEqual(seen['onBeforeRequest'], self.proxy.port)
        self.assertEqual(
            background.eval('self.asked').count('http://proxied.test/page?redirected'), 1)

        background.eval("""new Promise(done => {
            const socket = new WebSocket('ws://socket.test/chat');
            socket.onerror = socket.onclose = () => done();
        })""")
        self.assertEqual(events('ws://socket.test/chat', 'onErrorOccurred')['onBeforeRequest'],
                         self.proxy.port)


class FirefoxProxyStartTest(BrowserTest):
    """Firefox's proxy.onRequest from the browser's start: a tab restored at
    the start waits for the background of an add-on that listened before, and
    loads through its proxy."""

    # Continue where you left off, so that a restart restores the tab.
    prefs = {'session': {'restore_on_startup': 1}}

    @classmethod
    def setUpClass(cls):
        # A page from the cache would ask no proxy.
        headers = {'Content-Type': 'text/html', 'Cache-Control': 'no-store'}
        cls.server = Server({
            '/page': (200, headers, b'<!doctype html><title>Direct</title>direct')})
        cls.proxy = Server({
            '/page': (200, headers, b'<!doctype html><title>Through the proxy</title>proxied')})
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-proxy-start-'))
        xpi = cls.folder / 'add-on.xpi'
        with zipfile.ZipFile(xpi, 'w') as archive:
            archive.writestr('manifest.json', json.dumps({
                'manifest_version': 2,
                'name': 'Firefox proxy start test add-on',
                'version': '1',
                'browser_specific_settings': {'gecko': {'id': 'firefox-proxy-start@oganesson.test'}},
                'background': {'scripts': ['background.js']},
                'permissions': ['proxy', '<all_urls>'],
            }))
            # It is slow to start, so that the tab's request always comes first.
            archive.writestr('background.js', f"""
                const start = Date.now();
                while (Date.now() - start < 3000) {{}}
                browser.proxy.onRequest.addListener(
                    () => ({{type: 'http', host: '127.0.0.1', port: {cls.proxy.port}}}),
                    {{urls: ['http://start.test/*']}});
                self.started = true;
            """)
        cls.unpacked = unpack_xpi(xpi, cls.folder / 'unpacked')
        cls.browser_args = (f'--load-extension={cls.unpacked}',
                            f'--host-resolver-rules=MAP start.test 127.0.0.1:{cls.server.port}')
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.server.stop()
        cls.proxy.stop()
        shutil.rmtree(cls.folder)

    def test_restored_tab(self):
        background = self.browser.extension_background(extension_id(self.unpacked))
        try:
            wait_for(lambda: background.eval('self.started === true'), what='the background script')
        finally:
            background.close()
        page = self.browser.new_tab('http://start.test/page')
        wait_for(lambda: title(page) == 'Through the proxy', what='the page through the proxy')
        self.assertEqual(self.proxy.requests.count('/page'), 1)

        self.browser.quit()
        self.browser.start()
        page = self.browser.page('http://start.test/page')
        wait_for(lambda: title(page) in ('Through the proxy', 'Direct'), timeout=30,
                 what='the restored tab to load')
        self.assertEqual(title(page), 'Through the proxy')
        self.assertEqual(self.proxy.requests.count('/page'), 2)
        self.assertNotIn('/page', self.server.requests)

PROXY_AUTHORIZATION_ADD_ON = {
    'manifest.json': json.dumps({
        'manifest_version': 2,
        'name': 'Firefox proxy authorization test add-on',
        'version': '1',
        'browser_specific_settings': {'gecko': {'id': 'firefox-proxy-auth@oganesson.test'}},
        'background': {'scripts': ['background.js']},
        'permissions': ['proxy', 'webRequest', '<all_urls>'],
    }),
    # The test sets self.answers, the proxy of each host.
    'background.js': """
        self.answers = {};
        self.errors = [];
        self.sent = [];
        browser.proxy.onRequest.addListener(
            details => self.answers[new URL(details.url).hostname] || {type: 'direct'},
            {urls: ['<all_urls>']});
        browser.proxy.onError.addListener(error => self.errors.push(error.message));
        browser.webRequest.onSendHeaders.addListener(
            details => self.sent.push(...details.requestHeaders.map(h => h.name.toLowerCase())),
            {urls: ['http://*.test/*']}, ['requestHeaders']);
        self.started = true;
    """,
}


class RecordingProxy:
    """An HTTP proxy that keeps its connections open, and records each
    request's target, Proxy-Authorization (or None) and connection (the
    browser's port). It refuses each CONNECT."""

    def __init__(self):
        self.requests = []
        requests = self.requests

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'

            def reply(self, status):
                if self.headers.get('User-Agent', '').startswith('Mozilla/'):
                    requests.append((self.path, self.headers.get('Proxy-Authorization'),
                                     self.client_address[1]))
                self.send_response(status)
                self.send_header('Content-Length', '7')
                self.end_headers()
                self.wfile.write(b'proxied')

            def do_GET(self):
                self.reply(200)

            def do_CONNECT(self):
                self.reply(502)

            def log_message(self, *args):
                pass

        self.httpd = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def stop(self):
        self.httpd.shutdown()


class FirefoxProxyAuthorizationTest(BrowserTest):
    """proxyAuthorizationHeader of a proxy.onRequest answer: the proxy it is
    given for gets it as Proxy-Authorization, for http: and on CONNECT, and
    no other proxy of the list, origin server, webRequest listener or NetLog
    does. A connection made with one header serves no request with another."""

    @classmethod
    def setUpClass(cls):
        cls.server = Server({'/page': (200, {'Content-Type': 'text/plain'}, b'direct')})
        cls.proxy = RecordingProxy()
        with socket.socket() as closed:
            closed.bind(('127.0.0.1', 0))
            cls.closed_port = closed.getsockname()[1]
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-proxy-auth-'))
        xpi = cls.folder / 'add-on.xpi'
        with zipfile.ZipFile(xpi, 'w') as archive:
            for name, text in PROXY_AUTHORIZATION_ADD_ON.items():
                archive.writestr(name, text)
        cls.unpacked = unpack_xpi(xpi, cls.folder / 'unpacked')
        cls.net_log = cls.folder / 'net.json'
        cls.browser_args = (f'--load-extension={cls.unpacked}', f'--log-net-log={cls.net_log}',
                            f'--host-resolver-rules=MAP origin.test 127.0.0.1:{cls.server.port}')
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.server.stop()
        cls.proxy.stop()
        shutil.rmtree(cls.folder)

    def test_proxy_authorization_header(self):
        live = {'type': 'http', 'host': '127.0.0.1', 'port': self.proxy.port}
        dead = {**live, 'port': self.closed_port, 'proxyAuthorizationHeader': 'Basic dead-secret'}
        one = {**live, 'proxyAuthorizationHeader': 'Basic one-secret'}
        two = {**live, 'proxyAuthorizationHeader': 'Basic two-secret'}
        answers = {
            'one.test': one, 'two.test': two, 'none.test': live, 'tunnel.test': one,
            'next.test': [dead, live], 'origin.test': [dead, {'type': 'direct'}],
            'broken.test': {**live, 'proxyAuthorizationHeader': 'Basic x\r\nInjected: 1'},
        }
        background = self.browser.extension_background(extension_id(self.unpacked))
        try:
            wait_for(lambda: background.eval('self.started === true'), what='the background script')
            background.eval(f'self.answers = {json.dumps(answers)}, 0')

            def fetch(url):
                return background.eval(f'{PROXY_FETCH}({json.dumps(url)})')

            for host in ('one', 'two', 'none', 'next'):
                self.assertEqual(fetch(f'http://{host}.test/page'), 'proxied', host)
            # The connection of one.test's header is still open.
            self.assertEqual(fetch('http://one.test/again'), 'proxied')
            self.assertEqual(fetch('https://tunnel.test/page'), 'failed: TypeError')
            self.assertEqual(fetch('http://origin.test/page'), 'direct')
            self.assertEqual(fetch('http://broken.test/page'), 'failed: TypeError')
            wait_for(lambda: background.eval('self.errors.length'), what='proxy.onError')
            errors = background.eval('self.errors')
            sent = background.eval('self.sent')

            # The browser writes its NetLog in batches: more requests push
            # the first ones out.
            def logged():
                fetch('http://none.test/more')
                return 'Proxy-Authorization: [' in self.net_log.read_text(errors='replace')

            wait_for(logged, what='the header in the NetLog')
        finally:
            background.close()
        got = {}
        for target, header, connection in self.proxy.requests:
            got.setdefault(target, (header, connection))
        self.assertEqual({target: header for target, (header, _) in got.items()}, {
            'http://one.test/page': 'Basic one-secret',
            'http://two.test/page': 'Basic two-secret',
            'http://none.test/page': None,
            'http://next.test/page': None,
            'http://one.test/again': 'Basic one-secret',
            'tunnel.test:443': 'Basic one-secret',
            'http://none.test/more': None,
        })
        headers = {}
        for _, header, connection in self.proxy.requests:
            headers.setdefault(connection, set()).add(header)
        self.assertTrue(all(len(each) == 1 for each in headers.values()), self.proxy.requests)
        self.assertNotIn('Proxy-Authorization', self.server.headers['/page'])
        self.assertIn('user-agent', sent)
        self.assertNotIn('proxy-authorization', sent)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn('ProxyInfoData: Invalid proxy server authorization header', errors[0])
        self.assertNotIn('-secret', self.net_log.read_text(errors='replace'))


class RecordingSocksProxy:
    """A SOCKS 4 and 5 proxy that keeps its connections open. `requests` has
    the path of each HTTP request through it, with the host it was asked for,
    the login (username and password for SOCKS 5, the username for SOCKS 4,
    None for none) and the connection (the browser's port). `logins` has each
    SOCKS 5 login; it refuses those with the password "wrong"."""

    def __init__(self):
        self.requests = {}
        self.logins = []
        proxy = self

        class Handler(socketserver.StreamRequestHandler):

            def read(self, size):
                data = self.rfile.read(size)
                if len(data) < size:
                    raise ConnectionError('closed')
                return data

            def text(self):
                return self.read(self.read(1)[0]).decode()

            def until_null(self):
                data = b''
                while (byte := self.read(1)) != b'\0':
                    data += byte
                return data.decode()

            def socks4(self):
                address = self.read(7)[3:]
                login = self.until_null()
                # SOCKS 4a: 0.0.0.x, and the host's name follows.
                host = (self.until_null() if address[:3] == b'\0\0\0'
                        else socket.inet_ntoa(address))
                self.wfile.write(b'\0\x5a' + b'\0' * 6)
                return login, host

            def socks5(self):
                login = None
                if 2 in self.read(self.read(1)[0]):
                    self.wfile.write(b'\x05\x02')
                    self.read(1)
                    login = (self.text(), self.text())
                    proxy.logins.append(login)
                    if login[1] == 'wrong':
                        self.wfile.write(b'\x01\x01')
                        raise ConnectionError('refused')
                    self.wfile.write(b'\x01\x00')
                else:
                    self.wfile.write(b'\x05\x00')
                self.read(4)
                host = self.text()
                self.read(2)
                self.wfile.write(b'\x05\x00\x00\x01' + b'\0' * 6)
                return login, host

            def handle(self):
                try:
                    login, host = self.socks4() if self.read(1) == b'\x04' else self.socks5()
                    while line := self.rfile.readline():
                        while self.rfile.readline().strip():
                            pass
                        path = line.split()[1].decode()
                        proxy.requests[path] = (host, login, self.client_address[1])
                        self.wfile.write(b'HTTP/1.1 200 OK\r\nContent-Length: 7\r\n\r\nproxied')
                except ConnectionError:
                    pass

        self.server = socketserver.ThreadingTCPServer(('127.0.0.1', 0), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()


# An add-on that only watches the requests whose proxies another one chooses.
PROXY_WATCHER_ADD_ON = {
    'manifest.json': json.dumps({
        'manifest_version': 2,
        'name': 'Firefox proxy watcher test add-on',
        'version': '1',
        'browser_specific_settings': {'gecko': {'id': 'firefox-proxy-watcher@oganesson.test'}},
        'background': {'scripts': ['background.js']},
        'permissions': ['webRequest', '<all_urls>'],
    }),
    'background.js': 'self.started = true;',
}

# Keeps the proxyInfo of each request in self.infos.
RECORD_PROXY_INFO = """
    self.infos = {};
    for (const name of ['onBeforeRequest', 'onCompleted']) {
        browser.webRequest[name].addListener(
            ({url, proxyInfo}) => { self.infos[name + ' ' + new URL(url).pathname] = proxyInfo; },
            {urls: ['http://page.test/*']});
    }
    0
"""


class FirefoxProxyLoginTest(BrowserTest):
    """The username, password, connectionIsolationKey, failoverTimeout and
    proxyDNS of a proxy.onRequest answer. A SOCKS 5 proxy gets the login, the
    NetLog doesn't, and webRequest gives all of it but the password to the
    add-on that chose the proxy and nothing to another; connections with
    different logins or isolation keys are never shared; a proxy that refused
    the login is tried again after its failoverTimeout."""

    @classmethod
    def setUpClass(cls):
        cls.socks = RecordingSocksProxy()
        cls.http = RecordingProxy()
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-proxy-login-'))

        def unpacked(add_on, name):
            xpi = cls.folder / f'{name}.xpi'
            with zipfile.ZipFile(xpi, 'w') as archive:
                for file, text in add_on.items():
                    archive.writestr(file, text)
            return unpack_xpi(xpi, cls.folder / name)

        cls.unpacked = unpacked(PROXY_AUTHORIZATION_ADD_ON, 'chooser')
        cls.watcher = unpacked(PROXY_WATCHER_ADD_ON, 'watcher')
        cls.net_log = cls.folder / 'net.json'
        # Only local.test resolves in the browser.
        cls.browser_args = (
            f'--load-extension={cls.unpacked},{cls.watcher}', f'--log-net-log={cls.net_log}',
            '--host-resolver-rules=MAP local.test 127.0.0.1, MAP *.test ~NOTFOUND',
            '--disable-features=HttpsUpgrades')
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.socks.stop()
        cls.http.stop()
        shutil.rmtree(cls.folder)

    def setUp(self):
        self.background = self.browser.extension_background(extension_id(self.unpacked))
        self.addCleanup(self.background.close)
        wait_for(lambda: self.background.eval('self.started === true'),
                 what='the background script')

    def fetch(self, url, answer):
        """What a request to `url` gets when the add-on answers `answer`."""
        host = url.split('/')[2]
        self.background.eval(f'self.answers[{json.dumps(host)}] = {json.dumps(answer)}, 0')
        return self.background.eval(f'{PROXY_FETCH}({json.dumps(url)})')

    def proxy(self, kind='socks', **options):
        port = (self.http if kind == 'http' else self.socks).port
        return {'type': kind, 'host': '127.0.0.1', 'port': port, **options}

    def test_login_and_isolation_key(self):
        watcher = self.browser.extension_background(extension_id(self.watcher))
        self.addCleanup(watcher.close)
        wait_for(lambda: watcher.eval('self.started === true'), what="the watcher's script")
        for add_on in (self.background, watcher):
            add_on.eval(RECORD_PROXY_INFO)
        one = {'username': 'one-secret-name', 'password': 'one-secret'}
        two = {'username': 'one-secret-name', 'password': 'two-secret'}
        key = {**one, 'connectionIsolationKey': 'key-secret'}
        for path, options in (('one', one), ('two', two), ('key', key), ('key-again', key),
                              ('one-again', one), ('none', {})):
            self.assertEqual(self.fetch(f'http://same.test/{path}', self.proxy(**options)),
                             'proxied', path)
        for path, options in (('a', {'connectionIsolationKey': 'a'}),
                              ('b', {'connectionIsolationKey': 'b'}), ('none', {})):
            self.assertEqual(self.fetch(f'http://http.test/{path}', self.proxy('http', **options)),
                             'proxied', path)
        # A web page's request, because an add-on sees none of another's.
        self.background.eval(f'self.answers["page.test"] = {json.dumps(self.proxy(**key))}, 0')
        page = self.browser.new_tab('http://page.test/page')
        for add_on in (self.background, watcher):
            wait_for(lambda: add_on.eval('"onCompleted /page" in self.infos'),
                     what="the page's proxyInfo")
        self.browser.close_target(page)
        infos, watched = self.background.eval('self.infos'), watcher.eval('self.infos')

        # The browser writes its NetLog in batches: more requests push the
        # first ones out.
        def logged():
            self.fetch('http://more.test/more', self.proxy())
            return 'http://same.test/none' in self.net_log.read_text(errors='replace')

        wait_for(logged, what='the requests in the NetLog')

        requests = {path: request for path, request in self.socks.requests.items()
                    if request[0] == 'same.test'}
        login_one, login_two = tuple(one.values()), tuple(two.values())
        self.assertEqual({path: login for path, (_, login, _) in requests.items()}, {
            '/one': login_one, '/two': login_two, '/key': login_one, '/key-again': login_one,
            '/one-again': login_one, '/none': None})
        connections = {path: request[2] for path, request in requests.items()}
        self.assertEqual(connections['/one'], connections['/one-again'])
        self.assertEqual(connections['/key'], connections['/key-again'])
        self.assertEqual(
            len({connections[path] for path in ('/one', '/two', '/key', '/none')}), 4, connections)
        http_connections = {connection for target, _, connection in self.http.requests
                            if target.startswith('http://http.test/')}
        self.assertEqual(len(http_connections), 3, self.http.requests)
        plain = {'host': '127.0.0.1', 'port': self.socks.port, 'type': 'socks', 'proxyDNS': True}
        for event in ('onBeforeRequest', 'onCompleted'):
            self.assertEqual(infos[f'{event} /page'], {
                **plain, 'username': 'one-secret-name', 'connectionIsolationKey': 'key-secret',
                'proxyAuthorizationHeader': '', 'failoverTimeout': 10})
            self.assertEqual(watched[f'{event} /page'], {**plain, 'username': ''})
        self.assertNotIn('-secret', self.net_log.read_text(errors='replace'))

    def test_refused_login_and_failover_timeout(self):
        wrong = self.proxy(username='retry', password='wrong', failoverTimeout=5)
        self.assertEqual(self.fetch('http://refused.test/', wrong), 'failed: TypeError')

        def tries():
            return self.socks.logins.count(('retry', 'wrong'))

        proxies = [wrong, self.proxy()]
        self.assertEqual(self.fetch('http://retry.test/first', proxies), 'proxied')
        first = tries()
        self.assertGreaterEqual(first, 2)
        self.assertEqual(self.fetch('http://retry.test/second', proxies), 'proxied')
        self.assertEqual(tries(), first)
        # Less than the 10 s of a proxy without a failoverTimeout.
        time.sleep(5.5)
        self.assertEqual(self.fetch('http://retry.test/third', proxies), 'proxied')
        self.assertGreater(tries(), first)

    def test_socks4(self):
        """The proxy looks up the host with proxyDNS, the browser without."""
        remote = self.proxy('socks4', username='four', proxyDNS=True)
        self.assertEqual(self.fetch('http://remote.test/remote', remote), 'proxied')
        self.assertEqual(self.socks.requests['/remote'][:2], ('remote.test', 'four'))
        local = self.proxy('socks4', username='four')
        self.assertEqual(self.fetch('http://local.test/local', local), 'proxied')
        self.assertEqual(self.socks.requests['/local'][:2], ('127.0.0.1', 'four'))

    def test_too_long(self):
        self.background.eval('self.errors = [], 0')
        for proxy in (self.proxy(username='x' * 256), self.proxy(username='x', password='x' * 256),
                      self.proxy('http', proxyAuthorizationHeader='x' * 20000),
                      self.proxy(connectionIsolationKey='x' * 20000)):
            self.assertEqual(self.fetch('http://long.test/', proxy), 'failed: TypeError')
        wait_for(lambda: self.background.eval('self.errors.length === 4'), what='proxy.onError')
        for error, what in zip(self.background.eval('self.errors'), (
                'server username', 'server password', 'server authorization header',
                'connection isolation key')):
            self.assertIn(f'ProxyInfoData: Invalid proxy {what}', error)


GECKO_ID = 'gecko-id@oganesson.test'
PEER_GECKO_ID = '{6c3e1f0a-8b2d-4e5f-9a7b-1c2d3e4f5a6b}'
GECKO_ID_ADD_ON = {
    'manifest.json': json.dumps({
        'manifest_version': 2,
        'name': 'Gecko ID test add-on',
        'version': '1',
        'browser_specific_settings': {'gecko': {'id': GECKO_ID}},
        'background': {'scripts': ['background.js']},
        'permissions': ['storage'],
    }),
    'background.js': 'self.started = true;',
}
# An add-on that answers others by message and by port, as DeArrow answers
# SponsorBlock.
GECKO_PEER_ADD_ON = {
    'manifest.json': json.dumps({
        'manifest_version': 2,
        'name': 'Gecko ID peer test add-on',
        'version': '1',
        'applications': {'gecko': {'id': PEER_GECKO_ID}},
        'background': {'scripts': ['background.js']},
    }),
    'background.js': """
        browser.runtime.onMessageExternal.addListener((message, sender, respond) => {
            respond('pong ' + message);
        });
        browser.runtime.onConnectExternal.addListener(port => {
            port.onMessage.addListener(message => port.postMessage('pong ' + message));
        });
        self.started = true;
    """,
}
# The same, with a key, which gives its ID: it is reached by its Gecko ID all
# the same.
GECKO_KEYED_ADD_ON = {
    'manifest.json': json.dumps({
        **json.loads(GECKO_PEER_ADD_ON['manifest.json']),
        'name': 'Gecko ID keyed test add-on',
        'applications': {'gecko': {'id': 'keyed@oganesson.test'}},
        'key': ('MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQDJnRbHexNTjRkPiiY/aArVJM+iKGwGLV6K7ivyrBfl1h'
                'wn8AjDF2aD2+1AsxJ2LeZL8z7FxJ7WPxJAoIyCfMOULQPV9LJ8Pq8egUMcC5YKvZN4rpIuEvLvWdAtwZ'
                'lcFj6K2+Tlq8b5NE5Aj3BJwfRQVHtfdYj92BuW9zflWZPMDwIDAQAB'),
    }),
    'background.js': GECKO_PEER_ADD_ON['background.js'],
}
GECKO_ID_CALLS = """(async () => {
    const error = async call => {
        try {
            await call();
            return null;
        } catch (e) {
            return e.message;
        }
    };
    return {
        message: await browser.runtime.sendMessage('%(peer)s', 'ping'),
        keyed: await browser.runtime.sendMessage('keyed@oganesson.test', 'ping'),
        port: await new Promise(done => {
            const port = browser.runtime.connect('%(peer)s');
            port.onMessage.addListener(done);
            port.postMessage('ping');
        }),
        absent: await error(() => browser.runtime.sendMessage('absent@oganesson.test', 'ping')),
        invalid: await error(() => browser.runtime.sendMessage('not an ID', 'ping')),
    };
})()""" % {'peer': PEER_GECKO_ID}


class FirefoxGeckoIdTest(BrowserTest):
    """An add-on takes its ID from its Gecko ID, so the same add-on loaded
    from another folder is the same extension, with its storage, and other
    add-ons reach it by its Gecko ID, as in Firefox."""

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-gecko-id-'))
        for name, files in (('first', GECKO_ID_ADD_ON), ('second', GECKO_ID_ADD_ON),
                            ('peer', GECKO_PEER_ADD_ON), ('keyed', GECKO_KEYED_ADD_ON)):
            (cls.folder / name).mkdir()
            for file, text in files.items():
                (cls.folder / name / file).write_text(text)
        cls.others = f'{cls.folder / "peer"},{cls.folder / "keyed"}'
        cls.browser_args = (f'--load-extension={cls.folder / "first"},{cls.others}',)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(cls.folder)

    def started(self, folder):
        background = self.browser.extension_background(extension_id(folder))
        wait_for(lambda: background.eval('self.started === true'), what='the background script')
        return background

    def test_message_by_gecko_id(self):
        self.started(self.folder / 'peer').close()
        self.started(self.folder / 'keyed').close()
        background = self.started(self.folder / 'first')
        try:
            result = background.eval(GECKO_ID_CALLS)
        finally:
            background.close()
        self.assertEqual(result['message'], 'pong ping')
        self.assertEqual(result['port'], 'pong ping')
        self.assertEqual(result['keyed'], 'pong ping')
        self.assertIn('Receiving end does not exist', result['absent'])
        self.assertIn("Invalid extension id: 'not an ID'", result['invalid'])

    def test_reinstall_keeps_id_and_storage(self):
        # From the Gecko ID both folders share, not from either folder's path.
        add_on = extension_id(self.folder / 'first')
        background = self.started(self.folder / 'first')
        try:
            background.eval("browser.storage.local.set({kept: 'from the first folder'})")
        finally:
            background.close()
        self.browser.quit()
        self.browser.args = [arg for arg in self.browser.args
                             if not arg.startswith('--load-extension=')]
        self.browser.args.append(f'--load-extension={self.folder / "second"},{self.others}')
        self.browser.start()
        background = self.started(self.folder / 'second')
        try:
            stored = background.eval("browser.storage.local.get('kept')")
        finally:
            background.close()
        self.assertEqual(stored, {'kept': 'from the first folder'})
        self.assertTrue(self.browser.extension_info(add_on)['prettifiedPath']
                        .endswith('/second'))


class FirefoxGeckoIdOldInstallTest(BrowserTest):
    """An add-on with a Gecko ID installed unpacked before its ID came from
    the Gecko ID keeps the ID of its folder, and its storage with it."""

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-gecko-id-old-'))
        for file, text in GECKO_ID_ADD_ON.items():
            (cls.folder / file).write_text(text)
        cls.browser_args = (f'--load-extension={cls.folder}',)
        cls.prefs = DEVELOPER_MODE
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(cls.folder)

    def test_old_install_keeps_its_id(self):
        gecko = extension_id(self.folder)
        self.browser.extension_background(gecko).close()
        self.browser.quit()
        # The install as an earlier version left it: unpacked (location 4),
        # under the ID of its folder.
        folder_id = hashlib.sha256(str(self.folder.resolve()).encode()).hexdigest()[:32].translate(
            str.maketrans('0123456789abcdef', 'abcdefghijklmnop'))
        preferences = self.browser.profile / 'Default/Preferences'
        prefs = json.loads(preferences.read_text())
        settings = prefs['extensions']['settings']
        settings[folder_id] = {**settings.pop(gecko), 'location': 4}
        preferences.write_text(json.dumps(prefs))
        self.browser.args = [arg for arg in self.browser.args
                             if not arg.startswith('--load-extension=')]
        self.browser.start()
        background = self.browser.extension_background(folder_id)
        try:
            wait_for(lambda: background.eval('self.started === true'), what='the background script')
            background.eval("browser.storage.local.set({kept: 'before the reload'})")
            # A reload loads it from its folder again, as chrome://extensions'
            # Reload does. The page before it has the mark.
            background.eval('self.beforeReload = true; '
                            'setTimeout(() => browser.runtime.reload(), 100); true')
        finally:
            background.close()

        def reloaded():
            try:
                page = self.browser.extension_background(folder_id, timeout=1)
            except AssertionError:
                return None
            try:
                if page.eval('self.started === true && self.beforeReload !== true'):
                    return [page.eval("browser.storage.local.get('kept')")]
            except (OSError, AssertionError, RuntimeError):
                pass  # The page before the reload closed meanwhile.
            finally:
                page.close()
            return None

        stored = wait_for(reloaded, what='the reloaded background')[0]
        self.assertEqual(stored, {'kept': 'before the reload'})
        self.assertFalse([t for t in self.browser.targets() if gecko in t['url']])


BOOKMARK_IDS_ADD_ON = {
    'manifest.json': json.dumps({
        'manifest_version': 2,
        'name': 'Bookmark IDs test add-on',
        'version': '1',
        'browser_specific_settings': {'gecko': {'id': 'bookmark-ids@oganesson.test'}},
        'background': {'scripts': ['background.js']},
        'permissions': ['bookmarks'],
    }),
    'background.js': 'self.started = true;',
}
# Each of Firefox's folder IDs that takes bookmarks, as Pouch saves into
# "unfiled_____": a bookmark created in it, then its folder's children read
# through it, and Chromium's folder that it is. Mobile bookmarks, which
# Chromium's desktop hides while the folder is empty, refuses a bookmark as
# Chromium's own ID for it does.
BOOKMARK_IDS_CALLS = """(async () => {
    const ids = ['toolbar_____', 'menu________', 'unfiled_____'];
    const created = {};
    for (const id of ids) {
        const bookmark = await browser.bookmarks.create(
            {parentId: id, title: id, url: 'https://example.com/' + id});
        created[id] = bookmark.id;
    }
    const [root] = await browser.bookmarks.getTree();
    const folders = Object.fromEntries(root.children.map(f => [f.id, f.folderType]));
    const read = {};
    for (const id of ids) {
        const [folder] = await browser.bookmarks.get(id);
        read[id] = {
            folder: folders[folder.id],
            children: (await browser.bookmarks.getChildren(id)).map(b => b.title),
            subTree: (await browser.bookmarks.getSubTree(id))[0].id === folder.id,
        };
    }
    const error = call => call.then(() => null, e => e.message);
    const moved = await browser.bookmarks.move(created['toolbar_____'], {parentId: 'unfiled_____'});
    return {
        read,
        root: (await browser.bookmarks.get('root________'))[0].id === root.id,
        moved: folders[moved.parentId],
        createdInRoot: await error(browser.bookmarks.create({parentId: 'root________', title: 'x'})),
        removeFolder: await error(browser.bookmarks.remove('menu________')),
        unknown: await error(browser.bookmarks.get('places______')),
        removed: await error(browser.bookmarks.remove(created['menu________'])),
        mobile: await error(browser.bookmarks.create(
            {parentId: 'mobile______', title: 'x', url: 'https://example.com/'})),
        chromiumMobile: await error(browser.bookmarks.create(
            {parentId: '3', title: 'x', url: 'https://example.com/'})),
    };
})()"""


class FirefoxBookmarkIdsTest(BrowserTest):
    """The bookmarks API takes Firefox's fixed folder IDs: "toolbar_____" is
    the bookmarks bar, "menu________" the Bookmarks Menu folder
    (FirefoxBookmarksMenuTest), "unfiled_____" Other bookmarks,
    "mobile______" Mobile bookmarks and "root________" the root."""

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-bookmark-ids-'))
        for file, text in BOOKMARK_IDS_ADD_ON.items():
            (cls.folder / file).write_text(text)
        cls.browser_args = (f'--load-extension={cls.folder}',)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(cls.folder)

    def test_bookmark_ids(self):
        background = self.browser.extension_background(extension_id(self.folder))
        try:
            wait_for(lambda: background.eval('self.started === true'), what='the background script')
            result = background.eval(BOOKMARK_IDS_CALLS)
        finally:
            background.close()
        self.assertEqual(result['read'], {
            'toolbar_____': {'folder': 'bookmarks-bar', 'children': ['toolbar_____'],
                             'subTree': True},
            # An ordinary folder, so Chromium gives it no folderType.
            'menu________': {'children': ['menu________'], 'subTree': True},
            'unfiled_____': {'folder': 'other', 'children': ['unfiled_____'], 'subTree': True},
        })
        self.assertTrue(result['root'])
        self.assertEqual(result['moved'], 'other')
        self.assertEqual(result['createdInRoot'], 'The bookmark root cannot be modified')
        # Firefox's texts (ext-bookmarks.js): Places refuses a fixed folder's
        # removal at once, which the API reports as an invalid bookmark.
        self.assertEqual(result['removeFolder'], 'Invalid bookmark: {"guid":"menu________"}')
        self.assertEqual(result['unknown'], 'Bookmark not found')
        self.assertIsNone(result['removed'])
        self.assertEqual(result['mobile'], 'parentGuid must be valid')
        self.assertEqual(result['chromiumMobile'], result['mobile'])
        self.assertFalse(self.browser.extension_errors(extension_id(self.folder)))


class FirefoxBookmarksMenuTest(FirefoxTest):
    """Firefox's Bookmarks Menu is a folder in Other bookmarks, made for the
    first bookmark that an add-on puts into it. The add-on sees it in the root,
    as in Firefox, also before it is there, and doesn't see it in the folder
    that holds it. The folders have Firefox's titles for the add-on only."""

    BACKGROUND = JS(r'''function background() {
      const events = [];
      const {bookmarks} = browser;
      bookmarks.onCreated.addListener((id, node) =>
        events.push(["created", node.title, node.parentId, node.index]));
      bookmarks.onMoved.addListener((id, info) =>
        events.push(["moved", info.oldParentId, info.oldIndex, info.parentId, info.index]));
      bookmarks.onChanged.addListener((id, info) => events.push(["changed", info.title]));
      bookmarks.onRemoved.addListener((id, info) =>
        events.push(["removed", info.node.title, info.parentId, info.index]));

      const titles = nodes => nodes.map(node => node.title);
      const steps = {
        async look() {
          const [root] = await bookmarks.getTree();
          const [menu] = await bookmarks.get("menu________");
          const [subTree] = await bookmarks.getSubTree("menu________");
          return {
            root: root.children.map(f => [f.id, f.title, f.parentId, f.index, titles(f.children)]),
            rootChildren: (await bookmarks.getChildren("root________")).map(f => f.id),
            menu: [menu.id, menu.title, menu.type, menu.parentId, menu.index],
            menuChildren: titles(await bookmarks.getChildren("menu________")),
            subTree: titles(subTree.children),
            search: titles(await bookmarks.search({})),
          };
        },
        async change() {
          const error = call => call.then(() => null, e => e.message);
          return [
            await error(bookmarks.update("menu________", {title: "x"})),
            await error(bookmarks.move("menu________", {parentId: "toolbar_____"})),
            await error(bookmarks.removeTree("menu________")),
          ];
        },
        async create() {
          const add = (title, details) =>
            bookmarks.create({title, url: "https://example.com/" + title, ...details});
          const a = await add("a", {});
          await add("m", {parentId: "menu________"});
          await add("b", {});
          await add("c", {index: 1});
          const before = titles(await bookmarks.getChildren("unfiled_____"));
          const moved = await bookmarks.move(a.id, {index: 3});
          const after = (await bookmarks.getChildren("unfiled_____")).map(b => [b.title, b.index]);
          return {before, moved: moved.index, after};
        },
        async removeTree() {
          const [folder] = await bookmarks.search({title: "Folder"});
          const children = titles(await bookmarks.getChildren(folder.id));
          await bookmarks.removeTree(folder.id);
          return children;
        },
      };
      browser.test.onMessage.addListener(async step => {
        const result = await steps[step]();
        browser.test.sendMessage(step, {result, events: events.splice(0)});
      });
    }''')

    def user(self, source):
        """Runs `source` on the bookmark manager's page, with `other`, Other
        bookmarks as the user has it."""
        page = self.open_tab('chrome://bookmarks')
        try:
            return page.eval('''(async () => {
              const [root] = await chrome.bookmarks.getTree();
              const other = root.children.find(folder => folder.folderType == "other");
              ''' + source + '''
            })()''')
        finally:
            self.browser.close_target(page)

    def user_tree(self):
        return self.user('''
              const show = node => node.children ? [node.title, node.children.map(show)] : node.title;
              return show(other);''')

    def run_step(self, name):
        self.extension.send_message(name)
        answer = self.extension.await_message(name)
        return answer['result'], answer['events']

    def check_root(self, menu, other):
        result, _ = self.run_step('look')
        self.assertEqual(result['root'], [
            ['menu________', 'Bookmarks Menu', 'root________', 0, menu],
            ['toolbar_____', 'Bookmarks Toolbar', 'root________', 1, []],
            ['unfiled_____', 'Other Bookmarks', 'root________', 2, other],
        ])
        self.assertEqual(result['rootChildren'], ['menu________', 'toolbar_____', 'unfiled_____'])
        self.assertEqual(result['menu'],
                         ['menu________', 'Bookmarks Menu', 'folder', 'root________', 0])
        self.assertEqual(result['menuChildren'], menu)
        self.assertEqual(result['subTree'], menu)
        self.assertEqual(sorted(result['search']), sorted(menu + other))

    def check_no_change(self):
        special = "Can't modify the root bookmark folders."
        self.assertEqual(self.run_step('change'), ([
            special,
            "It's not possible to move Places root folders.",
            'Invalid bookmark: {"guid":"menu________"}',
        ], []))

    def test_bookmarks_menu(self):
        self.extension = self.load_extension(
            background=self.BACKGROUND, manifest={'permissions': ['bookmarks']})
        self.extension.startup()

        # Looking at the folder doesn't make it.
        self.check_root(menu=[], other=[])
        self.check_no_change()
        self.assertEqual(self.user_tree(), ['Other bookmarks', []])

        result, events = self.run_step('create')
        self.assertEqual(result, {
            'before': ['a', 'c', 'b'],
            'moved': 2,
            'after': [['c', 0], ['b', 1], ['a', 2]],
        })
        self.assertEqual(events, [
            ['created', 'a', 'unfiled_____', 0],
            ['created', 'm', 'menu________', 0],
            ['created', 'b', 'unfiled_____', 1],
            ['created', 'c', 'unfiled_____', 1],
            ['moved', 'unfiled_____', 0, 'unfiled_____', 2],
        ])
        self.check_root(menu=['m'], other=['c', 'b', 'a'])
        self.check_no_change()
        self.assertEqual(self.user_tree(),
                         ['Other bookmarks', [['Bookmarks Menu', ['m']], 'c', 'b', 'a']])

        # The user renames the folder and moves it into another one. An add-on
        # that removes that one, which is empty to it, doesn't remove the
        # Bookmarks Menu.
        self.user('''
              const menu = other.children.find(node => node.title == "Bookmarks Menu");
              const folder = await chrome.bookmarks.create({parentId: other.id, title: "Folder"});
              await chrome.bookmarks.update(menu.id, {title: "Mine"});
              await chrome.bookmarks.move(menu.id, {parentId: folder.id});''')
        self.assertEqual(self.user_tree(),
                         ['Other bookmarks', ['c', 'b', 'a', ['Folder', [['Mine', ['m']]]]]])
        self.check_root(menu=['m'], other=['c', 'b', 'a', 'Folder'])
        result, events = self.run_step('removeTree')
        self.assertEqual(result, [])
        self.assertEqual(events, [['removed', 'Folder', 'unfiled_____', 3]])
        self.assertEqual(self.user_tree(),
                         ['Other bookmarks', ['c', 'b', 'a', ['Mine', ['m']]]])
        self.extension.unload()


class FirefoxBookmarkSeparatorsTest(FirefoxTest):
    """An add-on's separator is a bookmark of its own URL and title here, which
    the bookmark bar and a folder's menu show as a line that opens nothing. A
    bookmark that the user gave the URL as a heading isn't one."""

    LINE = '──────────'
    BACKGROUND = JS(r'''function background() {
      const events = [];
      const {bookmarks} = browser;
      bookmarks.onCreated.addListener((id, node) =>
        events.push(["created", node.type, node.title, node.url]));
      bookmarks.onRemoved.addListener((id, {node}) =>
        events.push(["removed", node.type, node.title, node.url]));

      const bar = {parentId: "toolbar_____"};
      const show = nodes => nodes.map(({type, title, url}) => [type, title, url]);
      const error = call => call.then(() => null, e => e.message);
      const separator = async () => (await bookmarks.getChildren(bar.parentId))[1];
      const steps = {
        async create() {
          await bookmarks.create({...bar, title: "a", url: "https://a.example/"});
          await bookmarks.create({...bar, title: "b", url: "https://b.example/"});
          await bookmarks.create({...bar, type: "separator", index: 1});
          const folder = await bookmarks.create({...bar, title: "Folder"});
          await bookmarks.create({parentId: folder.id, title: "c", url: "https://c.example/"});
          await bookmarks.create({parentId: folder.id, type: "separator"});
          return {
            children: show(await bookmarks.getChildren(bar.parentId)),
            recent: (await bookmarks.getRecent(10)).map(node => node.title),
          };
        },
        async change() {
          const {id} = await separator();
          const same = await bookmarks.update(id, {title: ""});
          return {
            errors: [
              await error(bookmarks.create({type: "separator", title: "x"})),
              await error(bookmarks.update(id, {title: "x"})),
              await error(bookmarks.update(id, {url: "https://x.example/"})),
            ],
            same: show([same])[0],
          };
        },
        async remove() {
          await bookmarks.remove((await separator()).id);
          return show(await bookmarks.getChildren(bar.parentId));
        },
      };
      browser.test.onMessage.addListener(async step => {
        const result = await steps[step]();
        browser.test.sendMessage(step, {result, events: events.splice(0)});
      });
    }''')

    def run_step(self, name):
        self.extension.send_message(name)
        answer = self.extension.await_message(name)
        return answer['result'], answer['events']

    def bar_buttons(self, count):
        def buttons():
            found = sorted((v for v in self.browser.views('BookmarkButton') if v.visible),
                           key=lambda v: v.bounds['x'])
            return found if len(found) == count else None
        return self.browser.wait_settled(buttons, what=f'{count} bookmarks in the bookmark bar')

    def page_urls(self):
        return sorted(t['url'] for t in self.browser.targets() if t['type'] == 'page')

    def test_separators(self):
        self.extension = self.load_extension(
            background=self.BACKGROUND, manifest={'permissions': ['bookmarks']})
        self.extension.startup()
        separator = ['separator', '', 'data:']
        result, events = self.run_step('create')
        self.assertEqual(result['children'], [
            ['bookmark', 'a', 'https://a.example/'], separator,
            ['bookmark', 'b', 'https://b.example/'], ['folder', 'Folder', None]])
        self.assertEqual(sorted(result['recent']), ['a', 'b', 'c'])
        self.assertEqual(events[2], ['created', *separator])

        self.assertEqual(self.run_step('change'), ({
            'errors': [
                'Invalid bookmark: {"title":"x","type":3,"parentGuid":"unfiled_____"}',
                "Bookmarks.sys.mjs: update: Invalid value for property 'title': \"x\"",
                "Bookmarks.sys.mjs: update: Invalid value for property 'url': "
                '"https://x.example/"',
            ],
            'same': separator,
        }, []))

        # What the user has: a bookmark with a line for its title, and a heading
        # of their own.
        page = self.open_tab('chrome://bookmarks')
        nodes = page.eval('''(async () => {
          await chrome.bookmarks.create({parentId: "1", index: 3, title: "News", url: "data:"});
          return (await chrome.bookmarks.getChildren("1")).map(node => [node.title, node.url]);
        })()''')
        self.assertEqual(nodes[1], [self.LINE, 'data:'])

        head.toggle_bookmarks_toolbar(self, True)
        self.addCleanup(head.toggle_bookmarks_toolbar, self, False)
        buttons = self.bar_buttons(4)
        self.assertEqual([button['Text'] for button in buttons], ['a', '│', 'b', 'News'])
        before = self.page_urls()
        self.browser.click_view(buttons[1])
        time.sleep(2)
        self.assertEqual(self.page_urls(), before, 'a click on the separator opens nothing')

        folder = next(v for v in self.browser.views('BookmarkFolderButton')
                      if v.visible and v['Text'] == 'Folder')
        self.browser.click_view(folder)
        menus = wait_for(self.browser.menus, what="the folder's menu")
        self.assertEqual([head.label_of(item) for group in menus[0] for item in group],
                         ['c', self.LINE])
        self.browser.key('Escape')
        wait_for(lambda: not self.browser.menus(), what='the menu to close')

        result, events = self.run_step('remove')
        self.assertEqual([title for _, title, _ in result], ['a', 'b', 'News', 'Folder'])
        self.assertEqual(result[2][0], 'bookmark')
        self.assertEqual(events[-1], ['removed', *separator])
        self.extension.unload()



XPI_GECKO_ID = 'xpi-install@oganesson.test'
# The ID of an add-on without a Gecko ID, in its signature.
SIGNED_GECKO_ID = '{e8f509f0-b677-11de-8a39-0800200c9a66}'


def xpi_add_on(gecko_id, signed_id=None, root=None, sha1=False, cose=None, cose_id=None):
    """The files of a .xpi, signed as AMO signs them for the ID `signed_id`
    by the test root `root` (signing_root() by default), with amo_signed()'s
    `sha1`, `cose` and `cose_id`, or unsigned without `signed_id`."""
    manifest = {
        'manifest_version': 2,
        'name': ('Firefox .xpi install test add-on '
                 f'{gecko_id or signed_id or "without a Gecko ID"}'),
        'version': '1',
        'background': {'scripts': ['background.js']},
        'permissions': ['storage'],
    }
    if gecko_id:
        manifest['browser_specific_settings'] = {'gecko': {'id': gecko_id}}
    files = {
        'manifest.json': json.dumps(manifest),
        'background.js': 'self.started = true;',
    }
    if not signed_id:
        return files
    return amo_signed(files, signed_id, root, sha1, cose, cose_id)


LOCALIZED_GECKO_ID = 'xpi-localized@oganesson.test'


def localized_xpi():
    """A .xpi whose homepage_url is a message of its locale files."""
    return zipped(amo_signed({
        'manifest.json': json.dumps({
            'manifest_version': 2,
            'name': 'Firefox .xpi install test add-on with a localized homepage',
            'version': '1',
            'default_locale': 'en',
            'homepage_url': '__MSG_homepage__',
            'browser_specific_settings': {'gecko': {'id': LOCALIZED_GECKO_ID}},
            'background': {'scripts': ['background.js']},
        }),
        '_locales/en/messages.json': json.dumps(
            {'homepage': {'message': 'https://example.com/localized'}}),
        'background.js': 'self.started = true;',
    }, LOCALIZED_GECKO_ID))


THEME_GECKO_ID = 'xpi-theme@oganesson.test'
THEME_FRAME_COLOR = (160, 90, 40)


def theme_xpi():
    """A signed theme's .xpi, whose icon and frame image are SVG files.
    Chromium's ZipFileInstaller unzips only a theme's raster images and JSON
    files; dubna's also the signature in META-INF/ and SVG files."""
    return zipped(amo_signed({
        'manifest.json': json.dumps({
            'manifest_version': 2,
            'name': 'Firefox .xpi install test theme',
            'version': '1',
            'browser_specific_settings': {'gecko': {'id': THEME_GECKO_ID}},
            'icons': {'48': 'icon.svg'},
            'theme': {'colors': {'frame': [40, 90, 160]}, 'images': {'theme_frame': 'frame.svg'}},
        }),
        'icon.svg': svg(THEME_FRAME_COLOR),
        'frame.svg': svg(THEME_FRAME_COLOR, size=FRAME_IMAGE_SIZE),
    }, THEME_GECKO_ID))


DATA_GECKO_ID = 'xpi-data@oganesson.test'
# dubna's oganesson_firefox_add_ons_strings.grdp, in Firefox's words.
DATA_WARNING = 'The developer says this extension collects: '
NO_DATA = "The developer says this extension doesn't require data collection."
TECHNICAL_DATA = 'Share technical and interaction data with extension developer'
NO_DATA_GECKO_ID = 'xpi-no-data@oganesson.test'
DATA_REFUSED_GECKO_ID = 'xpi-data-refused@oganesson.test'


def data_collection_xpi(gecko_id, permissions):
    """A .xpi with the `data_collection_permissions` of its manifest."""
    files = xpi_add_on(gecko_id)
    manifest = json.loads(files['manifest.json'])
    manifest['browser_specific_settings']['gecko']['data_collection_permissions'] = permissions
    files['manifest.json'] = json.dumps(manifest)
    return zipped(amo_signed(files, gecko_id))


LARGE_ICON_GECKO_ID = 'xpi-large-icon@oganesson.test'


def large_icon_xpi():
    """A .xpi whose 48 px icon is a 2800×2800 PNG, as Clipboard Watchdog's:
    31 MB decoded, more than the 16 MB that Chromium's image decoder takes."""
    return zipped(amo_signed({
        'manifest.json': json.dumps({
            'manifest_version': 2,
            'name': 'Firefox .xpi install test add-on with a very large icon',
            'version': '1',
            'browser_specific_settings': {'gecko': {'id': LARGE_ICON_GECKO_ID}},
            'icons': {'48': 'icon48.png'},
            'background': {'scripts': ['background.js']},
        }),
        'icon48.png': png(2800),
        'background.js': 'self.started = true;',
    }, LARGE_ICON_GECKO_ID))


# Firefox's reason for a .xpi that doesn't install (dubna's
# firefox_xpi_installer.cc).
CORRUPT = 'This add-on could not be installed because it appears to be corrupt.'
# What dubna's oganesson_firefox_add_ons_strings.grdp says of an unsigned .xpi:
# in its install prompt, on chrome://extensions once installed, and when it
# would replace a verified add-on of its ID.
UNSIGNED_WARNING = ("Mozilla hasn't checked this add-on. Malicious add-ons can steal your "
                    'private information or harm your computer. Add it only if you trust its '
                    'source.')
UNVERIFIED = "This add-on could not be verified: Mozilla hasn't checked it. Proceed with caution."
UNSIGNED_OVER_VERIFIED = ('This add-on could not be installed because it has not been verified, '
                          'and a verified add-on with the same ID is installed.')
UNSIGNED_GECKO_ID = 'xpi-unsigned@oganesson.test'
DECLINED_GECKO_ID = 'xpi-declined@oganesson.test'
TAKEN_GECKO_ID = 'xpi-taken@oganesson.test'
LATER_SIGNED_GECKO_ID = 'xpi-later-signed@oganesson.test'
RACE_GECKO_ID = 'xpi-race@oganesson.test'
SHA1_COSE_GECKO_ID = 'xpi-sha1-cose@oganesson.test'
COSE_GECKO_ID = 'xpi-cose-gecko-id@oganesson.test'


class FirefoxXpiInstallTest(BrowserTest):
    """A .xpi downloaded after a user gesture opens the install prompt.
    Accepted, an add-on with a Gecko ID installs packed, without developer
    mode, with the ID from its Gecko ID; a second download reinstalls it and
    keeps its storage. As in Firefox, a .xpi installs only with a valid AMO
    signature, here by the test root that the browser trusts with
    --firefox-add-ons-signature-root (zakius/dubna#219), whose certificate's
    common name is the add-on's ID: one without a Gecko ID installs with
    that ID. Unsigned, it installs with its Gecko ID once the user accepts
    the prompt, which warns first that Mozilla hasn't checked it, as Firefox
    does with signatures not required, and chrome://extensions says it isn't
    verified (zakius/dubna#233); declined, it doesn't install, and over an
    installed add-on of its ID from a signed .xpi it is refused before the
    prompt, so a site can't take that ID and its storage, and again when its
    prompt is accepted after such an add-on installed (zakius/dubna#237). With a file
    changed after signing or one that manifest.mf doesn't list, signed by
    another root, or with another Gecko ID than the signature's, it "appears
    to be corrupt", and so does one without a Gecko ID or a signature, which
    has no ID, and one with a COSE signature but no PKCS #7. A SHA-1
    signature installs only with a valid COSE signature,
    which is checked whenever a .xpi has one (zakius/dubna#220): without
    one, or with a broken one, the add-on "appears to be corrupt" too, and
    so does one whose COSE certificate is from another root, whose
    cose.manifest has a wrong digest, or whose COSE certificate names
    another ID than its Gecko ID. The COSE certificate's common name is the
    ID, as in Firefox: one without a Gecko ID installs with it, not with the
    PKCS #7 certificate's.
    None of them installs, even in developer mode, and without a
    gesture a .xpi stays a file. An icon too large for Chromium's image
    decoder is scaled down to fit, and the add-on installs."""

    prefs = DEVELOPER_MODE

    @classmethod
    def setUpClass(cls):
        cls.browser_args = (signature_root_arg(),)
        xpi = (200, {'Content-Type': 'application/x-xpinstall'},
               zipped(xpi_add_on(XPI_GECKO_ID, XPI_GECKO_ID)))
        routes = {'/': (200, {'Content-Type': 'text/html'}, b'<p>add-ons</p>'),
                  '/add-on.xpi': xpi, '/no-gesture.xpi': xpi,
                  '/localized.xpi': (200, {'Content-Type': 'application/x-xpinstall'},
                                     localized_xpi()),
                  '/data.xpi': (200, {'Content-Type': 'application/x-xpinstall'},
                                data_collection_xpi(DATA_GECKO_ID, {
                                    'required': ['websiteContent', 'locationInfo'],
                                    'optional': ['healthInfo', 'technicalAndInteraction']})),
                  '/data-refused.xpi': (200, {'Content-Type': 'application/x-xpinstall'},
                                        data_collection_xpi(DATA_REFUSED_GECKO_ID, {
                                            'required': ['none'],
                                            'optional': ['technicalAndInteraction']})),
                  '/no-data.xpi': (200, {'Content-Type': 'application/x-xpinstall'},
                                   data_collection_xpi(NO_DATA_GECKO_ID,
                                                       {'required': ['none']}))}
        routes['/theme.xpi'] = (200, {'Content-Type': 'application/x-xpinstall'},
                                theme_xpi())
        # With a permission that the prompt lists.
        declined = xpi_add_on(DECLINED_GECKO_ID)
        declined['manifest.json'] = declined['manifest.json'].replace('"storage"', '"history"')
        changed = 'xpi-changed@oganesson.test'
        unlisted = 'xpi-unlisted@oganesson.test'
        other_root = 'xpi-other-root@oganesson.test'
        sha1 = 'xpi-sha1@oganesson.test'
        broken_cose = 'xpi-broken-cose@oganesson.test'
        cose_root = 'xpi-cose-root@oganesson.test'
        cose_digest = 'xpi-cose-digest@oganesson.test'
        cose_id = 'xpi-cose-id@oganesson.test'
        cose_only = 'xpi-cose-only@oganesson.test'
        for path, files in {
                '/signed.xpi': xpi_add_on(None, SIGNED_GECKO_ID),
                '/no-id.xpi': xpi_add_on(None),
                '/unsigned.xpi': xpi_add_on(UNSIGNED_GECKO_ID),
                '/declined.xpi': declined,
                '/taken-signed.xpi': xpi_add_on(TAKEN_GECKO_ID, TAKEN_GECKO_ID),
                # The same add-on unsigned, which says so once it runs.
                '/taken-unsigned.xpi': {**xpi_add_on(TAKEN_GECKO_ID),
                                        'background.js': 'self.started = self.unsigned = true;'},
                # Unsigned twice, each saying which it is once it runs, then signed.
                '/later-unsigned.xpi': {**xpi_add_on(LATER_SIGNED_GECKO_ID),
                                        'background.js': 'self.started = true; self.unsigned = 1;'},
                '/later-unsigned-2.xpi': {**xpi_add_on(LATER_SIGNED_GECKO_ID),
                                          'background.js': 'self.started = true; self.unsigned = 2;'},
                '/later-signed.xpi': xpi_add_on(LATER_SIGNED_GECKO_ID, LATER_SIGNED_GECKO_ID),
                '/race-signed.xpi': xpi_add_on(RACE_GECKO_ID, RACE_GECKO_ID),
                '/race-unsigned.xpi': {**xpi_add_on(RACE_GECKO_ID),
                                       'background.js': 'self.started = self.unsigned = true;'},
                '/changed.xpi': {**xpi_add_on(changed, changed),
                                 'background.js': 'self.started = "changed";'},
                '/unlisted.xpi': {**xpi_add_on(unlisted, unlisted), 'unlisted.js': ''},
                '/other-root.xpi': xpi_add_on(other_root, other_root, signing_root('other')),
                # Its Gecko ID isn't the one it is signed for.
                '/other-id.xpi': xpi_add_on('xpi-other-id@oganesson.test',
                                            'xpi-signed-id@oganesson.test'),
                '/sha1-cose.xpi': xpi_add_on(SHA1_COSE_GECKO_ID, SHA1_COSE_GECKO_ID,
                                             sha1=True, cose='valid'),
                '/sha1.xpi': xpi_add_on(sha1, sha1, sha1=True),
                # A SHA-256 PKCS #7 that is valid: the COSE signature fails.
                '/broken-cose.xpi': xpi_add_on(broken_cose, broken_cose, cose='broken'),
                # The PKCS #7 is valid in these too.
                '/cose-root.xpi': xpi_add_on(cose_root, cose_root, cose='other-root'),
                '/cose-digest.xpi': xpi_add_on(cose_digest, cose_digest, cose='wrong-digest'),
                '/cose-id.xpi': xpi_add_on(cose_id, cose_id, cose='valid',
                                           cose_id='xpi-cose-signed-id@oganesson.test'),
                '/cose-gecko-id.xpi': xpi_add_on(None, 'xpi-cose-pkcs7@oganesson.test',
                                                 cose='valid', cose_id=COSE_GECKO_ID),
                # A valid COSE signature without the PKCS #7.
                '/cose-only.xpi': {name: data for name, data in
                                   xpi_add_on(cose_only, cose_only, cose='valid').items()
                                   if name != 'META-INF/mozilla.rsa'},
        }.items():
            routes[path] = (200, {'Content-Type': 'application/x-xpinstall'}, zipped(files))
        cls.server = Server(routes)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.server.stop()

    def installed(self, add_on):
        page = self.browser.new_tab('chrome://extensions')
        try:
            wait_for(lambda: page.eval('!!chrome.developerPrivate'), what='chrome://extensions')
            return page.eval(f"""new Promise(done => chrome.developerPrivate.getExtensionsInfo(
                {{includeDisabled: true}}, all => done(all.filter(e => e.id === '{add_on}')
                    .map(e => ({{location: e.location, state: e.state}})))))""")
        finally:
            self.browser.close_target(page)

    def started(self, add_on, check='true'):
        """The add-on's background once it has started and `check` holds."""
        def ready():
            try:
                background = self.browser.extension_background(add_on, timeout=1)
            except AssertionError:
                return None
            try:
                if background.eval(f'self.started === true && {check}'):
                    return background
            except (OSError, RuntimeError, ConnectionError):
                pass
            background.close()
            return None
        return wait_for(ready, timeout=30, what='the background script')

    def test_download_installs(self):
        # Chromium's ID of the Gecko ID: its SHA-256, in letters a to p.
        add_on = hashlib.sha256(XPI_GECKO_ID.encode()).hexdigest()[:32].translate(
            str.maketrans('0123456789abcdef', 'abcdefghijklmnop'))
        self.browser.download(self.server.url('/'), '/add-on.xpi')
        self.browser.accept_install_prompt()
        background = self.started(add_on)
        try:
            background.eval("browser.storage.local.set({kept: 'from the first install'})")
            background.eval('self.first = true')
        finally:
            background.close()
        info = self.installed(add_on)
        self.assertEqual(len(info), 1)
        self.assertNotEqual(info[0]['location'], 'UNPACKED')
        self.assertEqual(info[0]['state'], 'ENABLED')

        self.browser.download(self.server.url('/'), '/add-on.xpi')
        self.browser.accept_install_prompt()
        # The reinstalled add-on's new background page.
        background = self.started(add_on, '!self.first')
        try:
            stored = background.eval("browser.storage.local.get('kept')")
        finally:
            background.close()
        self.assertEqual(stored, {'kept': 'from the first install'})
        self.assertEqual(len(self.installed(add_on)), 1)

    def test_localized_homepage_url(self):
        # Tab Rotator's: a packed install read it before it localized it.
        add_on = gecko_extension_id(LOCALIZED_GECKO_ID)
        self.browser.download(self.server.url('/'), '/localized.xpi')
        self.browser.accept_install_prompt()
        self.started(add_on).close()
        page = self.browser.new_tab('chrome://extensions')
        try:
            wait_for(lambda: page.eval('!!chrome.developerPrivate'), what='chrome://extensions')
            home = page.eval(f'chrome.developerPrivate.getExtensionInfo({json.dumps(add_on)})'
                             '.then(info => info.homePage.url)')
        finally:
            self.browser.close_target(page)
        self.assertEqual(home, 'https://example.com/localized')

    def test_gecko_id_from_signature(self):
        add_on = gecko_extension_id(SIGNED_GECKO_ID)
        self.browser.download(self.server.url('/'), '/signed.xpi')
        self.browser.accept_install_prompt()
        background = self.started(add_on)
        try:
            # In its manifest, so it counts as a Firefox add-on.
            manifest_id = background.eval(
                'browser.runtime.getManifest().browser_specific_settings.gecko.id')
        finally:
            background.close()
        self.assertEqual(manifest_id, SIGNED_GECKO_ID)
        info = self.installed(add_on)
        self.assertEqual(len(info), 1)
        self.assertNotEqual(info[0]['location'], 'UNPACKED')
        self.assertEqual(info[0]['state'], 'ENABLED')

    def test_large_png_icon(self):
        # Clipboard Watchdog's: the decoder refused the icon, which failed the
        # install.
        self.server.routes['/large-icon.xpi'] = (
            200, {'Content-Type': 'application/x-xpinstall'}, large_icon_xpi())
        add_on = gecko_extension_id(LARGE_ICON_GECKO_ID)
        self.browser.download(self.server.url('/'), '/large-icon.xpi')
        self.browser.accept_install_prompt()
        background = self.started(add_on)
        try:
            # The install saved the icon again, halved until it fit.
            size = background.eval("fetch('/icon48.png').then(r => r.blob())"
                                   '.then(createImageBitmap).then(b => [b.width, b.height])')
        finally:
            background.close()
        self.assertEqual(size, [1400, 1400])
        info = self.installed(add_on)
        self.assertEqual(len(info), 1)
        self.assertNotEqual(info[0]['location'], 'UNPACKED')
        self.assertEqual(info[0]['state'], 'ENABLED')

    def load_error(self, path, error):
        """Downloads the .xpi at `path` and waits for the browser's `error`
        for it."""
        self.browser.download(self.server.url('/'), path)
        # "Extension error: Failed to load extension from: <path>. <error>"
        wait_for(lambda: f'{path[1:]}. {error}' in self.browser.log_path.read_text(
            errors='replace'), timeout=30, what=f'the load error of {path}')

    def refused(self, path, error, name):
        """Downloads the .xpi at `path`, waits for the browser's `error` for
        it, and checks that no add-on whose name has `name` installed."""
        self.load_error(path, error)
        page = self.browser.new_tab('chrome://extensions')
        try:
            wait_for(lambda: page.eval('!!chrome.developerPrivate'), what='chrome://extensions')
            names = page.eval("""new Promise(done => chrome.developerPrivate.getExtensionsInfo(
                {includeDisabled: true}, all => done(all.map(e => e.name))))""")
        finally:
            self.browser.close_target(page)
        self.assertFalse([n for n in names if name in n])

    def test_no_gecko_id(self):
        # Neither a Gecko ID nor a signature: Firefox finds no ID.
        self.refused('/no-id.xpi', CORRUPT, 'without a Gecko ID')

    def wait_unsigned_warning(self):
        """Waits for the install prompt's warning of an unsigned .xpi, which
        comes before the list of what the add-on can do."""
        self.browser.wait_view(
            'Label', match=lambda v: v['Text'].startswith(UNSIGNED_WARNING))

    def test_unsigned(self):
        add_on = gecko_extension_id(UNSIGNED_GECKO_ID)
        self.browser.download(self.server.url('/'), '/unsigned.xpi')
        self.wait_unsigned_warning()
        self.browser.accept_install_prompt()
        self.started(add_on).close()
        info = self.browser.extension_info(add_on)
        self.assertNotEqual(info['location'], 'UNPACKED')
        self.assertEqual(info['state'], 'ENABLED')
        self.assertIn(UNVERIFIED, info['runtimeWarnings'])

    def test_unsigned_declined(self):
        add_on = gecko_extension_id(DECLINED_GECKO_ID)
        self.browser.download(self.server.url('/'), '/declined.xpi')
        # The warning isn't among the permissions (dubna#576).
        self.browser.wait_view(
            'Label', match=lambda v: v['Text'] == f'{UNSIGNED_WARNING}\n\nIt can:')
        # The prompt takes clicks once it enables "Add extension" (Chromium's
        # install prompt delay): Cancel shows as enabled before.
        self.browser.wait_view(
            'MdTextButton', match=lambda v: v['Enabled'] == 'true' and v['Text'] == 'Add extension')
        cancel = self.browser.wait_view(
            'MdTextButton', match=lambda v: v['Enabled'] == 'true' and v['Text'] == 'Cancel')
        self.browser.click_view(cancel)
        wait_for(lambda: not [v for v in self.browser.views('MdTextButton', Text='Add extension')
                              if v.visible], what='the install prompt to close')
        self.assertEqual(self.installed(add_on), [])

    def test_data_collection(self):
        """The prompt lists the data that the add-on says it collects. Its
        checkbox for technical data is on, and the add-on has that permission
        from its start, and after a restart, without the other optional one."""
        self.browser.download(self.server.url('/'), '/data.xpi')
        self.browser.wait_view(
            'Label', match=lambda v: f'{DATA_WARNING}location, website content' in v['Text'])
        self.browser.wait_view('Checkbox', Text=TECHNICAL_DATA)
        self.browser.accept_install_prompt()
        self.check_data(DATA_GECKO_ID,
                        ['websiteContent', 'locationInfo', 'technicalAndInteraction'])
        info = self.browser.extension_info(gecko_extension_id(DATA_GECKO_ID))
        self.assertIn(f'{DATA_WARNING}location, website content',
                      [p['message'] for p in info['permissions']['simplePermissions']])
        self.assertEqual([(p['name'], p['granted']) for p in info['firefoxDataPermissions']],
                         [('healthInfo', False), ('technicalAndInteraction', True)])
        self.browser.quit()
        self.browser.start()
        self.check_data(DATA_GECKO_ID,
                        ['websiteContent', 'locationInfo', 'technicalAndInteraction'])

    def check_data(self, gecko_id, data_collection):
        background = self.started(gecko_extension_id(gecko_id))
        try:
            self.assertEqual(background.eval('browser.permissions.getAll()'),
                             {'permissions': ['storage'], 'origins': [],
                              'data_collection': data_collection})
        finally:
            background.close()

    def test_technical_data_refused(self):
        """With the checkbox off the add-on installs without the permission,
        also over itself with it."""
        for refused in (False, True):
            self.browser.download(self.server.url('/'), '/data-refused.xpi')
            self.browser.wait_view('Label', match=lambda v: NO_DATA in v['Text'])
            checkbox = self.browser.wait_view('Checkbox', Text=TECHNICAL_DATA)
            if refused:
                self.browser.click_view(checkbox)
            self.browser.accept_install_prompt()
            add_on = gecko_extension_id(DATA_REFUSED_GECKO_ID)
            wait_for(lambda: [p['granted'] for p in self.browser.extension_info(add_on)[
                'firefoxDataPermissions']] == [not refused]
                if self.installed(add_on) else False,
                timeout=30, what='the answer to the checkbox')
            self.check_data(DATA_REFUSED_GECKO_ID,
                            [] if refused else ['technicalAndInteraction'])

    def test_no_data_collection(self):
        """The prompt and chrome://extensions say that the add-on collects
        nothing, and the prompt has no checkbox."""
        self.browser.download(self.server.url('/'), '/no-data.xpi')
        # No "It can:" without permissions (dubna#576).
        self.browser.wait_view('Label', match=lambda v: v['Text'] == NO_DATA)
        self.assertEqual([v['Text'] for v in self.browser.views('Label')
                          if v.visible and 'It can' in v['Text']], [])
        self.assertEqual([v for v in self.browser.views('Checkbox', Text=TECHNICAL_DATA)
                          if v.visible], [])
        self.browser.accept_install_prompt()
        self.check_data(NO_DATA_GECKO_ID, [])
        info = self.browser.extension_info(gecko_extension_id(NO_DATA_GECKO_ID))
        self.assertIn(NO_DATA, [p['message'] for p in info['permissions']['simplePermissions']])
        self.assertNotIn('firefoxDataPermissions', info)

    def test_unsigned_over_signed(self):
        add_on = gecko_extension_id(TAKEN_GECKO_ID)
        self.browser.download(self.server.url('/'), '/taken-signed.xpi')
        self.browser.accept_install_prompt()
        self.started(add_on).close()
        self.load_error('/taken-unsigned.xpi', UNSIGNED_OVER_VERIFIED)
        # The signed add-on stays, verified.
        background = self.started(add_on)
        try:
            self.assertFalse(background.eval('!!self.unsigned'))
        finally:
            background.close()
        info = self.browser.extension_info(add_on)
        self.assertEqual(info['state'], 'ENABLED')
        self.assertNotIn(UNVERIFIED, info['runtimeWarnings'])

    def test_unsigned_accepted_after_signed(self):
        # The signed add-on of its ID installs from another window while the
        # unsigned .xpi's prompt is open: accepting the prompt is refused. A
        # window shows one install prompt at a time, so the windows are side
        # by side, and each prompt's "Add extension" is told apart by where it is.
        add_on = gecko_extension_id(RACE_GECKO_ID)
        refusal = f'Extension error: {UNSIGNED_OVER_VERIFIED}'
        refusals = self.browser.log_path.read_text(errors='replace').count(refusal)
        tab = next(t for t in self.browser.targets() if t['type'] == 'page')
        first = self.browser.browser_call('Browser.getWindowForTarget', targetId=tab['id'])
        bounds = first['bounds']
        self.browser.browser_call('Browser.setWindowBounds', windowId=first['windowId'],
                                  bounds={'windowState': 'normal'})
        self.browser.browser_call('Browser.setWindowBounds', windowId=first['windowId'],
                                  bounds={'left': 700, 'top': 0, 'width': 700, 'height': 850})
        second = None
        try:
            self.browser.download(self.server.url('/'), '/race-unsigned.xpi')
            self.wait_unsigned_warning()
            second = self.browser.browser_call('Target.createTarget', url=self.server.url('/'),
                                               newWindow=True)['targetId']
            window = self.browser.browser_call('Browser.getWindowForTarget', targetId=second)
            self.browser.browser_call('Browser.setWindowBounds', windowId=window['windowId'],
                                      bounds={'left': 0, 'top': 0, 'width': 690, 'height': 850})
            page = Page(next(t for t in self.browser.targets() if t['id'] == second))
            url = self.server.url('/')
            wait_for(lambda: page.eval('location.href + document.readyState', gesture=False)
                     == url + 'complete', what='the page')
            page.eval("location.href = '/race-signed.xpi'")

            def add_button(left):
                return next((v for v in self.browser.views('MdTextButton', Text='Add extension')
                             if v.visible and v['Enabled'] == 'true'
                             and (v.center[0] < 695) == left), None)

            def accept(left, what):
                # A prompt ignores a click that comes right after its window
                # shows again (views' InputEventActivationProtector).
                wait_for(lambda: add_button(left), what=what)

                def clicked():
                    button = add_button(left)
                    if button:
                        self.browser.click_view(button)
                        time.sleep(1)
                    return not add_button(left)
                wait_for(clicked, what=f'{what} to close')

            accept(True, "the signed .xpi's prompt")
            self.started(add_on).close()
            self.browser.close_window(second)
            second = None
            accept(False, "the unsigned .xpi's prompt")
            wait_for(lambda: self.browser.log_path.read_text(errors='replace').count(refusal)
                     > refusals, timeout=30, what='the refusal')
        finally:
            if second:
                self.browser.close_window(second)
            self.browser.browser_call('Browser.setWindowBounds', windowId=first['windowId'],
                                      bounds={key: bounds[key] for key in
                                              ('left', 'top', 'width', 'height')})
            if bounds['windowState'] != 'normal':
                self.browser.browser_call('Browser.setWindowBounds',
                                          windowId=first['windowId'],
                                          bounds={'windowState': bounds['windowState']})
        # The signed add-on stays, verified.
        background = self.started(add_on)
        try:
            self.assertFalse(background.eval('!!self.unsigned'))
        finally:
            background.close()
        info = self.browser.extension_info(add_on)
        self.assertEqual(info['state'], 'ENABLED')
        self.assertNotIn(UNVERIFIED, info['runtimeWarnings'])

    def test_signed_over_unsigned(self):
        # An unsigned .xpi may replace an add-on from an unsigned one, and a
        # signed .xpi replaces it and is verified.
        add_on = gecko_extension_id(LATER_SIGNED_GECKO_ID)
        for path, number in (('/later-unsigned.xpi', 1), ('/later-unsigned-2.xpi', 2)):
            self.browser.download(self.server.url('/'), path)
            self.wait_unsigned_warning()
            self.browser.accept_install_prompt()
            self.started(add_on, f'self.unsigned === {number}').close()
            self.assertIn(UNVERIFIED, self.browser.extension_info(add_on)['runtimeWarnings'])
        self.browser.download(self.server.url('/'), '/later-signed.xpi')
        self.browser.accept_install_prompt()
        self.started(add_on, '!self.unsigned').close()
        info = self.browser.extension_info(add_on)
        self.assertEqual(info['state'], 'ENABLED')
        self.assertNotIn(UNVERIFIED, info['runtimeWarnings'])

    def test_cose_without_pkcs7(self):
        self.refused('/cose-only.xpi', CORRUPT, 'xpi-cose-only@')

    def test_changed_after_signing(self):
        self.refused('/changed.xpi', CORRUPT, 'xpi-changed@')

    def test_unlisted_file(self):
        self.refused('/unlisted.xpi', CORRUPT, 'xpi-unlisted@')

    def test_other_root(self):
        self.refused('/other-root.xpi', CORRUPT, 'xpi-other-root@')

    def test_other_gecko_id(self):
        self.refused('/other-id.xpi', CORRUPT, 'xpi-other-id@')

    def test_sha1_with_cose(self):
        add_on = gecko_extension_id(SHA1_COSE_GECKO_ID)
        self.browser.download(self.server.url('/'), '/sha1-cose.xpi')
        self.browser.accept_install_prompt()
        self.started(add_on).close()
        info = self.installed(add_on)
        self.assertEqual(len(info), 1)
        self.assertNotEqual(info[0]['location'], 'UNPACKED')
        self.assertEqual(info[0]['state'], 'ENABLED')

    def test_sha1_without_cose(self):
        self.refused('/sha1.xpi', CORRUPT, 'xpi-sha1@')

    def test_broken_cose(self):
        self.refused('/broken-cose.xpi', CORRUPT, 'xpi-broken-cose@')

    def test_cose_other_root(self):
        self.refused('/cose-root.xpi', CORRUPT, 'xpi-cose-root@')

    def test_cose_wrong_digest(self):
        self.refused('/cose-digest.xpi', CORRUPT, 'xpi-cose-digest@')

    def test_cose_other_gecko_id(self):
        self.refused('/cose-id.xpi', CORRUPT, 'xpi-cose-id@')

    def test_gecko_id_from_cose(self):
        add_on = gecko_extension_id(COSE_GECKO_ID)
        self.browser.download(self.server.url('/'), '/cose-gecko-id.xpi')
        self.browser.accept_install_prompt()
        background = self.started(add_on)
        try:
            manifest_id = background.eval(
                'browser.runtime.getManifest().browser_specific_settings.gecko.id')
        finally:
            background.close()
        self.assertEqual(manifest_id, COSE_GECKO_ID)
        info = self.installed(add_on)
        self.assertEqual(len(info), 1)
        self.assertNotEqual(info[0]['location'], 'UNPACKED')
        self.assertEqual(info[0]['state'], 'ENABLED')

    def test_signed_theme(self):
        # The other tests' tabs fill the tab strip, and with it the frame.
        self.browser.quit()
        self.browser.start()
        add_on = gecko_extension_id(THEME_GECKO_ID)
        self.browser.download(self.server.url('/'), '/theme.xpi')

        button = self.browser.wait_view(
            'MdTextButton', match=lambda v: v['Enabled'] == 'true' and v['Text'] == 'Add theme')
        self.browser.click_view(button)
        # chrome://extensions doesn't list themes: the installed theme's folder.
        wait_for(lambda: (self.browser.profile / 'Default/Extensions' / add_on).is_dir(),
                 timeout=30, what='the installed theme')
        # Its colour is in Chromium's form, which Firefox takes too.
        page = head.colors_page(self.browser)
        wait_for(lambda: head.frame_color(page) == '#285aa0', what="the theme's frame")
        wait_for(lambda: near(frame_pixel(self.browser), THEME_FRAME_COLOR),
                 what='the SVG frame image')
        self.browser.quit()
        self.browser.start()
        self.assertEqual(head.frame_color(head.colors_page(self.browser)), '#285aa0')
        wait_for(lambda: near(frame_pixel(self.browser), THEME_FRAME_COLOR),
                 what='the SVG frame image after a restart')

    def test_no_gesture(self):
        self.browser.download(self.server.url('/'), '/no-gesture.xpi', gesture=False)
        wait_for(lambda: (self.browser.home / 'Downloads' / 'no-gesture.xpi').exists(),
                 what='the download')
        # The prompt would open as the download completes, in under a second.
        time.sleep(2)
        self.assertFalse([v for v in self.browser.views('MdTextButton', Text='Add extension')
                          if v.visible])


class FirefoxXpiGarbageCollectionTest(BrowserTest):
    """Chromium's extension garbage collector, 30 seconds after a profile's
    extensions are ready, deletes the folders of unpacked add-ons that aren't
    installed. A .xpi that unzips then still gets its install prompt, not
    "Could not unzip extension for install.", as nervenschoner did in a corpus
    run, or "appears to be corrupt", with its manifest gone. The test stops
    the process that unzips until the collector's time is over."""

    FILES = 20000

    @classmethod
    def setUpClass(cls):
        files = xpi_add_on(UNSIGNED_GECKO_ID)
        # So many that the test finds the process while it unzips.
        files.update({f'files/{number}.txt': '' for number in range(cls.FILES)})
        cls.server = Server({
            '/': (200, {'Content-Type': 'text/html'}, b'<p>add-ons</p>'),
            '/large.xpi': (200, {'Content-Type': 'application/x-xpinstall'}, zipped(files))})
        super().setUpClass()
        # The extensions are ready by now.
        cls.ready = time.monotonic()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.server.stop()

    def log(self):
        return self.browser.log_path.read_text(errors='replace')

    def collected(self):
        return 'Garbage collection for extensions' in self.log()

    def unzipped(self):
        """How many of the .xpi's files are unzipped."""
        folders = (self.browser.profile / 'Default/UnpackedExtensions').glob('large_*/files')
        return sum(len(os.listdir(folder)) for folder in folders)

    def unzipper(self):
        """The process of this browser that unzips, once files come from it."""
        if not self.unzipped():
            return None
        ours = {process.pid for process in processes(str(self.browser.profile))}
        unzippers = [process.pid for process in processes('unzip.mojom.Unzipper')
                     if process.pid in ours]
        # Two while the one that unzipped the manifest still exits.
        return unzippers[0] if len(unzippers) == 1 else None

    def test_unzips_while_it_collects(self):
        self.browser.download(self.server.url('/'), '/large.xpi')
        unzipper = wait_for(self.unzipper, timeout=30, what='the process that unzips')
        os.kill(unzipper, signal.SIGSTOP)
        try:
            self.assertLess(self.unzipped(), self.FILES)
            self.assertFalse(self.collected(), 'the collector ran before the unzip')
            # The collector's time comes meanwhile, and it waits.
            time.sleep(max(0, self.ready + 35 - time.monotonic()))
            self.assertFalse(self.collected(), 'the collector ran during the unzip')
        finally:
            os.kill(unzipper, signal.SIGCONT)
        wait_for(lambda: 'Extension error: ' in self.log() or
                 [v for v in self.browser.views('MdTextButton', Text='Add extension')
                  if v.visible], timeout=60, what='the install prompt')
        self.assertNotIn('Extension error: ', self.log())


class FirefoxXpiAskWhereToSaveTest(FirefoxXpiInstallTest):
    """With "Ask where to save each file" on, a .xpi that installs doesn't
    ask where to save it: the install prompt opens, as in Firefox, and as on
    Android, which asks where to save every download by default."""

    prefs = {**DEVELOPER_MODE, 'download': {'prompt_for_download': True}}

    # Not the base class's tests again: unittest runs only what is callable.
    test_download_installs = test_no_gecko_id = test_no_gesture = None
    test_localized_homepage_url = test_gecko_id_from_signature = None
    test_large_png_icon = test_unsigned = test_changed_after_signing = None
    test_unlisted_file = test_other_root = test_other_gecko_id = None
    test_signed_theme = test_sha1_with_cose = test_sha1_without_cose = None
    test_broken_cose = test_cose_other_root = test_cose_wrong_digest = None
    test_cose_other_gecko_id = test_gecko_id_from_cose = None
    test_unsigned_declined = test_unsigned_over_signed = test_cose_without_pkcs7 = None
    test_signed_over_unsigned = test_unsigned_accepted_after_signed = None

    def test_ask_where_to_save(self):
        add_on = hashlib.sha256(XPI_GECKO_ID.encode()).hexdigest()[:32].translate(
            str.maketrans('0123456789abcdef', 'abcdefghijklmnop'))
        self.browser.download(self.server.url('/'), '/add-on.xpi')
        self.browser.accept_install_prompt()
        self.started(add_on).close()
        info = self.installed(add_on)
        self.assertEqual(len(info), 1)
        self.assertNotEqual(info[0]['location'], 'UNPACKED')
        self.assertEqual(info[0]['state'], 'ENABLED')


class FirefoxXpiDropTest(BrowserTest):
    """A .xpi dropped on chrome://extensions or on a page, or opened from
    file://, installs as a downloaded one does (FirefoxXpiInstallTest),
    without developer mode: the browser downloads its file:// URL after the
    user's gesture, and the install prompt opens. The drops come from
    DevTools (Input.dispatchDragEvent), as from a file manager, which Xvfb
    doesn't have."""

    # When chrome://extensions takes a drop.
    extensions_ready = '!!chrome.developerPrivate'

    @classmethod
    def setUpClass(cls):
        cls.browser_args = (signature_root_arg(),)
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-xpi-drop-'))
        cls.server = Server({'/': (200, {'Content-Type': 'text/html'}, b'<p>a page</p>')})
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.server.stop()
        shutil.rmtree(cls.folder)

    def xpi(self, gecko_id):
        """The file of a .xpi signed for `gecko_id`."""
        path = self.folder / f'{gecko_id.split("@")[0]}.xpi'
        path.write_bytes(zipped(xpi_add_on(gecko_id, gecko_id)))
        return path

    def drop(self, url, ready, path):
        """Drops the file at `path` in the middle of a new tab at `url`, once
        the JavaScript `ready` holds there."""
        page = self.browser.new_tab(url)
        try:
            # No gesture from DevTools: the drop is the user's.
            wait_for(lambda: page.eval(f'document.readyState == "complete" && {ready}',
                                       gesture=False), what=url)
            x, y = page.eval('[innerWidth / 2, innerHeight / 2]', gesture=False)
            data = {'items': [], 'files': [str(path)], 'dragOperationsMask': 1}
            for kind in ('dragEnter', 'dragOver', 'drop'):
                page.call('Input.dispatchDragEvent', type=kind, x=x, y=y, data=data)
        finally:
            page.close()

    def assert_installs(self, gecko_id, path):
        """Accepts the install prompt and checks that the add-on installed
        packed, and that its .xpi at `path` is still there: the install
        takes a downloaded copy, and must never remove the user's file."""
        self.browser.accept_install_prompt()
        add_on = gecko_extension_id(gecko_id)
        self.browser.extension_background(add_on, timeout=30).close()
        self.assertNotEqual(self.browser.extension_info(add_on)['location'], 'UNPACKED')
        self.assertTrue(path.is_file())

    def test_drop_on_extensions_page(self):
        gecko_id = 'xpi-drop-extensions@oganesson.test'
        path = self.xpi(gecko_id)
        self.drop('chrome://extensions', self.extensions_ready, path)
        self.assert_installs(gecko_id, path)

    def test_drop_on_page(self):
        gecko_id = 'xpi-drop-page@oganesson.test'
        path = self.xpi(gecko_id)
        self.drop(self.server.url('/'), 'true', path)
        self.assert_installs(gecko_id, path)

    def test_open_file_url(self):
        gecko_id = 'xpi-file-url@oganesson.test'
        path = self.xpi(gecko_id)
        url = path.as_uri()
        self.browser.key('ctrl+l')
        self.browser.xdotool('type', '--delay', '20', url)
        self.browser.key('Return')
        self.assert_installs(gecko_id, path)


class FirefoxXpiDropDeveloperModeTest(FirefoxXpiDropTest):
    """In developer mode, chrome://extensions takes a dropped .crx or .zip
    itself, and leaves a .xpi to the browser, which installs it as a
    download."""

    prefs = DEVELOPER_MODE
    # Its drop handler is on.
    extensions_ready = ("document.querySelector('extensions-manager')"
                        "?.shadowRoot.querySelector('extensions-drop-overlay')?.dragEnabled")

    # Not the base class's tests again: unittest runs only what is callable.
    test_drop_on_page = test_open_file_url = None


def gecko_extension_id(gecko_id):
    """The ID that an add-on installed from a .xpi gets from its Gecko ID:
    its SHA-256, in letters a to p."""
    digest = hashlib.sha256(gecko_id.encode()).hexdigest()[:32]
    return digest.translate(str.maketrans('0123456789abcdef', 'abcdefghijklmnop'))


def svg(color, view_box='0 0 16 16', size=None):
    """An SVG icon in one colour, as Firefox add-ons ship them: with only a
    viewBox, or `size` px wide and high too."""
    own_size = f' width="{size}" height="{size}"' if size else ''
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{view_box}"{own_size}>'
            f'<rect width="100%" height="100%" fill="rgb{color}"/></svg>')


def svg_xpi(gecko_id, action, color, background={'page': 'background/background.html'}, paint=''):
    """A .xpi whose icons and `action`'s icon are one SVG in `color`, as
    Pouch's are, signed by the test root. `background` is the manifest's, or
    None. `paint` comes before the colour in the SVG."""
    manifest = {
        'manifest_version': 2,
        'name': f'Firefox SVG icons test add-on {gecko_id}',
        'version': '1',
        'browser_specific_settings': {'gecko': {'id': gecko_id}},
        'icons': {size: 'icons/icon.svg' for size in ('16', '32', '48', '96', '128')},
        action: {'default_icon': {'48': 'icons/icon.svg'}, 'default_title': action},
    }
    if background:
        manifest['background'] = background
    files = {
        'manifest.json': json.dumps(manifest),
        'icons/icon.svg': svg(color).replace('fill="', f'fill="{paint}'),
        # Taller than wide, with only a viewBox: drawn at the middle.
        'icons/tall.svg': svg(SVG_SET_COLOR, view_box='0 0 8 16'),
        'background/background.html': '<!doctype html><script src="background.js"></script>',
        # Without a listener, an event page starts with the browser.
        'background/background.js': '''
            browser.runtime.onUpdateAvailable.addListener(() => {});
            self.started = true;''',
    }
    return zipped(amo_signed(files, gecko_id))


def near(color, other):
    """Whether two screen colours are the same, give or take rounding."""
    return all(abs(a - b) <= 8 for a, b in zip(color, other))


SVG_BROWSER_ACTION_COLOR = (0, 160, 0)
SVG_PAGE_ACTION_COLOR = (160, 0, 160)
SVG_SET_COLOR = (0, 0, 255)
SVG_NO_BACKGROUND_COLOR = (200, 100, 0)
SVG_EVENT_PAGE_COLOR = (0, 130, 130)


class FirefoxXpiSvgIconsTest(BrowserTest):
    """A .xpi with SVG icons, as uBlock Origin and Pouch have, installs from a
    download, and its toolbar button shows the SVG: the browser action's, a
    page action's, and one that setIcon() sets by its path, drawn at the
    icon's size with its aspect ratio. Cleared, that one gives way to the
    manifest's again. A colour after context-fill counts, as in Firefox. The
    install prompt and chrome://extensions show the SVG of `icons`. The toolbar
    button shows it too for an add-on without a background page and for one
    with an event page, which it doesn't wake, and again after a restart, from
    the image kept in the profile."""

    @classmethod
    def setUpClass(cls):
        cls.browser_args = (signature_root_arg(),)
        xpi = 'application/x-xpinstall'
        cls.server = Server({
            '/': (200, {'Content-Type': 'text/html'}, b'<p>add-ons</p>'),
            '/browser-action.xpi': (200, {'Content-Type': xpi}, svg_xpi(
                'svg-browser-action@oganesson.test', 'browser_action', SVG_BROWSER_ACTION_COLOR)),
            '/page-action.xpi': (200, {'Content-Type': xpi}, svg_xpi(
                'svg-page-action@oganesson.test', 'page_action', SVG_PAGE_ACTION_COLOR)),
            '/no-background.xpi': (200, {'Content-Type': xpi}, svg_xpi(
                'svg-no-background@oganesson.test', 'browser_action', SVG_NO_BACKGROUND_COLOR,
                background=None, paint='context-fill ')),
            '/event-page.xpi': (200, {'Content-Type': xpi}, svg_xpi(
                'svg-event-page@oganesson.test', 'browser_action', SVG_EVENT_PAGE_COLOR,
                background={'scripts': ['background/background.js'], 'persistent': False})),
        })
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.server.stop()

    def install(self, path, gecko_id):
        """Installs the .xpi at `path` and returns its background page."""
        add_on = gecko_extension_id(gecko_id)
        self.browser.download(self.server.url('/'), path)
        self.browser.accept_install_prompt()

        def started():
            try:
                background = self.browser.extension_background(add_on, timeout=1)
            except AssertionError:
                return None
            if background.eval('self.started === true'):
                return background
            background.close()
            return None
        return wait_for(started, timeout=30, what=f'the background of {gecko_id}')

    def icon_color(self, gecko_id, title, color):
        """Waits for the toolbar button's middle to be `color`, and returns
        the middle."""
        add_on = gecko_extension_id(gecko_id)
        button = self.browser.toolbar_button(add_on, title)
        x, y = button.center
        wait_for(lambda: near(self.browser.pixel(x, y), color),
                 timeout=30, what=f'the toolbar button in rgb{color}')
        return x, y

    def test_browser_action(self):
        gecko_id = 'svg-browser-action@oganesson.test'
        background = self.install('/browser-action.xpi', gecko_id)
        try:
            self.icon_color(gecko_id, 'browser_action', SVG_BROWSER_ACTION_COLOR)
            background.eval("browser.browserAction.setIcon({path: '/icons/tall.svg'})")
        finally:
            background.close()
        x, y = self.icon_color(gecko_id, 'browser_action', SVG_SET_COLOR)
        # Half as wide as tall, it is drawn in the middle of the 16 px icon,
        # not stretched: 6 px left of the middle, the toolbar shows through.
        self.assertFalse(near(self.browser.pixel(x - 6, y), SVG_SET_COLOR))
        # Cleared, the icon the add-on set gives way to the manifest's again.
        background = self.browser.extension_background(gecko_extension_id(gecko_id))
        try:
            background.eval('browser.browserAction.setIcon({path: null})')
        finally:
            background.close()
        self.icon_color(gecko_id, 'browser_action', SVG_BROWSER_ACTION_COLOR)

    def test_page_action(self):
        gecko_id = 'svg-page-action@oganesson.test'
        background = self.install('/page-action.xpi', gecko_id)
        try:
            # Pinned first: the button greys a page action that isn't shown.
            self.browser.toolbar_button(gecko_extension_id(gecko_id), 'page_action')
            background.eval('browser.tabs.query({active: true, lastFocusedWindow: true})'
                            '.then(([tab]) => browser.pageAction.show(tab.id))')
        finally:
            background.close()
        self.icon_color(gecko_id, 'page_action', SVG_PAGE_ACTION_COLOR)

    def test_no_background(self):
        self.check_icons('/no-background.xpi', 'svg-no-background@oganesson.test',
                         SVG_NO_BACKGROUND_COLOR)

    def test_event_page(self):
        self.check_icons('/event-page.xpi', 'svg-event-page@oganesson.test', SVG_EVENT_PAGE_COLOR)

    def check_icons(self, path, gecko_id, color):
        """Installs the .xpi at `path` and finds `color` in the install
        prompt, on chrome://extensions and in the toolbar button, there also
        after a restart."""
        add_on = gecko_extension_id(gecko_id)
        self.browser.download(self.server.url('/'), path)
        self.browser.wait_view('MdTextButton', match=lambda v: v['Text'] == 'Add extension')
        # Nothing else shows the icon before the add-on is installed.
        wait_for(lambda: any(near(self.browser.pixel(*image.center), color)
                             for image in self.browser.views('ImageView') if image.visible),
                 what="the prompt's icon")
        self.browser.accept_install_prompt()
        self.assertTrue(near(self.page_icon_color(add_on), color))
        self.icon_color(gecko_id, 'browser_action', color)

        images = self.browser.profile / 'Default/Firefox SVG Images' / add_on

        def drawn():
            return {file.name: file.stat().st_mtime_ns for file in images.glob('*.png')}
        before = wait_for(drawn, what='the kept images')
        self.browser.quit()
        self.browser.start()
        self.icon_color(gecko_id, 'browser_action', color)
        # Read, not drawn again.
        after = drawn()
        self.assertEqual({name: after.get(name) for name in before}, before)
        self.assertFalse([target for target in self.browser.targets()
                          if target['url'].startswith(f'chrome-extension://{add_on}/')])

    def page_icon_color(self, add_on):
        """The colour of the middle of the add-on's icon on
        chrome://extensions, once the add-on is there."""
        page = self.browser.new_tab('chrome://extensions')
        try:
            wait_for(lambda: page.eval('!!chrome.developerPrivate'), what='chrome://extensions')
            url = wait_for(lambda: page.eval(
                'chrome.developerPrivate.getExtensionsInfo({includeDisabled: true})'
                f".then(all => all.find(info => info.id === '{add_on}')?.iconUrl)"),
                           timeout=30, what='the installed add-on')
            return page.eval(f"""(async () => {{
                const image = new Image();
                image.src = {json.dumps(url)};
                await image.decode();
                const context = new OffscreenCanvas(image.width, image.height).getContext('2d');
                context.drawImage(image, 0, 0);
                return [...context.getImageData(image.width / 2, image.height / 2, 1, 1).data]
                    .slice(0, 3);
            }})()""")
        finally:
            self.browser.close_target(page)


FIRST_PARTY_DOMAIN_ADD_ON = {
    'manifest.json': json.dumps({
        'manifest_version': 2,
        'name': 'Firefox firstPartyDomain test add-on',
        'version': '1',
        'browser_specific_settings': {'gecko': {'id': 'firefox-first-party-domain@oganesson.test'}},
        'background': {'scripts': ['background.js']},
        'permissions': ['cookies', 'http://127.0.0.1/*'],
    }),
    'background.js': 'self.started = true;',
}

FIRST_PARTY_DOMAIN_CALLS = """(async () => {
    const error = async call => {
        try {
            return await call();
        } catch (e) {
            return e.message;
        }
    };
    const url = '%(url)s';
    const set = await browser.cookies.set({url, name: 'fpd', value: '1', firstPartyDomain: ''});
    const names = cookies => cookies.map(c => [c.name, c.firstPartyDomain]);
    return {
        set: [set.name, set.firstPartyDomain],
        setOther: await error(() => browser.cookies.set(
            {url, name: 'other', value: '1', firstPartyDomain: 'example.com'})),
        get: (await browser.cookies.get({url, name: 'fpd', firstPartyDomain: ''})).firstPartyDomain,
        getOther: await browser.cookies.get({url, name: 'fpd', firstPartyDomain: 'example.com'}),
        getAllNull: names(await browser.cookies.getAll({url, firstPartyDomain: null})),
        getAllEmpty: names(await browser.cookies.getAll({url, firstPartyDomain: ''})),
        getAllOther: names(await browser.cookies.getAll({url, firstPartyDomain: 'example.com'})),
        getAllPlain: names(await browser.cookies.getAll({url})),
        removeOther: await browser.cookies.remove({url, name: 'fpd', firstPartyDomain: 'example.com'}),
        remove: (await browser.cookies.remove({url, name: 'fpd', firstPartyDomain: ''})).name,
        left: names(await browser.cookies.getAll({url})),
    };
})()"""


class FirefoxFirstPartyDomainTest(BrowserTest):
    """Firefox's firstPartyDomain in the cookies API, as in Firefox with
    first-party isolation off: every cookie has "", "" or null matches every
    cookie, another value matches none, and set() refuses another value."""

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-first-party-domain-'))
        for file, text in FIRST_PARTY_DOMAIN_ADD_ON.items():
            (cls.folder / file).write_text(text)
        cls.browser_args = (f'--load-extension={cls.folder}',)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(cls.folder)

    def test_first_party_domain(self):
        add_on = extension_id(self.folder)
        background = self.browser.extension_background(add_on)
        try:
            wait_for(lambda: background.eval('self.started === true'), what='the background script')
            result = background.eval(FIRST_PARTY_DOMAIN_CALLS % {'url': 'http://127.0.0.1/'})
        finally:
            background.close()
        self.assertEqual(result, {
            'set': ['fpd', ''],
            'setOther': 'firstPartyDomain must be "": first-party isolation is off',
            'get': '',
            'getOther': None,
            'getAllNull': [['fpd', '']],
            'getAllEmpty': [['fpd', '']],
            'getAllOther': [],
            'getAllPlain': [['fpd', '']],
            'removeOther': None,
            'remove': 'fpd',
            'left': [],
        })
        self.assertFalse(self.browser.extension_errors(add_on))


PARTITIONED_COOKIE = """{url: 'http://third.example.net/', name: 'kept', value: '1',
    expirationDate: Date.now() / 1000 + 3600,
    partitionKey: {topLevelSite: 'http://first.example.com'}}"""


class FirefoxPartitionedCookieTest(FirefoxTest):
    """A Firefox add-on's cookies.set() makes a partitioned cookie without
    Secure (dubna#370), which the browser keeps across a restart and gives to
    the site's frame under that top-level site alone. A page and a Chrome
    extension still can't make one."""

    hosts = ('first.example.com', 'other.example.org', 'third.example.net')
    routes = {
        '/top': (200, {'Content-Type': 'text/html'}, b"""<!doctype html>
            <script>onmessage = e => { document.title = `frame: [${e.data}]`; };</script>
            <iframe src="//third.example.net/frame"></iframe>"""),
        '/frame': (200, {'Content-Type': 'text/html',
                         'Set-Cookie': 'header=1; path=/; Partitioned'}, b"""<!doctype html>
            <script>
                document.cookie = 'script=1; path=/; Partitioned';
                parent.postMessage(document.cookie, '*');
            </script>"""),
    }
    # A cookie without SameSite reaches another site's frames, as in Firefox;
    # Chromium takes it for SameSite=Lax otherwise.
    prefs = {'profile': {'cookie_controls_mode': 0,
                         'default_content_setting_values': {'legacy_cookie_access': 1}}}  # Allow.

    def frame_cookies(self, top_host):
        """The cookies that the frame's request had, and those its page reads."""
        page = self.open_tab(f'http://{top_host}/top')
        try:
            read = wait_for(lambda: title(page).startswith('frame: ') and title(page),
                            what="the frame's cookies")
        finally:
            self.browser.close_target(page)
        return self.server.headers['/frame'].get('Cookie'), read

    def test_without_secure(self):
        permissions = ['cookies', 'http://third.example.net/*']
        firefox = self.load_extension(
            manifest={'permissions': permissions},
            background=JS(f"""async function background() {{
                const details = {PARTITIONED_COOKIE};
                const {{url, name, partitionKey}} = details;
                const found = await browser.cookies.get({{url, name, partitionKey}});
                const cookie = found || await browser.cookies.set(details);
                browser.test.sendMessage('cookie', [
                    !!found, cookie.value, cookie.secure, JSON.stringify(cookie.partitionKey)]);
            }}"""),
            use_addon_manager='permanent')
        cookie = ['1', False,
                  '{"topLevelSite":"http://example.com","hasCrossSiteAncestor":true}']
        firefox.startup()
        self.assertEqual(firefox.await_message('cookie'), [False, *cookie])
        self.assertEqual(self.frame_cookies('first.example.com'), ('kept=1', 'frame: [kept=1]'))

        self.restart_browser()
        self.assertEqual(firefox.await_message('cookie'), [True, *cookie])
        self.assertEqual(self.frame_cookies('first.example.com'), ('kept=1', 'frame: [kept=1]'))
        self.assertEqual(self.frame_cookies('other.example.org'), (None, 'frame: []'))
        page = self.open_tab('http://third.example.net/frame')
        self.assertEqual(page.eval('document.cookie'), '')
        self.browser.close_target(page)

        chrome = self.load_extension(files={
            'manifest.json': {'manifest_version': 3, 'name': 'Chrome extension', 'version': '1',
                              'permissions': ['cookies'],
                              'host_permissions': ['http://third.example.net/*'],
                              'background': {'service_worker': 'worker.js'}},
            'worker.js': f"""chrome.cookies.set({{...{PARTITIONED_COOKIE}, name: 'chrome'}}).then(
                () => chrome.test.sendMessage('set', 'made'),
                e => chrome.test.sendMessage('set', e.message));""",
        })
        chrome.startup()
        self.assertEqual(chrome.await_message('set'),
                         'Failed to parse or set cookie named "chrome".')


AMO_HOST = 'addons.mozilla.org'
OTHER_HOST = 'other.oganesson.test'


class FirefoxAmoUserAgentTest(BrowserTest):
    """addons.mozilla.org (AMO) shows "Add to Firefox" only to Firefox, so the
    browser sends Firefox's user agent there, in the header and in
    navigator.userAgent, without user agent client hints. Other hosts get
    Chromium's, also after a link from AMO, whose override a navigation would
    otherwise inherit. AMO's page that a redirect onto AMO commits with
    Chromium's user agent loads again with Firefox's; a redirect away from AMO
    keeps Firefox's. A local HTTPS server stands in for both hosts."""

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-amo-'))
        cert, key = cls.folder / 'cert.pem', cls.folder / 'key.pem'
        subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1',
                        '-subj', f'/CN={AMO_HOST}',
                        '-addext', f'subjectAltName=DNS:{AMO_HOST},DNS:{OTHER_HOST}',
                        '-keyout', str(key), '-out', str(cert)], check=True, capture_output=True)
        html = (200, {'Content-Type': 'text/html'}, b'<p>page</p>')
        cls.server = Server({'/amo': html, '/amo-again': html, '/api': html, '/other': html,
                             '/from-amo': html, '/redirected': html, '/redirected-amo': html,
                             '/to-other': (302, {'Location': f'https://{OTHER_HOST}/redirected'},
                                           b''),
                             '/to-amo': (302, {'Location': f'https://{AMO_HOST}/redirected-amo'},
                                         b'')}, tls=(str(cert), str(key)))
        cls.browser_args = (f'--host-resolver-rules=MAP {AMO_HOST} 127.0.0.1:{cls.server.port},'
                            f'MAP {OTHER_HOST} 127.0.0.1:{cls.server.port}',
                            '--ignore-certificate-errors')
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.server.stop()
        shutil.rmtree(cls.folder)

    def open(self, url):
        page = self.browser.new_tab(url)
        wait_for(lambda: page.eval('location.href + document.readyState', gesture=False)
                 == url + 'complete', what=url)
        return page

    def follow(self, page, url):
        """Navigates the page to `url` as a click on a link does."""
        page.eval(f"location.href = '{url}'")
        wait_for(lambda: page.eval('location.href + document.readyState', gesture=False)
                 == url + 'complete', what=url)

    def assert_firefox(self, user_agent):
        self.assertRegex(user_agent, r'^Mozilla/5\.0 \([^)]*; rv:(\d+)\.0\) Gecko/\S+ Firefox/\1\.0$')

    def test_firefox_on_amo_only(self):
        page = self.open(f'https://{AMO_HOST}/amo')
        try:
            header = self.server.headers['/amo']['User-Agent']
            self.assert_firefox(header)
            self.assertFalse([h for h in self.server.headers['/amo'] if h.lower().startswith('sec-ch-ua')])
            self.assertEqual(page.eval('navigator.userAgent'), header)
            page.eval("fetch('/api').then(r => r.text())")
            self.assertEqual(self.server.headers['/api']['User-Agent'], header)
            self.follow(page, f'https://{AMO_HOST}/amo-again')
            self.assertEqual(self.server.headers['/amo-again']['User-Agent'], header)

            self.follow(page, f'https://{OTHER_HOST}/from-amo')
            chromium = self.server.headers['/from-amo']['User-Agent']
            self.assertIn(' Chrome/', chromium)
            self.assertEqual(page.eval('navigator.userAgent'), chromium)
        finally:
            self.browser.close_target(page)
        page = self.open(f'https://{OTHER_HOST}/other')
        try:
            self.assertEqual(self.server.headers['/other']['User-Agent'], chromium)
        finally:
            self.browser.close_target(page)

    @staticmethod
    def location_and_user_agent(page):
        """The page's URL and user agent, or None while it loads again."""
        try:
            return page.eval('location.href + navigator.userAgent', gesture=False)
        except (AssertionError, RuntimeError):
            return None

    def test_redirects(self):
        page = self.open(f'https://{OTHER_HOST}/other')
        try:
            def on_amo_as_firefox():
                state = self.location_and_user_agent(page) or ''
                return (state.startswith(f'https://{AMO_HOST}/redirected-amo')
                        and ' Firefox/' in state)

            page.eval(f"location.href = 'https://{OTHER_HOST}/to-amo'")
            wait_for(on_amo_as_firefox, what="AMO's page with Firefox's user agent")
            firefox = page.eval('navigator.userAgent')
            self.assert_firefox(firefox)
            self.assertEqual(self.server.headers['/redirected-amo']['User-Agent'], firefox)
            # Once with Chromium's user agent, then once with Firefox's.
            time.sleep(2)
            self.assertEqual(self.server.requests.count('/redirected-amo'), 2)

            # A redirect away from AMO keeps Firefox's user agent: its page
            # loads once.
            page.eval(f"location.href = 'https://{AMO_HOST}/to-other'")
            wait_for(lambda: self.location_and_user_agent(page)
                     == f'https://{OTHER_HOST}/redirected' + firefox,
                     what='the redirected page')
            time.sleep(2)
            self.assertEqual(self.server.requests.count('/redirected'), 1)
        finally:
            self.browser.close_target(page)


class FirefoxAmoUpdateTest(BrowserTest):
    """A packed Firefox add-on updates from addons.mozilla.org (AMO), as in
    Firefox: the browser asks AMO's API for the add-on's current version, by
    its Gecko ID and without cookies, and installs a higher one that AMO signed
    for that ID. It keeps the add-on's storage, an unsigned add-on's too.
    While the browser traffic settings' Firefox add-ons row is On request, only
    "Update now" does. One
    that needs more permissions waits, with the old version on, until the user
    accepts them in the notice in the app menu (dubna#438). A lower version,
    one that isn't signed for the add-on or isn't the version
    AMO said, and a file from another host don't install. An unpacked add-on
    isn't looked up. One with an update_url for Firefox updates from that
    server's JSON update manifest instead, over https only, and with AMO's
    signature too (dubna#151). A local HTTPS server stands in for AMO and for
    the other host."""

    UNPACKED_GECKO_ID = 'amo-unpacked@oganesson.test'

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-amo-update-'))
        # AMO has a persistent cookie of the user's.
        page = (200, {'Content-Type': 'text/html',
                      'Set-Cookie': 'user=1; Max-Age=3600; Secure; SameSite=None'},
                b'<p>add-ons</p>')
        cls.server = Server({'/': page}, tls=certificate(cls.folder, AMO_HOST))
        unpacked = cls.folder / 'unpacked'
        unpacked.mkdir()
        for name, text in cls.add_on(cls.UNPACKED_GECKO_ID, '1.0').items():
            (unpacked / name).write_text(text)
        cls.browser_args = (signature_root_arg(), f'--load-extension={unpacked}',
                            f'--host-resolver-rules=MAP {AMO_HOST} 127.0.0.1:{cls.server.port},'
                            f'MAP {OTHER_HOST} 127.0.0.1:{cls.server.port}',
                            '--ignore-certificate-errors')
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.server.stop()
        shutil.rmtree(cls.folder)

    @staticmethod
    def add_on(gecko_id, version, permissions=('storage',), **gecko):
        """The files of an add-on, unsigned. `gecko` adds to its
        browser_specific_settings.gecko."""
        return {
            'manifest.json': json.dumps({
                'manifest_version': 2,
                'name': f'Firefox update test add-on {gecko_id}',
                'version': version,
                'browser_specific_settings': {'gecko': {'id': gecko_id, **gecko}},
                'background': {'scripts': ['background.js']},
                'permissions': list(permissions),
            }),
            'background.js': 'self.started = true;',
        }

    @staticmethod
    def api_path(gecko_id):
        return f'/api/v5/addons/addon/{urllib.parse.quote(gecko_id, safe="")}/'

    def serve(self, path, files):
        self.server.routes[path] = (200, {'Content-Type': 'application/x-xpinstall'},
                                    zipped(files))

    def install(self, gecko_id, signed=True, **gecko):
        """Installs version 1.0 of the add-on from AMO's page, and returns
        its ID."""
        files = self.add_on(gecko_id, '1.0', **gecko)
        self.serve('/old.xpi', amo_signed(files, gecko_id) if signed else files)
        self.browser.download(f'https://{AMO_HOST}/', '/old.xpi')
        self.browser.accept_install_prompt()
        add_on = gecko_extension_id(gecko_id)
        self.background_eval(add_on, 'true')
        return add_on

    @staticmethod
    def file_path(gecko_id):
        return f'/new/{gecko_id}.xpi'

    def list_on_amo(self, gecko_id, version, files, host=AMO_HOST):
        """AMO's current version of the add-on is `version`, a .xpi with
        `files` on `host`."""
        path = self.file_path(gecko_id)
        self.serve(path, files)
        self.server.routes[self.api_path(gecko_id)] = (
            200, {'Content-Type': 'application/json'}, json.dumps({'current_version': {
                'version': version, 'file': {'url': f'https://{host}{path}'}}}).encode())
        self.server.requests.clear()

    def background_eval(self, add_on, js):
        background = self.browser.extension_background(add_on, timeout=30)
        try:
            wait_for(lambda: background.eval('self.started === true'), what='the background script')
            return background.eval(js)
        finally:
            background.close()

    def version(self, add_on):
        return self.browser.extension_info(add_on)['version']

    def wait_version(self, add_on, version):
        wait_for(lambda: self.version(add_on) == version, timeout=60, interval=0.5,
                 what=f'version {version}')

    def restart(self, on_request=False):
        """Restarts the browser, which checks for updates at its start, or
        doesn't with the Firefox add-ons row On request."""
        self.browser.quit()
        path = self.browser.profile / 'Local State'
        state = json.loads(path.read_text())
        state['browser_traffic'].setdefault('firefox_extensions', {})['download'] = int(on_request)
        path.write_text(json.dumps(state))
        self.browser.start()

    def update_from_extensions_page(self):
        """The Update button on chrome://extensions, until the check ends."""
        page = self.browser.new_tab('chrome://extensions')
        try:
            wait_for(lambda: page.eval('!!chrome.developerPrivate'), what='chrome://extensions')
            page.eval('chrome.developerPrivate.autoUpdate()')
        finally:
            self.browser.close_target(page)

    def test_update_keeps_storage(self):
        gecko_id = 'amo-update@oganesson.test'
        add_on = self.install(gecko_id)
        self.assertIn('user=1', self.server.headers['/old.xpi'].get('Cookie', ''))
        self.background_eval(add_on, "browser.storage.local.set({kept: 'from version 1.0'})")
        self.list_on_amo(gecko_id, '2.0', amo_signed(self.add_on(gecko_id, '2.0'), gecko_id))

        self.restart()
        self.wait_version(add_on, '2.0')
        self.assertEqual(self.background_eval(add_on, "browser.storage.local.get('kept')"),
                         {'kept': 'from version 1.0'})
        self.assertEqual(self.browser.extension_info(add_on)['state'], 'ENABLED')
        for path in (self.api_path(gecko_id), self.file_path(gecko_id)):
            self.assertNotIn('Cookie', self.server.headers[path])

    def test_update_of_an_unsigned_add_on(self):
        """AMO's add-on of the same Gecko ID takes over an unsigned one, and its
        storage, as in Firefox with xpinstall.signatures.required off, which
        doesn't look at the old one's signature (dubna#514)."""
        gecko_id = 'amo-update-unsigned@oganesson.test'
        add_on = self.install(gecko_id, signed=False)
        self.background_eval(add_on, "browser.storage.local.set({kept: 'from the unsigned one'})")
        self.list_on_amo(gecko_id, '2.0', amo_signed(self.add_on(gecko_id, '2.0'), gecko_id))

        self.restart()
        self.wait_version(add_on, '2.0')
        self.assertEqual(self.background_eval(add_on, "browser.storage.local.get('kept')"),
                         {'kept': 'from the unsigned one'})

    def test_on_request(self):
        gecko_id = 'amo-on-request@oganesson.test'
        add_on = self.install(gecko_id)
        self.list_on_amo(gecko_id, '2.0', amo_signed(self.add_on(gecko_id, '2.0'), gecko_id))

        self.restart(on_request=True)
        self.background_eval(add_on, 'true')
        # The check at the start would have come by now.
        time.sleep(5)
        self.assertNotIn(self.api_path(gecko_id), self.server.requests)

        # Update now, on the Firefox add-ons row.
        page = self.browser.new_tab('chrome://settings/updates')
        wait_for(lambda: page.eval("!!customElements.get('settings-browser-traffic-page')"),
                 what='the Browser traffic page')
        self.assertTrue(page.eval(
            "import('chrome://resources/js/cr.js').then(cr => "
            "cr.sendWithPromise('updateBrowserTrafficNow', 'firefox_extensions'))"))
        self.assertEqual(self.version(add_on), '2.0')

    def list_with_permissions(self, gecko_id, version, *permissions):
        self.list_on_amo(gecko_id, version, amo_signed(
            self.add_on(gecko_id, version, permissions=('storage', *permissions)), gecko_id))

    def waiting(self, add_on):
        """What chrome://extensions says of an update that waits for the
        user, or None."""
        return next((w for w in self.browser.extension_info(add_on)['runtimeWarnings']
                     if 'needs new permissions' in w), None)

    def assert_waits(self, add_on, version):
        """Version 1.0 runs, and the update to `version` waits."""
        wait_for(lambda: f'Version {version} ' in (self.waiting(add_on) or ''), timeout=60,
                 interval=0.5, what=f'the notice of version {version}')
        info = self.browser.extension_info(add_on)
        self.assertEqual((info['version'], info['state']), ('1.0', 'ENABLED'))
        self.background_eval(add_on, 'true')

    def answer_notice(self, gecko_id, button):
        """Opens the notice of the add-on's update from the app menu, and
        clicks `button` until the bubble closes: a dialog ignores clicks for a
        moment after it opens."""
        self.browser.click_view(self.browser.wait_view('BrowserAppMenuButton'))
        self.browser.click_view(self.browser.wait_view(
            'MenuItemView', match=lambda v: gecko_id in v['Title']
            and 'needs new permissions to update' in v['Title']))
        self.browser.wait_view('MdTextButton', Text=button)

        def closed():
            view = next((v for v in self.browser.views('MdTextButton', Text=button)
                         if v.visible), None)
            if view:
                self.browser.click_view(view)
            return not view
        wait_for(closed, interval=1, what='the notice to close')

    def test_more_permissions(self):
        gecko_id = 'amo-permissions@oganesson.test'
        file = self.file_path(gecko_id)
        add_on = self.install(gecko_id)
        self.list_with_permissions(gecko_id, '2.0', 'tabs')
        self.update_from_extensions_page()
        self.assert_waits(add_on, '2.0')

        # The next check knows it already.
        self.server.requests.clear()
        self.update_from_extensions_page()
        self.assertIn(self.api_path(gecko_id), self.server.requests)
        self.assertNotIn(file, self.server.requests)
        self.assert_waits(add_on, '2.0')

        # After a restart, the check at the start finds it again.
        self.restart()
        self.assert_waits(add_on, '2.0')

        self.answer_notice(gecko_id, 'Accept permissions')
        self.wait_version(add_on, '2.0')
        self.assertEqual(self.browser.extension_info(add_on)['state'], 'ENABLED')
        self.assertIsNone(self.waiting(add_on))
        self.assertTrue(self.background_eval(
            add_on, "browser.permissions.contains({permissions: ['tabs']})"))

    def test_refused_permissions(self):
        gecko_id = 'amo-refused-permissions@oganesson.test'
        file = self.file_path(gecko_id)
        add_on = self.install(gecko_id)
        self.list_with_permissions(gecko_id, '2.0', 'tabs')
        self.update_from_extensions_page()
        self.assert_waits(add_on, '2.0')
        self.answer_notice(gecko_id, 'Keep current version')
        wait_for(lambda: not self.waiting(add_on), what='the notice to go')

        # The browser's own checks don't ask about that version again.
        self.server.requests.clear()
        self.restart()
        wait_for(lambda: self.api_path(gecko_id) in self.server.requests, timeout=60,
                 what='the check at the start')
        time.sleep(3)
        self.assertNotIn(file, self.server.requests)
        self.assertIsNone(self.waiting(add_on))
        info = self.browser.extension_info(add_on)
        self.assertEqual((info['version'], info['state']), ('1.0', 'ENABLED'))

        # The user's own check does.
        self.update_from_extensions_page()
        self.assert_waits(add_on, '2.0')

    def test_accepted_permissions_only(self):
        """What the user accepts is what the notice said: a later version that
        needs more asks again. One without new permissions installs."""
        gecko_id = 'amo-accepted@oganesson.test'
        add_on = self.install(gecko_id)
        self.list_with_permissions(gecko_id, '2.0', 'tabs')
        self.update_from_extensions_page()
        self.assert_waits(add_on, '2.0')
        self.list_with_permissions(gecko_id, '3.0', 'tabs', 'bookmarks')
        self.answer_notice(gecko_id, 'Accept permissions')
        self.assert_waits(add_on, '3.0')
        self.assertFalse(self.background_eval(
            add_on, "browser.permissions.contains({permissions: ['tabs']})"))

        self.list_with_permissions(gecko_id, '4.0', 'alarms')
        self.update_from_extensions_page()
        self.wait_version(add_on, '4.0')
        self.assertEqual(self.browser.extension_info(add_on)['state'], 'ENABLED')
        self.assertIsNone(self.waiting(add_on))

    def test_refused_updates(self):
        gecko_id = 'amo-refused@oganesson.test'
        other_id = 'amo-refused-other@oganesson.test'
        file = self.file_path(gecko_id)
        add_on = self.install(gecko_id)
        new = self.add_on(gecko_id, '2.0')
        signed = amo_signed(new, gecko_id)
        for case, files in {
                'unsigned': new,
                'signed by another root': amo_signed(new, gecko_id, signing_root('other')),
                'changed after signing': {**signed, 'background.js': 'self.started = 1;'},
                'signed for another ID': amo_signed(new, other_id),
                'another add-on': amo_signed(self.add_on(other_id, '2.0'), other_id),
                'another version than AMO said': amo_signed(self.add_on(gecko_id, '3.0'), gecko_id),
                'a theme': amo_signed({'manifest.json': json.dumps({
                    'manifest_version': 2, 'name': 'Theme', 'version': '2.0',
                    'browser_specific_settings': {'gecko': {'id': gecko_id}},
                    'theme': {'colors': {'frame': 'orange'}}})}, gecko_id),
        }.items():
            with self.subTest(case):
                self.list_on_amo(gecko_id, '2.0', files)
                self.update_from_extensions_page()
                self.assertIn(file, self.server.requests)
                self.assertEqual(self.version(add_on), '1.0')

        for case, version in {'the same version': '1.0', 'a lower version': '0.9',
                              "a version Chromium can't parse": 'new'}.items():
            with self.subTest(case):
                self.list_on_amo(gecko_id, version, signed)
                self.update_from_extensions_page()
                self.assertIn(self.api_path(gecko_id), self.server.requests)
                self.assertNotIn(file, self.server.requests)
                self.assertEqual(self.version(add_on), '1.0')

        with self.subTest('a file on another host'):
            self.list_on_amo(gecko_id, '2.0', signed, OTHER_HOST)
            self.update_from_extensions_page()
            self.assertIn(self.api_path(gecko_id), self.server.requests)
            self.assertNotIn(file, self.server.requests)
            self.assertEqual(self.version(add_on), '1.0')

        with self.subTest('a redirect to another host'):
            self.list_on_amo(gecko_id, '2.0', signed)
            self.serve('/elsewhere.xpi', signed)
            self.server.routes[file] = (
                302, {'Location': f'https://{OTHER_HOST}/elsewhere.xpi'}, b'')
            self.update_from_extensions_page()
            self.assertIn(file, self.server.requests)
            self.assertNotIn('/elsewhere.xpi', self.server.requests)
            self.assertEqual(self.version(add_on), '1.0')

        # The same file, as AMO serves it.
        self.list_on_amo(gecko_id, '2.0', signed)
        self.update_from_extensions_page()
        self.assertEqual(self.version(add_on), '2.0')

    def test_not_looked_up(self):
        gecko_id = 'amo-looked-up@oganesson.test'
        insecure_id = 'amo-insecure-update-url@oganesson.test'
        self.install(gecko_id)
        insecure = self.install(insecure_id, update_url=f'http://{OTHER_HOST}/insecure.json')
        for each in (gecko_id, insecure_id, self.UNPACKED_GECKO_ID):
            self.list_on_amo(each, '2.0', amo_signed(self.add_on(each, '2.0'), each))
        self.update_from_extensions_page()
        self.assertIn(self.api_path(gecko_id), self.server.requests)
        for each in (insecure_id, self.UNPACKED_GECKO_ID):
            self.assertNotIn(self.api_path(each), self.server.requests)
        self.assertNotIn('/insecure.json', self.server.requests)
        self.assertEqual(self.version(insecure), '1.0')

    def list_on_own_server(self, gecko_id, *updates):
        """The add-on's own update manifest, on the other host, with
        `updates`."""
        self.server.routes[self.own_path(gecko_id)] = (
            200, {'Content-Type': 'application/json'},
            json.dumps({'addons': {gecko_id: {'updates': updates}}}).encode())
        self.server.requests.clear()

    @staticmethod
    def own_path(gecko_id):
        return f'/own/{gecko_id}.json'

    def own_url(self, gecko_id):
        return f'https://{OTHER_HOST}{self.own_path(gecko_id)}'

    def test_own_server(self):
        gecko_id = 'own-server@oganesson.test'
        url = self.own_url(gecko_id)
        file = self.file_path(gecko_id)
        link = f'https://{OTHER_HOST}{file}'
        add_on = self.install(gecko_id, update_url=url)
        self.assertEqual(self.browser.extension_info(add_on)['updateUrl'], url)
        new = self.add_on(gecko_id, '2.0', update_url=url)
        signed = amo_signed(new, gecko_id)
        update = {'version': '2.0', 'update_link': link}

        for case, updates in {
                'no update': [],
                'the same version': [{**update, 'version': '1.0'}],
                'no link': [{'version': '2.0'}],
                'an http link': [{**update, 'update_link': f'http://{OTHER_HOST}{file}'}],
                'a later Firefox': [{**update, 'applications': {
                    'gecko': {'strict_min_version': '9999.0'}}}],
                'an earlier Firefox': [{**update, 'applications': {
                    'gecko': {'strict_max_version': '60.*'}}}],
                'another application': [{**update, 'applications': {'other': {}}}],
                'not an update': ['2.0'],
        }.items():
            with self.subTest(case):
                self.serve(file, signed)
                self.list_on_own_server(gecko_id, *updates)
                self.update_from_extensions_page()
                self.assertIn(self.own_path(gecko_id), self.server.requests)
                self.assertNotIn(self.api_path(gecko_id), self.server.requests)
                self.assertNotIn(file, self.server.requests)
                self.assertEqual(self.version(add_on), '1.0')

        for case, files, changes in (
                ('unsigned', new, {}),
                ('another hash', signed, {'update_hash': 'sha256:' + '0' * 64}),
                ('an unknown hash', signed, {'update_hash': 'md5:' + '0' * 32})):
            with self.subTest(case):
                self.serve(file, files)
                self.list_on_own_server(gecko_id, {**update, **changes})
                self.update_from_extensions_page()
                self.assertIn(file, self.server.requests)
                self.assertEqual(self.version(add_on), '1.0')

        # The highest that runs here, wherever it stands in the list.
        self.serve(file, signed)
        digest = hashlib.sha256(self.server.routes[file][2]).hexdigest()
        self.list_on_own_server(
            gecko_id, {**update, 'version': '1.5', 'update_link': link + '-1.5'},
            {**update, 'update_hash': f'sha256:{digest}',
             'applications': {'gecko': {'strict_min_version': '60.0'}}},
            {**update, 'version': '1.6', 'update_link': link + '-1.6'})
        self.update_from_extensions_page()
        self.assertEqual(self.version(add_on), '2.0')
        for path in (self.own_path(gecko_id), file):
            self.assertNotIn('Cookie', self.server.headers[path])

    def test_own_server_waits_for_listener(self):
        """Firefox's test_ext_browserSettings.js, delay_updates: an add-on
        that listens to runtime.onUpdateAvailable gets the new version there,
        and updates once the browser restarts."""
        gecko_id = 'own-server-delay@oganesson.test'
        url = self.own_url(gecko_id)
        old = self.add_on(gecko_id, '1.0', update_url=url)
        old['background.js'] = """
            browser.runtime.onUpdateAvailable.addListener(details =>
                browser.storage.local.set({available: details.version}));
            self.started = true;"""
        self.serve('/old.xpi', amo_signed(old, gecko_id))
        self.browser.download(f'https://{AMO_HOST}/', '/old.xpi')
        self.browser.accept_install_prompt()
        add_on = gecko_extension_id(gecko_id)
        self.background_eval(add_on, 'true')
        file = self.file_path(gecko_id)
        self.serve(file, amo_signed(self.add_on(gecko_id, '2.0', update_url=url), gecko_id))
        self.list_on_own_server(gecko_id, {'version': '2.0',
                                           'update_link': f'https://{OTHER_HOST}{file}'})

        self.restart()
        wait_for(lambda: self.background_eval(add_on, "browser.storage.local.get('available')")
                 == {'available': '2.0'}, timeout=60, interval=0.5, what='onUpdateAvailable')
        self.assertEqual(self.version(add_on), '1.0')
        self.restart()
        self.wait_version(add_on, '2.0')


BLANK_HASH_ADD_ON = {
    'manifest.json': json.dumps({
        'manifest_version': 2,
        'name': 'Firefox about:blank hash test add-on',
        'version': '1',
        'browser_specific_settings': {'gecko': {'id': 'firefox-blank-hash@oganesson.test'}},
        'background': {'scripts': ['background.js']},
        'permissions': ['tabs'],
    }),
    'background.js': 'self.started = true;',
}


class FirefoxBlankHashTest(BrowserTest):
    """An add-on's tabs.update() to about:blank#ref on a new tab's about:blank
    is a same-document navigation, as in Firefox: the tab keeps its document.
    Chromium's check of that about:blank's site took the add-on's origin for
    the document's, and crashed the browser (Firefox's pageAction tests change
    the hash so)."""

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-blank-hash-'))
        xpi = cls.folder / 'add-on.xpi'
        with zipfile.ZipFile(xpi, 'w') as archive:
            for name, text in BLANK_HASH_ADD_ON.items():
                archive.writestr(name, text)
        cls.unpacked = unpack_xpi(xpi, cls.folder / 'unpacked')
        cls.browser_args = (f'--load-extension={cls.unpacked}',)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(cls.folder)

    def test_update_to_hash(self):
        page = self.browser.new_tab('about:blank')
        background = self.browser.extension_background(extension_id(self.unpacked))
        try:
            wait_for(lambda: background.eval('self.started === true'), what='the background script')
            page.eval('window.marker = "same document"')
            tab_id = background.eval('browser.tabs.query({active: true, lastFocusedWindow: true})'
                                     '.then(([tab]) => tab.id)')
            self.assertEqual(background.eval(f'browser.tabs.get({tab_id}).then(tab => tab.url)'),
                             'about:blank')
            background.eval(f"browser.tabs.update({tab_id}, {{url: 'about:blank#ref'}})"
                            ".then(() => true)")
            wait_for(lambda: page.eval('location.href') == 'about:blank#ref', what='the new hash')
            self.assertEqual(page.eval('window.marker'), 'same document')
            self.assertEqual(background.eval(f'browser.tabs.get({tab_id}).then(tab => tab.url)'),
                             'about:blank#ref')
        finally:
            background.close()
            self.browser.close_target(page)


class FirefoxMenusClickTest(head.ContextMenuTest):
    """menus as Firefox's ext-menus.js has them (dubna#205): a checkbox item
    with a command changes its state before the command runs, an item moved
    under a parent without contexts takes the parent's, and a click in the
    tab strip's or the toolbar button's menu gives its modifiers. The menus
    are the browser's own, clicked as Firefox's ported tests click them
    (firefox/head.py)."""

    def test_command_checkbox(self):
        extension = self.load_extension(
            manifest={'name': 'Menus test', 'permissions': ['menus'], 'browser_action': {}},
            background=JS('''function background() {
              browser.menus.create({id: "box", title: "box", type: "checkbox",
                                    contexts: ["all"], command: "_execute_browser_action"});
              browser.menus.create({id: "other", title: "other", contexts: ["all"]});
              browser.menus.onClicked.addListener(() => {
                browser.test.fail("menus.onClicked fired for a command item");
              });
              browser.browserAction.onClicked.addListener(() => {
                browser.test.sendMessage("action");
              });
              browser.test.sendMessage("ready");
            }'''))
        tab = self.open_tab(MENUS_PAGE)
        extension.startup()
        extension.await_message('ready')
        for checked in (True, False):
            menu = head.open_extension_context_menu(self, tab, name='Menus test')
            box = menu.by_label('box')[0]
            self.assertEqual(menu.is_checked(box), not checked)
            head.close_extension_context_menu(self, box)
            extension.await_message('action')
            menu = head.open_extension_context_menu(self, tab, name='Menus test')
            self.assertEqual(menu.is_checked(menu.by_label('box')[0]), checked)
            head.close_context_menu(self)

    def test_moved_item_takes_parent_contexts(self):
        extension = self.load_extension(
            manifest={'permissions': ['menus']},
            background=JS('''async function background() {
              browser.menus.create({id: "parent", title: "parent", contexts: ["all"]});
              browser.menus.create({id: "child", title: "child", contexts: ["link"]});
              await browser.menus.update("child", {parentId: "parent"});
              browser.test.sendMessage("ready");
            }'''))
        tab = self.open_tab(MENUS_PAGE)
        extension.startup()
        extension.await_message('ready')
        menu = head.open_context_menu(self, tab, '#img1')
        parent = menu.by_label('parent')
        self.assertEqual(len(parent), 1, 'the parent shows on an image')
        self.assertTrue(head.has_submenu(self, parent[0]),
                        'the child, now in all contexts as its parent, shows on an image')
        self.assertEqual([head.label_of(item) for item in head.open_submenu(self, parent[0]).items],
                         ['child'])
        head.close_context_menu(self)

    def test_modifiers_in_tab_and_action_menus(self):
        extension = self.load_extension(
            manifest={'permissions': ['menus'], 'browser_action': {}},
            background=JS('''function background() {
              browser.menus.create({id: "tab", title: "tab item", contexts: ["tab"]});
              browser.menus.create({id: "action", title: "action item",
                                    contexts: ["browser_action"]});
              browser.menus.onClicked.addListener(info => {
                browser.test.sendMessage("clicked", {
                  id: info.menuItemId, modifiers: info.modifiers, button: info.button,
                });
              });
              browser.test.sendMessage("ready");
            }'''))
        self.open_tab(MENUS_PAGE)
        extension.startup()
        extension.await_message('ready')
        menu = head.open_tab_context_menu(self)
        head.close_extension_context_menu(self, menu.by_label('tab item')[0], {'shiftKey': True})
        self.assertEqual(extension.await_message('clicked'),
                         {'id': 'tab', 'modifiers': ['Shift'], 'button': 0})
        menu = head.open_action_context_menu(self, extension, 'browser')
        head.close_extension_context_menu(self, menu.by_label('action item')[0], {'ctrlKey': True})
        self.assertEqual(extension.await_message('clicked'),
                         {'id': 'action', 'modifiers': ['Ctrl'], 'button': 0})

    def test_nbsp_selection_is_no_selection(self):
        # dubna#222: Firefox trims the selection with JavaScript's trim(),
        # which strips &nbsp;, so a selected &nbsp; alone is no selection.
        extension = self.load_extension(
            manifest={'permissions': ['menus']},
            background=JS('''function background() {
              browser.menus.create({id: "page", title: "page item", contexts: ["page"]});
              browser.menus.create({id: "selection", title: "selection item",
                                    contexts: ["selection"]});
              browser.test.sendMessage("ready");
            }'''))
        tab = self.open_tab(MENUS_PAGE)
        extension.startup()
        extension.await_message('ready')
        selected = tab.eval('''(() => {
          document.body.insertAdjacentHTML(
            "afterbegin", '<p id="nbsp">&nbsp;</p><div id="blank" style="height: 50px"></div>');
          const range = document.createRange();
          range.selectNodeContents(document.getElementById("nbsp"));
          getSelection().removeAllRanges();
          getSelection().addRange(range);
          return getSelection().toString();
        })()''')
        self.assertEqual(selected, '\xa0')
        labels = [head.label_of(item) for item in head.open_context_menu(self, tab, '#blank').items]
        self.assertIn('page item', labels)
        self.assertNotIn('selection item', labels)
        head.close_context_menu(self)


class FirefoxMenusTargetPatternsTest(head.ContextMenuTest):
    """An item with targetUrlPatterns (dubna#231) never shows in the tab
    strip's or the toolbar button's menu, as in Firefox's enabledForContext():
    those menus have no link or medium for the patterns to match. In a page's
    menu it shows on a link that matches."""

    def test_target_patterns_only_on_a_matching_link(self):
        extension = self.load_extension(
            manifest={'name': 'Menus test', 'permissions': ['menus'], 'browser_action': {}},
            background=JS('''function background() {
              // "all" leaves out the tab strip's menu, as in Firefox.
              browser.menus.create({id: "target", title: "target item", contexts: ["all", "tab"],
                                    targetUrlPatterns: ["*://*/*some-link"]});
              browser.menus.create({id: "plain", title: "plain item", contexts: ["all", "tab"]});
              browser.test.sendMessage("ready");
            }'''))
        tab = self.open_tab(MENUS_PAGE)
        extension.startup()
        extension.await_message('ready')

        labels = [head.label_of(item) for item in head.open_tab_context_menu(self).items]
        self.assertIn('plain item', labels)
        self.assertNotIn('target item', labels)
        head.close_context_menu(self)

        menu = head.open_action_context_menu(self, extension, 'browser')
        labels = [head.label_of(item) for item in menu.items]
        self.assertIn('plain item', labels)
        self.assertNotIn('target item', labels)
        head.close_context_menu(self)

        menu = head.open_extension_context_menu(self, tab, '#link1', name='Menus test')
        labels = [head.label_of(item) for item in menu.items]
        self.assertIn('target item', labels)
        head.close_context_menu(self)


class FirefoxMenusRefreshTest(head.ContextMenuTest):
    """menus.refresh() (dubna#43) rebuilds an add-on's items in the open menu
    and nothing else: refreshed again and again, a page's menu keeps one
    separator before them, as an add-on whose items are the only extension
    items once got one more at each refresh()."""

    def test_refresh_keeps_one_separator(self):
        extension = self.load_extension(
            manifest={'permissions': ['menus']},
            background=JS('''function background() {
              browser.menus.create({id: "a", title: "item a", contexts: ["all"]});
              browser.test.onMessage.addListener(async () => {
                await browser.menus.refresh();
                browser.test.sendMessage("refreshed");
              });
              browser.test.sendMessage("ready");
            }'''))
        tab = self.open_tab(MENUS_PAGE)
        extension.startup()
        extension.await_message('ready')
        head.open_context_menu(self, tab, 'body')

        def gap_above_item():
            # A second separator shows as a wider gap between the groups. The
            # gap above the extension items' group: the bundled uBlock
            # Origin's item joins it, above the add-on's, once uBlock has
            # started.
            groups = self.browser.menus()[0]
            first = next(group for group in groups
                         if 'item a' in [head.label_of(item) for item in group])[0]
            items = [item for group in groups for item in group]
            index = next(i for i, item in enumerate(items) if item is first)
            above = items[index - 1]
            return first.bounds['y'] - above.bounds['y'] - above.bounds['height']
        gap = gap_above_item()
        for _ in range(3):
            extension.send_message('refresh')
            extension.await_message('refreshed')
            self.assertEqual(wait_for(gap_above_item), gap)
        head.close_context_menu(self)

    def test_add_ons_refresh_in_turn(self):
        # dubna#229: two add-ons that refreshed in turn each took command IDs
        # above the other's, and past the menu's range of 1000 their items
        # vanished. "a" refreshes, then asks "b" to, 600 times, without a
        # round trip through the test for each.
        second = self.load_extension(
            manifest={'permissions': ['menus'],
                      'browser_specific_settings': {'gecko': {'id': 'refresh-b@mochi.test'}}},
            background=JS('''function background() {
              browser.menus.create({id: "b", title: "item b", contexts: ["all"]});
              browser.runtime.onMessageExternal.addListener((message, sender, respond) => {
                browser.menus.refresh().then(() => respond("refreshed"));
                return true;
              });
              browser.test.sendMessage("ready");
            }'''))
        first = self.load_extension(
            manifest={'permissions': ['menus']},
            background=JS('''function background() {
              browser.menus.create({id: "a", title: "item a", contexts: ["all"]});
              browser.test.onMessage.addListener(async () => {
                for (let i = 0; i < 600; i++) {
                  await browser.menus.refresh();
                  await browser.runtime.sendMessage("refresh-b@mochi.test", "refresh");
                }
                browser.test.sendMessage("refreshed");
              });
              browser.test.sendMessage("ready");
            }'''))
        tab = self.open_tab(MENUS_PAGE)
        for extension in (second, first):
            extension.startup()
            extension.await_message('ready')
        head.open_context_menu(self, tab, 'body')
        first.send_message('refresh')
        first.await_message('refreshed', timeout=180)
        labels = [head.label_of(item) for group in self.browser.menus()[0] for item in group]
        self.assertIn('item a', labels)
        self.assertIn('item b', labels)
        head.close_context_menu(self)


class FirefoxMenusOverrideTest(head.ContextMenuTest):
    """menus.overrideContext() (dubna#221) and menus.refresh() in one menu:
    the menu that an add-on's page opens for a tab has the add-on's items, a
    separator and other add-ons' items, also after either add-on changed its
    items in the open menu. Firefox's own tests of overrideContext() are
    ported as firefox/browser_ext_menus_replace_menu*.py."""

    BACKGROUND = JS('''function background() {
      browser.test.onMessage.addListener(async (method, ...args) => {
        await browser.menus[method](...args);
        await browser.menus.refresh();
        browser.test.sendMessage("refreshed");
      });
      browser.menus.create({id: "tab", title: browser.runtime.getManifest().description,
                            contexts: ["tab"]}, () => browser.test.sendMessage("ready"));
    }''')

    def titles(self):
        """The open menu's groups of items, by their labels."""
        return [[head.label_of(item) for item in group] for group in self.browser.menus()[0]]

    def test_refresh_in_the_menu_of_a_tab(self):
        other = self.load_extension(
            manifest={'permissions': ['menus'], 'description': 'theirs'},
            background=self.BACKGROUND)
        own = self.load_extension(
            manifest={'permissions': ['menus', 'menus.overrideContext', 'tabs'],
                      'description': 'own'},
            files={'page.html': '<!DOCTYPE html><script src="page.js"></script><p>a tab',
                   'page.js': '''document.addEventListener("contextmenu", () => {
                     browser.menus.overrideContext({context: "tab", tabId});
                   });
                   let tabId;
                   browser.tabs.getCurrent().then(tab => {
                     tabId = tab.id;
                     browser.test.sendMessage("page");
                   });'''},
            background=self.BACKGROUND)
        for extension in (other, own):
            extension.startup()
            extension.await_message('ready')
        page = self.open_tab(f'chrome-extension://{own.id}/page.html')
        own.await_message('page')

        head.open_context_menu(self, page, 'p')
        self.assertEqual(self.titles(), [['own'], ['theirs']])
        for extension, call, expected in (
                (own, ('update', 'tab', {'title': 'own, changed'}),
                 [['own, changed'], ['theirs']]),
                (other, ('update', 'tab', {'title': 'theirs, changed'}),
                 [['own, changed'], ['theirs, changed']]),
                # No separator above or below no items.
                (own, ('remove', 'tab'), [['theirs, changed']]),
                (own, ('create', {'title': 'own, new', 'contexts': ['tab']}),
                 [['own, new'], ['theirs, changed']]),
                (other, ('remove', 'tab'), [['own, new']])):
            extension.send_message(*call)
            extension.await_message('refreshed')
            wait_for(lambda: self.titles() == expected, what=f'{expected} in the menu')
        head.close_context_menu(self)


STORED_MENUS_ADD_ON = {
    'manifest.json': {
        'manifest_version': 2,
        'name': 'Stored menus test add-on',
        'version': '1',
        'background': {'scripts': ['background.js'], 'persistent': False},
        'permissions': ['contextMenus'],
    },
    'background.js': '',
    'page.html': '<!DOCTYPE html>',
}


class FirefoxMenusStoredPatternsTest(BrowserTest):
    """An event page's item stored before dubna#153, with Chromium's
    target_url_patterns only, keeps targetUrlPatterns cleared after it
    (dubna#222): the next start doesn't take Chromium's old ones again. The
    add-on stores the item as a Chrome extension, which stores Chromium's
    key only, then gets a Gecko key without an ID, which keeps its ID and
    makes it a Firefox add-on. It loads from the profile, as an install does:
    --load-extension would install it again at each start, which drops its
    stored items."""

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-stored-menus-'))
        for file, content in STORED_MENUS_ADD_ON.items():
            text = json.dumps(content) if isinstance(content, dict) else content
            (cls.folder / file).write_text(text)
        cls.browser_args = (f'--load-extension={cls.folder}',)
        cls.prefs = DEVELOPER_MODE
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(cls.folder)

    def extension_page_eval(self, protocol, js):
        page = self.browser.new_tab(f'chrome-extension://{extension_id(self.folder)}/page.html')
        try:
            # The new tab's blank document is complete too, before the page commits.
            wait_for(lambda: page.eval(f"location.protocol == '{protocol}'"
                                       " && document.readyState == 'complete'"),
                     what='the page')
            page.eval(js)
        finally:
            self.browser.close_target(page)
        # MenuManager writes an event page's items a second after a change.
        time.sleep(2)

    def restart(self):
        """The browser restarts, with the add-on from the profile, unpacked
        (location 4)."""
        self.browser.quit()
        preferences = self.browser.profile / 'Default/Preferences'
        prefs = json.loads(preferences.read_text())
        prefs['extensions']['settings'][extension_id(self.folder)]['location'] = 4
        preferences.write_text(json.dumps(prefs))
        self.browser.args = [arg for arg in self.browser.args
                             if not arg.startswith('--load-extension=')]
        self.browser.start()

    def link_menu_labels(self, href):
        """The labels of the context menu of a link to `href`."""
        page = self.browser.new_tab(f'data:text/html,<a%20id=link%20href="{href}">link</a>')
        try:
            wait_for(lambda: page.eval("location.protocol == 'data:' && document.readyState == 'complete'"),
                     what='the page')
            self.browser.click_element(page, '#link', button=3)
            labels = wait_for(lambda: [head.label_of(i) for menu in self.browser.menus()
                                       for group in menu for i in group], what='the menu')
            head.close_context_menu(self)
            return labels
        finally:
            self.browser.close_target(page)

    def test_cleared_patterns_after_restart(self):
        self.extension_page_eval('chrome-extension:', '''new Promise(done => chrome.contextMenus.create({
            id: "link", title: "link item", contexts: ["link"],
            targetUrlPatterns: ["https://example.com/*"]}, done))''')
        manifest = {**STORED_MENUS_ADD_ON['manifest.json'],
                    'browser_specific_settings': {'gecko': {}}}
        (self.folder / 'manifest.json').write_text(json.dumps(manifest))
        self.restart()
        # The stored item, with its old patterns as Firefox's.
        wait_for(lambda: 'link item' in self.link_menu_labels('https://example.com/a'),
                 what='the stored item')
        self.assertNotIn('link item', self.link_menu_labels('https://example.org/'))
        self.extension_page_eval('moz-extension:', 'browser.menus.update("link", {targetUrlPatterns: []})')
        self.restart()
        wait_for(lambda: 'link item' in self.link_menu_labels('https://example.org/'),
                 what='the item on any link')


class FirefoxUpdateFilterBindingsTest(FirefoxTest):
    """tabs.onUpdated takes Firefox's filter (dubna#30) in a Firefox add-on
    only. A Chrome Web Store extension keeps Chromium's event, which takes no
    filter: Violentmonkey tries one, and only when that throws drops the one
    it passes later, `isFirefox && filter`, so `false` stopped its service
    worker."""

    def test_only_in_firefox_add_ons(self):
        source = '''(() => {
          const errors = [];
          for (const filter of [{properties: ["status"]}, false]) {
            try {
              chrome.tabs.onUpdated.addListener(() => {}, filter);
              errors.push(null);
            } catch (e) {
              errors.push(e.message);
            }
          }
          chrome.test.sendMessage("errors", errors);
        })();'''
        firefox = self.load_extension(manifest={'permissions': ['tabs']},
                                      background=JS(f'function background() {{ {source} }}'))
        # Violentmonkey's kind: a manifest without a Gecko ID, and a service
        # worker.
        chrome = self.load_extension(files={
            'manifest.json': {'manifest_version': 3, 'name': 'Chrome extension', 'version': '1',
                              'permissions': ['tabs'],
                              'background': {'service_worker': 'worker.js'}},
            'worker.js': source,
        })
        firefox.startup()
        chrome.startup()
        self.assertEqual(firefox.await_message('errors'),
                         [None, 'Incorrect argument types for tabs.onUpdated.'])
        self.assertEqual(chrome.await_message('errors'),
                         ['This event does not support filters'] * 2)


class FirefoxPopupCloseTest(FirefoxTest):
    """A popup that asks the browser for something and closes itself at once still gets the answer,
    as in Firefox. Multi-Account Containers' "Always Open This Site in..." does that. The popup is
    gone at once, and a click opens a new one while the old page is still there."""

    def test_answer_after_close(self):
        extension = self.load_extension(files={
            'manifest.json': {'manifest_version': 2, 'name': 'Popup close', 'version': '1',
                              'browser_specific_settings': {'gecko': {'id': 'popup-close@test'}},
                              'permissions': ['tabs'],
                              'browser_action': {'default_popup': 'popup.html'},
                              'background': {'scripts': ['background.js']}},
            'background.js': """
                browser.runtime.onMessage.addListener(() => {
                    browser.test.sendMessage('asked');
                });""",
            'popup.html': '<!DOCTYPE html><meta charset="utf-8"><script src="popup.js"></script>',
            'popup.js': """
                async function sendTab() {
                    const [tab] = await browser.tabs.query({active: true, currentWindow: true});
                    await browser.runtime.sendMessage(tab.url);
                }
                function sendTabAndClose() {
                    sendTab();
                    window.close();
                }"""})
        extension.startup()
        head.pin_to_toolbar(self, extension, True)
        seen = set()

        def new_popup():
            return next((target for target in head_pageAction.popup_targets(self, extension)
                         if target['id'] not in seen), None)
        for _ in range(10):
            self.browser.click_view(head.action_button(self))
            target = wait_for(new_popup, what='a new popup')
            seen.add(target['id'])
            popup = Page(target)
            popup.wait_loaded('the popup', gesture=False)
            wait_for(lambda: head_pageAction.popup_view(self), what='the popup to show')
            popup.eval('void setTimeout(sendTabAndClose, 100)')
            extension.await_message('asked')
            wait_for(lambda: head_pageAction.popup_view(self) is None, what='the popup to hide')
        head_pageAction.wait_popup_hidden(self, extension)

    def test_popup_with_media(self):
        """A popup that plays media has a media session, which asks the popup's host for a title
        while the popup closes. The browser crashed there."""
        extension = self.load_extension(files={
            'manifest.json': {'manifest_version': 2, 'name': 'Popup media', 'version': '1',
                              'browser_specific_settings': {'gecko': {'id': 'popup-media@test'}},
                              'browser_action': {'default_popup': 'popup.html'}},
            'popup.html': '<!DOCTYPE html><meta charset="utf-8"><audio src="tone.wav" loop></audio>',
            'tone.wav': tone()})
        extension.startup()
        head.pin_to_toolbar(self, extension, True)
        self.browser.click_view(head.action_button(self))
        popup = Page(wait_for(lambda: next(iter(head_pageAction.popup_targets(self, extension)),
                                           None), what='the popup'))
        popup.wait_loaded('the popup')
        popup.eval("""(async () => {
            navigator.mediaSession.setActionHandler('pause', () => {});
            await document.querySelector('audio').play();
            await new Promise(done => setTimeout(done, 500));
        })()""")
        self.browser.key('Escape')
        head_pageAction.wait_popup_hidden(self, extension)
        # A browser that is crashing can't open a page.
        self.browser.new_tab('about:blank')
        self.assertIsNone(self.browser.proc.poll(), 'the browser is still running')


class FirefoxPopupWidthTest(FirefoxTest):
    """An add-on's popup gets Firefox's width (zakius/dubna#244) in the cases
    that Firefox's own tests don't cover. A Chrome extension's keeps
    Chromium's."""

    POPUP = ('<!DOCTYPE html><html><head><meta charset="utf-8">'
             '<style>body { margin: 0; width: 300px }</style></head>'
             '<body><div style="width: 600px; height: 50px"></div></body></html>')
    # The room that a scroll bar takes: none, since the browser's are overlay ones.
    SCROLL_BAR = 0
    # A popup's least width and height.
    LEAST = 25

    SIZE = """(() => {
        const page = document.scrollingElement;
        return {width: innerWidth, height: innerHeight, pageHeight: page.clientHeight,
                contentWidth: page.scrollWidth};
    })()"""

    def open_popup(self, manifest):
        extension = self.load_extension(files={
            'manifest.json': {'manifest_version': 2, 'version': '1',
                              'browser_action': {'default_popup': 'popup.html'}, **manifest},
            'popup.html': self.POPUP})
        extension.startup()
        head.pin_to_toolbar(self, extension, True)
        return head_browserAction.open_browser_action_panel(self, extension, pinned=True)

    def turn_wheel(self, popup):
        """Scrolls sideways as the user does, which a page can prevent, unlike
        its own scrollTo()."""
        popup.call('Input.dispatchMouseEvent', type='mouseWheel', x=20, y=20, deltaX=1000, deltaY=0)

    def wait_size(self, popup, what, expected):
        """Waits for the popup's sizes to have the `expected` ones."""
        size = None

        def matches():
            nonlocal size
            size = popup.eval(self.SIZE, gesture=False)
            return all(size[key] == value for key, value in expected.items())
        try:
            wait_for(matches, what=what)
        except AssertionError as error:
            raise AssertionError(f'{error}: {size}, not {expected}') from None

    def test_firefox_add_on(self):
        popup = self.open_popup({
            'name': 'Firefox popup width',
            'browser_specific_settings': {'gecko': {'id': 'popup-width@oganesson.test'}}})

        # A line wider than the page doesn't widen the popup: it scrolls, and
        # the scroll bar doesn't cover the content.
        self.wait_size(popup, 'a popup that scrolls sideways',
                       {'width': 300, 'contentWidth': 600, 'pageHeight': 50,
                        'height': 50 + self.SCROLL_BAR})
        self.turn_wheel(popup)
        wait_for(lambda: popup.eval('scrollX', gesture=False) == 300, what='the wheel to scroll it')
        popup.eval('scrollTo(0, 0)')

        # A page that hides what overflows gets no scroll bar.
        popup.eval("document.documentElement.style.overflowX = 'hidden'")
        self.wait_size(popup, 'a popup that hides its overflow', {'width': 300, 'height': 50})
        self.turn_wheel(popup)
        time.sleep(1)
        self.assertEqual(popup.eval('scrollX', gesture=False), 0)
        popup.eval("document.documentElement.style.overflowX = ''")
        self.wait_size(popup, 'the scroll bar again', {'width': 300, 'height': 50 + self.SCROLL_BAR})

        # The popup widens for a vertical scroll bar, since the page's width is
        # fixed, and its width comes back after.
        popup.eval("document.body.firstElementChild.style.cssText = 'height: 900px'")
        self.wait_size(popup, 'a popup of the largest height', {'width': 300 + self.SCROLL_BAR, 'height': 600})
        popup.eval("document.body.firstElementChild.style.cssText = 'height: 10px'")
        self.wait_size(popup, 'a short popup', {'width': 300, 'height': self.LEAST})

        # A grid has a width of its own too.
        popup.eval("document.body.style.cssText = 'display: grid; width: auto;"
                   " grid-template-columns: 100px 140px'")
        self.wait_size(popup, 'a popup as wide as its grid', {'width': 240})

        # An empty page, such as one that its script fills later, has the
        # least size, without a scroll bar.
        popup.eval("document.body.style.cssText = 'width: auto'; document.body.textContent = ''")
        self.wait_size(popup, 'an empty popup', {'width': self.LEAST, 'height': self.LEAST})

    def test_chrome_extension(self):
        popup = self.open_popup({'name': 'Chrome popup width'})
        self.wait_size(popup, "a Chrome extension's popup", {'width': 600, 'height': 50})


class FirefoxPopupClassicScrollBarTest(FirefoxPopupWidthTest):
    """The same with scroll bars that take room, as chrome://flags can set."""

    SCROLL_BAR = 15
    browser_args = (*FirefoxPopupWidthTest.browser_args, '--disable-features=OverlayScrollbar')


class PopupInSmallWindowTest(FirefoxTest):
    """An add-on's popup and the Extensions menu scroll in a window that is
    too small for them, where X11 draws them inside the window and used to
    cut them off (#256). On Wayland both have a window of their own."""

    HEIGHT = 400
    ADD_ONS = 8

    def bottom(self, view):
        return view.bounds['y'] + view.bounds['height']

    @unittest.skipIf(WAYLAND, 'both have a window of their own')
    def test_popup_and_menu_fit_the_window(self):
        extensions = [self.load_extension(manifest={
            'name': f'Small window {n}',
            'browser_action': {'default_popup': 'popup.html'},
        }, files={'popup.html': '<!DOCTYPE html><html><head><meta charset="utf-8">'
                                '<style>body { margin: 0; width: 300px }</style></head>'
                                '<body><div style="height: 900px"></div></body></html>'})
                      for n in range(self.ADD_ONS)]
        for extension in extensions:
            extension.startup()
        head.pin_to_toolbar(self, extensions[-1], True)

        tab = next(t for t in self.browser.targets() if t['type'] == 'page')
        window = self.browser.browser_call('Browser.getWindowForTarget', targetId=tab['id'])
        self.browser.browser_call('Browser.setWindowBounds', windowId=window['windowId'],
                                  bounds={'height': self.HEIGHT})
        browser_view = self.browser.wait_view(
            'BrowserView', match=lambda v: v.bounds['height'] <= self.HEIGHT)

        popup = head_browserAction.open_browser_action_panel(self, extensions[-1], pinned=True)
        view = self.browser.wait_view('ExtensionPopup', match=lambda v: v.bounds['height'] > 200)
        self.assertLessEqual(self.bottom(view), self.bottom(browser_view))
        popup.call('Input.dispatchMouseEvent', type='mouseWheel', x=20, y=20, deltaX=0, deltaY=2000)
        wait_for(lambda: popup.eval('Math.round(scrollY + innerHeight)', gesture=False) == 900,
                 what="the wheel to scroll to the popup's end")

        # A popup that fits is as high as its content.
        popup.eval("document.body.firstElementChild.style.height = '50px'")
        wait_for(lambda: popup.eval('innerHeight', gesture=False) == 50, what='a short popup')
        head_browserAction.close_browser_action(self, extensions[-1])

        # The menu's last item is in reach, below a list that scrolls.
        self.browser.click_view(head.window_view(self, 'ExtensionsToolbarButton'))
        manage = self.browser.wait_view('BubbleMenuItemButton', Text='Manage extensions')
        self.assertLessEqual(self.bottom(manage), self.bottom(browser_view))
        self.browser.click_view(manage)
        wait_for(lambda: any(t['url'].startswith('chrome://extensions')
                             for t in self.browser.targets()), what='chrome://extensions')

    @unittest.skipIf(WAYLAND, 'both always have a window of their own')
    def test_popup_and_menu_leave_a_tiny_window(self):
        """A window too low for either gives them a window of their own, here
        below it. The popup closes when the user goes back to the page."""
        extension = self.load_extension(manifest={
            'name': 'Tiny window', 'browser_action': {'default_popup': 'popup.html'},
        }, files={'popup.html': '<!DOCTYPE html><meta charset="utf-8">'
                                '<style>body { margin: 0; width: 300px; height: 400px }</style>'
                                '<input autofocus>'})
        extension.startup()
        head.pin_to_toolbar(self, extension, True)
        tab = next(t for t in self.browser.targets() if t['type'] == 'page')
        window = self.browser.browser_call('Browser.getWindowForTarget', targetId=tab['id'])
        self.browser.browser_call('Browser.setWindowBounds', windowId=window['windowId'],
                                  bounds={'top': 0, 'height': 80})
        browser_view = self.browser.wait_view(
            'BrowserView', match=lambda v: v.bounds['height'] <= 300)

        popup = head_browserAction.open_browser_action_panel(self, extension, pinned=True)
        view = self.browser.wait_view('ExtensionPopup', match=lambda v: v.bounds['height'] == 400)
        self.assertGreater(self.bottom(view), self.bottom(browser_view))
        wait_for(lambda: popup.eval('document.hasFocus()', gesture=False), what='the popup to have the focus')
        self.browser.xdotool('key', 'a')
        wait_for(lambda: popup.eval('document.querySelector("input").value', gesture=False) == 'a',
                 what='a key to reach the popup')
        self.browser.click_view(head.window_view(self, 'ExtensionsToolbarButton'))
        wait_for(lambda: not self.browser.views('ExtensionPopup'), what='the popup to close')

        manage = self.browser.wait_view('BubbleMenuItemButton', Text='Manage extensions')
        self.assertGreater(self.bottom(manage), self.bottom(browser_view))
        self.browser.click_view(manage)
        wait_for(lambda: any(t['url'].startswith('chrome://extensions')
                             for t in self.browser.targets()), what='chrome://extensions')


class FirefoxStorageCloneTest(FirefoxTest):
    """A Firefox add-on's storage.local and storage.session keep values by
    structured clone (dubna#126), and what JSON holds stays JSON on disk."""

    hosts = ('example.com',)
    routes = {'/': (200, {'Content-Type': 'text/html'}, b'<!DOCTYPE html><p>page</p>')}

    # What the add-on's pages and its content script run: `items()` makes the
    # values, `describe()` says what came back of them.
    VALUES = r"""
        class Settings {
          constructor() { this.a = 1; }
          toJSON() { return "toJSON() was called"; }
        }
        const items = () => ({
          date: new Date(5),
          map: new Map([["k", new Set([1])]]),
          // AdBlock keeps its toolbar icon so.
          icon: {1: new ImageData(new Uint8ClampedArray([9, 8, 7, 255]), 1, 1)},
          bytes: new Uint8Array([1, 2, 255]),
          undef: {a: undefined},
          half: "\ud800",
          numbers: [NaN, -0, 10n],
          lookalike: {"dubna-structured-clone": "AAAA"},
          plain: {n: 1.5, list: [true, null, "\u017c"], nested: {}},
          settings: new Settings(),
        });
        const describe = found => ({
          date: found.date instanceof Date && found.date.getTime(),
          map: found.map instanceof Map && [...found.map.get("k")],
          bytes: found.bytes instanceof Uint8Array && [...found.bytes],
          undef: Object.keys(found.undef),
          half: found.half.charCodeAt(0),
          numbers: [isNaN(found.numbers[0]), Object.is(found.numbers[1], -0), String(found.numbers[2])],
          icon: found.icon[1] instanceof ImageData && [...found.icon[1].data],
          lookalike: found.lookalike,
          plain: found.plain,
          settings: found.settings,
        });
    """
    DESCRIBED = {
        'date': 5,
        'map': [1],
        'icon': [9, 8, 7, 255],
        'bytes': [1, 2, 255],
        'undef': ['a'],
        'half': 0xd800,
        'numbers': [True, True, '10'],
        'lookalike': {'dubna-structured-clone': 'AAAA'},
        'plain': {'n': 1.5, 'list': [True, None, 'ż'], 'nested': {}},
        'settings': {'a': 1},
    }

    def load(self, **options):
        extension = self.load_extension(
            manifest={
                'permissions': ['storage'],
                'browser_specific_settings': {'gecko': {'id': 'storage-clone@oganesson.test'}},
                'content_scripts': [{'matches': ['http://example.com/*'], 'js': ['content.js']}],
            },
            background=self.VALUES,
            files={'content.js': self.VALUES + """
                (async () => {
                  const found = describe(await browser.storage.local.get());
                  await browser.storage.local.set({fromPage: new Date(6)});
                  const error = await browser.storage.local.set({window}).catch(e => e.message);
                  browser.test.sendMessage("content", {found, error});
                })();"""},
            **options)
        extension.startup()
        return extension

    def test_areas(self):
        extension = self.load()
        background = self.browser.extension_background(extension.id)
        try:
            for area in ('local', 'session'):
                with self.subTest(area):
                    result = background.eval("""(async () => {
                        const area = browser.storage.%s;
                        const changed = new Promise(done => area.onChanged.addListener(done));
                        const named = new Promise(done => browser.storage.onChanged.addListener(done));
                        await area.set(items());
                        const newValues = changes => describe(Object.fromEntries(
                            Object.entries(changes).map(([key, change]) => [key, change.newValue])));
                        const found = {
                          all: describe(await area.get()),
                          keys: describe(await area.get(Object.keys(items()))),
                          callback: describe(await new Promise(done => chrome.storage.%s.get(null, done))),
                          changed: newValues(await changed),
                          named: newValues(await named),
                        };
                        const removed = new Promise(done => area.onChanged.addListener(done));
                        await area.remove("date");
                        const missing = await area.get({date: new Date(7), plain: 0});
                        return {
                          found,
                          oldValue: (await removed).date.oldValue.getTime(),
                          missing: [missing.date.getTime(), missing.plain.n],
                        };
                    })()""" % (area, area))
                    for way, described in result['found'].items():
                        self.assertEqual(described, self.DESCRIBED, way)
                    self.assertEqual(result['oldValue'], 5)
                    self.assertEqual(result['missing'], [7, 1.5])
        finally:
            background.close()
        extension.unload()

    def test_refused_values(self):
        extension = self.load()
        background = self.browser.extension_background(extension.id)
        try:
            result = background.eval("""(async () => {
                const refused = {function: () => {}, window, element: document.body,
                                 nested: [{f() {}}], symbol: Symbol()};
                const errors = {};
                for (const [name, value] of Object.entries(refused)) {
                  errors[name] = await browser.storage.local.set({good: 1, value}).catch(e => e.message);
                }
                errors.callback = await new Promise(done => chrome.storage.session.set(
                    {value: () => {}}, () => done(chrome.runtime.lastError.message)));
                return {errors, stored: await browser.storage.local.get()};
            })()""")
        finally:
            background.close()
        for name, error in result['errors'].items():
            self.assertEqual(error, 'DataCloneError: The object could not be cloned.', name)
        self.assertEqual(result['stored'], {})
        extension.unload()

    def test_on_disk(self):
        extension = self.load(use_addon_manager='permanent')
        background = self.browser.extension_background(extension.id)
        try:
            background.eval('browser.storage.local.set(items())')
            stored = background.call('Extensions.getStorageItems', id=extension.id,
                                     storageArea='local')['data']
            # As a browser without the format stored it.
            background.call('Extensions.setStorageItems', id=extension.id, storageArea='local',
                            values={'earlier': {'list': [1, {'a': None}]}})
        finally:
            background.close()
        plain = {name for name, value in stored.items()
                 if not (isinstance(value, dict) and 'dubna-structured-clone' in value)}
        self.assertEqual(plain, {'plain', 'settings'})
        self.assertEqual(stored['plain'], self.DESCRIBED['plain'])
        self.assertEqual(stored['settings'], self.DESCRIBED['settings'])

        self.restart_browser()
        background = self.browser.extension_background(extension.id)
        try:
            wait_for(lambda: background.eval('typeof describe') == 'function', what='the background script')
            self.assertEqual(background.eval('browser.storage.local.get().then(describe)'),
                             self.DESCRIBED)
            self.assertEqual(background.eval("browser.storage.local.get('earlier')"),
                             {'earlier': {'list': [1, {'a': None}]}})
        finally:
            background.close()

        page = self.open_tab('http://example.com/')
        content = extension.await_message('content')
        self.assertEqual(content['found'], self.DESCRIBED)
        self.assertEqual(content['error'], 'DataCloneError: The object could not be cloned.')
        background = self.browser.extension_background(extension.id)
        try:
            self.assertEqual(background.eval(
                "browser.storage.local.get('fromPage').then(found => found.fromPage.getTime())"), 6)
        finally:
            background.close()
        self.browser.close_target(page)
        extension.unload()

    def test_chrome_extension(self):
        # Chromium's JSON, as before.
        chrome = self.load_extension(files={
            'manifest.json': {'manifest_version': 3, 'name': 'Chrome extension', 'version': '1',
                              'permissions': ['storage'],
                              'background': {'service_worker': 'worker.js'}},
            'worker.js': """(async () => {
                await chrome.storage.local.set({date: new Date(5), f: () => {}});
                chrome.test.sendMessage("stored", JSON.stringify(await chrome.storage.local.get()));
            })();""",
        })
        chrome.startup()
        self.assertEqual(json.loads(chrome.await_message('stored'))['date'], {})
        chrome.unload()


class FirefoxStorageBlobTest(FirefoxTest):
    """A Firefox add-on's storage.local and storage.session keep the content of
    Blobs and Files, with their type, name and lastModified (dubna#442)."""

    hosts = ('example.com',)
    routes = {path: (200, {'Content-Type': 'text/html'}, b'<!DOCTYPE html><p>page</p>')
              for path in ('/', '/closing')}

    # The picture is large enough that the browser asks the renderer for its
    # bytes, where a small Blob's come with it.
    VALUES = r"""
        const picture = (seed, length = 300000) => new Blob(
            [Uint8Array.from({length}, (_, i) => (i * 7 + seed) % 251)], {type: "image/png"});
        const items = () => ({
          picture: picture(1),
          nested: {
            files: [new File(["za\u017c\u00f3\u0142\u0107"], "notes \u017c.txt", {type: "text/plain", lastModified: 5})],
            map: new Map([["empty", new Blob([])]]),
            icon: new ImageData(new Uint8ClampedArray([9, 8, 7, 255]), 1, 1),
          },
        });
        const describeBlob = async blob => ({
          kind: Object.prototype.toString.call(blob),
          type: blob.type,
          size: blob.size,
          name: blob.name ?? null,
          lastModified: blob.lastModified ?? null,
          sum: new Uint8Array(await blob.arrayBuffer()).reduce((sum, byte) => (sum * 31 + byte) % 1000003, 0),
        });
        const describe = async found => ({
          picture: await describeBlob(found.picture),
          file: await describeBlob(found.nested.files[0]),
          empty: await describeBlob(found.nested.map.get("empty")),
          icon: [...found.nested.icon.data],
        });
    """

    def load(self, permissions=('storage',), **options):
        extension = self.load_extension(
            manifest={
                'permissions': list(permissions),
                'browser_specific_settings': {'gecko': {'id': 'storage-blob@oganesson.test'}},
                'content_scripts': [{'matches': ['http://example.com/'], 'js': ['content.js']},
                                    {'matches': ['http://example.com/closing'], 'js': ['closing-tab.js']}],
            },
            background=self.VALUES,
            files={
                'content.js': self.VALUES + """
                    (async () => {
                      const found = await describe(await browser.storage.local.get());
                      await browser.storage.local.set({fromPage: picture(4)});
                      browser.test.sendMessage("content", found);
                    })();""",
                'closing.html': '<!DOCTYPE html><script src="closing.js"></script>',
                # The second set() still waits for the first when the page goes.
                'closing.js': self.VALUES + """
                    browser.storage.local.set({first: picture(2)});
                    browser.storage.local.set({second: picture(3)});
                    window.close();""",
                # Nothing else keeps this page's process.
                'closing-tab.js': self.VALUES + """
                    browser.storage.local.set({large: picture(7, 5000000)});
                    window.close();""",
            },
            **options)
        extension.startup()
        return extension

    def check_described(self, described, expected):
        self.assertEqual(described, expected)
        self.assertEqual(
            {name: described['file'][name] for name in ('kind', 'type', 'name', 'lastModified')},
            {'kind': '[object File]', 'type': 'text/plain', 'name': 'notes ż.txt', 'lastModified': 5})
        self.assertEqual(
            {name: described['picture'][name] for name in ('kind', 'type', 'size')},
            {'kind': '[object Blob]', 'type': 'image/png', 'size': 300000})

    def test_areas(self):
        extension = self.load()
        background = self.browser.extension_background(extension.id)
        try:
            for area in ('local', 'session'):
                with self.subTest(area):
                    result = background.eval("""(async () => {
                        const area = browser.storage.%s;
                        const nextChange = () => new Promise(done => area.onChanged.addListener(
                            function listener(changes) {
                              area.onChanged.removeListener(listener);
                              done(changes);
                            }));
                        const set = nextChange();
                        await area.set(items());
                        const newValues = Object.fromEntries(
                            Object.entries(await set).map(([key, change]) => [key, change.newValue]));
                        const found = {
                          get: await describe(await area.get()),
                          changed: await describe(newValues),
                          defaults: await describe(await area.get({...items(), picture: 0, missing: 1})),
                        };
                        const usedBytes = await area.getBytesInUse("picture");
                        const missing = await area.get({missing: {blob: picture(5)}});

                        // Reading a Blob takes time, and the calls keep their order.
                        const replaced = nextChange();
                        area.set({picture: picture(6)});
                        area.set({picture: "later"});
                        const later = await area.get("picture");
                        const {oldValue, newValue} = (await replaced).picture;
                        return {
                          expected: await describe(items()),
                          found,
                          usedBytes,
                          missing: [await describeBlob(missing.missing.blob), await describeBlob(picture(5))],
                          later,
                          replaced: [await describeBlob(oldValue), await describeBlob(newValue)],
                          replacedExpected: [await describeBlob(picture(1)), await describeBlob(picture(6))],
                        };
                    })()""" % area)
                    for way, described in result['found'].items():
                        with self.subTest(way):
                            self.check_described(described, result['expected'])
                    self.assertGreaterEqual(result['usedBytes'], 300000)
                    self.assertLess(result['usedBytes'], 301000)
                    self.assertEqual(*result['missing'])
                    self.assertEqual(result['later'], {'picture': 'later'})
                    self.assertEqual(result['replaced'], result['replacedExpected'])
        finally:
            background.close()
        extension.unload()

    def test_too_large(self):
        extension = self.load()
        background = self.browser.extension_background(extension.id)
        try:
            result = background.eval("""(async () => {
                const errors = {};
                for (const area of ["local", "session"]) {
                  await browser.storage[area].set({kept: 1});
                  const large = new Blob([new Uint8Array(64 * 1024 * 1024 + 1)]);
                  const set = browser.storage[area].set({kept: 2, large}).catch(e => e.message);
                  // A call that waited for it runs all the same.
                  const stored = await browser.storage[area].get();
                  errors[area] = [await set, stored];
                }
                // Over storage.local's quota, which counts the base64.
                errors.quota = await browser.storage.local.set(
                    {large: new Blob([new Uint8Array(12 * 1024 * 1024)])}).catch(e => e.message);
                return errors;
            })()""")
        finally:
            background.close()
        error = 'QuotaExceededError: storage.%s API call exceeded its quota limitations.'
        self.assertEqual(result, {
            'local': [error % 'local', {'kept': 1}],
            'session': [error % 'session', {'kept': 1}],
            'quota': error % 'local',
        })
        extension.unload()

    def test_unlimited_storage(self):
        extension = self.load(permissions=('storage', 'unlimitedStorage'))
        background = self.browser.extension_background(extension.id)
        try:
            used, error = background.eval("""(async () => {
                const area = browser.storage.local;
                await area.set({large: new Blob([new Uint8Array(12 * 1024 * 1024)])});
                return [
                  await area.getBytesInUse("large"),
                  await area.set({large: new Blob([new Uint8Array(64 * 1024 * 1024 + 1)])}).catch(e => e.message),
                ];
            })()""")
        finally:
            background.close()
        self.assertGreaterEqual(used, 12 * 1024 * 1024)
        self.assertEqual(error, 'QuotaExceededError: storage.local API call exceeded its quota limitations.')
        extension.unload()

    def test_after_restart(self):
        extension = self.load(use_addon_manager='permanent')
        background = self.browser.extension_background(extension.id)
        try:
            expected = background.eval('browser.storage.local.set(items()).then(() => describe(items()))')
            stored = background.call('Extensions.getStorageItems', id=extension.id,
                                     storageArea='local')['data']
        finally:
            background.close()
        self.assertEqual([sorted(blob) for blob in stored['picture']['blobs']], [['data', 'type']])

        self.restart_browser()
        background = self.browser.extension_background(extension.id)
        try:
            wait_for(lambda: background.eval('typeof describe') == 'function', what='the background script')
            self.check_described(background.eval('browser.storage.local.get().then(describe)'), expected)
        finally:
            background.close()

        page = self.open_tab('http://example.com/')
        self.check_described(extension.await_message('content'), expected)
        self.browser.close_target(page)
        background = self.browser.extension_background(extension.id)
        try:
            self.assertEqual(*background.eval("""(async () => [
                await describeBlob((await browser.storage.local.get()).fromPage),
                await describeBlob(picture(4))])()"""))
        finally:
            background.close()
        extension.unload()

    def test_page_that_closes(self):
        extension = self.load()
        background = self.browser.extension_background(extension.id)
        try:
            background.eval('void browser.tabs.create({url: "closing.html"})')
            wait_for(lambda: background.eval(
                'browser.storage.local.get().then(found => Object.keys(found).length)') == 2,
                what='what the closed page stored')
            wait_for(lambda: not any(target['url'].endswith('/closing.html')
                                     for target in self.browser.targets()), what='the page to close')
            found, expected = background.eval("""(async () => {
                const {first, second} = await browser.storage.local.get();
                return [[await describeBlob(first), await describeBlob(second)],
                        [await describeBlob(picture(2)), await describeBlob(picture(3))]];
            })()""")
            self.assertEqual(found, expected)
        finally:
            background.close()
        extension.unload()

    def test_tab_that_closes(self):
        extension = self.load()
        background = self.browser.extension_background(extension.id)
        try:
            background.eval('void browser.tabs.create({url: "http://example.com/closing"})')
            wait_for(lambda: background.eval(
                'browser.storage.local.get().then(found => Object.keys(found))') == ['large'],
                what='what the closed tab stored')
            wait_for(lambda: not any(target['url'].endswith('/closing')
                                     for target in self.browser.targets()), what='the tab to close')
            self.assertEqual(*background.eval("""(async () => [
                await describeBlob((await browser.storage.local.get()).large),
                await describeBlob(picture(7, 5000000))])()"""))
        finally:
            background.close()
        extension.unload()


class FirefoxDiscardedTabsTest(FirefoxTest):
    """Discarded tabs as Firefox gives them (dubna#217): tabs.discard() with
    several tabs keeps them and their IDs, a tab that was opened discarded has
    its URL as the title, tabs.query() finds both kinds, and tabs.onUpdated
    says when each loads. Firefox's own tests are ported as
    firefox/browser_ext_tabs_discard*.py."""

    routes = {f'/{name}': (200, {'Content-Type': 'text/html'},
                           f'<!DOCTYPE html><title>page {name}</title>'.encode())
              for name in ('one', 'two', 'lazy')}

    def test_discard_and_load(self):
        extension = self.load_extension(
            manifest={'permissions': ['tabs']},
            background=JS('''function background() {
              const changes = [];
              browser.tabs.onUpdated.addListener((tabId, change) => {
                changes.push([tabId, change]);
              }, {properties: ["discarded"]});
              const seen = ({id, url, title, discarded}) => ({id, url, title, discarded});
              const calls = {
                changes: async () => changes.splice(0),
                create: async options => seen(await browser.tabs.create(options)),
                discard: ids => browser.tabs.discard(ids),
                get: async id => seen(await browser.tabs.get(id)),
                query: async options => (await browser.tabs.query(options)).map(tab => tab.id),
                select: async id => void await browser.tabs.update(id, {active: true}),
              };
              browser.test.onMessage.addListener(async (name, ...args) => {
                browser.test.sendMessage(name, await calls[name](...args));
              });
              browser.test.sendMessage("ready");
            }'''))
        extension.startup()
        extension.await_message('ready')

        def call(name, *args):
            extension.send_message(name, *args)
            return extension.await_message(name)

        base = f'http://127.0.0.1:{self.server.port}'
        tabs = []
        for name in ('one', 'two'):
            tab = call('create', {'url': f'{base}/{name}', 'active': False})['id']
            loaded = {'id': tab, 'url': f'{base}/{name}', 'title': f'page {name}',
                      'discarded': False}
            wait_for(lambda: call('get', tab) == loaded, what=f'{name} to load')
            tabs.append(loaded)
        lazy = call('create', {'url': f'{base}/lazy', 'discarded': True})
        self.assertEqual(lazy, {**lazy, 'url': f'{base}/lazy', 'title': f'{base}/lazy',
                                'discarded': True})
        self.assertEqual(call('changes'), [])

        ids = [tab['id'] for tab in tabs]
        call('discard', ids)
        self.assertEqual(call('changes'), [[tab, {'discarded': True}] for tab in ids])
        for tab in tabs:
            self.assertEqual(call('get', tab['id']), {**tab, 'discarded': True})
        self.assertCountEqual(call('query', {'discarded': True}), [*ids, lazy['id']])
        self.assertFalse({*ids, lazy['id']} & {*call('query', {'discarded': False})})

        tabs.append({**lazy, 'title': 'page lazy', 'discarded': False})
        for tab in tabs:
            call('select', tab['id'])
            wait_for(lambda: call('changes') == [[tab['id'], {'discarded': False}]],
                     what=f'the update of {tab["url"]}')
            wait_for(lambda: call('get', tab['id']) == tab, what=f'{tab["url"]} to load')
        self.assertEqual(call('query', {'discarded': True}), [])
        extension.unload()


class FirefoxHistoryTitleTest(FirefoxTest):
    """history.onTitleChanged (dubna#76): a page's first title and a later one."""

    hosts = ('example.com',)
    routes = {'/page': (200, {'Content-Type': 'text/html'}, b'<title>first</title>')}

    def test_title(self):
        extension = self.load_extension(
            manifest={'permissions': ['history']},
            background=JS("""function background() {
              browser.history.onTitleChanged.addListener(
                changed => browser.test.sendMessage(changed.title, changed));
              browser.test.sendMessage("ready");
            }"""))
        extension.startup()
        extension.await_message('ready')
        page = self.open_tab('http://example.com/page')
        first = extension.await_message('first')
        self.assertEqual(first, {'id': first['id'], 'title': 'first',
                                 'url': 'http://example.com/page'})
        self.assertRegex(first['id'], r'^\d+$')
        page.eval("document.title = 'second'")
        self.assertEqual(extension.await_message('second'), {**first, 'title': 'second'})
        self.browser.close_target(page)
        extension.unload()


class FirefoxTopSitesTest(FirefoxTest):
    """topSites.get() with Firefox's options (dubna#211), and tabs.update()'s
    loadReplace."""

    hosts = ('example.com', 'www.example.com', 'example.org')
    routes = {
        '/one': (200, {'Content-Type': 'text/html'}, b'<title>one</title>'),
        '/two': (200, {'Content-Type': 'text/html'}, b'<title>two</title>'),
    }

    def visit(self, page, url, times):
        # Only an address typed in, or a bookmark's, counts as a top site.
        for _ in range(times):
            page.call('Page.navigate', url=url, transitionType='typed')
            self.wait_url(page, url)

    def wait_url(self, page, url):
        wait_for(lambda: page.eval("document.readyState == 'complete' && location.href") == url,
                 what=f'{url} to load')

    def test_options(self):
        page = self.open_tab('about:blank')
        self.visit(page, 'http://example.com/one', 3)
        self.visit(page, 'http://www.example.com/two', 2)
        self.visit(page, 'http://example.org/one', 1)
        self.browser.close_target(page)

        extension = self.load_extension(
            manifest={'permissions': ['topSites']},
            background=JS("""function background() {
              browser.test.onMessage.addListener(async options => {
                const sites = options ? await browser.topSites.get(options)
                                      : await browser.topSites.get();
                browser.test.sendMessage("sites", sites);
              });
            }"""))
        extension.startup()

        def sites(options=None):
            extension.send_message(options)
            return extension.await_message('sites')

        one = {'type': 'url', 'url': 'http://example.com/one', 'title': 'one', 'favicon': None}
        two = {'type': 'url', 'url': 'http://www.example.com/two', 'title': 'two', 'favicon': None}
        other = {'type': 'url', 'url': 'http://example.org/one', 'title': 'one', 'favicon': None}
        # The visits reach the history a moment after the page has loaded.
        wait_for(lambda: len(sites({'onePerDomain': False})) == 3, what='the visits')
        self.assertEqual(sites(), [one, other])
        self.assertEqual(sites({'onePerDomain': False, 'includeBlocked': True, 'limit': 100}),
                         [one, two, other])
        self.assertEqual(sites({'providers': ['places'], 'limit': 1}), [one])
        extension.unload()

    def test_load_replace(self):
        extension = self.load_extension(
            background=JS("""function background() {
              browser.test.onMessage.addListener(async (url, loadReplace) => {
                const [tab] = await browser.tabs.query({active: true, currentWindow: true});
                await browser.tabs.update(tab.id, {url, loadReplace});
              });
            }"""))
        extension.startup()
        first, second = 'http://example.com/one', 'http://example.com/two'
        page = self.open_tab(first)
        entries = page.eval('history.length')
        extension.send_message(second, False)
        self.wait_url(page, second)
        self.assertEqual(page.eval('history.length'), entries + 1)
        extension.send_message(first, True)
        self.wait_url(page, first)
        self.assertEqual(page.eval('history.length'), entries + 1)
        self.browser.close_target(page)
        extension.unload()


class FirefoxPageCspTest(FirefoxTest):
    """The Content Security Policy of an add-on's pages (dubna#390): Firefox
    runs WebAssembly in every Manifest V2 add-on, takes its default policy for
    one that Chromium refuses, and has upgrade-insecure-requests in Manifest V3's
    default policy (dubna#448; the port test_ext_csp_upgrade_requests.py)."""

    hosts = ('example.com',)
    routes = {'/': (200, {'Access-Control-Allow-Origin': '*'}, b'ok')}

    BACKGROUND = JS("""async function background() {
      const script = document.createElement("script");
      script.src = "http://localhost/remote.js";
      const blocked = new Promise(resolve => {
        document.addEventListener("securitypolicyviolation",
                                  event => resolve(event.effectiveDirective), {once: true});
      });
      document.body.append(script);
      let wasm;
      try {
        // An empty module: the magic number and the version.
        await WebAssembly.instantiate(new Uint8Array([0, 97, 115, 109, 1, 0, 0, 0]));
        wasm = "runs";
      } catch (error) {
        wasm = error.name;
      }
      browser.test.sendMessage("policy", {wasm, blocked: await blocked});
    }""")

    def policy(self, manifest):
        extension = self.load_extension(manifest=manifest, background=self.BACKGROUND)
        extension.startup()
        policy = extension.await_message('policy')
        extension.unload()
        return policy

    def test_wasm_in_manifest_v2(self):
        runs = {'wasm': 'runs', 'blocked': 'script-src-elem'}
        for csp in (None, "script-src 'self'; object-src 'self'", "default-src 'self'"):
            with self.subTest(csp=csp):
                manifest = {'content_security_policy': csp} if csp else {}
                self.assertEqual(self.policy(manifest), runs)

    def test_refused_policy_in_manifest_v3(self):
        # Native MPEG-Dash + HLS Playback leaves out the semicolon.
        for csp in ("script-src 'self' object-src 'self'",
                    "script-src 'self' https://example.com"):
            with self.subTest(csp=csp):
                self.assertEqual(
                    self.policy({'manifest_version': 3,
                                 'content_security_policy': {'extension_pages': csp}}),
                    {'wasm': 'CompileError', 'blocked': 'script-src-elem'})

    # Resolves to the scheme that a request went out with, or to why it failed.
    FETCH = 'url => fetch(url).then(response => new URL(response.url).protocol, e => e.message)'

    def test_insecure_requests_in_manifest_v3(self):
        fetched = {}
        urls = ['http://example.com/', self.server.url('/')]
        background = (f'Promise.all({json.dumps(urls)}.map({self.FETCH}))'
                      '.then(results => chrome.test.sendMessage("fetched", results));')
        for name, extension in (
                ('Firefox', self.load_extension(manifest={'manifest_version': 3},
                                                background=background)),
                ('refused policy', self.load_extension(
                    manifest={'manifest_version': 3, 'content_security_policy': {
                        'extension_pages': "script-src 'self' https://example.com"}},
                    background=background)),
                ('Manifest V2', self.load_extension(background=background)),
                ('Chrome', self.load_extension(files={
                    'manifest.json': {'manifest_version': 3, 'name': 'Chrome extension',
                                      'version': '1',
                                      'background': {'service_worker': 'worker.js'}},
                    'worker.js': background}))):
            extension.startup()
            fetched[name] = extension.await_message('fetched')
            extension.unload()
        # The test's server has no HTTPS, so an upgraded request fails.
        # localhost needs no upgrade.
        upgraded, as_it_is = ['Failed to fetch', 'http:'], ['http:', 'http:']
        self.assertEqual(fetched, {'Firefox': upgraded, 'refused policy': upgraded,
                                   'Manifest V2': as_it_is, 'Chrome': as_it_is})


class FirefoxPassedOverTest(FirefoxTest):
    """What Firefox passes over and Chromium refuses (dubna#390): the
    manifest's externally_connectable, and an event filter that is undefined
    or null."""

    hosts = ('example.com',)
    routes = {'/page': (200, {'Content-Type': 'text/html'}, b'<title>page</title>')}

    def test_add_on_loads_and_listens(self):
        extension = self.load_extension(
            manifest={'permissions': ['webNavigation'],
                      # Night Eye's: a Gecko ID without its braces.
                      'externally_connectable': {'ids': ['c1b48edf-f3c7-4d56-aed1-b5dce75df3c6']}},
            background=JS("""function background() {
              const send = name => details => {
                if (details.url == "http://example.com/page") {
                  browser.test.sendMessage(name);
                }
              };
              browser.webNavigation.onCommitted.addListener(send("undefined"), undefined);
              browser.webNavigation.onCompleted.addListener(send("null"), null);
              browser.test.sendMessage("ready");
            }"""))
        extension.startup()
        extension.await_message('ready')
        page = self.open_tab('http://example.com/page')
        extension.await_message('undefined')
        extension.await_message('null')
        self.browser.close_target(page)
        extension.unload()


class FirefoxNotificationsTest(FirefoxTest):
    """What Firefox's test_ext_notifications.html doesn't check of a
    notification that Chromium refuses (dubna#77): options that don't fit the
    type, an icon that doesn't load, and a priority below 0."""

    routes = {'/icon.png': (200, {'Content-Type': 'image/png'}, png(10))}

    def test_refused_by_chromium(self):
        extension = self.load_extension(
            manifest={'permissions': ['notifications']},
            background=JS("""async function background() {
              const text = {title: "Title", message: "Message"};
              const cases = {
                badIcon: {...text, type: "basic", iconUrl: "missing.png"},
                badMask: {...text, type: "basic", appIconMaskUrl: "missing.png"},
                lowPriority: {...text, type: "basic", priority: -1},
                imageWithoutImage: {...text, type: "image"},
                listWithoutItems: {...text, type: "list"},
                basicWithItems: {...text, type: "basic", items: [{title: "a", message: "b"}]},
                basicWithProgress: {...text, type: "basic", progress: 50},
              };
              const result = {};
              for (const [id, options] of Object.entries(cases)) {
                const shown = new Promise(resolve => {
                  browser.notifications.onShown.addListener(function listener(id) {
                    browser.notifications.onShown.removeListener(listener);
                    resolve(id);
                  });
                });
                try {
                  await browser.notifications.create(id, options);
                  result[id] = await shown;
                } catch (error) {
                  result[id] = error.message;
                }
                await browser.notifications.clear(id);
              }
              browser.test.sendMessage("result", result);
            }"""))
        extension.startup()
        result = extension.await_message('result')
        self.assertEqual(len(result), 7)
        for notification, shown in result.items():
            self.assertEqual(shown, notification)

    def test_other_sites_images(self):
        """The mask and a button's icon from another site (dubna#508): the
        notification shows, and the browser doesn't end the add-on's page for
        an image that isn't pixels."""
        extension = self.load_extension(
            manifest={'permissions': ['notifications']},
            background=JS("""function background() {
              browser.notifications.onShown.addListener(id => {
                browser.test.sendMessage("shown", id);
              });
              browser.test.onMessage.addListener((id, options) => {
                browser.notifications.create(id, {
                  type: "basic", title: "Title", message: "Message", ...options});
              });
            }"""))
        extension.startup()
        icon = self.server.url('/icon.png')
        for name, options in {
            'mask': {'iconUrl': icon, 'appIconMaskUrl': icon},
            'button': {'iconUrl': icon, 'buttons': [{'title': 'Button', 'iconUrl': icon}]},
            'image': {'iconUrl': icon, 'type': 'image', 'imageUrl': icon},
        }.items():
            extension.send_message(name, options)
            self.assertEqual(extension.await_message('shown'), name)
        extension.unload()


class FirefoxOpenPagesTest(FirefoxTest):
    """A Firefox add-on's manifest content scripts run in the pages that are
    open when it starts, as in Firefox (dubna#172)."""

    hosts = ('example.com', 'other.example.com')
    routes = {
        '/page': (200, {'Content-Type': 'text/html'},
                  b'<!DOCTYPE html><p>page</p><iframe src="/frame"></iframe>'),
        '/frame': (200, {'Content-Type': 'text/html'}, b'<!DOCTYPE html><p>frame</p>'),
    }
    # Each script adds its name to the page's <html>, which every world sees.
    MARK = 'document.documentElement.dataset.ran = (document.documentElement.dataset.ran || "") + "%s ";'
    # A page that reloads has no <html> for a moment.
    RAN = 'document.documentElement?.dataset.ran || ""'
    COLOR = 'getComputedStyle(document.querySelector("p")).color'

    def add_on(self, color='rgb(1, 2, 3)', **manifest):
        matches = ['http://example.com/*']
        return self.load_extension(
            manifest={
                'browser_specific_settings': {'gecko': {'id': 'open-pages@oganesson.test'}},
                'content_scripts': [
                    {'matches': matches, 'js': ['idle.js'], 'all_frames': True},
                    {'matches': matches, 'js': ['end.js'], 'run_at': 'document_end'},
                    {'matches': matches, 'js': ['start.js'], 'css': ['page.css'],
                     'run_at': 'document_start'},
                ],
                **manifest,
            },
            files={
                'start.js': self.MARK % 'start',
                'end.js': self.MARK % 'end',
                'idle.js': self.MARK % 'idle' + """
                    globalThis.runs = (globalThis.runs || 0) + 1;
                    browser.test.sendMessage(location.pathname, [runs, browser.runtime.id]);""",
                'page.css': f'p {{ color: {color}; }}',
            })

    def test_start_and_update(self):
        page = self.open_tab('http://example.com/page')
        other = self.open_tab('http://other.example.com/page')

        first = self.add_on()
        first.startup()
        self.assertEqual(first.await_message('/page'), [1, first.id])
        self.assertEqual(first.await_message('/frame'), [1, first.id])
        self.assertEqual(page.eval(self.RAN), 'start end idle ')
        self.assertEqual(page.eval('frames[0].' + self.RAN), 'idle ')
        self.assertEqual(page.eval(self.COLOR), 'rgb(1, 2, 3)')

        # A page that loads later runs them once.
        page.call('Page.reload')
        self.assertEqual(first.await_message('/page'), [1, first.id])
        self.assertEqual(first.await_message('/frame'), [1, first.id])
        self.assertEqual(page.eval(self.RAN), 'start end idle ')

        # An update: the new scripts run in a new world, and the old style
        # sheet goes.
        second = self.add_on(color='inherit', version='2.0')
        second.startup()
        self.assertEqual(second.await_message('/page'), [1, first.id])
        self.assertEqual(second.await_message('/frame'), [1, first.id])
        self.assertEqual(page.eval(self.RAN), 'start end idle start end idle ')
        self.assertEqual(page.eval(self.COLOR), 'rgb(0, 0, 0)')
        first.unload()

        # Only where the add-on's patterns match.
        self.assertEqual(other.eval(self.RAN), '')
        second.unload()
        self.browser.close_target(page)
        self.browser.close_target(other)

    def test_old_scripts_end(self):
        """When an add-on stops, all that its content scripts do ends, and what
        they added to the page stays (dubna#530)."""
        # Each part counts in an attribute of the page's <html>.
        script = """
            const version = browser.runtime.getManifest().version[0];
            const count = name => {
              const data = document.documentElement.dataset;
              data[name + version] = Number(data[name + version] ?? 0) + 1;
            };
            setInterval(() => count('timer'), 20);
            addEventListener('click', () => count('click'));
            new MutationObserver(() => count('observer')).observe(document.body, {attributes: true});
            const channel = new MessageChannel();
            channel.port1.onmessage = () => setTimeout(() => channel.port2.postMessage(1), 20, count('port'));
            channel.port2.postMessage(1);
            (async () => { for (;;) { await new Promise(go => setTimeout(go, 20)); count('promise'); } })();
            const button = document.createElement('button');
            button.id = 'made' + version;
            button.onclick = () => count('button');
            document.body.append(button);
            exportFunction(() => 5, window, {defineAs: 'exported' + version});
            browser.test.sendMessage('ready');"""
        work = """
            new Promise(done => {
              document.querySelectorAll('button').forEach(button => button.click());
              document.body.setAttribute('x', Math.random());
              setTimeout(done, 300);
            }).then(() => ({...document.documentElement.dataset}))"""
        parts = ('timer', 'click', 'observer', 'port', 'promise', 'button')

        def add_on(version):
            return self.load_extension(
                manifest={'version': version,
                          'browser_specific_settings': {'gecko': {'id': 'end@oganesson.test'}},
                          'content_scripts': [{'matches': ['http://example.com/*'], 'js': ['page.js']}]},
                files={'page.js': script})

        def worked(page):
            """The names of the parts that count while the page is used."""
            before = page.eval('({...document.documentElement.dataset})')
            after = page.eval(work)
            return {name for name in after if after[name] != before.get(name)}

        page = self.open_tab('http://example.com/page')
        first = add_on('1.0')
        first.startup()
        first.await_message('ready')
        self.assertEqual(worked(page), {part + '1' for part in parts})
        self.assertEqual(page.eval('exported1()'), 5)

        second = add_on('2.0')
        second.startup()
        second.await_message('ready')
        self.assertEqual(worked(page), {part + '2' for part in parts})
        self.assertEqual(page.eval('try { exported1() } catch (e) { String(e) }'),
                         "TypeError: can't access dead object")
        self.assertEqual(page.eval('exported2()'), 5)
        first.unload()

        second.unload()
        wait_for(lambda: not worked(page), what='the scripts of a removed add-on to end')
        self.assertEqual(page.eval('[...document.querySelectorAll("button")].map(b => b.id)'),
                         ['made1', 'made2'])
        self.browser.close_target(page)

    def test_registered_scripts(self):
        """Registering a script sends the page the add-on's scripts again:
        none of them runs again there, nor does the new one."""
        page = self.open_tab('http://example.com/page')
        extension = self.add_on(permissions=['http://example.com/*'],
                                background={'scripts': ['background.js']})
        extension.files['background.js'] = """
            browser.contentScripts.register({
              matches: ["http://example.com/*"],
              js: [{code: "document.documentElement.dataset.ran += 'registered ';"}],
            }).then(() => browser.test.sendMessage("registered"));"""
        extension.startup()
        extension.await_message('registered')
        extension.await_message('/page')
        extension.await_message('/frame')
        time.sleep(1)
        self.assertEqual(page.eval(self.RAN), 'start end idle ')
        extension.unload()
        self.browser.close_target(page)

    def test_not_in_private_windows(self):
        """An add-on without access to private windows stays out of the open
        ones."""
        opener = self.load_extension(
            background="""browser.windows.create({incognito: true, url: "http://example.com/frame"});""",
            incognito_override='spanning')
        opener.startup()
        private = self.browser.page('example.com/frame')
        private.wait_loaded('the private page')
        page = self.open_tab('http://example.com/page')
        extension = self.add_on()
        extension.startup()
        extension.await_message('/page')
        extension.await_message('/frame')
        time.sleep(1)
        self.assertEqual(private.eval(self.RAN), '')
        extension.unload()
        self.browser.close_target(private)
        self.browser.close_target(page)
        opener.unload()

    def test_chrome_extension(self):
        """A Chrome extension's scripts run only in pages that load later."""
        page = self.open_tab('http://example.com/page')
        extension = self.load_extension(files={
            'manifest.json': {'manifest_version': 3, 'name': 'Chrome extension', 'version': '1',
                              'content_scripts': [{'matches': ['http://example.com/page'],
                                                   'js': ['idle.js']}]},
            'idle.js': self.MARK % 'idle'})
        extension.startup()
        time.sleep(1)
        self.assertEqual(page.eval(self.RAN), '')
        page.call('Page.reload')
        wait_for(lambda: page.eval(self.RAN) == 'idle ', what='the content script')
        extension.unload()
        self.browser.close_target(page)


class FirefoxBackgroundCrashTest(FirefoxTest):
    """A Firefox add-on stays enabled when its background page crashes, and
    the page starts again with its storage.session, as in Firefox
    (dubna#128)."""

    # Says how often the background has started since storage.session was
    # last empty.
    COUNT = """
        browser.storage.session.get({starts: 0}).then(async ({starts}) => {
          await browser.storage.session.set({starts: starts + 1});
          browser.test.sendMessage("starts", starts + 1);
        });"""

    def add_on(self, persistent, background=''):
        return self.load_extension(
            manifest={'permissions': ['storage'], 'background': {'persistent': persistent}},
            background=self.COUNT + background)

    def state(self, extension):
        return self.browser.extension_info(extension.id)['state']

    def reload(self, extension):
        page = self.open_tab('chrome://extensions')
        page.eval(f'chrome.developerPrivate.reload({json.dumps(extension.id)}, {{failQuietly: true}})')
        self.browser.close_target(page)

    def test_event_page(self):
        extension = self.add_on(False, """
            browser.tabs.onCreated.addListener(() => browser.test.sendMessage("tab"));""")
        tabs = []
        extension.on_message('tab', lambda: tabs.append(True))
        extension.startup()
        self.assertEqual(extension.await_message('starts'), 1)

        extension.crash_background()
        time.sleep(2)
        prefix = f'chrome-extension://{extension.id}/'
        self.assertFalse([t for t in self.browser.targets() if t['url'].startswith(prefix)],
                         'the event page waits for its next event')

        # The event that starts it reaches it.
        page = self.open_tab('about:blank')
        self.assertEqual(extension.await_message('starts'), 2)
        self.wait_reports(lambda: tabs, "the new tab's event")
        self.assertEqual(self.state(extension), 'ENABLED')
        extension.unload()
        self.browser.close_target(page)

    def test_event_page_without_listeners(self):
        """No event would start it, and a crash doesn't either, as in
        Firefox."""
        extension = self.add_on(False)
        extension.startup()
        self.assertEqual(extension.await_message('starts'), 1)
        extension.crash_background()
        time.sleep(2)
        prefix = f'chrome-extension://{extension.id}/'
        self.assertFalse([t for t in self.browser.targets() if t['url'].startswith(prefix)],
                         'the event page stays stopped')
        self.assertEqual(self.state(extension), 'ENABLED')
        extension.wakeup_background()
        self.assertEqual(extension.await_message('starts'), 2)
        extension.unload()

    def test_persistent_page_that_keeps_crashing(self):
        """It starts again at once, up to Firefox's five crashes in 30
        seconds. Then the add-on stops until the user loads it again, which
        empties storage.session."""
        extension = self.add_on(True)
        extension.startup()
        self.assertEqual(extension.await_message('starts'), 1)
        for starts in range(2, 7):
            extension.crash_background()
            self.assertEqual(extension.await_message('starts'), starts)
        extension.crash_background()
        self.assertEqual(self.state(extension), 'TERMINATED')
        self.reload(extension)
        self.assertEqual(extension.await_message('starts'), 1)
        extension.unload()

    def test_chrome_extension(self):
        """A Chrome extension stops at its first crash."""
        extension = self.load_extension(files={
            'manifest.json': {'manifest_version': 2, 'name': 'Chrome extension', 'version': '1',
                              'background': {'scripts': ['background.js']}},
            'background.js': 'chrome.test.sendMessage("started");'})
        extension.startup()
        extension.await_message('started')
        extension.crash_background()
        self.assertEqual(self.state(extension), 'TERMINATED')
        self.reload(extension)
        extension.await_message('started')


class FirefoxTabSuccessorsTest(FirefoxTest):
    """What Firefox's browser_ext_tabs_successors.js doesn't check of
    tabs.moveInSuccession() (dubna#42): which tab becomes active when several
    tabs of a succession close at once, and when the active tab moves to
    another window."""

    def test_active_tab_after_closing(self):
        extension = self.load_extension(
            manifest={'permissions': ['tabs']},
            background=JS("""async function background() {
              const create = async () =>
                (await browser.tabs.create({url: "about:blank"})).id;
              const ids = [];
              for (let i = 0; i < 6; i++) {
                ids.push(await create());
              }
              const {windowId} = await browser.tabs.get(ids[0]);
              const activeTab = async () =>
                ids.indexOf((await browser.tabs.query({windowId, active: true}))[0].id);
              const successor = async i =>
                ids.indexOf((await browser.tabs.get(ids[i])).successorTabId);
              const result = {};

              await browser.tabs.moveInSuccession([ids[0], ids[4], ids[2], ids[5]]);
              await browser.tabs.update(ids[0], {active: true});
              await browser.tabs.remove([ids[0], ids[4]]);
              result.severalClosed = await activeTab();

              // Tab 1 takes over tab 2's successor when tab 2 leaves the window.
              await browser.tabs.update(ids[1], {successorTabId: ids[2]});
              const other = await browser.windows.create({tabId: ids[2]});
              result.moved = await activeTab();
              result.handedOn = await successor(1);
              result.movedTabsOwn = await successor(2);

              // A background tab that closes leaves the active tab alone.
              await browser.tabs.remove(ids[1]);
              result.backgroundClosed = await activeTab();

              await browser.windows.remove(other.id);
              await browser.tabs.remove([ids[3], ids[5]]);
              browser.test.sendMessage("result", result);
            }"""))
        extension.startup()
        self.assertEqual(extension.await_message('result'),
                         {'severalClosed': 2, 'moved': 5, 'handedOn': 5, 'movedTabsOwn': -1,
                          'backgroundClosed': 5})
        extension.unload()



class FirefoxSessionValuesTest(FirefoxTest):
    """What Firefox's sessions tests don't check of the values that an add-on
    keeps with tabs and windows, and of forgetClosedTab() (dubna#39): they are
    the same after a restart that restores the session."""

    hosts = ('example.com',)
    routes = {'/': (200, {'Content-Type': 'text/html'},
                    b'<!DOCTYPE html><title>example.com</title>')}
    # Continue where you left off.
    prefs = {'session': {'restore_on_startup': 1}}

    # Longer than an entry of Chromium's session file.
    LONG = 200_000
    MANIFEST = {'permissions': ['sessions', 'tabs'],
                'browser_specific_settings': {'gecko': {'id': 'session-values@oganesson.test'}}}
    BACKGROUND = """function background() {
        // Waits for the tab, which a restored session brings back a little later.
        const find = async query => {
            for (;;) {
                const [tab] = await browser.tabs.query({url: `http://example.com/?${query}`});
                if (tab) {
                    return tab;
                }
                await new Promise(resolve => setTimeout(resolve, 100));
            }
        };
        const read = async tab => ({
            tab: await browser.sessions.getTabValue(tab.id, "tab"),
            window: await browser.sessions.getWindowValue(tab.windowId, "window"),
        });
        const restore = async session => {
            const {tab, window} = await browser.sessions.restore(session.sessionId);
            return read(tab || window.tabs[0]);
        };
        const closed = async () =>
            (await browser.sessions.getRecentlyClosed()).map(s => s.tab || s.window);
        const actions = {
            async set(length) {
                const tab = await find("kept");
                await browser.sessions.setTabValue(tab.id, "tab",
                    {long: "\u0105".repeat(length), date: new Date(0), none: undefined});
                await browser.sessions.setTabValue(tab.id, "short", "a".repeat(length));
                await browser.sessions.setTabValue(tab.id, "short", "b");
                await browser.sessions.setTabValue(tab.id, "gone", 1);
                await browser.sessions.removeTabValue(tab.id, "gone");
                await browser.sessions.setWindowValue(tab.windowId, "window", [1, null, "x"]);
            },
            async get() {
                const tab = await find("kept");
                const {tab: value, window} = await read(tab);
                return {
                    long: value?.long == "\u0105".repeat(value?.long?.length),
                    length: value?.long?.length, date: value?.date, keys: Object.keys(value || {}),
                    short: await browser.sessions.getTabValue(tab.id, "short"),
                    gone: typeof await browser.sessions.getTabValue(tab.id, "gone"),
                    window,
                };
            },
            async closeTab(query, value) {
                const tab = await find(query);
                await browser.sessions.setTabValue(tab.id, "tab", value);
                await browser.tabs.remove(tab.id);
            },
            async closed() {
                return (await closed()).map(s => s.url).filter(url => url);
            },
            async forget(query) {
                const tab = (await closed()).find(s => s.url?.endsWith(`?${query}`));
                await browser.sessions.forgetClosedTab(tab.windowId, tab.sessionId);
            },
            async reopen(query) {
                const tab = (await closed()).find(s => s.url?.endsWith(`?${query}`));
                return (await restore(tab)).tab;
            },
            async closeWindow(query, length) {
                const {id, tabs} = await browser.windows.create(
                    {url: [`http://example.com/?${query}`, "http://example.com/?second"]});
                let loaded;
                do {
                    await new Promise(resolve => setTimeout(resolve, 100));
                    loaded = await browser.tabs.query({windowId: id, status: "complete"});
                } while (loaded.filter(t => t.url.startsWith("http:")).length < 2);
                await browser.sessions.setTabValue(tabs[0].id, "tab", "in a window");
                await browser.sessions.setWindowValue(id, "window", "c".repeat(length));
                await browser.windows.remove(id);
                while ((await browser.windows.getAll()).some(w => w.id == id)) {
                    await new Promise(resolve => setTimeout(resolve, 100));
                }
            },
            async reopenWindow(query) {
                const {tab, window} = await restore((await closed()).find(
                    s => s.tabs?.some(t => t.url.endsWith(`?${query}`))));
                return {tab, window: window == "c".repeat(window?.length) && window.length};
            },
        };
        browser.test.onMessage.addListener(async (action, ...args) => {
            try {
                browser.test.sendMessage("done", {result: await actions[action](...args)});
            } catch (error) {
                browser.test.sendMessage("done", {error: String(error)});
            }
        });
        browser.test.sendMessage("ready");
    }"""

    def run_action(self, extension, *args):
        extension.send_message(*args)
        answer = extension.await_message('done')
        self.assertNotIn('error', answer, args)
        return answer.get('result')

    def test_values_and_forgotten_tabs_after_restart(self):
        extension = self.load_extension(manifest=self.MANIFEST, background=JS(self.BACKGROUND),
                                        use_addon_manager='permanent')
        extension.startup()
        extension.await_message('ready')
        self.open_tab('http://example.com/?kept')
        expected = {'long': True, 'length': self.LONG, 'date': '1970-01-01T00:00:00.000Z',
                    'keys': ['date', 'long'], 'short': 'b', 'gone': 'undefined',
                    'window': [1, None, 'x']}
        self.run_action(extension, 'set', self.LONG)
        self.assertEqual(self.run_action(extension, 'get'), expected)
        self.run_action(extension, 'closeWindow', 'window1', 6)
        self.assertEqual(self.run_action(extension, 'reopenWindow', 'window1'),
                         {'tab': 'in a window', 'window': 6})

        for query in ('forgotten', 'reopened'):
            self.open_tab(f'http://example.com/?{query}')
            self.run_action(extension, 'closeTab', query, query)
        self.run_action(extension, 'forget', 'forgotten')
        self.assertNotIn('http://example.com/?forgotten', self.run_action(extension, 'closed'))
        self.run_action(extension, 'closeWindow', 'window2', self.LONG)

        self.restart_browser()
        extension.await_message('ready')
        self.assertEqual(self.run_action(extension, 'get'), expected)
        closed = self.run_action(extension, 'closed')
        self.assertIn('http://example.com/?reopened', closed)
        self.assertNotIn('http://example.com/?forgotten', closed)
        self.assertEqual(self.run_action(extension, 'reopen', 'reopened'), 'reopened')
        # A window closed before the restart (dubna#544).
        self.assertEqual(self.run_action(extension, 'reopenWindow', 'window2'),
                         {'tab': 'in a window', 'window': self.LONG})
        extension.unload()


class FirefoxCaptureTabTest(FirefoxTest):
    """What Firefox's test_ext_tabs_captureTab.html doesn't check of
    tabs.captureTab (dubna#71): that a background tab's image shows that tab,
    also an area outside its viewport and its page, and in a zoomed tab; and
    that captureVisibleTab shows what the add-on has just changed."""

    hosts = ('example.com',)
    routes = {
        '/background': (200, {'Content-Type': 'text/html'}, b"""<!DOCTYPE html>
            <body style="margin: 0; background: #0f0">
            <div style="position: absolute; top: 3000px; width: 100px; height: 100px;
                        background: #00f"></div>"""),
        '/active': (200, {'Content-Type': 'text/html'},
                    b'<!DOCTYPE html><body style="background: #f00">'),
    }
    BACKGROUND = """async function background() {
      // The image's size, and its colours at `points`.
      async function read(url, points) {
        const image = new Image();
        // decode() waits for a frame, which this page never draws.
        await new Promise((done, failed) => {
          image.onload = done;
          image.onerror = failed;
          image.src = url;
        });
        const context = new OffscreenCanvas(image.width, image.height).getContext("2d");
        context.drawImage(image, 0, 0);
        return {
          size: [image.width, image.height],
          colors: points.map(([x, y]) => [...context.getImageData(x, y, 1, 1).data].join()),
        };
      }
      const [tab] = await browser.tabs.query({url: "http://example.com/background"});
      const rect = {x: -10, y: 2990, width: 50, height: 50};
      const corners = [[5, 50], [30, 5], [30, 60]];
      const result = {
        active: tab.active,
        tab: [tab.width, tab.height],
        viewport: await read(await browser.tabs.captureTab(tab.id, {scale: 1}), [[5, 5]]),
        area: await read(await browser.tabs.captureTab(tab.id, {rect, scale: 2}), corners),
      };
      await browser.tabs.setZoom(tab.id, 2);
      result.zoomed = await read(
        await browser.tabs.captureTab(tab.id, {rect, scale: 1}), corners);
      await browser.tabs.executeScript({code: "document.body.style.background = '#ff0'; 0"});
      result.changed = await read(await browser.tabs.captureVisibleTab(), [[50, 50]]);
      browser.test.sendMessage("result", result);
    }"""

    def test_capture(self):
        background = self.open_tab('http://example.com/background')
        active = self.open_tab('http://example.com/active')
        extension = self.load_extension(manifest={'permissions': ['tabs', '<all_urls>']},
                                        background=JS(self.BACKGROUND))
        extension.startup()
        result = extension.await_message('result')
        green, blue, white = '0,255,0,255', '0,0,255,255', '255,255,255,255'
        self.assertFalse(result['active'])
        self.assertEqual(result['viewport'], {'size': result['tab'], 'colors': [green]})
        area = {'size': [100, 100], 'colors': [white, green, blue]}
        self.assertEqual(result['area'], area)
        self.assertEqual(result['zoomed'], area)
        self.assertEqual(result['changed']['colors'], ['255,255,0,255'])
        self.browser.close_target(active)
        self.browser.close_target(background)
        extension.unload()

    def test_zoom(self):
        """tabs.setZoom() resolves once the page has the zoom, also in a tab
        that was never shown (dubna#409)."""
        extension = self.load_extension(
            manifest={'permissions': ['tabs', '<all_urls>']},
            background=JS("""async function background() {
              const url = "http://example.com/background";
              const loaded = new Promise(resolve => {
                browser.tabs.onUpdated.addListener((id, {status}, tab) => {
                  if (status === "complete" && tab.url === url) {
                    resolve(id);
                  }
                });
              });
              await browser.tabs.create({url, active: false});
              const id = await loaded;
              const ratios = [];
              for (const zoom of [2, 1, 2, 1]) {
                await browser.tabs.setZoom(id, zoom);
                ratios.push(...await browser.tabs.executeScript(id, {code: "devicePixelRatio"}));
              }
              await browser.tabs.remove(id);
              browser.test.sendMessage("ratios", ratios);
            }"""))
        extension.startup()
        self.assertEqual(extension.await_message('ratios'), [2, 1, 2, 1])
        extension.unload()


class FirefoxCaptureDataPageTest(FirefoxTest):
    """An add-on with access to all sites captures a data: page and about:blank
    without activeTab, as in Firefox (dubna#71). Such a page may show what the
    page that opened it put there, so when the add-on may not access that one,
    the image is blurred (dubna#563). An add-on without access to all sites gets
    neither page."""

    hosts = ('example.com',)
    routes = {'/': (200, {'Content-Type': 'text/html'},
                    b'<!DOCTYPE html><body style="background: lime">')}
    GREEN = 'data:text/html,<body style="background: lime">'
    CAPTURE = JS("""function background() {
      browser.test.onMessage.addListener(async () => {
        const [{id, windowId}] = await browser.tabs.query({active: true, currentWindow: true});
        const color = async url => {
          const context = new OffscreenCanvas(1, 1).getContext("2d");
          const image = await createImageBitmap(await (await fetch(url)).blob());
          if (image.width <= 300 && image.height <= 300) {
            return "blurred";
          }
          context.drawImage(image, 0, 0);
          return [...context.getImageData(0, 0, 1, 1).data].join();
        };
        browser.test.sendMessage("captured", [
          // Without all sites or activeTab the add-on lacks these functions.
          await browser.tabs.captureTab?.(id).then(color, String) ?? "no function",
          await browser.tabs.captureVisibleTab?.(windowId).then(color, String) ?? "no function",
        ]);
      });
    }""")

    # The largest step in brightness from one pixel to the next in a row.
    CONTRAST = JS("""function background() {
      browser.test.onMessage.addListener(async () => {
        const url = await browser.tabs.captureVisibleTab();
        const image = await createImageBitmap(await (await fetch(url)).blob());
        const context = new OffscreenCanvas(image.width, 1).getContext("2d");
        context.drawImage(image, 0, 0);
        const {data} = context.getImageData(0, 0, image.width, 1);
        let contrast = 0;
        for (let i = 4; i < data.length; i += 4) {
          contrast = Math.max(contrast, Math.abs(data[i] - data[i - 4]));
        }
        browser.test.sendMessage("captured", contrast);
      });
    }""")

    def add_on(self, *permissions, background=CAPTURE):
        extension = self.load_extension(manifest={'permissions': ['tabs', *permissions]},
                                        background=background)
        extension.startup()
        return extension

    def deny_files(self, extension):
        """The add-on may no longer read file: pages."""
        extension.ready = False
        head_contentscript.developer_private(self, 'updateExtensionConfiguration', {
            'extensionId': extension.id, 'fileAccess': False})
        self.wait_reports(lambda: extension.ready, 'the background to load again')

    def capture(self, extension):
        extension.send_message('capture')
        return extension.await_message('captured')

    def assert_captured(self, extension, color):
        self.assertEqual(self.capture(extension), [f'{color},255'] * 2)

    def assert_refused(self, extension):
        for answer in self.capture(extension):
            self.assertRegex(answer, 'no function|permission|Cannot access')

    def test_access(self):
        all_sites = self.add_on('<all_urls>')
        one_site = self.add_on('http://example.com/*')
        active_tab = self.add_on('activeTab')
        for url, color in ((self.GREEN, '0,255,0'), ('about:blank', '255,255,255')):
            with self.subTest(url):
                page = self.open_tab(url)
                self.assert_captured(all_sites, color)
                self.assert_refused(one_site)
                # The user hasn't clicked its button.
                self.assert_refused(active_tab)
                self.browser.close_target(page)

    def test_blur(self):
        file = self.browser.root / 'stripes.html'
        file.write_text('<!DOCTYPE html><body style="background: repeating-linear-gradient('
                        'to right, black 0 40px, white 40px 80px)">')
        extension = self.add_on('<all_urls>', background=self.CONTRAST)
        page = self.open_tab(file.as_uri())
        self.assertEqual(self.capture(extension), 255)
        self.deny_files(extension)
        self.assertLess(self.capture(extension), 50)
        self.browser.close_target(page)

    def test_opener_with_access(self):
        """about:blank has the origin of the page that opened it, here one that
        the add-on may read."""
        extension = self.add_on('<all_urls>')
        opener = self.open_tab('http://example.com/')
        known = {target['id'] for target in self.browser.targets()}
        opener.eval('void window.open("about:blank")')
        page = Page(wait_for(lambda: next((
            target for target in self.browser.targets()
            if target['id'] not in known and target['type'] == 'page'), None),
            what='the popup'))
        self.assertEqual(page.eval('[location.href, origin]'),
                         ['about:blank', 'http://example.com'])
        self.assert_captured(extension, '255,255,255')
        self.browser.close_target(page)
        self.browser.close_target(opener)

    def test_opener(self):
        """A sandboxed frame of a local file opens about:blank, which has an
        origin of its own there."""
        file = self.browser.root / 'opener.html'
        file.write_text("""<!DOCTYPE html><script>onmessage = () => { window.ready = true; }</script>
            <iframe id="frame" sandbox="allow-scripts allow-popups" srcdoc="<script>
              onmousemove = () => parent.postMessage('', '*');
              onclick = () => open();
            </script>"></iframe>""")
        extension = self.add_on('<all_urls>')
        opener = self.open_tab(file.as_uri())

        def frame_gets_the_mouse():
            opener.call('Input.dispatchMouseEvent', type='mouseMoved', x=50, y=50)
            return opener.eval('window.ready')
        wait_for(frame_gets_the_mouse, what='the frame to get the mouse')
        for file_access in (True, False):
            with self.subTest(file_access=file_access):
                if not file_access:
                    self.deny_files(extension)
                known = {target['id'] for target in self.browser.targets()}
                opener.click('#frame')
                page = Page(wait_for(lambda: next((
                    target for target in self.browser.targets()
                    if target['id'] not in known and target['type'] == 'page'), None),
                    what='the popup'))
                self.assertEqual(page.eval('[location.href, origin]'), ['about:blank', 'null'])
                if file_access:
                    self.assert_captured(extension, '255,255,255')
                else:
                    self.assertEqual(self.capture(extension), ['blurred'] * 2)
                self.browser.close_target(page)
        self.browser.close_target(opener)


class FirefoxPrintTest(FirefoxTest):
    """What Firefox's tests don't check of its print functions (dubna#73):
    that saveAsPDF follows its page settings, and that print() opens the
    print dialog."""

    hosts = ('example.com',)
    routes = {'/': (200, {'Content-Type': 'text/html'},
                    b'<!DOCTYPE html><title>Title</title><p>First</p>'
                    b'<p style="break-before: page">Second</p>'),
              # A red colour and a blue image, each 192 pixels wide and high.
              '/backgrounds': (200, {'Content-Type': 'text/html'},
                               b'<!DOCTYPE html><style>body { margin: 0 }'
                               b'div { width: 192px; height: 192px }</style>'
                               b'<div style="background-color: red"></div>'
                               b'<div style="background-image: linear-gradient(blue, blue)"></div>'),
              '/distance': (200, {'Content-Type': 'text/html'},
                            b'<!DOCTYPE html><style>body { margin: 0 }'
                            b'span { position: absolute; left: 96px }</style>'
                            b'Start<span>End</span>'),
              '/wide': (200, {'Content-Type': 'text/html'},
                        b'<!DOCTYPE html><style>body { margin: 0 }'
                        b'div { width: 1000px; text-align: right }</style>'
                        b'Start<div>End</div>')}

    def save(self, name, settings):
        """The PDF file that saveAsPDF(settings) makes."""
        extension = self.load_extension(background=JS(
            """async settings => {
              browser.test.sendMessage("status", await browser.tabs.saveAsPDF(settings));
            }""", json.dumps({'toFileName': name, **settings})))
        extension.startup()
        self.browser.answer_save_dialog()
        self.assertEqual(extension.await_message('status'), 'saved')
        extension.unload()
        return self.browser.home / 'Downloads' / f'{name}.pdf'

    def words(self, name, settings):
        """The words of that file, with their places on the page in points: for
        each page its size and {word: (left, top)}."""
        html = subprocess.run(['pdftotext', '-bbox', self.save(name, settings), '-'],
                              capture_output=True, text=True, check=True).stdout
        return [((round(float(width)), round(float(height))),
                 {word: (float(left), float(top)) for left, top, word in re.findall(
                     r'<word xMin="([^"]+)" yMin="([^"]+)"[^>]*>([^<]*)<', page)})
                for width, height, page in re.findall(
                    r'<page width="([^"]+)" height="([^"]+)">(.*?)</page>', html, re.S)]

    def test_1_default_settings(self):
        page = self.open_tab('http://example.com/')
        pages = self.words('default', {})
        self.browser.close_target(page)
        self.assertEqual([size for size, _ in pages], [(612, 792)] * 2)
        first, second = (words for _, words in pages)
        # In the corners: the title and the URL, "1 of 2" and the date.
        self.assertLess(first['Title'][1], 36)
        self.assertLess(first['Title'][0], 36)
        self.assertLess(first['http://example.com/'][1], 36)
        self.assertGreater(first['http://example.com/'][0], 306)
        self.assertGreater(first['of'][1], 792 - 36)
        self.assertLess(first['of'][0], 36)
        self.assertGreaterEqual(first['First'][0], 36)
        self.assertIn('Second', second)

    def test_2_page_settings(self):
        page = self.open_tab('http://example.com/')
        pages = self.words('settings', {
            'paperSizeUnit': 1, 'paperWidth': 127, 'paperHeight': 254, 'orientation': 1,
            'marginTop': 1, 'marginLeft': 2, 'edgeTop': 0.5, 'edgeLeft': 1,
            'headerLeft': '<b>&L', 'headerCenter': 'Center', 'headerRight': '',
            'footerLeft': '', 'footerRight': ''})
        self.browser.close_target(page)
        self.assertEqual([size for size, _ in pages], [(720, 360)] * 2)
        words = pages[0][1]
        self.assertEqual(set(words), {'&lt;b&gt;2', 'Center', 'First'})
        left, top = words['&lt;b&gt;2']
        self.assertAlmostEqual(left, 72, delta=2)
        self.assertAlmostEqual(top, 36, delta=4)
        self.assertAlmostEqual(words['First'][0], 144, delta=8)
        self.assertGreater(words['First'][1], 72)

    def test_4_backgrounds(self):
        page = self.open_tab('http://example.com/backgrounds')
        red, blue, white = (255, 0, 0), (0, 0, 255), (255, 255, 255)
        for colors, images in itertools.product((False, True), repeat=2):
            path = self.save(f'backgrounds-{colors}-{images}', {
                'showBackgroundColors': colors, 'showBackgroundImages': images})
            # A pixel for each point, in the middle of each element.
            ppm = subprocess.run(['pdftoppm', '-r', '72', path], capture_output=True,
                                 check=True).stdout
            self.assertEqual(ppm[:15], b'P6\n612 792\n255\n')
            found = [tuple(ppm[15 + 3 * (612 * y + 108):][:3]) for y in (108, 252)]
            self.assertEqual(found, [red if colors else white, blue if images else white],
                             (colors, images))
        self.browser.close_target(page)

    def distance(self, name, settings):
        """How far End is right of Start, in points: 72 at 100%."""
        words = self.words(name, settings)[0][1]
        return words['End'][0] - words['Start'][0] if 'End' in words else None

    def test_5_scaling(self):
        page = self.open_tab('http://example.com/distance')
        for scaling in (0.05, 1, 3, 5):
            distance = self.distance(f'scaling-{scaling}',
                                     {'shrinkToFit': False, 'scaling': scaling})
            self.assertAlmostEqual(distance, 72 * scaling, delta=2, msg=scaling)
        # The page fits, so it isn't scaled.
        distance = self.distance('fits', {'shrinkToFit': True, 'scaling': 3})
        self.assertAlmostEqual(distance, 72, delta=2)
        self.browser.close_target(page)

    def test_6_shrink_to_fit(self):
        page = self.open_tab('http://example.com/wide')
        shrunk = self.distance('shrunk', {'shrinkToFit': True})
        self.assertLess(shrunk, 540)
        page.eval("document.querySelector('div').style.width = '3000px'")
        shrunk = self.distance('shrunk-much', {'shrinkToFit': True})
        self.assertLess(shrunk, 540)
        page.eval("document.querySelector('div').style.width = ''")
        # 1000 pixels are 750 points, and the page is 612 wide.
        cut = self.distance('cut', {'shrinkToFit': False})
        self.assertTrue(cut is None or cut > 700, cut)
        self.browser.close_target(page)

    def test_3_print(self):
        page = self.open_tab('http://example.com/')
        extension = self.load_extension(background=JS('() => browser.tabs.print()'))
        extension.startup()
        self.browser.page('chrome://print').close()
        extension.unload()
        self.browser.close_target(page)


class FirefoxReaderModeTest(FirefoxTest):
    """What Firefox's browser_ext_tabs_readerMode.js doesn't check of reader
    mode (dubna#78): what the user sees, and that an add-on toggles it from a
    message's sender.tab, as Gesturefy does."""

    hosts = ('example.com',)
    routes = {'/article': (200, {'Content-Type': 'text/html'}, (
        b'<!DOCTYPE html><title>Title</title><nav><a href="/">Navigation</a></nav>'
        b'<article><h1>Title</h1>' + (b'<p>' + b'A sentence of the article, with some words. ' * 12
                                      + b'</p>') * 4 + b'</article>'))}
    routes['/created'] = routes['/landed'] = routes['/article']
    routes['/moved'] = (302, {'Location': '/landed'}, b'')
    routes['/missing'] = (404, *routes['/article'][1:])
    routes['/file'] = (200, {'Content-Type': 'application/octet-stream',
                             'Content-Disposition': 'attachment; filename="reader.bin"'}, b'file')
    routes['/to-file'] = (302, {'Location': '/file'}, b'')
    routes['/framed'] = (*routes['/article'][:2], routes['/article'][2].replace(
        b'</article>', b'<iframe src="/file?frame"></iframe></article>'))
    prefs = {'download': {'prompt_for_download': False}}
    READER = 'about:reader?url=http%3A%2F%2Fexample.com%2F'
    CONTENT = "document.getElementById('content')?.innerText"

    def reader_tabs(self, **manifest):
        """An add-on that runs the browser.* calls of self.call()."""
        extension = self.load_extension(
            manifest={'permissions': ['tabs', 'downloads'], **manifest},
            background=JS("""function () {
              browser.test.onMessage.addListener(async (method, ...args) => {
                const [api, name] = method.split(".");
                browser.test.sendMessage("result", await browser[api][name](...args) ?? null);
              });
              browser.test.sendMessage("ready");
            }"""), files={'page.html': '<!DOCTYPE html><img src="http://example.com/pixel">'})
        extension.startup()
        extension.await_message('ready')
        return extension

    def call(self, extension, method, *args):
        extension.send_message(method, *args)
        return extension.await_message('result')

    def open_reader(self, extension, path):
        return self.call(extension, 'tabs.create', {
            'url': f'http://example.com/{path}', 'openInReaderMode': True})['id']

    def hold(self, path, answer):
        """`path` gives `answer` once the event that this returns is set."""
        event = threading.Event()

        def route(_headers):
            event.wait(15)
            return answer
        self.server.routes[path] = route
        self.addCleanup(event.set)
        return event

    def wait_requests(self, path, count=1):
        wait_for(lambda: self.server.requests.count(path) >= count, what=f'{count} of {path}')

    def reader_text(self):
        """The reader tab's page, and its text once the article or the error
        has come."""
        page = self.browser.page('chrome-distiller://')
        return page, wait_for(lambda: page.eval(self.CONTENT), what="the reader's content")

    def test_create_never_downloads(self):
        extension = self.reader_tabs()
        for path in ('file', 'to-file', 'framed'):
            with self.subTest(path=path):
                files = self.server.requests.count('/file')
                self.open_reader(extension, path)
                page, text = self.reader_text()
                self.assertEqual('A sentence of the article' in text, path == 'framed')
                # Firefox's reader fetches the page without its frames.
                self.assertEqual(self.server.requests.count('/file') - files,
                                 0 if path == 'framed' else 1)
                time.sleep(1)
                self.assertEqual(self.call(extension, 'downloads.search', {}), [])
                self.browser.close_target(page)
        # The same file in a tab without the reader is a download.
        tab = self.call(extension, 'tabs.create', {'url': 'http://example.com/file'})
        # Chromium holds it until the user keeps it, as it comes over http:.
        [item] = wait_for(lambda: self.call(extension, 'downloads.search', {}),
                          what='the download')
        self.assertEqual(item['url'], 'http://example.com/file')
        self.call(extension, 'downloads.cancel', item['id'])
        self.call(extension, 'downloads.erase', {})
        if tab['id'] in [other['id'] for other in self.call(extension, 'tabs.query', {})]:
            self.call(extension, 'tabs.remove', tab['id'])
        extension.unload()

    def test_create_redirect_to_add_on(self):
        # Only an http: or https: page is read, also after a redirect.
        extension = self.reader_tabs(web_accessible_resources=['page.html'])
        self.server.routes['/to-page'] = (
            302, {'Location': f'chrome-extension://{extension.id}/page.html'}, b'')
        self.open_reader(extension, 'to-page')
        page, text = self.reader_text()
        self.assertNotIn('A sentence of the article', text)
        self.browser.close_target(page)
        self.assertNotIn('/pixel', self.server.requests)
        # A tab without the reader follows it, and loads the page's image.
        tab = self.call(extension, 'tabs.create', {'url': 'http://example.com/to-page'})
        self.wait_requests('/pixel')
        self.call(extension, 'tabs.remove', tab['id'])
        extension.unload()

    def test_create_reload_while_loading(self):
        extension = self.reader_tabs()
        self.open_reader(extension, 'article')
        page, once = self.reader_text()
        self.assertIn('A sentence of the article', once)
        self.browser.close_target(page)
        answer = self.hold('/reloaded', self.routes['/article'])
        tab = self.open_reader(extension, 'reloaded')
        self.wait_requests('/reloaded')
        self.call(extension, 'tabs.reload', tab)
        self.wait_requests('/reloaded', 2)
        answer.set()
        page, _ = self.reader_text()
        # Time for the first load to add its article to the new reader.
        time.sleep(1)
        self.assertEqual(page.eval(self.CONTENT), once)
        self.assertEqual(self.call(extension, 'tabs.get', tab)['url'], self.READER + 'reloaded')
        self.browser.close_target(page)
        extension.unload()

    def test_create_close_while_loading(self):
        extension = self.reader_tabs()
        answer = self.hold('/closed', self.routes['/article'])
        tab = self.open_reader(extension, 'closed')
        self.wait_requests('/closed')
        self.call(extension, 'tabs.remove', tab)
        answer.set()
        time.sleep(1)
        self.assertFalse([target for target in self.browser.targets()
                          if 'example.com' in target['url']])
        self.open_reader(extension, 'article')
        page, text = self.reader_text()
        self.assertIn('A sentence of the article', text)
        self.browser.close_target(page)
        extension.unload()

    def test_create_redirect_while_leaving(self):
        # The article of the final page never shows under the first address,
        # also when the tab is on its way to a page that then doesn't come.
        extension = self.reader_tabs()
        redirect = self.hold('/held', (302, {'Location': '/landed'}, b''))
        leaving = self.hold('/nothing', (204, {}, b''))
        tab = self.open_reader(extension, 'held')
        self.wait_requests('/held')
        landed = self.server.requests.count('/landed')
        extension.send_message('tabs.update', tab, {'url': 'http://example.com/nothing'})
        self.wait_requests('/nothing')
        redirect.set()
        self.wait_requests('/landed', landed + 1)
        time.sleep(1)
        page = self.browser.page('chrome-distiller://')
        self.assertNotIn('A sentence of the article', page.eval(self.CONTENT) or '')
        leaving.set()
        extension.await_message('result')
        wait_for(lambda: self.call(extension, 'tabs.get', tab)['url'] == self.READER + 'landed',
                 what="the final page's reader")
        page, text = self.reader_text()
        self.assertIn('A sentence of the article', text)
        self.browser.close_target(page)
        extension.unload()

    def test_create_in_container(self):
        extension = self.load_extension(
            manifest={'permissions': ['tabs', 'cookies', 'http://example.com/*']},
            background=JS("""async function background() {
              const url = "http://example.com/created?a=1&b=2#part";
              const cookieStoreId = "firefox-container-2";
              await browser.cookies.set({url, storeId: cookieStoreId, name: "reader", value: "work"});
              const created = new Map();
              const changes = [];
              browser.tabs.onCreated.addListener(tab => created.set(tab.id, tab));
              browser.tabs.onUpdated.addListener((id, change, tab) => {
                if (change.url) changes.push([id, change.url, tab.url, tab.isInReaderMode]);
              });
              for (const openInReaderMode of [false, true]) {
                const initial = await browser.tabs.create({url, cookieStoreId, openInReaderMode});
                const {id} = initial;
                let tab;
                do {
                  await new Promise(resolve => setTimeout(resolve, 25));
                  tab = await browser.tabs.get(id);
                } while (tab.status !== "complete" || !created.has(id));
                const updates = changes.filter(change => change[0] === id);
                browser.test.sendMessage(openInReaderMode ? "reader" : "ordinary",
                                         {initial, created: created.get(id), updates, tab});
                if (!openInReaderMode) await browser.tabs.remove(id);
              }
            }"""))
        extension.startup()
        ordinary = extension.await_message('ordinary')
        url = 'http://example.com/created?a=1&b=2#part'
        self.assertEqual(ordinary['tab']['url'], url)
        self.assertFalse(ordinary['tab']['isInReaderMode'])
        reader = extension.await_message('reader')
        tab = reader['tab']
        expected = 'about:reader?url=http%3A%2F%2Fexample.com%2Fcreated%3Fa%3D1%26b%3D2%23part'
        for initial in (reader['initial'], reader['created']):
            self.assertEqual(initial['id'], tab['id'])
            self.assertFalse(initial['isInReaderMode'])
            self.assertFalse(initial['isArticle'])
            self.assertNotIn('chrome-distiller:', str(initial))
        self.assertEqual(reader['updates'], [[tab['id'], expected, expected, True]])
        self.assertEqual(tab['url'], expected)
        self.assertTrue(tab['isInReaderMode'])
        self.assertFalse(tab['isArticle'])
        self.assertEqual(tab['cookieStoreId'], 'firefox-container-2')
        page = self.browser.page('chrome-distiller://')
        text = wait_for(lambda: page.eval("document.getElementById('content')?.innerText"),
                        what='the article in the new tab')
        self.assertIn('A sentence of the article', text)
        self.assertNotIn('Navigation', page.eval('document.body.innerText'))
        self.assertEqual(self.server.requests.count('/created'), 2)
        self.assertIn('reader=work', self.server.headers['/created'].get('Cookie', ''))
        self.browser.close_target(page)
        extension.unload()

    def test_create_redirect_and_error(self):
        # As in Firefox, the reader of a page that redirects gives way to the
        # final page's reader, and only status 200 gives an article.
        extension = self.load_extension(
            manifest={'permissions': ['tabs']},
            background=JS("""async function background() {
              const changes = [];
              browser.tabs.onUpdated.addListener((id, change) => {
                if (change.url) changes.push([id, change.url]);
              });
              browser.test.onMessage.addListener(async (path, last) => {
                const url = `http://example.com/${path}`;
                const {id} = await browser.tabs.create({url, openInReaderMode: true});
                let tab;
                do {
                  await new Promise(resolve => setTimeout(resolve, 25));
                  tab = await browser.tabs.get(id);
                } while (tab.status !== "complete" || !tab.url.endsWith(last));
                browser.test.sendMessage("urls", {
                  urls: changes.filter(change => change[0] === id).map(change => change[1]),
                  isInReaderMode: tab.isInReaderMode});
              });
              browser.test.sendMessage("ready");
            }"""))
        extension.startup()
        extension.await_message('ready')
        reader = 'about:reader?url=http%3A%2F%2Fexample.com%2F'
        content = "document.getElementById('content')?.innerText"

        extension.send_message('moved', 'landed')
        self.assertEqual(extension.await_message('urls'),
                         {'urls': [reader + 'moved', reader + 'landed'], 'isInReaderMode': True})
        page = self.browser.page('chrome-distiller://')
        text = wait_for(lambda: page.eval(content), what='the article of the final page')
        self.assertIn('A sentence of the article', text)
        self.assertEqual(page.eval('history.length'), 1)
        self.assertEqual(self.server.requests.count('/landed'), 1)
        self.browser.close_target(page)

        extension.send_message('missing', 'missing')
        self.assertEqual(extension.await_message('urls'),
                         {'urls': [reader + 'missing'], 'isInReaderMode': True})
        page = self.browser.page('chrome-distiller://')
        text = wait_for(lambda: page.eval(content), what='the error')
        self.assertNotIn('A sentence of the article', text)
        self.browser.close_target(page)
        extension.unload()

    def test_create_options(self):
        extension = self.load_extension(
            manifest={'permissions': ['tabs']},
            background=JS("""async function background() {
              const create = options => browser.tabs.create({...options, openInReaderMode: true});
              const tab = await create({});
              await browser.tabs.remove(tab.id);
              const error = options => create(options).then(() => null, e => e.message);
              const url = "https://example.com/";
              browser.test.sendMessage("result", [
                tab.isInReaderMode,
                await error({url: "about:addons"}),
                await error({url, discarded: true}),
                await error({url, discarded: true, active: true}),
                await error({url, discarded: true, pinned: true}),
                await error({url, title: "title"}),
              ]);
            }"""))
        extension.startup()
        self.assertEqual(extension.await_message('result'), [
            False, 'Illegal URL: about:addons', 'Cannot create a discarded new tab or "about" urls.',
            'Active tabs cannot be created and discarded.',
            'Pinned tabs cannot be created and discarded.',
            'Title may only be set for discarded tabs.'])
        extension.unload()

    def test_toggle(self):
        extension = self.load_extension(
            manifest={'permissions': ['tabs'], 'content_scripts': [
                {'matches': ['http://example.com/*'], 'js': ['content.js']}]},
            background=JS("""function () {
              browser.runtime.onMessage.addListener(async (message, {tab}) => {
                if (tab.isArticle || tab.isInReaderMode) {
                  await browser.tabs.toggleReaderMode(tab.id);
                }
              });
              browser.test.onMessage.addListener(async message => {
                if (message === "toggle") {
                  await browser.tabs.toggleReaderMode();
                }
                const [tab] = await browser.tabs.query({active: true, currentWindow: true});
                browser.test.sendMessage("tab", tab);
              });
            }"""),
            files={'content.js': """document.addEventListener('gesture',
                () => browser.runtime.sendMessage('toggle'));"""})
        extension.startup()
        requests = self.server.requests.count('/article')
        page = self.open_tab('http://example.com/article')

        def tab(message='get'):
            extension.send_message(message)
            return extension.await_message('tab')

        wait_for(lambda: tab()['isArticle'], what='isArticle')
        self.assertFalse(tab()['isInReaderMode'])
        page.eval("document.dispatchEvent(new Event('gesture'))")
        reader = wait_for(lambda: (now := tab())['isInReaderMode'] and now['status'] == 'complete'
                          and now, what='reader mode')
        self.assertEqual(reader['url'], 'about:reader?url=http%3A%2F%2Fexample.com%2Farticle')
        self.assertFalse(reader['isArticle'])
        text = wait_for(lambda: page.eval("document.getElementById('content')?.innerText"),
                        what='the article')
        self.assertIn('A sentence of the article', text)
        self.assertNotIn('Navigation', page.eval('document.body.innerText'))

        # The article stays with its tab, also when it loads again: the
        # distiller makes no request of its own, which would have the normal
        # windows' cookies in a private window or a container.
        page.eval('window.old = true; location.reload()')
        text = wait_for(lambda: not page.eval('window.old')
                        and page.eval("document.getElementById('content')?.innerText"),
                        what='the article again')
        self.assertIn('A sentence of the article', text)
        self.assertEqual(self.server.requests.count('/article') - requests, 1)

        length = page.eval('history.length')
        tab('toggle')
        wait_for(lambda: page.eval('location.href') == 'http://example.com/article',
                 what='the page again')
        self.assertEqual(page.eval('history.length'), length)
        wait_for(lambda: tab()['isArticle'], what='isArticle again')
        self.assertFalse(tab()['isInReaderMode'])
        self.browser.close_target(page)
        extension.unload()


class FirefoxFindTest(FirefoxTest):
    """What Firefox's browser_ext_find.js doesn't check of the find API
    (dubna#74): a frame that the add-on may not search, whose own frames it
    may, where matches are on a scrolled page, and highlighting them."""

    hosts = ('example.com',)
    routes = {
        '/page': (200, {'Content-Type': 'text/html'},
                  b'<!DOCTYPE html><style>* {margin: 0; font: 20px/20px monospace}</style>'
                  b'<p>needle one</p><div style="height: 3000px"></div><p>a Needle two</p>'),
        '/framed': (200, {'Content-Type': 'text/html'}, b'<!DOCTYPE html><p>needle framed</p>'),
        '/fields': (200, {'Content-Type': 'text/html; charset=utf-8'}, """<!DOCTYPE html>
            <style>* {font: 20px/20px monospace}</style>
            <p>first needle</p>
            <x-card><template shadowrootmode="open">
              <p>shadow needle <slot></slot><span>own</span></p></template>slotted needle</x-card>
            <input value="a needle in text"><input type="email" value="needle@example.com">
            <input type="password" value="needle"><input placeholder="needle">
            <div style="height: 3000px"></div>
            <textarea rows="4">old</textarea><p>last needle</p>
            <p>Łódź – smørrebrød, it’s</p>
            <script>document.querySelector("textarea").value = "two\\nneedle lines"</script>
            """.encode()),
    }
    HIGHLIGHTED = "[...(CSS.highlights.get('firefox-add-on-find') || [])].map(String)"

    def finder(self):
        extension = self.load_extension(
            manifest={'permissions': ['find']},
            background=JS("""function background() {
              browser.test.onMessage.addListener(async (method, ...args) => {
                try {
                  browser.test.sendMessage("result", await browser.find[method](...args));
                } catch (e) {
                  browser.test.sendMessage("result", e.message);
                }
              });
            }"""))
        extension.startup()

        def call(*args):
            extension.send_message(*args)
            return extension.await_message('result')
        return extension, call

    def test_positions_and_highlights(self):
        page = self.open_tab('http://example.com/page')
        extension, find = self.finder()
        self.assertEqual(find('highlightResults'), 'no search results to highlight')

        page.eval('scrollTo(0, 1000)')
        result = find('find', 'needle', {'includeRectData': True})
        self.assertEqual(result['count'], 2)
        self.assertNotIn('rangeData', result)
        first, second = result['rectData']
        self.assertEqual([first['text'], second['text']], ['needle', 'Needle'])
        self.assertEqual(first['rectsAndTexts']['textList'], ['needle'])
        # From the top of the page, not of what the window shows. The font can
        # be a few pixels taller than its line.
        self.assertAlmostEqual(first['rectsAndTexts']['rectList'][0]['top'], 0, delta=5)
        self.assertAlmostEqual(second['rectsAndTexts']['rectList'][0]['top'], 3020, delta=5)

        find('highlightResults')
        self.assertEqual(page.eval(self.HIGHLIGHTED), ['needle', 'Needle'])
        self.assertEqual(page.eval('scrollY'), 1000)
        find('highlightResults', {'rangeIndex': 1, 'noScroll': True})
        self.assertEqual(page.eval(self.HIGHLIGHTED), ['Needle'])
        self.assertEqual(page.eval('scrollY'), 1000)
        find('highlightResults', {'rangeIndex': 1})
        self.assertGreater(page.eval('scrollY'), 1500)
        find('removeHighlighting')
        self.assertEqual(page.eval(self.HIGHLIGHTED), [])
        self.assertEqual(page.eval('document.adoptedStyleSheets.length'), 0)

        # A page that loads later has nothing to highlight.
        page.call('Page.reload')
        page.wait_loaded('http://example.com/page')
        wait_for(lambda: find('highlightResults') == 'no search results to highlight',
                 what='the matches to go with the page')
        extension.unload()
        self.browser.close_target(page)

    def test_fields_and_shadow_trees(self):
        """Text in form fields and open shadow trees (dubna#554)."""
        page = self.open_tab('http://example.com/fields')
        extension, find = self.finder()
        result = find('find', 'needle', {'includeRectData': True, 'includeRangeData': True})
        # Not the password or the placeholder.
        self.assertEqual(result['count'], 7)
        offsets = [match['startOffset'] for match in result['rangeData']]
        self.assertEqual(offsets, [6, 7, 8, 2, 0, 4, 5])
        nodes = page.eval("""(() => {
          const walker = document.createTreeWalker(document, NodeFilter.SHOW_TEXT);
          const texts = [];
          while (walker.nextNode()) texts.push(walker.currentNode.data);
          return texts;
        })()""")
        positions = [match['startTextNodePos'] for match in result['rangeData']]
        self.assertEqual([nodes[position] for position in (positions[0], positions[2], positions[6])],
                         ['first needle', 'slotted needle', 'last needle'])
        for index in (1, 3, 4, 5):
            self.assertEqual(positions[index], len(nodes) - 1)
        field = page.eval("""(() => {
          const {top, bottom} = document.querySelector('textarea').getBoundingClientRect();
          return [top + scrollY, bottom + scrollY];
        })()""")
        rects = result['rectData'][5]['rectsAndTexts']
        self.assertEqual(rects['textList'], ['needle'])
        self.assertGreater(rects['rectList'][0]['top'], field[0] + 15)  # Its second line.
        self.assertLess(rects['rectList'][0]['bottom'], field[1])

        find('highlightResults')
        # All but the email field, whose text no range can be in.
        self.assertEqual(page.eval("CSS.highlights.get('firefox-add-on-find').size"), 6)
        self.assertGreater(page.eval("""(() => {
          const {top, left} = document.querySelector('input').getBoundingClientRect();
          return CSS.highlights.highlightsFromPoint(left + 40, top + 12).length;
        })()"""), 0)
        find('highlightResults', {'rangeIndex': 5})
        self.assertGreater(page.eval('scrollY'), 1500)
        find('highlightResults', {'rangeIndex': 1})
        self.assertLess(page.eval('scrollY'), 500)

        for text, count in {'two needle': 1, 'needle slotted': 0, 'needle own': 1,
                            'lodz - smorrebrod': 1, "it's": 1}.items():
            with self.subTest(text=text):
                self.assertEqual(find('find', text)['count'], count)
        self.assertEqual(find('find', 'lodz', {'matchDiacritics': True})['count'], 0)
        extension.unload()
        self.browser.close_target(page)

    def test_frame_of_another_add_on(self):
        framed = self.load_extension(
            manifest={'web_accessible_resources': ['frame.html']},
            background=JS('() => browser.test.sendMessage("url", browser.runtime.getURL("frame.html"))'),
            files={'frame.html': '<!DOCTYPE html><p>needle refused</p>'
                                 '<iframe src="http://example.com/framed"></iframe>'})
        framed.startup()
        self.assertEqual(framed.await_message('url'), f'moz-extension://{framed.id}/frame.html')
        # A web page can load only the real web-accessible URL.
        url = f'chrome-extension://{framed.id}/frame.html'
        page = self.open_tab('http://example.com/page')
        page.eval(f"""new Promise(resolve => {{
          const frame = document.createElement('iframe');
          frame.onload = resolve;
          frame.src = {json.dumps(url)};
          document.body.append(frame);
        }})""")
        extension, find = self.finder()
        result = find('find', 'needle', {'includeRangeData': True})
        self.assertEqual([match['framePos'] for match in result['rangeData']], [0, 0, 1])
        self.assertEqual(find('find', 'refused')['count'], 0)
        self.assertEqual(find('find', 'framed')['count'], 1)
        extension.unload()
        framed.unload()
        self.browser.close_target(page)


class FirefoxResponseFilterTest(FirefoxTest):
    """webRequest.filterResponseData() (dubna#66), beyond Firefox's own tests
    (firefox/test_ext_webRequest_filterResponseData.py and others): a page
    and its script rewritten, an add-on that goes in the middle of a response,
    and a body larger than every buffer on its way."""

    hosts = ('example.com',)
    LARGE = bytes(range(251)) * 80000  # 20 MB
    manifest = {'permissions': ['webRequest', 'webRequestBlocking', 'http://example.com/*']}

    @classmethod
    def setUpClass(cls):
        cls.second_part = threading.Event()

        def two_parts(_headers):
            def body():
                yield b'first '
                cls.second_part.wait(30)
                yield b'second'
            return 200, {'Content-Type': 'text/plain'}, body()

        cls.routes = {
            '/': (200, {'Content-Type': 'text/html'}, b'<title>Page</title>'),
            '/article': (200, {'Content-Type': 'text/html', 'Content-Encoding': 'gzip'},
                         gzip.compress(b'<body><p>An old page</p><script src="/article.js">'
                                       b'</script></body>')),
            '/article.js': (200, {'Content-Type': 'text/javascript'},
                            b'document.body.append("An old script")'),
            '/two-parts': two_parts,
            '/large': (200, {'Content-Type': 'application/octet-stream'}, cls.LARGE),
        }
        super().setUpClass()

    def test_rewrites_page_and_script(self):
        extension = self.load_extension(manifest=self.manifest, background=JS("""function () {
            browser.webRequest.onBeforeRequest.addListener(({requestId}) => {
              const filter = browser.webRequest.filterResponseData(requestId);
              const decoder = new TextDecoder();
              let text = "";
              filter.ondata = ({data}) => {
                text += decoder.decode(data, {stream: true});
              };
              filter.onstop = () => {
                filter.write(new TextEncoder().encode(text.replace("old", "entirely new")));
                filter.close();
              };
            }, {urls: ["http://example.com/article*"]}, ["blocking"]);
          }"""))
        extension.startup()
        page = self.open_tab('http://example.com/article')
        self.assertEqual(page.eval('document.body.innerText'),
                         'An entirely new page\n\nAn entirely new script')
        self.browser.close_target(page)
        extension.unload()

    def test_add_on_goes_in_the_middle(self):
        page = self.open_tab('http://example.com/')
        extension = self.load_extension(manifest=self.manifest, background=JS("""function () {
            browser.webRequest.onBeforeRequest.addListener(({requestId}) => {
              const filter = browser.webRequest.filterResponseData(requestId);
              filter.ondata = ({data}) => {
                filter.write(new TextEncoder().encode("filtered "));
                filter.write(data);
                browser.test.sendMessage("data");
              };
            }, {urls: ["http://example.com/two-parts"]}, ["blocking"]);
          }"""))
        extension.startup()
        page.eval("fetch('/two-parts').then(r => r.text()).then(t => { window.result = t; }); 0")
        extension.await_message('data')
        extension.unload()
        self.second_part.set()
        wait_for(lambda: page.eval('window.result'), what='the response to end')
        self.assertEqual(page.eval('window.result'), 'filtered first second')
        self.browser.close_target(page)

    def test_body_that_ends_first(self):
        """The page gets every response's end, also when the filter lets the
        body through and it ends before the browser hears that the response
        has."""
        page = self.open_tab('http://example.com/')
        extension = self.load_extension(manifest=self.manifest, background=JS("""function () {
            browser.webRequest.onBeforeRequest.addListener(({requestId}) => {
              const filter = browser.webRequest.filterResponseData(requestId);
              filter.onstart = () => {
                filter.disconnect();
                browser.test.sendMessage("filtered");
              };
            }, {urls: ["http://example.com/?*"]}, ["blocking"]);
          }"""))
        extension.startup()
        page.eval("""window.ended = 0;
            (async () => {
              for (let i = 0; i < 40; i++) {
                await Promise.all(Array.from({length: 10}, (_, j) =>
                  fetch(`/?${i}-${j}`).then(r => r.text()).then(() => { ended++; })));
              }
            })(); 0""")
        wait_for(lambda: page.eval('ended') == 400, what='every response to end')
        for _ in range(400):
            extension.await_message('filtered')
        self.browser.close_target(page)
        extension.unload()

    def test_large_body(self):
        page = self.open_tab('http://example.com/')
        extension = self.load_extension(manifest=self.manifest, background=JS("""function () {
            browser.webRequest.onBeforeRequest.addListener(({requestId}) => {
              const filter = browser.webRequest.filterResponseData(requestId);
              // Stops reading for a while, so that the buffers fill.
              filter.onstart = () => {
                filter.suspend();
                setTimeout(() => filter.resume(), 1000);
              };
              filter.ondata = ({data}) => filter.write(data);
              filter.onstop = () => filter.close();
            }, {urls: ["http://example.com/large"]}, ["blocking"]);
          }"""))
        extension.startup()
        first_wrong = page.eval("""fetch('/large').then(r => r.arrayBuffer()).then(buffer => {
            const wrong = new Uint8Array(buffer).findIndex((byte, i) => byte != i % 251);
            return [buffer.byteLength, wrong];
        })""")
        self.assertEqual(first_wrong, [len(self.LARGE), -1])
        self.browser.close_target(page)
        extension.unload()


class FirefoxHiddenTabsTest(FirefoxTest):
    """tabs.hide() and tabs.show() (dubna#44): a hidden tab stays open at its
    index, and the tab strip, tab search and the keyboard leave it out."""

    tab_view = 'Tab'
    routes = {f'/{name}': (200, {'Content-Type': 'text/html'},
                           f'<title>{name} page</title>'.encode())
              for name in ('one', 'two', 'three')}

    def setUp(self):
        super().setUp()
        self.pages = {name: self.open_tab(self.server.url(f'/{name}'))
                      for name in ('one', 'two', 'three')}
        self.extension = self.load_extension(
            manifest={'permissions': ['tabs', 'tabHide']}, background='')
        self.extension.startup()

    def tearDown(self):
        self.run_js('''await browser.tabs.remove(
            [ids.one, ids.two, ids.three].filter(id => id !== undefined));''')
        super().tearDown()

    def run_js(self, body):
        """Runs `body` in the add-on's background, with `ids`, the tabs' IDs
        by the name of their page."""
        page = self.browser.extension_background(self.extension.id)
        try:
            return page.eval('''(async () => {
                const ids = Object.fromEntries((await browser.tabs.query({})).map(
                  tab => [new URL(tab.url).pathname.slice(1), tab.id]));
                %s })()''' % body, gesture=False)
        finally:
            page.close()

    def wait_shown(self, count):
        def shown():
            return len([v for v in self.browser.views(self.tab_view) if v.visible])
        wait_for(lambda: shown() == count, what=f'{count} tabs in the strip')

    def wait_active(self, name):
        wait_for(lambda: self.pages[name].eval('document.visibilityState') == 'visible',
                 what=f'the tab {name} in front')

    def test_answers(self):
        result = self.run_js('''
            const error = promise => promise.then(() => null, e => e.message);
            await browser.tabs.update(ids.one, {pinned: true});
            const pinned = await browser.tabs.hide(ids.one);
            await browser.tabs.update(ids.one, {pinned: false});
            const answers = {
              pinned,
              active: await browser.tabs.hide(ids.three),
              none: await browser.tabs.hide([]),
              unknown: await error(browser.tabs.hide([ids.two, 999999])),
              afterUnknown: (await browser.tabs.get(ids.two)).hidden,
              hidden: (await browser.tabs.hide([ids.two, ids.three]))[0] === ids.two,
              again: await browser.tabs.hide(ids.two),
              shown: await browser.tabs.show(ids.two) ?? null,
              afterShow: (await browser.tabs.get(ids.two)).hidden,
            };
            // Pinning or selecting a hidden tab shows it.
            await browser.tabs.hide([ids.one, ids.two]);
            await browser.tabs.update(ids.one, {pinned: true});
            await browser.tabs.update(ids.two, {active: true});
            answers.left = (await browser.tabs.query({hidden: true})).length;
            return answers;''')
        self.assertEqual(result, {
            'pinned': [], 'active': [], 'none': [], 'unknown': 'Invalid tab ID: 999999',
            'afterUnknown': False, 'hidden': True, 'again': [], 'shown': None,
            'afterShow': False, 'left': 0})

    def test_strip_search_and_keys(self):
        self.wait_shown(4)
        index = 'return (await browser.tabs.get(ids.three)).index;'
        before = self.run_js(index)
        self.run_js('await browser.tabs.hide(ids.one);')
        self.wait_shown(3)
        self.assertEqual(self.run_js(index), before, 'the index counts the hidden tab')

        # The strip is: the first tab, two, three.
        self.browser.key('ctrl+2')
        self.wait_active('two')
        self.browser.key('ctrl+3')
        self.wait_active('three')
        self.browser.key('ctrl+Next')  # the first tab
        self.browser.key('ctrl+Next')
        self.wait_active('two')
        self.run_js('await browser.tabs.hide(ids.three);')
        self.wait_shown(2)
        self.browser.key('ctrl+1')
        wait_for(lambda: self.pages['two'].eval('document.visibilityState') == 'hidden',
                 what='the first tab in front')
        self.browser.key('ctrl+9')
        self.wait_active('two')

        self.browser.key('ctrl+shift+a')
        search = self.browser.page('chrome://tab-search.top-chrome')
        text = '''(function text(node) {
            return [...(node?.shadowRoot?.childNodes ?? []), ...(node?.childNodes ?? [])]
              .map(child => child.nodeType === Node.TEXT_NODE ? child.data : text(child)).join(' ');
          })(document.body)'''
        listed = wait_for(lambda: next((t for t in [search.eval(text)] if 'two page' in t), None),
                          what="tab search's list")
        # Not the tabs of other tests under Recently Closed.
        listed = listed.partition('Recently Closed')[0]
        self.assertNotIn('one page', listed)
        self.assertNotIn('three page', listed)
        self.browser.key('Escape')

        self.run_js('await browser.tabs.show([ids.one, ids.three]);')
        self.wait_shown(4)

    def test_group(self):
        """A group's tabs, one hidden and then both."""
        self.run_js('await browser.tabs.group({tabIds: [ids.one, ids.two]});')
        self.wait_shown(4)
        self.run_js('await browser.tabs.hide(ids.one);')
        self.wait_shown(3)
        self.run_js('await browser.tabs.hide(ids.two);')
        self.wait_shown(2)
        self.run_js('await browser.tabs.show([ids.one, ids.two]);')
        self.wait_shown(4)

    def test_closing_the_active_tab_selects_a_visible_one(self):
        self.run_js('''await browser.tabs.update(ids.two, {active: true});
                       await browser.tabs.hide([ids.one, ids.three]);
                       await browser.tabs.remove(ids.two);''')
        self.wait_shown(1)
        self.assertEqual(self.run_js('''
            return (await browser.tabs.query({})).map(tab => [tab.active, tab.hidden]);'''),
            [[True, False], [False, True], [False, True]])

    def test_closing_the_last_visible_tab_closes_the_window(self):
        # A second window with the tabs one and two, and one hidden.
        self.run_js('''
            const {id} = await browser.windows.create({tabId: ids.two});
            await browser.tabs.move(ids.one, {windowId: id, index: -1});
            await browser.tabs.update(ids.two, {active: true});
            await browser.tabs.hide(ids.one);''')
        self.wait_shown(3)
        self.run_js('await browser.tabs.remove(ids.two);')
        wait_for(lambda: self.run_js('return (await browser.windows.getAll()).length;') == 1,
                 what='the window to close')
        self.assertEqual(self.run_js('return "one" in ids;'), False)

    def test_moving_the_last_visible_tab_closes_the_window(self):
        # As above, and the visible tab goes to the first window.
        self.run_js('''
            const {id} = await browser.windows.create({tabId: ids.two});
            await browser.tabs.move(ids.one, {windowId: id, index: -1});
            await browser.tabs.update(ids.two, {active: true});
            await browser.tabs.hide(ids.one);''')
        self.wait_shown(3)
        self.run_js('const {windowId} = await browser.tabs.get(ids.three);'
                    'await browser.tabs.move(ids.two, {windowId, index: -1});')
        wait_for(lambda: self.run_js('return (await browser.windows.getAll()).length;') == 1,
                 what='the window to close')
        self.assertEqual(self.run_js('return ["one" in ids, "two" in ids];'), [False, True])

    def test_split_view(self):
        """The half beside the active tab leaves the split view and hides, and
        a split view in the background hides whole."""
        split = '''
            return (await Promise.all([ids.one, ids.two].map(id => browser.tabs.get(id))))
              .map(tab => [tab.hidden, tab.splitViewId !== browser.tabs.SPLIT_VIEW_ID_NONE]);'''
        self.run_js('await browser.tabs.createSplit([ids.one, ids.two]);'
                    'await browser.tabs.update(ids.two, {active: true});')
        self.assertEqual(self.run_js(split), [[False, True], [False, True]])
        self.assertTrue(self.run_js(
            'return (await browser.tabs.hide([ids.one, ids.two])).join() === `${ids.one}`;'))
        self.assertEqual(self.run_js(split), [[True, False], [False, False]])
        self.wait_shown(3)
        self.wait_active('two')

        self.run_js('await browser.tabs.show(ids.one);'
                    'await browser.tabs.createSplit([ids.one, ids.two]);'
                    'await browser.tabs.update(ids.three, {active: true});')
        self.assertTrue(self.run_js('''
            const both = [ids.one, ids.two];
            return (await browser.tabs.hide([...both, ids.one])).join() === both.join();'''))
        self.assertEqual(self.run_js(split), [[True, True], [True, True]])
        self.wait_split(shown=False)

        # One half takes the other along.
        self.run_js('await browser.tabs.show([ids.one, ids.two]);')
        self.wait_split(shown=True)
        self.assertTrue(self.run_js(
            'return (await browser.tabs.hide(ids.two)).join() === `${ids.two}`;'))
        self.assertEqual(self.run_js(split), [[True, True], [True, True]])
        self.wait_split(shown=False)

    def wait_split(self, shown):
        self.wait_shown(4 if shown else 2)


class FirefoxHiddenTabsVerticalTest(FirefoxHiddenTabsTest):
    """The same with vertical tabs."""

    prefs = {'helium': {'browser': {'layout': 2}}}
    tab_view = 'TabView'

    def wait_split(self, shown):
        # The split view has a view of its own, whose tabs stay visible in it.
        wait_for(lambda: [v.visible for v in self.browser.views('SplitTabView')] == [shown],
                 what='the split view to show' if shown else 'the split view to hide')


class FirefoxSidebarOpenTest(FirefoxTest):
    """An add-on's sidebar opens when the add-on installs, and an update
    leaves it open or closed."""

    images = {'icon.svg': (0, 128, 0)}

    def load(self, version):
        return self.load_extension(
            manifest={
                'version': version,
                'browser_specific_settings': {'gecko': {'id': 'sidebar-open@oganesson.test'}},
                'sidebar_action': {'default_panel': 'panel.html', 'default_icon': 'icon.svg'},
            },
            background='',
            files={'panel.html': '<!doctype html><p>The sidebar panel</p>',
                   'icon.svg': svg(self.images['icon.svg'])})

    def test_opens_at_install_without_the_focus(self):
        tab = self.open_tab('about:blank')
        wait_for(lambda: tab.eval('document.hasFocus()'), what='the tab to have the focus')
        extension = self.load('1')
        extension.startup()
        head.wait_sidebar(self, extension)
        # The header shows the SVG default_icon.
        wait_for(lambda: head.sidebar_state(self, self.images)['icon'] == 'icon.svg',
                 interval=0.2, what="the sidebar's icon")
        self.assertTrue(tab.eval('document.hasFocus()'))
        extension.unload()
        self.browser.close_target(tab)

    def test_update_leaves_the_sidebar_as_it_is(self):
        extension = self.load('1')
        extension.startup()
        head.wait_sidebar(self, extension)
        updated = self.load('2')
        updated.startup()
        head.wait_sidebar(self, updated)

        head.hide_sidebar(self)
        updated = self.load('3')
        updated.startup()
        # A sidebar that opened by mistake would take a moment.
        time.sleep(1)
        self.assertFalse(head.sidebar_is_open(self))
        updated.unload()

    def test_start_with_load_extension(self):
        """Each browser start installs the add-ons of --load-extension anew,
        which opens no sidebar."""
        extension = self.load_extension(
            use_addon_manager='permanent',  # Loads it with --load-extension.
            manifest={'sidebar_action': {'default_panel': 'panel.html'}},
            background='',
            files={'panel.html': '<!doctype html><p>The sidebar panel</p>'})
        extension.startup()
        self.browser.extension_background(extension.id).close()
        time.sleep(1)
        self.assertFalse(head.sidebar_is_open(self))
        extension.unload()

    def test_shortcut_toggles_the_sidebar(self):
        """_execute_sidebar_action opens and closes the sidebar, also when the
        sidebar has the focus, and sends no commands.onCommand."""
        extension = self.load_extension(
            manifest={
                'commands': {
                    '_execute_sidebar_action': {'suggested_key': {'default': 'Alt+Shift+J'}},
                },
                'sidebar_action': {'default_panel': 'panel.html', 'open_at_install': False},
            },
            background=JS('''() => {
                browser.commands.onCommand.addListener(
                    name => browser.test.fail(`onCommand got ${name}`));
            }'''),
            files={'panel.html': '<!doctype html><p>The sidebar panel</p>'})
        extension.startup()
        for _ in range(2):
            self.browser.key('alt+shift+j')
            # A key press while the panel still slides in goes unheard.
            self.browser.wait_settled(lambda: head.sidebar_header(self), what='the sidebar')
            self.browser.key('alt+shift+j')
            wait_for(lambda: not head.sidebar_is_open(self), what='the sidebar to close')
        extension.unload()


class FirefoxTabSearchMenuTest(FirefoxTest):
    """The tab strip's menu on a tab's row in Tab Search (zakius/oganesson#148),
    for a background tab and one of another window: the add-on's `tab` item
    and the menu's own commands get the row's tab."""

    routes = {f'/{name}': (200, {'Content-Type': 'text/html'},
                           f'<title>{name} page</title>'.encode())
              for name in ('one', 'two', 'three')}

    def test_menu(self):
        urls = {name: self.server.url(f'/{name}') for name in ('one', 'two', 'three')}
        for url in urls.values():
            self.open_tab(url)
        extension = self.load_extension(
            manifest={'permissions': ['menus', 'tabs']}, background=JS('''function background() {
              browser.menus.create({id: "item", title: "Row item", contexts: ["tab"]});
              browser.menus.onShown.addListener(
                (info, tab) => browser.test.sendMessage("shown", [info.contexts, tab.url]));
              browser.menus.onHidden.addListener(() => browser.test.sendMessage("hidden"));
              browser.menus.onClicked.addListener(
                (info, tab) => browser.test.sendMessage("clicked", [info.menuItemId, tab.url]));
              browser.test.onMessage.addListener(async url => {
                const [tab] = (await browser.tabs.query({})).filter(tab => tab.url === url);
                await browser.windows.create({tabId: tab.id});
                browser.test.sendMessage("moved");
              });
              browser.test.sendMessage("ready");
            }'''))
        extension.startup()
        extension.await_message('ready')
        extension.send_message(urls['two'])
        extension.await_message('moved')

        for name in ('one', 'two'):
            menu = head.open_tab_search_context_menu(self, urls[name])
            self.assertEqual(extension.await_message('shown'), [['tab'], urls[name]])
            self.browser.click_view(menu.by_label('Row item')[0])
            self.assertEqual(extension.await_message('clicked'), ['item', urls[name]])
            extension.await_message('hidden')
            head.close_tab_search(self)

        # A command of the menu's own, on a tab that isn't its window's active one.
        menu = head.open_tab_search_context_menu(self, urls['one'])
        extension.await_message('shown')
        self.browser.click_view(menu.by_label('Close')[0])
        extension.await_message('hidden')
        wait_for(lambda: all(target['url'] != urls['one'] for target in self.browser.targets()),
                 what="the row's tab to close")
        head.close_tab_search(self)
        extension.unload()


THEME_ICONS_XPI = 'theme-icons@oganesson.test'
THEME_ICONS_DARK = (0, 0, 192)
THEME_ICONS_LIGHT = (200, 100, 0)


def theme_icons_xpi():
    """A .xpi whose theme_icons are a PNG for dark text and an SVG for light
    text."""
    files = {
        'manifest.json': json.dumps({
            'manifest_version': 2,
            'name': 'Firefox theme_icons test add-on',
            'version': '1',
            'browser_specific_settings': {'gecko': {'id': THEME_ICONS_XPI}},
            'browser_action': {
                'default_title': 'Theme icons',
                'theme_icons': [{'dark': 'dark.png', 'light': 'light.svg', 'size': 16},
                                {'dark': 'dark.png', 'light': 'light.svg', 'size': 32}],
            },
        }),
        'dark.png': colour_png(THEME_ICONS_DARK),
        'light.svg': svg(THEME_ICONS_LIGHT),
    }
    return zipped(amo_signed(files, THEME_ICONS_XPI))


class FirefoxThemeIconsTest(BrowserTest):
    """The toolbar button of an installed .xpi with theme_icons shows the icon
    named after the toolbar's text: the dark one on the light toolbar, and the
    light one, an SVG, once a theme gives the toolbar light text. The
    Extensions menu, which stays light, keeps the dark one."""
    prefs = {**DEVELOPER_MODE, 'browser': {'theme': {'color_scheme2': 1}}}  # Light.

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-firefox-theme-icons-'))
        for name, text in THEME_UPDATE_ADD_ON.items():
            (cls.folder / name).write_text(text)
        cls.browser_args = (f'--load-extension={cls.folder}', signature_root_arg())
        cls.server = Server({
            '/': (200, {'Content-Type': 'text/html'}, b'<p>add-ons</p>'),
            '/theme-icons.xpi': (200, {'Content-Type': 'application/x-xpinstall'},
                                 theme_icons_xpi()),
        })
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.server.stop()
        shutil.rmtree(cls.folder)

    icon_color = FirefoxXpiSvgIconsTest.icon_color
    page_icon_color = FirefoxXpiSvgIconsTest.page_icon_color

    def test_theme_icons(self):
        self.browser.download(self.server.url('/'), '/theme-icons.xpi')
        self.browser.accept_install_prompt()
        self.page_icon_color(gecko_extension_id(THEME_ICONS_XPI))  # Waits for the add-on.
        self.icon_color(THEME_ICONS_XPI, 'Theme icons', THEME_ICONS_DARK)

        background = self.browser.extension_background(extension_id(self.folder))
        try:
            wait_for(lambda: background.eval('self.started === true'), what='the background script')
            background.eval("browser.theme.update({colors: {frame: '#101010', toolbar: '#202020',"
                            " tab_background_text: '#ffffff'}})")
            self.icon_color(THEME_ICONS_XPI, 'Theme icons', THEME_ICONS_LIGHT)

            self.browser.click_view(self.browser.wait_view('ExtensionsToolbarButton'))
            row = self.browser.wait_view('ExtensionsMenuButton',
                                         Text='Firefox theme_icons test add-on')
            icon = head.check_image(self, row)
            wait_for(lambda: near(self.browser.pixel(*icon.center), THEME_ICONS_DARK),
                     what="the menu's dark icon")
            self.browser.key('Escape')

            background.eval('browser.theme.reset()')
            self.icon_color(THEME_ICONS_XPI, 'Theme icons', THEME_ICONS_DARK)
        finally:
            background.close()



class FirefoxWebPopupTest(FirefoxTest):
    """A web page as a Firefox add-on's popup (zakius/dubna#242): it loads as in
    a tab, without anything of the add-on's."""

    # A page of localhost is a secure context, which mediaDevices needs.
    hosts = ('localhost', 'example.com')
    routes = {path: (200, {'Content-Type': 'text/html'},
                     f'<!DOCTYPE html><title>{path}</title><p>{"word " * 100}'.encode())
              for path in ('/popup', '/other')}
    browser_args = ('--use-fake-device-for-media-stream',)
    PAGE = 'http://localhost/popup'
    MANIFEST = {'browser_action': {'default_area': 'navbar'}}

    def load_add_on(self, manifest=None, **options):
        extension = self.load_extension(manifest={**self.MANIFEST, **(manifest or {})}, background=JS(
            """function () {
              browser.test.onMessage.addListener(async details => {
                const answer = await browser.browserAction.setPopup(details).then(
                  () => browser.browserAction.getPopup({}), error => error.message);
                browser.test.sendMessage("answer", answer);
              });
            }"""), **options)
        extension.startup()
        head.pin_to_toolbar(self, extension, True)
        return extension

    def set_popup(self, extension, popup):
        extension.send_message({'popup': popup})
        return extension.await_message('answer')

    def click(self, url=PAGE):
        """The popup at `url` that a click on the add-on's button opens."""
        before = {target['id'] for target in self.browser.targets()}
        self.browser.click_view(head.action_button(self))
        page = Page(wait_for(lambda: next((t for t in self.browser.targets()
                                           if t['id'] not in before and t['url'] == url), None),
                             what=f'the popup at {url}'))
        page.wait_loaded('the popup', gesture=False)
        self.browser.wait_view('ExtensionPopup')
        return page

    def wait_closed(self):
        wait_for(lambda: not any(view.visible for view in self.browser.views('ExtensionPopup')),
                 what='the popup to close')

    def test_web_page(self):
        extension = self.load_add_on()
        self.assertEqual(self.set_popup(extension, self.PAGE), self.PAGE)
        page = self.click()

        # Firefox's width, as an add-on's own page has it: the text wraps at
        # the popup's largest width, not at its longest word.
        wait_for(lambda: page.eval('innerWidth', gesture=False) > 600, what="Firefox's width")
        self.assertFalse(page.eval('!!globalThis.chrome?.runtime?.id || !!globalThis.browser?.runtime?.id',
                                   gesture=False))
        # Refused, not asked for in the add-on's name.
        self.assertEqual(page.eval("""navigator.mediaDevices.getUserMedia({audio: true})
            .then(() => 'allowed', error => error.name)""", gesture=False), 'NotAllowedError')

        # A window opens only from a gesture.
        tabs = len(self.browser.targets())
        page.eval("void open('/other')", gesture=False)
        time.sleep(1)
        self.assertEqual(len(self.browser.targets()), tabs)

        # The page may go to another site.
        page.eval("void (location.href = 'http://example.com/other')", gesture=False)
        wait_for(lambda: any(t['id'] == page.id and t['url'] == 'http://example.com/other'
                             for t in self.browser.targets()), what='the other site in the popup')
        page.wait_loaded('the other site', gesture=False)

        # Its crash closes the popup alone.
        page.call('Page.navigate', url='chrome://crash')
        self.wait_closed()
        self.browser.new_fatal_lines()
        page.close()
        self.assertEqual(self.set_popup(extension, ''), '')
        extension.unload()

    def test_window_from_a_click(self):
        extension = self.load_add_on()
        self.set_popup(extension, self.PAGE)
        page = self.click()
        # The new tab closes the popup, often before it answers.
        with contextlib.suppress(ConnectionError):
            page.eval("void open('/other')")
        wait_for(lambda: any(t['url'] == 'http://localhost/other' for t in self.browser.targets()),
                 what='the new tab')
        page.close()
        extension.unload()

    def test_default_popup(self):
        extension = self.load_add_on({'browser_action': {**self.MANIFEST['browser_action'],
                                                         'default_popup': self.PAGE}})
        self.assertEqual(self.browser.install_warnings(extension.id), [])
        self.click().close()
        self.browser.key('Escape')
        self.wait_closed()
        extension.unload()

    def test_private_window(self):
        """The popup has the private window's cookies, not the normal ones."""
        tab = self.open_tab(self.PAGE)
        tab.eval("document.cookie = 'window=normal'")
        extension = self.load_add_on(incognito_override='spanning')
        self.set_popup(extension, self.PAGE)
        private = head.open_private_window(self)
        page = self.click()
        self.assertEqual(page.eval('document.cookie', gesture=False), '')
        page.close()
        head.close_window(self, head.window_of(self, private))
        extension.unload()

    def test_refused(self):
        extension = self.load_add_on()
        for popup in ('about:addons', 'chrome://settings/', 'file:///etc/passwd', 'data:text/html,x',
                      'javascript:1', 'view-source:http://localhost/popup'):
            with self.subTest(popup=popup):
                self.assertEqual(self.set_popup(extension, popup), f'Access denied for URL {popup}')
        extension.unload()


class FirefoxBrowserObjectTest(FirefoxTest):
    """browser's and chrome's API objects (dubna#115): two in the pages of a
    Manifest V2 add-on, as in Firefox, so a function that the add-on sets on
    one can call the other's."""

    hosts = ('example.com',)
    routes = {'/page': (200, {'Content-Type': 'text/html'}, b'<title>page</title>')}

    def test_replaced_functions(self):
        extension = self.load_extension(
            manifest={'permissions': ['cookies', 'storage']},
            background=JS("""async function background() {
              // Cookie Manager's, set before browser.cookies is first read.
              chrome.cookies.getAllCookieStores = callback => {
                browser.cookies.getAllCookieStores().then(callback);
              };
              const stores = await new Promise(done => chrome.cookies.getAllCookieStores(done));
              browser.test.assertEq("firefox-default", stores[0].id, "the cookie stores");

              // The other way round, and in an object of an API's object.
              browser.storage.local.get = key =>
                new Promise(done => chrome.storage.local.get(key, done));
              await browser.storage.local.set({key: "value"});
              const {key} = await browser.storage.local.get("key");
              browser.test.assertEq("value", key, "the stored value");

              // An event's function.
              browser.runtime.onMessage.addListener = listener =>
                chrome.runtime.onMessage.addListener(listener);
              const listener = () => {};
              browser.runtime.onMessage.addListener(listener);
              browser.test.assertTrue(browser.runtime.onMessage.hasListener(listener),
                                      "the listener was added");
              browser.test.notifyPass("replaced");
            }"""))
        extension.startup()
        extension.await_finish('replaced')
        extension.unload()

    def test_shared_state(self):
        extension = self.load_extension(
            manifest={'permissions': ['tabs', 'storage', 'webRequest', 'http://example.com/*']},
            background=JS("""async function background() {
              const at = (root, path) => path.split(".").reduce((o, name) => o[name], root);
              for (const [path, ...args] of [
                ["tabs.onUpdated"],
                ["storage.local.onChanged"],
                ["webRequest.onCompleted", {urls: ["http://example.com/*"]}],
              ]) {
                for (const [first, second] of [[browser, chrome], [chrome, browser]]) {
                  const listener = () => {};
                  at(first, path).addListener(listener, ...args);
                  browser.test.assertTrue(at(second, path).hasListener(listener), `${path} has it`);
                  at(second, path).removeListener(listener);
                  browser.test.assertFalse(at(first, path).hasListener(listener), `${path} lost it`);
                }
                browser.test.assertFalse(at(browser, path) === at(chrome, path), `${path} is two`);
              }

              // A listener added under both names runs once.
              const keys = [];
              await new Promise(done => {
                const listener = changes => {
                  keys.push(...Object.keys(changes));
                  if (changes.last) {
                    done();
                  }
                };
                browser.storage.onChanged.addListener(listener);
                chrome.storage.onChanged.addListener(listener);
                chrome.storage.local.set({first: 1}, () => browser.storage.local.set({last: 1}));
              });
              browser.test.assertDeepEq(["first", "last"], keys, "the changes");

              const [message, same] = await new Promise(done => chrome.tabs.get(999999, () => done(
                [browser.runtime.lastError?.message,
                 browser.runtime.lastError === chrome.runtime.lastError])));
              browser.test.assertTrue(!!message && same, "lastError in both");
              // This runs in a microtask of the callback, which still has it.
              await new Promise(done => setTimeout(done));
              browser.test.assertEq(null, browser.runtime.lastError, "lastError after the callback");
              browser.test.notifyPass("shared");
            }"""))
        extension.startup()
        extension.await_finish('shared')
        extension.unload()

    def test_one_object(self):
        """Manifest V3 and content scripts, where Firefox has one object."""
        report = 'browser.test.sendMessage(%s, browser.runtime === chrome.runtime);'
        extension = self.load_extension(
            manifest={'manifest_version': 3},
            background=JS('function background() { %s }' % (report % '"background"')))
        extension.startup()
        self.assertTrue(extension.await_message('background'))
        extension.unload()

        extension = self.load_extension(
            manifest={'content_scripts': [{'matches': ['http://example.com/*'],
                                           'js': ['content.js']}]},
            files={'content.js': report % '"content"'})
        extension.startup()
        page = self.open_tab('http://example.com/page')
        self.assertTrue(extension.await_message('content'))
        self.browser.close_target(page)
        extension.unload()


class FirefoxRedeclaredTopTest(FirefoxTest):
    """A content script that declares `top` or another name of the window's own
    at its top level (dubna#102), as Save Screenshot's does: in Firefox its
    global is a sandbox, where such a name is free."""

    # Runtime.exceptionThrown includes every extension in the tab. Open it
    # after uBlock's first reload so its old content script isn't invalidated.
    wait_ubo = True
    hosts = ('example.com',)
    routes = {'/page': (200, {'Content-Type': 'text/html'}, b'<title>page</title>')}

    def test_content_script(self):
        extension = self.load_extension(
            manifest={'content_scripts': [{'matches': ['http://example.com/*'],
                                           'js': ['first.js', 'strict.js', 'last.js',
                                                  'throws.js']}]},
            files={
                'first.js': """let left, top, width, height = 0;
                    var shared = "a var";
                    var runs = (window.runs || 0) + 1;
                    function read() { return [typeof top, height]; }
                    top = 5;
                    const location = "mine";
                    browser.test.sendMessage("first", [top, location, read()]);""",
                'strict.js': """// A comment before the directive.
                    "use strict";
                    const document = "mine";
                    browser.test.sendMessage("strict",
                        [document, (function() { return this === undefined; })()]);""",
                'last.js': """browser.test.sendMessage("last",
                    [shared, runs, read(), top === window.top, document.title, location.pathname]);
                    // The end""",
                'throws.js': 'throw new Error("own error");',
            })
        extension.startup()
        page = self.open_tab('http://example.com/page')
        self.assertEqual(extension.await_message('first'), [5, 'mine', ['number', 0]])
        self.assertEqual(extension.await_message('strict'), ['mine', True])
        # The first script's `top` and `location` are there for the next ones.
        self.assertEqual(extension.await_message('last'),
                         ['a var', 1, ['number', 0], False, None, None])

        # Only the script's own error is reported, and once.
        page.call('Runtime.enable')
        errors = wait_for(lambda: page.eval('1') and [
            event['params']['exceptionDetails'].get('exception', {}).get('description', '')
            for event in page.events if event.get('method') == 'Runtime.exceptionThrown'],
            what="the script's own error")
        self.assertEqual([error.splitlines()[0] for error in errors], ['Error: own error'])
        self.browser.close_target(page)
        extension.unload()

    def test_execute_script(self):
        """The result of a script that runs again, and a script's own error,
        which must not run it again."""
        extension = self.load_extension(
            manifest={'permissions': ['tabs', 'http://example.com/*']},
            background=JS("""async function background() {
              const loaded = new Promise(done => browser.tabs.onUpdated.addListener((id, info, tab) => {
                if (info.status === "complete" && tab.url === "http://example.com/page") {
                  done(id);
                }
              }));
              browser.tabs.create({url: "http://example.com/page"});
              const id = await loaded;
              const run = code => browser.tabs.executeScript(id, {code});
              browser.test.assertDeepEq([7], await run("let top = 7; top"), "the result");
              await run("var count = (window.count || 0) + 1; throw new Error('own error');")
                .catch(() => {});
              browser.test.assertDeepEq([1], await run("count"), "the script that threw ran once");
              // No result is undefined, and only null is null (dubna#545).
              const kinds = async code => (await run(code)).map(
                result => result === undefined ? "undefined" : JSON.stringify(result));
              browser.test.assertDeepEq(["undefined"], await kinds("undefined"), "undefined");
              browser.test.assertDeepEq(["undefined"], await kinds("var unused = 1;"), "no result");
              browser.test.assertDeepEq(["null"], await kinds("null"), "null");
              browser.test.assertDeepEq(['{"a":null}'], await kinds("({a: null, b: undefined})"),
                                        "inside an object");
              await browser.tabs.remove(id);
              browser.test.notifyPass("executed");
            }"""))
        extension.startup()
        extension.await_finish('executed')
        extension.unload()


class FirefoxDnsTest(FirefoxTest):
    """Firefox's dns.resolve() (dubna#249): an address, the errors by Firefox's
    names, and no lookup for a name that a SOCKS 5 proxy resolves itself, while
    a SOCKS 4 proxy leaves it to this computer. An address needs no lookup."""

    host_rules = ('MAP dns.test 192.0.2.7', 'MAP * ~NOTFOUND', 'EXCLUDE 192.0.2.8')

    def test_resolve(self):
        extension = self.load_extension(
            incognito_override='spanning',
            manifest={'permissions': ['dns', 'proxy']},
            background=JS("""function background() {
              const resolve = async (...args) => {
                try {
                  return await browser.dns.resolve(...args);
                } catch (error) {
                  return error.message;
                }
              };
              const proxy = (socks, socksVersion) => browser.proxy.settings.set(
                {value: {proxyType: "manual", socks, socksVersion}});
              (async () => {
                const result = {
                  name: await resolve("dns.test"),
                  flags: await resolve("dns.test", [
                    "allow_name_collisions", "bypass_cache", "disable_ipv6", "disable_trr",
                    "priority_low", "priority_medium", "speculate"]),
                  unknown: await resolve("unknown.test"),
                  offline: await resolve("unknown.test", ["offline"]),
                };
                await proxy("127.0.0.1:1", 4);
                result.socks4 = await resolve("dns.test");
                await proxy("127.0.0.1:1", 5);
                result.socks5 = await resolve("dns.test");
                result.address = await resolve("192.0.2.8", ["canonical_name"]);
                await browser.proxy.settings.clear({});
                browser.test.sendMessage("result", result);
              })();
            }"""))
        extension.startup()
        record = {'addresses': ['192.0.2.7'], 'isTRR': False}
        self.assertEqual(extension.await_message('result'), {
            'name': record,
            'flags': record,
            'unknown': 'NS_ERROR_UNKNOWN_HOST',
            'offline': 'NS_ERROR_OFFLINE',
            'socks4': record,
            'socks5': 'NS_ERROR_UNKNOWN_PROXY_HOST',
            'address': {'addresses': ['192.0.2.8'], 'canonicalName': '192.0.2.8', 'isTRR': False},
        })
        extension.unload()


class FirefoxDohSettingsTest(FirefoxTest):
    """Firefox's dns.dohSettings (dubna#249), where Firefox's own test doesn't
    look: a cached address keeps isTRR, a config without a server gets one,
    set() wins over what the user changed after the last one, excludedDomains
    takes effect at once, clear() gives the
    user the latest of their own values back, and only a set() of an add-on that
    controls the setting changes anything."""

    # The DoH server has a certificate of its own.
    browser_args = (*FirefoxTest.browser_args, '--ignore-certificate-errors')

    def secure_dns(self):
        return [head_containers.get_pref(self, f'dns_over_https.{name}')
                for name in ('mode', 'templates')]

    def load(self, gecko_id):
        extension = self.load_extension(
            incognito_override='spanning',
            manifest={'permissions': ['dns', 'proxy'],
                      'browser_specific_settings': {'gecko': {'id': gecko_id}}},
            background=JS("""function background() {
              const {dohSettings} = browser.dns;
              const steps = {
                get: () => dohSettings.get({}),
                set: value => dohSettings.set({value}),
                clear: () => dohSettings.clear({}),
                resolve: hostname => browser.dns.resolve(hostname),
              };
              browser.test.onMessage.addListener(
                async (step, arg) => browser.test.sendMessage(step, await steps[step](arg)));
            }"""))
        extension.startup()

        def run(step, *args):
            extension.send_message(step, *args)
            return extension.await_message(step)
        return extension, run

    def test_lookup(self):
        server = DohServer('doh.test')
        try:
            server.register_doh_answers('name.test', 'A', {
                'answers': [{'ttl': 300, 'data': '192.0.2.9'}]})
            extension, run = self.load('doh-lookup@oganesson.test')
            self.assertIs(run('set', {
                'mode': 'doh-only', 'url': f'https://doh.test:{server.port()}/dns-query',
                'bootstrapAddress': '127.0.0.1'}), True)
            record = {'addresses': ['192.0.2.9'], 'isTRR': True}
            self.assertEqual(run('resolve', 'name.test'), record)
            self.assertEqual(run('resolve', 'name.test'), record)
            self.assertEqual(server.request_count('name.test', 'A'), 1, 'the second is cached')
            extension.unload()
        finally:
            server.stop()

    def test_excluded_domains(self):
        """A name of an excluded domain, as the domain itself: cached answers
        don't outlive a change of the list, and the list ends when the user
        changes secure DNS."""
        name = 'sub.localhost.localdomain'  # The system knows it without a network.
        server = DohServer('doh.test')
        before = self.secure_dns()
        try:
            server.register_doh_answers(name, 'A', {
                'answers': [{'ttl': 300, 'data': '192.0.2.9'}]})
            config = {'mode': 'doh-only', 'bootstrapAddress': '127.0.0.1',
                      'url': f'https://doh.test:{server.port()}/dns-query'}
            extension, run = self.load('doh-excluded@oganesson.test')
            by_server = {'addresses': ['192.0.2.9'], 'isTRR': True}

            run('set', config)
            self.assertEqual(run('resolve', name), by_server)
            run('set', {**config, 'excludedDomains': ['LocalDomain']})
            by_system = run('resolve', name)
            self.assertIs(by_system['isTRR'], False)
            self.assertIn('127.0.0.1', by_system['addresses'])
            run('set', {**config, 'excludedDomains': [name]})
            self.assertEqual(run('resolve', name), by_system)
            run('set', {**config, 'excludedDomains': ['host.localdomain']})
            self.assertEqual(run('resolve', name), by_server)
            run('set', {**config, 'excludedDomains': [name]})
            self.assertEqual(run('resolve', name.upper()), by_system)

            # Another path: the user's own server.
            templates = self.secure_dns()[1].replace('/dns-query', '/user')
            head_containers.set_pref(self, 'dns_over_https.templates', templates)
            wait_for(lambda: run('resolve', name) == by_server, what='the server to resolve it')
            extension.unload()
        finally:
            server.stop()
            head_containers.set_pref(self, 'dns_over_https.templates', before[1])
            head_containers.set_pref(self, 'dns_over_https.mode', before[0])

    def test_control(self):
        before = self.secure_dns()
        first, run = self.load('doh-first@oganesson.test')
        self.assertIs(run('set', {'mode': 'doh-first'}), True)
        mode, templates = self.secure_dns()
        self.assertEqual(mode, 'automatic')
        self.assertTrue(templates.startswith('https://'), templates)
        self.assertEqual(run('get')['value'], {
            'mode': 'doh-first', 'url': '', 'bootstrapAddress': '', 'excludedDomains': []})

        head_containers.set_pref(self, 'dns_over_https.templates', 'https://user.test/dns')
        head_containers.set_pref(self, 'dns_over_https.mode', 'secure')
        self.assertEqual(run('get'), {
            'levelOfControl': 'controlled_by_this_extension',
            'value': {'mode': 'doh-only', 'url': 'https://user.test/dns',
                      'bootstrapAddress': '', 'excludedDomains': []}})

        second, run_second = self.load('doh-second@oganesson.test')
        self.assertIs(run_second('set', {'mode': 'off'}), True)
        self.assertEqual(self.secure_dns(), ['off', ''])
        self.assertIs(run('set', {'mode': 'doh-first', 'url': 'https://first.test/dns'}), False)
        self.assertEqual(self.secure_dns(), ['off', ''])
        self.assertIs(run_second('clear'), True)
        self.assertEqual(self.secure_dns(), ['automatic', 'https://first.test/dns'])
        self.assertIs(run('clear'), True)
        self.assertEqual(self.secure_dns(), ['secure', 'https://user.test/dns'])

        head_containers.set_pref(self, 'dns_over_https.templates', before[1])
        head_containers.set_pref(self, 'dns_over_https.mode', before[0])
        first.unload()
        second.unload()


class FirefoxNavigatorTest(FirefoxTest):
    """An add-on's own pages and workers (dubna#89) and its content scripts and
    user scripts (dubna#582) see Firefox's navigator. Web pages, also one in a
    frame of the add-on's page, and every request's User-Agent header keep
    Chromium's."""

    hosts = ('example.com',)
    routes = {
        '/page': (200, {'Content-Type': 'text/html'}, b'<!doctype html><title>Page</title>'),
        '/scripts': (200, {'Content-Type': 'text/html'},
                     b'<!doctype html><iframe src="/page"></iframe>'),
        '/from-script': (200, {'Content-Type': 'text/plain'}, b'script'),
        '/frame': (200, {'Content-Type': 'text/html'},
                   b'<script>parent.postMessage(navigator.userAgent, "*")</script>'),
        '/from-page': (200, {'Content-Type': 'text/plain'}, b'page'),
        '/from-worker': (200, {'Content-Type': 'text/plain'}, b'worker'),
    }

    def test_navigator(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['http://example.com/*'],
            },
            background=JS("""async function background() {
              const describe = ({userAgent, appVersion, vendor, productSub, oscpu, buildID}) =>
                ({userAgent, appVersion, vendor, productSub, oscpu, buildID});
              const blank = document.createElement("iframe");
              document.body.append(blank);
              const web = document.createElement("iframe");
              const inFrame = new Promise(resolve => {
                addEventListener("message", event => resolve(event.data), {once: true});
              });
              web.src = "http://example.com/frame";
              document.body.append(web);
              const inWorker = await new Promise(resolve => {
                new Worker("worker.js").onmessage = event => resolve(event.data);
              });
              await fetch("http://example.com/from-page");
              browser.test.sendMessage("navigators", {
                page: describe(navigator),
                blank: describe(blank.contentWindow.navigator),
                data: ["userAgentData" in navigator,
                       "userAgentData" in blank.contentWindow.navigator],
                worker: inWorker,
                frame: await inFrame,
              });
            }"""),
            files={
                'worker.js': """(async () => {
                  // Only the request's header counts, not its answer.
                  await fetch("http://example.com/from-worker").catch(() => {});
                  postMessage([navigator.userAgent, navigator.appVersion,
                               "userAgentData" in navigator]);
                })();""",
            })
        extension.startup()
        found = extension.await_message('navigators')
        page = found['page']
        self.assertRegex(page['userAgent'],
                         r'^Mozilla/5\.0 \([^)]*; rv:(\d+)\.0\) Gecko/20100101 Firefox/\1\.0$')
        self.assertRegex(page['appVersion'], r'^5\.0 \(\w+\)$')
        self.assertIn(page['oscpu'], page['userAgent'])
        self.assertEqual((page['vendor'], page['productSub'], page['buildID']),
                         ('', '20100101', '20181001000000'))
        self.assertEqual(found['blank'], page)
        self.assertEqual(found['data'], [False, False])
        self.assertEqual(found['worker'], [page['userAgent'], page['appVersion'], False])

        tab = self.open_tab('http://example.com/page')
        chromium = tab.eval('navigator.userAgent')
        self.assertIn(' Chrome/', chromium)
        self.assertEqual(found['frame'], chromium)
        for path in ('/page', '/frame', '/from-page', '/from-worker'):
            self.assertEqual(self.server.headers[path]['User-Agent'], chromium, path)
        self.browser.close_target(tab)
        extension.unload()

    def test_scripts(self):
        """A content script and a user script have the navigator of their
        add-on's own pages, before and after the page runs, and the page's
        stays Chromium's."""
        script = r"""
          const describe = navigator => [
            ...["userAgent", "appVersion", "vendor", "productSub", "oscpu", "buildID", "platform"]
                .map(name => navigator[name]), "userAgentData" in navigator];
          const found = {
            global: describe(navigator), window: describe(window.navigator),
            kept: navigator === window.navigator && navigator instanceof Navigator,
            keys: JSON.stringify(Object.keys(Object.getOwnPropertyDescriptors(Navigator.prototype))
                .filter(name => ["oscpu", "buildID", "userAgentData"].includes(name))),
          };
          if (navigator.wrappedJSObject) {
            found.page = describe(navigator.wrappedJSObject);
            found.pageWindow = describe(window.wrappedJSObject.navigator);
            found.evaluated = window.eval("navigator.userAgent");
          }
          const report = () => {
            const {contentWindow} = document.querySelector("iframe");
            found.frame = describe(contentWindow.navigator);
            document.documentElement.setAttribute("KIND", JSON.stringify(found));
          };
          addEventListener("load", () => fetch("/from-script").then(report), {once: true});
        """
        matches = ['http://example.com/scripts']
        for version in (2, 3):
            with self.subTest(manifest_version=version):
                gecko_id = f'navigator-{version}@example.com'
                if version == 3:
                    head_userScripts.grant_user_scripts(self, gecko_id)
                extension = self.load_extension(
                    manifest={
                        'manifest_version': version,
                        'browser_specific_settings': {'gecko': {'id': gecko_id}},
                        'content_scripts': [{'matches': matches, 'js': ['content.js'],
                                             'run_at': 'document_start'}],
                        **({'permissions': matches, 'user_scripts': {}} if version == 2 else
                           {'host_permissions': matches, 'optional_permissions': ['userScripts']})},
                    background=JS("""async () => {
                        const script = {js: [{code: %s}], matches: %s, runAt: "document_start"};
                        await browser.userScripts.register(%s);
                        browser.test.sendMessage("own", [
                          ...["userAgent", "appVersion", "vendor", "productSub", "oscpu", "buildID",
                              "platform"].map(name => navigator[name]), "userAgentData" in navigator]);
                    }""" % (json.dumps(script.replace('KIND', 'user-script')), json.dumps(matches),
                            'script' if version == 2 else '[{id: "x", ...script}]')),
                    files={'content.js': script.replace('KIND', 'content-script')})
                extension.startup()
                own = extension.await_message('own')
                self.assertIn(' Firefox/', own[0])
                page = self.open_tab('http://example.com/scripts')
                of_page = page.eval("""["userAgent", "appVersion", "vendor", "productSub", "oscpu",
                    "buildID", "platform"].map(name => navigator[name] ?? null).concat("userAgentData" in navigator)""")
                self.assertIn(' Chrome/', of_page[0])
                for kind in ('content-script', 'user-script'):
                    found = json.loads(wait_for(
                        lambda kind=kind: page.eval(f'document.documentElement.getAttribute("{kind}")'),
                        what=kind))
                    with self.subTest(kind):
                        self.assertEqual([found[name] for name in ('global', 'window', 'frame')], [own] * 3)
                        self.assertTrue(found['kept'])
                        self.assertEqual(found['keys'], '["oscpu","buildID"]')
                    if kind == 'content-script':
                        self.assertEqual([found['page'], found['pageWindow'], found['evaluated']],
                                         [of_page, of_page, of_page[0]])
                for path in ('/scripts', '/from-script'):
                    self.assertEqual(self.server.headers[path]['User-Agent'], of_page[0], path)
                self.browser.close_target(page)
                extension.unload()

    def test_ublock_origin_has_firefox_navigator(self):
        """uBlock Origin detects Firefox through its page's protocol."""
        extension = self.load_extension(
            manifest={'browser_specific_settings': {'gecko': {'id': 'uBlock0@raymondhill.net'}}},
            background=JS("""() => {
                new Worker("worker.js").onmessage = ({data}) => browser.test.sendMessage("navigator",
                    [navigator.userAgent, navigator.vendor, "userAgentData" in navigator, data]);
            }"""),
            files={'worker.js': 'postMessage(navigator.userAgent);'})
        extension.startup()
        agent, vendor, has_data, worker_agent = extension.await_message('navigator')
        self.assertIn(' Firefox/', agent)
        self.assertEqual((vendor, has_data, worker_agent), ('', False, agent))
        extension.unload()


class FirefoxSidebarWebsiteTest(FirefoxTest):
    """A website in a Firefox add-on's sidebar (zakius/dubna#392), and the
    sidebar that is back after a restart."""

    # A page of localhost is a secure context, which mediaDevices needs.
    hosts = ('localhost', 'example.com')
    browser_args = ('--use-fake-device-for-media-stream',)

    @staticmethod
    def login(headers):
        if headers.get('Authorization') == 'Basic ' + base64.b64encode(b'user:pass').decode():
            return 200, {'Content-Type': 'text/html'}, b'<!DOCTYPE html><title>Logged in</title>'
        return 401, {'WWW-Authenticate': 'Basic realm="sidebar"'}, b''

    routes = {**{path: (200, {'Content-Type': 'text/html'},
                        b'<!DOCTYPE html><a id="same" href="/second">same host</a> '
                        b'<a id="other" href="http://example.com/tab">other host</a>')
                 for path in ('/first', '/second', '/tab')},
              '/login': login}

    def load(self, **options):
        extension = self.load_extension(
            manifest={'sidebar_action': {'default_panel': 'panel.html', 'open_at_install': False}},
            background='',
            files={'panel.html': '<!doctype html><p>The sidebar panel</p>'},
            **options)
        extension.startup()
        return extension

    def open_sidebar(self, extension):
        """The add-on's page in its sidebar, which opens."""
        head.show_sidebar(self, extension)
        page = self.browser.page(f'chrome-extension://{extension.id}/panel.html')
        page.wait_loaded('the sidebar', gesture=False)
        return page

    def urls(self):
        return [target['url'] for target in self.browser.targets()]

    def wait_url(self, page, url):
        """Waits until `page`, which stays the same target, is at `url`."""
        wait_for(lambda: any(t['id'] == page.id and t['url'] == url
                             for t in self.browser.targets()), what=f'{url} in the sidebar')
        page.wait_loaded(url, gesture=False)

    def test_website(self):
        extension = self.load()
        panel = f'chrome-extension://{extension.id}/panel.html'
        page = self.open_sidebar(extension)

        # As Firefox: a location change stays in the sidebar.
        page.eval("void (location.href = 'http://localhost/first')", gesture=False)
        self.wait_url(page, 'http://localhost/first')

        # An ordinary page, without anything of the add-on's.
        self.assertFalse(page.eval('!!globalThis.chrome?.runtime?.id || !!globalThis.browser?.runtime?.id',
                                   gesture=False))
        self.assertEqual(page.eval("""navigator.mediaDevices.getUserMedia({audio: true})
            .then(() => 'allowed', error => error.name)""", gesture=False), 'NotAllowedError')

        # A link to the same host stays, and one to another opens a tab, but
        # only from a click of the user.
        head.click_in_sidebar(self, page, '#same')
        self.wait_url(page, 'http://localhost/second')
        page.eval("document.querySelector('#other').click()", gesture=False)
        time.sleep(1)
        self.assertNotIn('http://example.com/tab', self.urls())
        head.click_in_sidebar(self, page, '#other')
        tab = self.browser.page('http://example.com/tab')
        self.assertIn('http://localhost/second', self.urls())
        self.browser.close_target(tab)

        # And back to the add-on's own page, with its APIs.
        page.back(2)
        self.wait_url(page, panel)
        self.assertEqual(page.eval('browser.runtime.id', gesture=False), extension.id)
        page.close()
        extension.unload()

    def test_login(self):
        extension = self.load()
        page = self.open_sidebar(extension)
        page.eval("void (location.href = 'http://localhost/login')", gesture=False)
        head.log_in(self, 'user', 'pass')
        self.wait_url(page, 'http://localhost/login')
        wait_for(lambda: page.eval('document.title', gesture=False) == 'Logged in',
                 what='the page behind the login')
        page.close()
        extension.unload()

    def test_private_window(self):
        """A website has the private window's cookies, not the normal ones, and
        the add-on's own page is back in the normal profile."""
        tab = self.open_tab('http://localhost/first')
        tab.eval("document.cookie = 'window=normal'")
        extension = self.load(incognito_override='spanning')
        private = head.open_private_window(self)
        page = self.open_sidebar(extension)
        page.eval("void (location.href = 'http://localhost/second')", gesture=False)
        page.close()
        # The sidebar opens anew, with another target.
        website = self.browser.page('http://localhost/second')
        website.wait_loaded('the website', gesture=False)
        self.assertEqual(website.eval('document.cookie', gesture=False), '')
        self.assertTrue(head.sidebar_is_open(self))
        website.close()

        background = self.browser.extension_background(extension.id)
        background.eval("browser.sidebarAction.setPanel({panel: 'panel.html?again'})")
        background.close()
        page = self.browser.page('panel.html?again')
        page.wait_loaded("the add-on's page", gesture=False)
        # A page of the normal profile, that knows it is in a private window.
        self.assertTrue(page.eval('browser.extension.inIncognitoContext', gesture=False))
        page.close()

        head.close_window(self, head.window_of(self, private))
        self.browser.close_target(tab)
        extension.unload()

    def test_restart(self):
        extension = self.load(use_addon_manager='permanent')
        self.assertFalse(head.sidebar_is_open(self))
        self.open_sidebar(extension).close()
        self.restart_from_profile()
        head.wait_sidebar(self, extension)

        # One that the user closed stays closed.
        head.hide_sidebar(self)
        self.restart_from_profile()
        self.browser.extension_background(extension.id).close()
        time.sleep(1)
        self.assertFalse(head.sidebar_is_open(self))
        extension.unload()



class FirefoxBookmarkManagerMenuTest(FirefoxTest):
    """A Firefox add-on's bookmark items in the context menu of the bookmark
    manager, chrome://bookmarks, which its page draws itself (oganesson#104):
    for one bookmark or folder, in the list and in the folder tree, with their
    icons and submenus (oganesson#308). The events come as on the bookmark bar.
    The bookmarks side panel's menu has the same items."""

    # A disabled item in the submenu, a submenu in the submenu, and one whose
    # only item is hidden.

    BACKGROUND = JS("""async function background() {
      const {bookmarks, menus} = browser;
      const parentId = "toolbar_____";
      const folder = await bookmarks.create({parentId, title: "Menu folder"});
      await bookmarks.create({parentId, title: "Menu bookmark", url: "https://example.com/"});
      const event = (...args) => browser.test.sendMessage("event", args);
      menus.onShown.addListener(info => event("shown", info.contexts, info.bookmarkId));
      menus.onClicked.addListener((info, tab) =>
        event("clicked", info.menuItemId, info.bookmarkId, info.checked, tab === undefined));
      menus.onHidden.addListener(() => event("hidden"));
      const contexts = ["bookmark"];
      menus.create({id: "parent", title: "Add-on <b>menu</b>", contexts});
      menus.create({parentId: "parent", id: "keep", type: "checkbox", checked: true,
                    title: "Keep", contexts});
      menus.create({parentId: "parent", id: "line", type: "separator", contexts});
      menus.create({parentId: "parent", id: "off", title: "Off", enabled: false, contexts});
      menus.create({parentId: "parent", id: "more", title: "More", contexts});
      menus.create({parentId: "parent", id: "empty", title: "Empty", contexts});
      menus.create({parentId: "empty", id: "hidden", title: "Hidden", visible: false, contexts});
      menus.create({parentId: "more", id: "deep", title: "Deep", contexts},
                   () => browser.test.sendMessage("ready", folder.id));
    }""")
    LABELS = ['Keep', 'Off', 'More', 'Empty']
    SUBMENU = find('el => el.dataset.firefoxSubmenu && el.open')
    # The innermost one that is open: a submenu comes after the one it is in.
    LAST_SUBMENU = """(() => {
      const root = %s?.getRootNode();
      return [...root?.querySelectorAll("[data-firefox-submenu]") ?? []]
          .filter(menu => menu.open).at(-1);
    })()""" % SUBMENU

    def submenu_labels(self, page):
        return page.eval(f'[...({self.LAST_SUBMENU})?.querySelectorAll("button") ?? []]'
                         '.map(b => b.textContent.trim())')

    def wait_submenu(self, page, labels):
        wait_for(lambda: self.submenu_labels(page) == labels,
                 what=f'{labels}, not {self.submenu_labels(page)}')

    def item(self, menu, label):
        return (f'[...({menu}).querySelectorAll("button")]'
                f'.find(b => b.textContent.trim() == {json.dumps(label)})')

    def press(self, page, key):
        for kind in ('keyDown', 'keyUp'):
            page.call('Input.dispatchKeyEvent', type=kind, key=key, code=key,
                      windowsVirtualKeyCode={'ArrowLeft': 37, 'ArrowRight': 39, 'Escape': 27}[key])

    def check_submenus(self, page):
        """The add-on's item in the open menu, with the add-on's icon, and its
        submenus by the mouse and the keyboard. Leaves the first one open."""
        title = self.item(OPEN_MENU, 'Add-on <b>menu</b>')
        self.assertTrue(page.eval(
            f'(async () => {{ const image = ({title}).querySelector("img");'
            ' await image.decode(); return image.src.startsWith("data:image/png")'
            ' && image.getBoundingClientRect().width == 16; })()'))
        self.assertEqual(self.submenu_labels(page), [])
        click_in(page, title)
        self.wait_submenu(page, self.LABELS)
        self.assertEqual(
            page.eval(f'[...{self.SUBMENU}.querySelectorAll("button")]'
                      '.map(b => [b.disabled, b.getAttribute("aria-checked"),'
                      ' b.getAttribute("aria-haspopup")])'),
            [[False, 'true', None], [True, None, None], [False, None, 'menu'], [True, None, None]])
        click_in(page, self.item(self.SUBMENU, 'More'))
        self.wait_submenu(page, ['Deep'])
        self.press(page, 'ArrowLeft')
        self.wait_submenu(page, self.LABELS)
        self.press(page, 'ArrowRight')
        self.wait_submenu(page, ['Deep'])
        self.press(page, 'Escape')
        self.wait_submenu(page, self.LABELS)
        self.press(page, 'Escape')
        self.wait_submenu(page, [])
        self.assertIn('Add-on <b>menu</b>', webui_menu_labels(page), 'the menu stays')
        click_in(page, title)
        self.wait_submenu(page, self.LABELS)

    def click_submenu(self, page, label):
        """Clicks the item of the innermost submenu, and every menu closes."""
        click_in(page, self.item(self.LAST_SUBMENU, label))
        wait_for(lambda: page.eval(f'!{OPEN_MENU}'), what='the menus to close')

    def test_items(self):
        extension = self.load_extension(
            manifest={'permissions': ['menus', 'bookmarks'], 'icons': {'32': 'icon.png'}},
            files={'icon.png': png(32)}, background=self.BACKGROUND)
        extension.startup()
        folder_id = extension.await_message('ready')
        page = self.open_tab('chrome://bookmarks/?id=1')

        def row(title):
            return find(f'el => el.tagName == "BOOKMARKS-ITEM" && el.item_?.title == "{title}"')
        folder, bookmark = row('Menu folder'), row('Menu bookmark')
        for node in (folder, bookmark):
            wait_for(lambda node=node: page.eval(f'!!{node}'), what='the row in the bookmark manager')

        self.assertEqual(open_webui_context_menu(page, folder)[-1], 'Add-on <b>menu</b>')
        self.assertEqual(extension.await_message('event'), ['shown', ['bookmark'], folder_id])
        self.check_submenus(page)
        self.click_submenu(page, 'Keep')
        self.assertEqual(extension.await_message('event'),
                         ['clicked', 'keep', folder_id, False, True])
        self.assertEqual(extension.await_message('event'), ['hidden'])

        # The folder tree, with Firefox's ID for the bookmark bar's folder.
        bar = find('el => el.tagName == "BOOKMARKS-FOLDER-NODE" && el.item_?.legacyId == 1')
        labels = open_webui_context_menu(page, f'{bar}.shadowRoot.querySelector("#container")')
        self.assertEqual(labels[-1], 'Add-on <b>menu</b>')
        self.assertEqual(extension.await_message('event'), ['shown', ['bookmark'], 'toolbar_____'])
        close_webui_context_menu(page)
        self.assertEqual(extension.await_message('event'), ['hidden'])

        # Two selected rows: no items, as in Firefox.
        click_in(page, folder)
        page.eval(f'{bookmark}.dispatchEvent(new MouseEvent('
                  '"click", {ctrlKey: true, bubbles: true, composed: true}))')
        self.assertNotIn('Add-on <b>menu</b>', open_webui_context_menu(page, folder))
        close_webui_context_menu(page)

        self.browser.close_target(page)
        extension.unload()

    def test_side_panel(self):
        extension = self.load_extension(
            manifest={'permissions': ['menus', 'bookmarks'], 'icons': {'32': 'icon.png'}},
            files={'icon.png': png(32)}, background=self.BACKGROUND)
        extension.startup()
        extension.await_message('ready')
        page = ContextMenusTest.show_bookmarks_side_panel(self)
        labels = open_webui_context_menu(page, TOOLBAR_FOLDER_ROW)
        self.assertEqual(labels[-1], 'Add-on <b>menu</b>')
        self.assertEqual(extension.await_message('event'), ['shown', ['bookmark'], 'toolbar_____'])
        self.check_submenus(page)
        click_in(page, self.item(self.SUBMENU, 'More'))
        self.wait_submenu(page, ['Deep'])
        self.click_submenu(page, 'Deep')
        self.assertEqual(extension.await_message('event'),
                         ['clicked', 'deep', 'toolbar_____', None, True])
        self.assertEqual(extension.await_message('event'), ['hidden'])
        extension.unload()


class FirefoxDownloadsStoreTest(FirefoxTest):
    """downloads.download() with `cookieStoreId` and `incognito`, and the
    cookieStoreId of a DownloadItem (dubna#394): a download has the cookies of
    its container or of private windows, also when it goes on or starts again."""

    prefs = {'download': {'prompt_for_download': False}}
    stores = ('firefox-default', 'firefox-private', 'firefox-container-1')
    # The Cookie header of each request, by path.
    sent = {'/cookies': [], '/broken': [], '/stalled': []}
    # Ends the response that stalls.
    stop = threading.Event()

    def cookies(headers):
        """The request's cookies, and one of the server's."""
        cookie = headers.get('Cookie', '')
        FirefoxDownloadsStoreTest.sent['/cookies'].append(cookie)
        return 200, {'Content-Type': 'text/plain', 'Set-Cookie': 'server=1'}, cookie.encode()

    def broken(headers):
        """The first response ends early, and the next one is whole."""
        sent = FirefoxDownloadsStoreTest.sent['/broken']
        sent.append(headers.get('Cookie', ''))
        length = {'Content-Length': '8'} if len(sent) == 1 else {}
        return 200, {'Content-Type': 'text/plain', 'X-Content-Type-Options': 'nosniff',
                     **length}, iter([b'part' if len(sent) == 1 else b'complete'])

    def stalled(headers):
        """The first response never ends, and the next one is whole."""
        sent = FirefoxDownloadsStoreTest.sent['/stalled']
        sent.append(headers.get('Cookie', ''))

        def body():
            yield b'part'
            FirefoxDownloadsStoreTest.stop.wait()
        return 200, {'Content-Type': 'text/plain', 'X-Content-Type-Options': 'nosniff'
                     }, body() if len(sent) == 1 else b'complete'

    routes = {'/cookies': cookies, '/broken': broken, '/stalled': stalled}

    BACKGROUND = JS('''function background() {
        const created = {};
        browser.downloads.onCreated.addListener(item => { created[item.id] = item; });
        const calls = {
            created: id => created[id],
            blob: (text, options) => browser.downloads.download(
                {...options, url: URL.createObjectURL(new Blob([text]))}),
            setCookie: details => browser.cookies.set(details),
            cookies: async storeId => (await browser.cookies.getAll({storeId}))
                .map(({name, value}) => `${name}=${value}`).sort(),
        };
        browser.test.onMessage.addListener(async (name, ...args) => {
            try {
                const call = calls[name] || browser.downloads[name];
                browser.test.sendMessage("result", {result: await call(...args)});
            } catch (error) {
                browser.test.sendMessage("result", {error: error.message});
            }
        });
        browser.test.sendMessage("ready");
    }''')

    @classmethod
    def tearDownClass(cls):
        cls.stop.set()
        super().tearDownClass()

    def load(self, *permissions, **options):
        extension = self.load_extension(
            manifest={'permissions': ['downloads', *permissions]},
            background=self.BACKGROUND, **options)
        extension.startup()
        extension.await_message('ready')
        return extension

    def load_with_cookies(self, **options):
        """An add-on with the cookies permission, and a cookie in each store
        that it reaches, `store`, whose value is the store's ID."""
        extension = self.load('cookies', 'http://127.0.0.1/*', **options)
        reached = self.stores if 'incognito_override' in options else (
            'firefox-default', 'firefox-container-1')
        for store in reached:
            self.call(extension, 'setCookie', {
                'url': 'http://127.0.0.1/', 'name': 'store', 'value': store, 'storeId': store,
                # So that they outlive a restart.
                'expirationDate': time.time() + 3600})
        return extension

    def answer(self, extension, name, *args):
        extension.send_message(name, *args)
        return extension.await_message('result')

    def call(self, extension, name, *args):
        answer = self.answer(extension, name, *args)
        self.assertNotIn('error', answer)
        return answer.get('result')

    def wait_state(self, extension, download_id, state):
        def item():
            [found] = self.call(extension, 'search', {'id': download_id})
            return found['state'] == state and found
        return wait_for(item, what=f'the download to be {state}')

    def test_stores(self):
        extension = self.load_with_cookies(incognito_override='spanning')
        # Without other tests' downloads.
        self.call(extension, 'erase', {})
        url = self.server.url('/cookies')
        downloads = {}
        # Regular and private downloads in turn: no two may have the same ID.
        for options, store in (
                ({}, 'firefox-default'),
                ({'incognito': True}, 'firefox-private'),
                ({'cookieStoreId': 'firefox-container-1'}, 'firefox-container-1'),
                ({'incognito': True, 'cookieStoreId': 'firefox-private'}, 'firefox-private'),
                ({'incognito': False, 'cookieStoreId': 'firefox-default'}, 'firefox-default')):
            with self.subTest(options=options):
                download_id = self.call(extension, 'download', {'url': url, **options})
                self.assertNotIn(download_id, downloads)
                downloads[download_id] = store
                if store == 'firefox-private':
                    # Chromium always asks there.
                    self.browser.answer_save_dialog()
                item = self.wait_state(extension, download_id, 'complete')
                self.assertIn(f'store={store}', Path(item['filename']).read_text())
                created = self.call(extension, 'created', download_id)
                for found in (created, item):
                    self.assertEqual((found['cookieStoreId'], found['incognito']),
                                     (store, store == 'firefox-private'))
        for store in self.stores:
            found = self.call(extension, 'search', {'cookieStoreId': store})
            self.assertEqual({item['id'] for item in found},
                             {i for i, of in downloads.items() if of == store})
            # The server's cookie went to the download's store.
            self.assertEqual(self.call(extension, 'cookies', store),
                             ['server=1', f'store={store}'])
        # The other stores' downloads stay when the container's go.
        erased = self.call(extension, 'erase', {'cookieStoreId': 'firefox-container-1'})
        self.assertEqual(erased, [i for i, of in downloads.items() if of == 'firefox-container-1'])
        self.assertEqual({item['id'] for item in self.call(extension, 'search', {})},
                         set(downloads) - set(erased))
        self.call(extension, 'erase', {})
        extension.unload()

    def test_errors(self):
        url = self.server.url('/cookies')
        no_access = 'private browsing access not allowed'
        for permissions, options, incognito, cookie_store_id, error in (
                ((), {}, False, 'firefox-default',
                 'No permission for cookieStoreId: firefox-default'),
                ((), {}, True, None, no_access),
                # Private windows come before the permission.
                ((), {}, True, 'firefox-container-1', no_access),
                (('cookies',), {}, False, 'firefox-container-999',
                 'No cookie store exists with ID firefox-container-999'),
                (('cookies',), {}, False, 'other', 'Illegal cookieStoreId: other'),
                (('cookies',), {}, False, 'firefox-private',
                 'Illegal to set private cookieStoreId in a non-private window'),
                (('cookies',), {'incognito_override': 'spanning'}, True, 'firefox-container-1',
                 'Illegal to set non-private cookieStoreId in a private window')):
            with self.subTest(error=error, cookie_store_id=cookie_store_id):
                extension = self.load(*permissions, **options)
                details = {'url': url, 'incognito': incognito}
                if cookie_store_id:
                    details['cookieStoreId'] = cookie_store_id
                self.assertEqual(self.answer(extension, 'download', details), {'error': error})
                self.assertEqual(self.call(extension, 'search', {'url': url}), [])
                extension.unload()

    def test_resume_in_container(self):
        extension = self.load_with_cookies()
        download_id = self.call(extension, 'download', {
            'url': self.server.url('/broken'), 'cookieStoreId': 'firefox-container-1'})
        self.wait_state(extension, download_id, 'interrupted')
        self.call(extension, 'resume', download_id)
        item = self.wait_state(extension, download_id, 'complete')
        self.assertEqual(Path(item['filename']).read_bytes(), b'complete')
        self.assertEqual(item['cookieStoreId'], 'firefox-container-1')
        self.assertGreater(len(self.sent['/broken']), 1)
        for cookie in self.sent['/broken']:
            self.assertIn('store=firefox-container-1', cookie)
        extension.unload()

    def test_retry_in_container(self):
        """Retry in chrome://downloads starts a new download, in the same
        container."""
        extension = self.load_with_cookies()
        url = self.server.url('/stalled')
        cancelled = self.call(extension, 'download', {
            'url': url, 'cookieStoreId': 'firefox-container-1'})
        # chrome://downloads leaves out a download that has no file yet.
        wait_for(lambda: self.call(extension, 'search', {'id': cancelled})[0]['filename'],
                 what="the first download's file")
        self.call(extension, 'cancel', cancelled)
        page = self.open_tab('chrome://downloads/')
        retry = f"""[...document.querySelector('downloads-manager').shadowRoot
            .querySelectorAll('downloads-item')].find(item => item.data?.url === {json.dumps(url)})
            ?.shadowRoot.querySelector('#retry:not([hidden])')"""
        wait_for(lambda: page.eval(f'!!({retry})'), what='Retry')
        page.eval(f'({retry}).click()')
        items = wait_for(
            lambda: [item for item in self.call(extension, 'search', {'url': url})
                     if item['id'] != cancelled and item['state'] == 'complete'],
            what='the new download')
        self.assertEqual([item['cookieStoreId'] for item in items], ['firefox-container-1'])
        self.assertIn('store=firefox-container-1', self.sent['/stalled'][1])
        self.browser.close_target(page)
        extension.unload()

    def test_blob(self):
        """A blob: URL of the add-on's page, in stores that aren't the page's."""
        extension = self.load_with_cookies(incognito_override='spanning')
        for options in ({}, {'incognito': True}, {'cookieStoreId': 'firefox-container-1'}):
            with self.subTest(options=options):
                download_id = self.call(extension, 'blob', 'text of the blob', options)
                if options.get('incognito'):
                    self.browser.answer_save_dialog()
                item = self.wait_state(extension, download_id, 'complete')
                self.assertEqual(Path(item['filename']).read_text(), 'text of the blob')
        extension.unload()

    def test_store_after_a_restart(self):
        extension = self.load_with_cookies(use_addon_manager='permanent')
        # Without other tests' downloads.
        self.call(extension, 'erase', {})
        for store in ('firefox-default', 'firefox-container-1'):
            download_id = self.call(extension, 'download', {
                'url': self.server.url('/cookies'), 'cookieStoreId': store})
            self.wait_state(extension, download_id, 'complete')
        # The history writes its changes after a while.
        time.sleep(2)
        self.restart_browser()
        extension.await_message('ready')
        found = wait_for(lambda: (items := self.call(extension, 'search', {})) and len(items) == 2
                         and items, what='the downloads of the last run')
        self.assertEqual({item['cookieStoreId'] for item in found},
                         {'firefox-default', 'firefox-container-1'})
        [item] = self.call(extension, 'search', {'cookieStoreId': 'firefox-container-1'})
        self.assertIn('store=firefox-container-1', Path(item['filename']).read_text())
        extension.unload()


class FirefoxDevToolsTest(FirefoxTest):
    """A Firefox add-on's devtools page gets Firefox's forms (dubna#252): the
    promise of inspectedWindow.eval() is of [result, error] also when the code
    throws, a panel's path is relative to the page that creates it, as HackBar's
    is, and the light theme is "light". A Chrome extension keeps Chromium's.
    The ports of Firefox's browser_ext_devtools_*.js cover the rest."""

    hosts = ('mochi.test',)
    routes = head_devtools.ROUTES
    FILES = {
        'devtools/page.html': head_devtools.create_page('page.js'),
        'devtools/page.js': JS("""async function() {
          const {inspectedWindow, panels} = chrome.devtools;
          chrome.test.sendMessage("forms", [
            ["getResources" in inspectedWindow, "openResource" in panels,
             "setThemeChangeHandler" in panels, "recorder" in chrome.devtools],
            await inspectedWindow.eval("1 + 1"),
            await inspectedWindow.eval("throw 1").then(
                result => result[1].isException, () => "rejects"),
            panels.themeName,
            typeof panels.onThemeChanged,
          ]);
          await panels.create("Forms", "", "panel.html");
          chrome.test.sendMessage("created");
        }"""),
        'devtools/panel.html': head_devtools.create_page('/panel.js'),
        'panel.html': head_devtools.create_page('/panel.js'),
        'panel.js': 'chrome.test.sendMessage("panel", location.pathname);',
    }

    def check_forms(self, extension, forms, panel):
        tab = self.open_tab('http://mochi.test:8888/')
        toolbox = head_devtools.open_toolbox_for_tab(self, tab)
        toolbox.switch_theme('light')
        toolbox.close()

        extension.startup()
        toolbox = head_devtools.open_toolbox_for_tab(self, tab)
        self.assertEqual(extension.await_message('forms'), forms)
        extension.await_message('created')
        toolbox.select(toolbox.extension_panels(extension)[0])
        self.assertEqual(extension.await_message('panel'), panel)

        toolbox.close()
        extension.unload()
        self.browser.close_target(tab)

    def test_firefox_add_on(self):
        self.check_forms(
            self.load_extension(manifest={'devtools_page': 'devtools/page.html'},
                                files=self.FILES),
            [[False] * 4, [2, None], True, 'light', 'object'], '/devtools/panel.html')

    def test_chrome_extension(self):
        self.check_forms(
            self.load_extension(files={
                **self.FILES,
                'manifest.json': {'manifest_version': 3, 'name': 'Chrome extension',
                                  'version': '1', 'devtools_page': 'devtools/page.html'},
            }),
            [[True] * 4, 2, 'rejects', 'default', 'undefined'], '/panel.html')

    # A devtools page whose two panels have one title, and which inspects an
    # object of the page and then an element of it.
    PANELS_FILES = {
        'page.html': head_devtools.create_page('page.js'),
        'page.js': JS("""async function() {
          const {inspectedWindow, panels} = chrome.devtools;
          panels.onThemeChanged?.addListener(
            name => chrome.test.sendMessage("page theme", name));
          for (const name of ["first", "second"]) {
            await new Promise(resolve =>
              panels.create("Same title", "", `panel.html?${name}`, resolve));
          }
          chrome.test.sendMessage("created");
          const inspect = expression => new Promise(resolve =>
            inspectedWindow.eval(`inspect(${expression}); 1`, resolve));
          await inspect("({inspected: 1})");
          await inspect("document.body");
          chrome.test.sendMessage("inspected");
        }"""),
        'panel.html': head_devtools.create_page('panel.js'),
        'panel.js': JS("""function() {
          const {panels} = chrome.devtools;
          panels.onThemeChanged?.addListener(name => chrome.test.sendMessage(
            `panel theme ${location.search}`, [name, panels.themeName]));
          chrome.test.sendMessage("panel", location.search);
        }"""),
    }

    def test_started_with_devtools_open(self):
        """dubna#402: a Firefox add-on that starts while DevTools is open is in
        it, each of its panels shows and hears of a new theme as its devtools
        page does, and inspect() shows an object in the console and an element
        in Elements. A Chrome extension that starts then isn't in DevTools."""
        tab = self.open_tab('http://mochi.test:8888/')
        toolbox = head_devtools.open_toolbox_for_tab(self, tab)
        toolbox.switch_theme('light')
        toolbox.select('network')
        self.assertFalse(toolbox.drawer_visible())
        chrome_extension = self.load_extension(files={
            **self.PANELS_FILES,
            'manifest.json': {'manifest_version': 3, 'name': 'Chrome extension',
                              'version': '1', 'devtools_page': 'page.html'}})
        chrome_extension.startup()
        add_on = self.load_extension(manifest={'devtools_page': 'page.html'},
                                     files=self.PANELS_FILES)
        add_on.startup()

        add_on.await_message('created')
        self.assertEqual(toolbox.extension_panels(chrome_extension), [])
        panels = toolbox.extension_panels(add_on)
        self.assertEqual([toolbox.panel_title(panel) for panel in panels], ['Same title'] * 2)

        add_on.await_message('inspected')
        toolbox.wait_selected('elements')
        wait_for(lambda: toolbox.selected_node() == 'BODY', what='the inspected element')
        wait_for(toolbox.drawer_visible, what='the console to open')
        self.assertEqual(toolbox.console_objects(), ['Object'])

        shown = []
        for panel in panels:
            toolbox.select(panel)
            shown.append(add_on.await_message('panel'))
        self.assertEqual(sorted(shown), ['?first', '?second'])
        toolbox.switch_theme('dark')
        self.assertEqual(add_on.await_message('page theme'), 'dark')
        for name in shown:
            self.assertEqual(add_on.await_message(f'panel theme {name}'), ['dark', 'dark'])

        toolbox.switch_theme('light')
        self.assertEqual(add_on.await_message('page theme'), 'light')
        for name in shown:
            self.assertEqual(add_on.await_message(f'panel theme {name}'), ['light', 'light'])
        toolbox.close()
        add_on.unload()
        chrome_extension.unload()
        self.browser.close_target(tab)

    def test_stopped_with_devtools_open(self):
        """dubna#452: DevTools stays open when a Firefox add-on in it stops,
        without the add-on's pages and panels, and the add-on is in it again
        when it starts again, as after an update. A Chrome extension that stops
        closes DevTools."""
        tab = self.open_tab('http://mochi.test:8888/')
        add_on = self.load_extension(manifest={'devtools_page': 'page.html'},
                                     files=self.PANELS_FILES)
        add_on.startup()
        toolbox = head_devtools.open_toolbox_for_tab(self, tab)

        def pages():
            return [t for t in self.browser.targets() if t['type'] == 'iframe'
                    and t['url'].startswith(f'chrome-extension://{add_on.id}/')]

        for _ in range(2):
            add_on.await_message('created')
            add_on.await_message('inspected')
            toolbox.wait_selected('elements')
            [first, second] = toolbox.extension_panels(add_on)
            toolbox.select(first)
            self.assertEqual(add_on.await_message('panel'), '?first')
            # The page and the panel that shows.
            self.assertEqual(len(pages()), 2)

            add_on.set_enabled(False)
            wait_for(lambda: toolbox.extension_panels(add_on) == [], what='the panels to go')
            wait_for(lambda: not pages(), what="the add-on's pages to go")
            self.assertTrue(toolbox.is_open())
            add_on.set_enabled(True)

        add_on.await_message('created')
        self.assertEqual(len(toolbox.extension_panels(add_on)), 2)
        add_on.await_message('inspected')
        toolbox.close()
        add_on.unload()

        chrome_extension = self.load_extension(files={
            **self.PANELS_FILES,
            'manifest.json': {'manifest_version': 3, 'name': 'Chrome extension',
                              'version': '1', 'devtools_page': 'page.html'}})
        chrome_extension.startup()
        toolbox = head_devtools.open_toolbox_for_tab(self, tab)
        chrome_extension.await_message('created')
        chrome_extension.await_message('inspected')
        chrome_extension.unload()
        wait_for(lambda: not toolbox.is_open(), what='DevTools to close')
        toolbox.close()
        self.browser.close_target(tab)

    def test_chrome_extension_optional(self):
        """devtools stays no optional permission of a Chrome extension: its
        devtools page runs without it."""
        tab = self.open_tab('http://mochi.test:8888/')
        extension = self.load_extension(files={
            **self.PANELS_FILES,
            'manifest.json': {'manifest_version': 3, 'name': 'Chrome extension', 'version': '1',
                              'devtools_page': 'page.html',
                              'optional_permissions': ['devtools']}})
        extension.startup()
        toolbox = head_devtools.open_toolbox_for_tab(self, tab)
        extension.await_message('created')
        extension.await_message('inspected')
        toolbox.close()
        extension.unload()
        self.browser.close_target(tab)

    def test_chrome_extension_panels(self):
        """Chromium's way stays for a Chrome extension: the second panel with a
        title is dropped, and inspect() of an object shows nothing."""
        tab = self.open_tab('http://mochi.test:8888/')
        extension = self.load_extension(files={
            **self.PANELS_FILES,
            'manifest.json': {'manifest_version': 3, 'name': 'Chrome extension',
                              'version': '1', 'devtools_page': 'page.html'}})
        extension.startup()
        toolbox = head_devtools.open_toolbox_for_tab(self, tab, 'network')
        extension.await_message('created')
        extension.await_message('inspected')
        toolbox.wait_selected('elements')
        self.assertEqual(len(toolbox.extension_panels(extension)), 1)
        self.assertEqual(toolbox.console_objects(), [])
        self.assertFalse(toolbox.drawer_visible())

        toolbox.close()
        extension.unload()
        self.browser.close_target(tab)


class FirefoxMissingBackgroundTest(FirefoxTest):
    """A background file that isn't in the package (zakius/dubna#401): the
    add-on loads with a warning, and its other background scripts run, as in
    Firefox. Chromium refuses a Chrome extension like this. The port
    test_ext_background_file_invalid covers a missing page."""

    def test_missing_script(self):
        extension = self.load_extension(
            manifest={'background': {'scripts': ['missing.js', 'there.js']}},
            files={'there.js': 'browser.test.sendMessage("runs");'})
        extension.startup()
        extension.await_message('runs')
        self.assertEqual(self.browser.install_warnings(extension.id),
                         ["Could not load background script 'missing.js'."])
        extension.unload()

    def test_persistent_without_a_page(self):
        extension = self.load_extension(
            manifest={'background': {'scripts': [], 'persistent': False}})
        extension.startup()
        self.assertEqual(
            self.browser.install_warnings(extension.id),
            ['Reading manifest: Warning processing background: background.scripts is empty.'])
        extension.unload()

    def test_chrome_extension_refused(self):
        extension = self.load_extension(files={
            'manifest.json': {'manifest_version': 3, 'name': 'Chrome extension', 'version': '1',
                              'background': {'service_worker': 'missing.js'}}})
        # The test API goes before the worker, in a file of its own.
        del extension.files['fxtest-worker.js']
        with self.assertRaisesRegex(RuntimeError, 'Could not load background script'):
            extension.startup()


class FirefoxSecurityInfoTest(head_mochitest.MochitestTest):
    """webRequest.getSecurityInfo() (dubna#404): what Firefox's own tests
    (firefox/test_ext_webrequest_getSecurityInfo.py and _hsts.py) don't check,
    the values themselves."""

    valid_certificate = True
    ERROR = {}

    routes = {
        '/old': (302, {'Location': '/new'}, b''),
        '/new': (200, {'Content-Type': 'text/plain'}, b'new'),
    }

    def openssl(self, *args):
        return subprocess.run(['openssl', 'x509', '-in', self.certificate_file, *args],
                              check=True, capture_output=True).stdout

    def test_values(self):
        extension = self.load_extension(
            manifest={'permissions': ['webRequest', 'webRequestBlocking', '*://example.com/*']},
            background=JS('''function background() {
              let last;
              browser.webRequest.onHeadersReceived.addListener(async ({requestId}) => {
                const all = await browser.webRequest.getSecurityInfo(
                    requestId, {certificateChain: true, rawDER: true});
                browser.test.sendMessage("info", all ?? null);
                last = requestId;
              }, {urls: ["*://example.com/*"], types: ["main_frame"]}, ["blocking"]);
              browser.test.onMessage.addListener(async () => {
                const late = await browser.webRequest.getSecurityInfo(last);
                browser.test.sendMessage("late", late ?? null);
              });
            }'''))
        extension.startup()
        path = f'{head_mochitest.DIR}/file_sample.html'
        page = self.open_tab(f'https://example.com{path}')
        info = extension.await_message('info')
        der = self.openssl('-outform', 'der')

        def colons(digits):
            return ':'.join(digits[i:i + 2] for i in range(0, len(digits), 2)).upper()

        [certificate_info] = info.pop('certificates')
        validity = certificate_info.pop('validity')
        self.assertEqual(validity['end'] - validity['start'], 24 * 60 * 60 * 1000)
        self.assertEqual(certificate_info, {
            'subject': 'CN=example.com',
            'issuer': 'CN=example.com',
            'fingerprint': {'sha1': colons(hashlib.sha1(der).hexdigest()),
                            'sha256': colons(hashlib.sha256(der).hexdigest())},
            'serialNumber': colons(self.openssl('-serial', '-noout').decode().strip()
                                   .removeprefix('serial=')),
            'isBuiltInRoot': False,
            'subjectPublicKeyInfoDigest': {
                'sha256': head_mochitest.public_key_hash(self.certificate_file)},
            'rawDER': list(der),
        })
        self.assertEqual(info.pop('protocolVersion'), 'TLSv1.3')
        self.assertRegex(info.pop('cipherSuite'), '^TLS_(AES|CHACHA20)_')
        self.assertIn(info.pop('secretKeyLength'), (128, 256))
        self.assertIn(info.pop('keaGroupName'), ('x25519', 'mlkem768x25519'))
        self.assertEqual(info.pop('signatureSchemeName'), 'RSA-PSS-SHA256')
        # No usedPrivateDns: Chromium doesn't tell.
        self.assertEqual(info, {
            'state': 'secure', 'isExtendedValidation': False,
            'certificateTransparencyStatus': 'not_applicable', 'hsts': False, 'hpkp': False,
            'usedEch': False, 'usedDelegatedCredentials': False, 'usedOcsp': False, **self.ERROR})

        # A request that no listener holds any more has none.
        extension.send_message('late')
        self.assertIsNone(extension.await_message('late'))

        self.load_url(page, f'http://example.com{path}')
        self.assertEqual(extension.await_message('info'), {'state': 'insecure'})
        self.browser.close_target(page)
        extension.unload()

    def test_holding_add_on_only(self):
        """A page's own request, which a listener matches only after its
        redirect, has the values too. As in Firefox, only an add-on whose own
        blocking listener has the request gets them (dubna#409)."""
        manifest = {'permissions': ['webRequest', 'webRequestBlocking', '*://example.com/*']}
        holder = self.load_extension(manifest=manifest, background=JS('''function background() {
              let release;
              browser.webRequest.onHeadersReceived.addListener(async ({requestId}) => {
                const info = await browser.webRequest.getSecurityInfo(requestId);
                browser.test.sendMessage("held", {requestId, info: info ?? null});
                await new Promise(resolve => { release = resolve; });
              }, {urls: ["https://example.com/new"]}, ["blocking"]);
              browser.test.onMessage.addListener(() => release());
            }'''))
        other = self.load_extension(manifest=manifest, background=JS('''function background() {
              browser.webRequest.onHeadersReceived.addListener(
                () => {}, {urls: ["https://example.com/new"]});
              browser.test.onMessage.addListener(async requestId => {
                const info = await browser.webRequest.getSecurityInfo(requestId);
                browser.test.sendMessage("info", info ?? null);
              });
            }'''))
        holder.startup()
        other.startup()
        page = self.open_tab(f'https://example.com{head_mochitest.DIR}/file_sample.html')
        page.eval("void fetch('/old').then(response => response.text())"
                  ".then(text => { document.title = text; })")
        held = holder.await_message('held')
        self.assertEqual(held['info']['state'], 'secure')
        self.assertEqual(held['info']['certificates'][0]['subject'], 'CN=example.com')
        self.assertEqual({key: held['info'].get(key) for key in self.ERROR}, self.ERROR)
        other.send_message(held['requestId'])
        self.assertIsNone(other.await_message('info'))
        holder.send_message('release')
        wait_for(lambda: page.eval('document.title') == 'new', what='the response')
        self.browser.close_target(page)
        holder.unload()
        other.unload()


class FirefoxSecurityInfoErrorTest(FirefoxSecurityInfoTest):
    """The same after a certificate error that was let pass."""

    valid_certificate = False
    ERROR = {'overridableErrorCategory': 'trust_error', 'isUntrusted': True}


class FirefoxBrowsingDataTest(FirefoxTest):
    """What Firefox's own tests of browsingData (dubna#405) don't check: form
    data leaves the user's addresses alone, the cache goes in the containers
    too, whatever `since` says, and a cookieStoreId clears that store alone."""

    # Helium saves no addresses by default.
    prefs = {'autofill': {'profile_enabled': True}}

    # The page's title says whether /cached was in the cache, and then it is.
    routes = {
        '/': (200, {'Content-Type': 'text/html', 'Cache-Control': 'no-store'}, b"""<!doctype html>
            <title>page</title><script>
            fetch('/cached', {cache: 'only-if-cached', mode: 'same-origin'})
              .then(() => 'cached', () => 'missing')
              .then(async state => {
                await (await fetch('/cached', {cache: 'reload'})).text();
                document.title = state;
              });
            </script>"""),
        '/cached': (200, {'Content-Type': 'text/plain', 'Cache-Control': 'max-age=3600'}, b'x'),
        # The title says whether localStorage had the item, and then it has.
        '/storage': (200, {'Content-Type': 'text/html'}, b"""<!doctype html><title>page</title>
            <script>
            document.title = localStorage.getItem('item') ?? 'missing';
            localStorage.setItem('item', 'stored');
            </script>"""),
    }

    def test_remove_passwords(self):
        """removePasswords() itself: Firefox's test of passwords only gets to
        remove()."""
        page = self.open_tab('chrome://password-manager')
        wait_for(lambda: page.eval('!!chrome.passwordsPrivate'), what='password manager')
        page.eval("""chrome.passwordsPrivate.addPassword({url: 'https://example.com/',
            username: 'name', password: 'password', note: '', useAccountStore: false})""")
        def saved():
            return page.eval('chrome.passwordsPrivate.getSavedPasswordList().then(list => list.length)')
        wait_for(lambda: saved() == 1, what='the saved password')
        extension = self.load_extension(
            manifest={'permissions': ['browsingData']},
            background=JS("""async function background() {
              browser.test.sendMessage("removed", await browser.browsingData.removePasswords({})
                .then(() => null, String));
            }"""))
        extension.startup()
        self.assertIsNone(extension.await_message('removed'))
        wait_for(lambda: saved() == 0, what='no saved password')
        extension.unload()

    def addresses(self, page):
        return page.eval('chrome.autofillPrivate.getAddressList().then(list => list.length)')

    def test_form_data_keeps_addresses(self):
        page = self.open_tab('chrome://settings/addresses')
        wait_for(lambda: page.eval('!!chrome.autofillPrivate'), what='chrome.autofillPrivate')
        # It refuses until the browser has loaded the addresses.
        def saved():
            if self.addresses(page):
                return True
            page.eval("""chrome.autofillPrivate.saveAddress({fields: [
                {type: 'NAME_FULL', value: 'Marie Curie'},
                {type: 'ADDRESS_HOME_CITY', value: 'Warszawa'},
                {type: 'ADDRESS_HOME_COUNTRY', value: 'PL'}]})""")
            return False
        wait_for(saved, interval=1, what='the saved address')
        extension = self.load_extension(
            manifest={'permissions': ['browsingData']},
            background=JS("""async function background() {
              await browser.browsingData.removeFormData({});
              await browser.browsingData.remove({since: Date.now() - 3600000}, {formData: true});
              browser.test.sendMessage("removed");
            }"""))
        extension.startup()
        extension.await_message('removed')
        page.call('Page.reload')
        wait_for(lambda: page.eval('!!chrome.autofillPrivate'), what='chrome.autofillPrivate')
        self.assertEqual(self.addresses(page), 1)
        extension.unload()

    def test_cache_of_containers(self):
        extension = self.load_extension(
            manifest={'permissions': ['browsingData', 'cookies', 'tabs']},
            background=JS("""async function background(url) {
              const visit = async () => {
                const {id} = await browser.tabs.create({url, cookieStoreId: "firefox-container-1"});
                let title;
                do {
                  await new Promise(resolve => setTimeout(resolve, 50));
                  title = (await browser.tabs.get(id)).title;
                } while (title !== "cached" && title !== "missing");
                await browser.tabs.remove(id);
                return title;
              };
              const states = [await visit(), await visit()];
              await browser.browsingData.removeCache({since: Date.now()});
              states.push(await visit());
              browser.test.sendMessage("states", states);
            }""", json.dumps(self.server.url('/'))))
        extension.startup()
        self.assertEqual(extension.await_message('states'), ['missing', 'cached', 'missing'])
        extension.unload()

    def test_stores(self):
        """Without a cookieStoreId every store is cleared, with one only that
        store: the default one too, and each container."""
        extension = self.load_extension(
            manifest={'permissions': ['browsingData', 'cookies', 'tabs', '<all_urls>']},
            background=JS("""async function background(url) {
              const stores = ["firefox-default", "firefox-container-1", "firefox-container-2"];
              const visit = async cookieStoreId => {
                const {id} = await browser.tabs.create({url, cookieStoreId});
                let title;
                do {
                  await new Promise(resolve => setTimeout(resolve, 50));
                  title = (await browser.tabs.get(id)).title;
                } while (title !== "stored" && title !== "missing");
                await browser.tabs.remove(id);
                return title === "stored";
              };
              // The stores that keep their cookie, and their localStorage, after a removal.
              const left = async (options, types) => {
                for (const storeId of stores) {
                  await visit(storeId);
                  await browser.cookies.set({url, storeId, name: "a", value: "1"});
                }
                await browser.browsingData.remove(options, types);
                const kept = {cookies: [], localStorage: []};
                for (const storeId of stores) {
                  if (await browser.cookies.get({url, storeId, name: "a"})) {
                    kept.cookies.push(storeId);
                  }
                  if (await visit(storeId)) {
                    kept.localStorage.push(storeId);
                  }
                }
                return kept;
              };
              const both = {cookies: true, localStorage: true};
              const results = [await left({}, both)];
              for (const cookieStoreId of stores) {
                results.push(await left({cookieStoreId}, both));
              }
              browser.test.sendMessage("left", results);
              browser.test.sendMessage("hostnames",
                                       await left({hostnames: ["127.0.0.1"]}, {cookies: true}));
            }""", json.dumps(self.server.url('/storage'))))
        extension.startup()
        stores = ['firefox-default', 'firefox-container-1', 'firefox-container-2']
        kept = [[]] + [[s for s in stores if s != cleared] for cleared in stores]
        self.assertEqual(extension.await_message('left', timeout=60),
                         [{'cookies': k, 'localStorage': k} for k in kept])
        self.assertEqual(extension.await_message('hostnames'),
                         {'cookies': [], 'localStorage': stores})
        extension.unload()


class FirefoxWindowOptionsTest(FirefoxTest):
    """What the ports of Firefox's windows and webNavigation tests don't check
    (dubna#399): allowScriptsToClose after the tab went to another page, which
    Chromium's own rule refuses, the tab of a popup without a URL, and that
    another add-on doesn't hear of an add-on's own pages."""

    hosts = ('mochi.test',)
    routes = {f'/{name}.html': (200, {'Content-Type': 'text/html'},
                                f'<!DOCTYPE html><title>{name}</title>'.encode())
              for name in ('first', 'second')}

    def test_scripts_close_the_window_after_a_navigation(self):
        extension = self.load_extension(background=JS("""function () {
            browser.windows.onRemoved.addListener(id => browser.test.sendMessage("closed", id));
            browser.test.onMessage.addListener(async options => {
                browser.test.sendMessage("window", (await browser.windows.create(options)).id);
            });
        }"""))
        extension.startup()
        for allow in (False, True):
            with self.subTest(allowScriptsToClose=allow):
                extension.send_message({'url': 'http://mochi.test:8888/first.html',
                                        'allowScriptsToClose': allow})
                window = extension.await_message('window')
                page = self.browser.page('/first.html')
                page.wait_loaded('http://mochi.test:8888/first.html')
                self.load_url(page, 'http://mochi.test:8888/second.html')
                self.assertEqual(page.eval('history.length'), 2)
                page.eval('setTimeout(() => window.close())')
                if allow:
                    self.assertEqual(extension.await_message('closed'), window)
                else:
                    time.sleep(1)
                    self.assertEqual(page.eval('document.title'), 'second')
                    self.browser.close_target(page)
                    extension.await_message('closed')
        extension.unload()

    def test_popup_without_a_url_has_a_tab(self):
        extension = self.load_extension(background=JS("""async function () {
            const {id, type, tabs} = await browser.windows.create({type: "popup"});
            browser.test.assertEq("popup", type, "a popup");
            browser.test.assertEq(1, tabs.length, "with a tab");
            await browser.windows.remove(id);
            browser.test.sendMessage("done");
        }"""))
        extension.startup()
        extension.await_message('done')
        extension.unload()

    def test_events_of_own_pages_only(self):
        listen = """function () {
            for (const event of ["onBeforeNavigate", "onDOMContentLoaded", "onCompleted"]) {
                browser.webNavigation[event].addListener(({url}) => {
                    if (url.endsWith("/page.html") || url.endsWith("/first.html")) {
                        browser.test.sendMessage(event, new URL(url).pathname);
                    }
                });
            }
        }"""
        own, other = [self.load_extension(manifest={'permissions': ['webNavigation']},
                                          background=JS(listen),
                                          files={'page.html': '<!DOCTYPE html><title>page</title>'})
                      for _ in range(2)]
        own.startup()
        other.startup()
        for url in (f'chrome-extension://{own.id}/page.html', 'http://mochi.test:8888/first.html'):
            self.open_tab(url)
        for event in ('onBeforeNavigate', 'onDOMContentLoaded', 'onCompleted'):
            self.assertEqual(own.await_message(event), '/page.html')
            self.assertEqual(own.await_message(event), '/first.html')
            # The first that the other add-on hears of is the website's.
            self.assertEqual(other.await_message(event), '/first.html')
        own.unload()
        other.unload()


class FirefoxScriptingAnswersTest(FirefoxTest):
    """A Firefox add-on gets Firefox's answers from the scripting API and from
    testMatchOutcome() (dubna#400): a frame's result has the error that its
    script threw, a registered script has a cssOrigin, an update may change its
    world and leaves it persistent, a page that the add-on may not script gives
    Firefox's error, and testMatchOutcome() takes includeOtherExtensions. A
    Chrome extension of the same code keeps Chromium's. The ports of Firefox's
    test_ext_scripting_*.js and test_ext_dnr_*.js cover the rest."""

    routes = {'/': (200, {'Content-Type': 'text/html'}, b'<p>page</p>')}
    MANIFEST = {
        'manifest_version': 3,
        'permissions': ['scripting', 'declarativeNetRequest', 'declarativeNetRequestFeedback',
                        'tabs'],
        'host_permissions': ['http://127.0.0.1/*'],
    }
    BACKGROUND = JS("""async function() {
      const {scripting, tabs, declarativeNetRequest: dnr} = chrome;
      const error = call => Promise.resolve().then(call).then(() => null, e => e.message);
      chrome.test.onMessage.addListener(async otherHost => {
        const answers = {};
        const [{id: tabId}] = await tabs.query({url: "http://127.0.0.1/*"});
        const run = func => scripting.executeScript({target: {tabId}, func});
        const [thrown] = await run(() => { throw new TypeError("thrown"); });
        answers.error = "error" in thrown &&
            [thrown.error instanceof TypeError, thrown.error.message, "result" in thrown];
        const [rejected] = await run(
            () => Promise.reject(new DOMException("gone", "AbortError")));
        answers.domException = "error" in rejected && [rejected.error.name, rejected.error.message];
        const [value] = await run(() => ({a: 1}));
        answers.value = [value.result, "error" in value];

        const script = {id: "a", matches: ["http://127.0.0.1/*"], js: ["script.js"]};
        answers.cssOriginRefused = await error(
            () => scripting.registerContentScripts([{...script, cssOrigin: "user"}])) !== null;
        if (answers.cssOriginRefused) {
          await scripting.registerContentScripts([script]);
        }
        await scripting.updateContentScripts([{id: "a", world: "MAIN"}]);
        const [registered] = await scripting.getRegisteredContentScripts();
        answers.registered = [registered.cssOrigin ?? null, registered.world,
                              registered.persistAcrossSessions];
        await scripting.unregisterContentScripts();

        const other = await tabs.create({url: otherHost, active: false});
        answers.noPermission = (await error(() => scripting.insertCSS(
            {target: {tabId: other.id, allFrames: true}, css: "a {}"}))) ===
                "Missing host permission for the tab or frames";
        await tabs.remove(other.id);

        await dnr.updateSessionRules({addRules: [
            {id: 1, condition: {urlFilter: "blocked"}, action: {type: "block"}}]});
        const request = {url: "http://127.0.0.1/blocked", type: "image"};
        answers.matched = (await dnr.testMatchOutcome(request)).matchedRules;
        answers.includeOtherRefused = await error(
            () => dnr.testMatchOutcome(request, {includeOtherExtensions: true})) !== null;
        chrome.test.sendMessage("answers", answers);
      });
      chrome.test.sendMessage("ready");
    }""")

    def answers(self, extension):
        page = self.open_tab(self.server.url('/'))
        extension.startup()
        extension.await_message('ready')
        extension.send_message(self.server.url('/', host='localhost'))
        answers = extension.await_message('answers')
        extension.unload()
        self.browser.close_target(page)
        return answers

    def test_firefox_add_on(self):
        extension = self.load_extension(manifest=self.MANIFEST, background=self.BACKGROUND,
                                        files={'script.js': ''})
        self.assertEqual(self.answers(extension), {
            'error': [True, 'thrown', False],
            'domException': ['AbortError', 'gone'],
            'value': [{'a': 1}, False],
            'cssOriginRefused': False,
            'registered': ['user', 'MAIN', True],
            'noPermission': True,
            'matched': [{'ruleId': 1, 'rulesetId': '_session'}],
            'includeOtherRefused': False,
        })

    def test_chrome_extension(self):
        extension = self.load_extension(files={
            'manifest.json': {**self.MANIFEST, 'name': 'Chrome extension', 'version': '1',
                              'background': {'service_worker': 'background.js'}},
            'background.js': self.BACKGROUND,
            'script.js': '',
        })
        self.assertEqual(self.answers(extension), {
            'error': False,
            'domException': False,
            'value': [{'a': 1}, False],
            'cssOriginRefused': True,
            'registered': [None, 'ISOLATED', False],
            'noPermission': False,
            'matched': [{'ruleId': 1, 'rulesetId': '_session'}],
            'includeOtherRefused': True,
        })



class FirefoxWebRequestStartTest(FirefoxTest):
    """A Firefox add-on's blocking webRequest listeners from the browser's
    start: a request that matches one waits for the add-on's background, for a
    second at most. A Chrome extension's doesn't wait."""

    SVG = {'Content-Type': 'image/svg+xml', 'Cache-Control': 'no-store'}
    IMAGE = (200, SVG, b'<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>')
    hosts = ('example.com',)
    routes = {
        '/early': (200, {'Content-Type': 'text/html', 'Cache-Control': 'no-store'},
                   b'<!doctype html><title>early</title>'
                   b'<img src="/blocked.svg"><img src="/allowed.svg">'),
        '/blocked.svg': IMAGE,
        '/allowed.svg': IMAGE,
    }
    PERMISSIONS = ['webRequest', 'webRequestBlocking', 'http://example.com/']

    @staticmethod
    def background(delay):
        """A background script that adds its listener after `delay` ms."""
        return JS("""() => {
            const start = Date.now();
            while (Date.now() - start < %d) {}
            chrome.webRequest.onBeforeRequest.addListener(
                () => ({cancel: true}), {urls: ["http://example.com/blocked.svg"]}, ["blocking"]);
        }""" % delay)

    def early_page(self, extension):
        """The page that the browser opens as it starts again."""
        extension.startup()
        self.server.requests.clear()
        self.restart_from_profile('http://example.com/early')
        page = self.browser.page('http://example.com/early')
        page.wait_loaded('http://example.com/early')
        self.assertIn('/allowed.svg', self.server.requests)
        return page

    @staticmethod
    def wait_of(image, page):
        """How long the page waited for the image, in ms."""
        return page.eval(f'performance.getEntriesByName(new URL("{image}", location).href)'
                         '[0].duration')

    def test_an_early_request_waits_for_the_listener(self):
        extension = self.load_extension(
            use_addon_manager='permanent', manifest={'permissions': self.PERMISSIONS},
            background=self.background(500))
        self.early_page(extension)
        self.assertNotIn('/blocked.svg', self.server.requests)
        extension.unload()

    def test_it_waits_for_a_second_at_most(self):
        extension = self.load_extension(
            use_addon_manager='permanent', manifest={'permissions': self.PERMISSIONS},
            background=self.background(6000))
        page = self.early_page(extension)
        self.assertIn('/blocked.svg', self.server.requests)
        self.assertLess(self.wait_of('/blocked.svg', page), 3000)
        extension.unload()

    def test_a_slow_start_keeps_the_next_ones_wait(self):
        """An add-on that adds its listener too late once is still waited for
        at the browser's next start."""
        extension = self.load_extension(
            use_addon_manager='permanent', manifest={'permissions': self.PERMISSIONS},
            background=JS("""() => {
                const starts = Number(localStorage.starts || 0) + 1;
                localStorage.starts = starts;
                setTimeout(() => {
                    chrome.webRequest.onBeforeRequest.addListener(
                        () => ({cancel: true}), {urls: ["http://example.com/blocked.svg"]},
                        ["blocking"]);
                    chrome.test.sendMessage("added");
                }, [0, 15000, 500][starts - 1]);
            }"""))
        # The page opens within those 15 s, also on a busy machine.
        self.early_page(extension)
        self.assertIn('/blocked.svg', self.server.requests)
        # The listener of this slow start, not the first one's.
        extension.await_message('added')
        extension.await_message('added')
        self.server.requests.clear()
        self.restart_from_profile('http://example.com/early')
        page = self.browser.page('http://example.com/early')
        page.wait_loaded('http://example.com/early')
        self.assertIn('/allowed.svg', self.server.requests)
        self.assertNotIn('/blocked.svg', self.server.requests)
        extension.await_message('added')
        extension.unload()

    def test_a_listener_added_much_too_late_is_not_waited_for(self):
        """A listener that the add-on adds more than 20 s after the browser's
        start isn't one of its start: the next start holds no request for it."""
        extension = self.load_extension(
            use_addon_manager='permanent', manifest={'permissions': self.PERMISSIONS},
            background=JS("""() => {
                const starts = Number(localStorage.starts || 0) + 1;
                localStorage.starts = starts;
                // The third start adds none, so that a request would wait in vain.
                if (starts === 3) return;
                setTimeout(() => {
                    chrome.webRequest.onBeforeRequest.addListener(
                        () => ({cancel: true}), {urls: ["http://example.com/blocked.svg"]},
                        ["blocking"]);
                    chrome.test.sendMessage("added");
                }, [0, 30000][starts - 1]);
            }"""))
        self.early_page(extension)
        extension.await_message('added')
        extension.await_message('added', timeout=60)
        self.server.requests.clear()
        self.restart_from_profile('http://example.com/early')
        page = self.browser.page('http://example.com/early')
        page.wait_loaded('http://example.com/early')
        self.assertIn('/blocked.svg', self.server.requests)
        # A request that waits does so for a second.
        self.assertLess(self.wait_of('/blocked.svg', page) - self.wait_of('/allowed.svg', page), 700)
        extension.unload()

    def test_a_chrome_extension_holds_nothing(self):
        extension = self.load_extension(use_addon_manager='permanent', files={
            'manifest.json': {
                'manifest_version': 2, 'name': 'Chrome extension', 'version': '1',
                'permissions': self.PERMISSIONS,
                'background': {'scripts': ['background.js']},
            },
            'background.js': self.background(6000),
        })
        page = self.early_page(extension)
        self.assertIn('/blocked.svg', self.server.requests)
        self.assertLess(self.wait_of('/blocked.svg', page), 900)
        extension.unload()


class FirefoxRequestRulesTest(FirefoxTest):
    """A Firefox add-on's declarativeNetRequest rules follow Firefox (dubna#414):
    a wrong rule gets Firefox's error, the first of two equal rules comes first,
    a rule has its default priority, an empty excludedResourceTypes includes
    main_frame, "append" takes a request header of any name, a
    regexSubstitution is the whole new URL, an excluded domain wins over a
    longer one that isn't, and updateStaticRules() disables a regexFilter rule.
    A Chrome extension of the same code keeps Chromium's. The ports of Firefox's test_ext_dnr_*.js cover the rest."""

    routes = {path: (200, {'Content-Type': 'text/plain', 'Access-Control-Allow-Origin': '*'}, b'')
              for path in ('/from-a', '/a')}
    MANIFEST = {
        'manifest_version': 3,
        'permissions': ['declarativeNetRequest', 'declarativeNetRequestFeedback'],
        'host_permissions': ['<all_urls>'],
        'declarative_net_request': {
            'rule_resources': [{'id': 'static', 'enabled': True, 'path': 'static.json'}],
        },
    }
    STATIC_RULES = [{'id': 3, 'condition': {'regexFilter': r'//static\.'}, 'action': {'type': 'block'}}]
    BACKGROUND = JS(r"""async function() {
      const {declarativeNetRequest: dnr} = chrome;
      const error = call => Promise.resolve().then(call).then(() => null, e => e.message);
      const matches = async (type, url = "http://example.com/") => (await dnr.testMatchOutcome(
          {url, type})).matchedRules.map(({ruleId}) => ruleId);
      const set = (id, condition, action) => dnr.updateSessionRules(
          {removeRuleIds: [1, 2], addRules: [{id, condition, action}]});
      const example = {urlFilter: "example"};
      const headers = [{header: "x-a", operation: "append", value: "1"}];
      chrome.test.onMessage.addListener(async url => {
        const answers = {};
        answers.error = await error(() => set(1, {urlFilter: "||*x"}, {type: "block"})) ===
            "urlFilter should not start with '||*'";

        await dnr.updateSessionRules({addRules: [1, 2].map(id => ({
            id, condition: example, action: {type: "modifyHeaders", responseHeaders: headers}}))});
        answers.order = await matches("image");
        answers.priority = (await dnr.getSessionRules())[0].priority ?? null;

        await set(1, {excludedResourceTypes: []}, {type: "block"});
        answers.mainFrame = await matches("main_frame");

        answers.appendRefused = await error(
            () => set(1, example, {type: "modifyHeaders", requestHeaders: headers})) !== null;

        await set(1, {regexFilter: "/from-(\\w+)", resourceTypes: ["xmlhttprequest"]},
                  {type: "redirect", redirect: {regexSubstitution: `${url}\\1`}});
        answers.redirect = (await fetch(`${url}from-a`)).url.replace(url, "");

        await set(1, {requestDomains: ["www.example.com"],
                      excludedRequestDomains: ["example.com"]}, {type: "block"});
        answers.excluded = await matches("image", "http://www.example.com/");

        await dnr.updateStaticRules({rulesetId: "static", disableRuleIds: [3]});
        answers.disabledRegex = await matches("image", "http://static.example/");
        chrome.test.sendMessage("answers", answers);
      });
      chrome.test.sendMessage("ready");
    }""")

    def answers(self, extension):
        extension.startup()
        extension.await_message('ready')
        extension.send_message(self.server.url('/'))
        answers = extension.await_message('answers')
        extension.unload()
        return answers

    def test_firefox_add_on(self):
        extension = self.load_extension(manifest=self.MANIFEST, background=self.BACKGROUND,
                                        files={'static.json': self.STATIC_RULES})
        self.assertEqual(self.answers(extension), {
            'error': True,
            'order': [1, 2],
            'priority': 1,
            'mainFrame': [1],
            'appendRefused': False,
            'redirect': 'a',
            'excluded': [],
            'disabledRegex': [],
        })

    def test_chrome_extension(self):
        extension = self.load_extension(files={
            'manifest.json': {**self.MANIFEST, 'name': 'Chrome extension', 'version': '1',
                              'background': {'service_worker': 'background.js'}},
            'background.js': self.BACKGROUND,
            'static.json': self.STATIC_RULES,
        })
        self.assertEqual(self.answers(extension), {
            'error': False,
            'order': [2, 1],
            'priority': None,
            'mainFrame': [],
            'appendRefused': True,
            # The new URL starts with what the filter doesn't match, so it is no URL.
            'redirect': 'from-a',
            'excluded': [1],
            'disabledRegex': [3],
        })


class FirefoxRequestMethodsTest(FirefoxTest):
    """A Firefox add-on's declarativeNetRequest rules may name any request
    method, and match a request by its own (dubna#441): in static, dynamic and
    session rules, and after a restart. "other" is a method like any other
    there. A Chrome extension keeps Chromium's list, where "other" stands for
    every method that isn't in it."""

    hosts = ('example.com',)
    PATHS = ('/static', '/upper', '/dynamic', '/excluded', '/other', '/session')
    METHODS = ('GET', 'PUT', 'NONSIMPLE', 'PROPFIND')
    routes = {path: (200, {'Content-Type': 'text/html'}, b'<!doctype html><p>page')
              for path in ('/page', *PATHS)}
    ID = 'request-methods@test-extension'
    MANIFEST = {
        'manifest_version': 3,
        'permissions': ['declarativeNetRequest', 'declarativeNetRequestFeedback'],
        'host_permissions': ['<all_urls>'],
        'declarative_net_request': {
            'rule_resources': [{'id': 'static', 'enabled': True, 'path': 'static.json'}],
        },
    }
    BLOCK = {'type': 'block'}
    STATIC_RULES = [
        {'id': 1, 'action': BLOCK,
         'condition': {'urlFilter': '/static', 'requestMethods': ['propfind']}},
        # Not in lower case, so it is left out.
        {'id': 2, 'action': BLOCK,
         'condition': {'urlFilter': '/upper', 'requestMethods': ['PROPFIND']}},
    ]
    DYNAMIC_RULES = [
        {'id': 1, 'priority': 1, 'action': BLOCK,
         'condition': {'urlFilter': '/dynamic', 'requestMethods': ['put', 'propfind']}},
        {'id': 2, 'priority': 1, 'action': BLOCK,
         'condition': {'urlFilter': '/excluded', 'excludedRequestMethods': ['put', 'propfind']}},
        {'id': 3, 'priority': 1, 'action': BLOCK,
         'condition': {'urlFilter': '/other', 'requestMethods': ['other']}},
    ]
    SESSION_RULES = [
        {'id': 1, 'priority': 1, 'action': BLOCK,
         'condition': {'regexFilter': '/sess', 'requestMethods': ['propfind']}},
    ]
    BACKGROUND = JS(r"""function() {
      const {declarativeNetRequest: dnr} = chrome;
      chrome.test.onMessage.addListener(async (name, ...args) => {
        const answer = await Promise.resolve().then(() => dnr[name](...args)).then(
            result => result ?? null, () => "error");
        chrome.test.sendMessage("answer", answer);
      });
      chrome.test.sendMessage("ready");
    }""")

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        head_dnr.serve_every_method(cls.server)

    def call(self, extension, name, *args):
        extension.send_message(name, *args)
        return extension.await_message('answer')

    def blocked(self):
        """The methods that don't get through, by path."""
        page = self.open_tab('http://example.com/page')
        self.addCleanup(self.browser.close_target, page)
        return page.eval(f"""(async () => {{
            const blocked = {{}};
            for (const path of {json.dumps(self.PATHS)}) {{
              blocked[path] = [];
              for (const method of {json.dumps(self.METHODS)}) {{
                await fetch(path, {{method, cache: "no-store"}}).catch(
                    () => blocked[path].push(method));
              }}
            }}
            return blocked;
        }})()""")

    def test_firefox_add_on(self):
        extension = self.load_extension(
            use_addon_manager='permanent', background=self.BACKGROUND,
            manifest={**self.MANIFEST, 'browser_specific_settings': {'gecko': {'id': self.ID}}},
            files={'static.json': self.STATIC_RULES})
        extension.startup()
        extension.await_message('ready')
        self.assertIsNone(self.call(extension, 'updateDynamicRules',
                                    {'addRules': self.DYNAMIC_RULES}))
        self.assertIsNone(self.call(extension, 'updateSessionRules',
                                    {'addRules': self.SESSION_RULES}))
        self.assertEqual(self.call(extension, 'getDynamicRules'), self.DYNAMIC_RULES)
        self.assertEqual(self.call(extension, 'getSessionRules'), self.SESSION_RULES)
        blocked = {
            '/static': ['PROPFIND'],
            '/upper': [],
            '/dynamic': ['PUT', 'PROPFIND'],
            '/excluded': ['GET', 'NONSIMPLE'],
            '/other': [],
            '/session': ['PROPFIND'],
        }
        self.assertEqual(self.blocked(), blocked)
        self.doCleanups()  # Close the tab while its browser still runs.
        for method, rules in (('propfind', [1]), ('nonsimple', []), ('put', [1])):
            outcome = self.call(extension, 'testMatchOutcome', {
                'url': 'http://example.com/dynamic', 'type': 'xmlhttprequest', 'method': method})
            self.assertEqual([rule['ruleId'] for rule in outcome['matchedRules']], rules, method)

        self.restart_from_profile()
        extension.wakeup_background()
        extension.await_message('ready')
        self.assertEqual(self.call(extension, 'getDynamicRules'), self.DYNAMIC_RULES)
        self.assertEqual(self.blocked(), {**blocked, '/session': []})
        # A change writes the kept rules again.
        self.assertIsNone(self.call(extension, 'updateDynamicRules', {'removeRuleIds': [3]}))
        self.assertEqual(self.call(extension, 'getDynamicRules'), self.DYNAMIC_RULES[:2])
        self.assertEqual(self.blocked(), {**blocked, '/session': []})
        extension.unload()

    def test_chrome_extension(self):
        extension = self.load_extension(files={
            'manifest.json': {**self.MANIFEST, 'name': 'Chrome extension', 'version': '1',
                              'background': {'service_worker': 'background.js'}},
            'background.js': self.BACKGROUND,
            'static.json': self.STATIC_RULES,
        })
        extension.startup()
        extension.await_message('ready')
        self.assertEqual(self.call(extension, 'updateDynamicRules',
                                   {'addRules': self.DYNAMIC_RULES}), 'error')
        self.assertIsNone(self.call(extension, 'updateDynamicRules',
                                    {'addRules': self.DYNAMIC_RULES[2:]}))
        self.assertEqual(self.blocked(), {
            **{path: [] for path in self.PATHS}, '/other': ['NONSIMPLE', 'PROPFIND']})
        extension.unload()


class FirefoxResourceTypesTest(FirefoxTest):
    """A Firefox add-on's declarativeNetRequest rules may name Firefox's
    resource types (dubna#447), in static, dynamic and session rules, and after
    a restart. They match the requests that webRequest gives those types here:
    a JSON module is "json" and no "script", and an image of a srcset is
    "imageset" and no "image". A Chrome extension keeps Chromium's list, where a JSON module is a script.
    FirefoxRequestTypesTest has the other types that requests have."""

    hosts = ('example.com',)
    PATHS = ('/static', '/scripts', '/excluded', '/none', '/any', '/session', '/set', '/image')
    KINDS = {
        'json': ('application/json', b'{}'),
        'js': ('text/javascript', b'export default 1;'),
        'svg': ('image/svg+xml', b'<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>'),
    }
    routes = {
        '/page': (200, {'Content-Type': 'text/html'}, b"""<!doctype html><script>
            const loads = {
              json: url => import(url, {with: {type: "json"}}),
              js: url => import(url),
              svg: url => new Promise((resolve, reject) => {
                const image = new Image();
                image.onload = resolve;
                image.onerror = reject;
                image.srcset = url;
              }),
            };
            // The kinds that don't load, by path.
            async function blocked(paths) {
              const result = {};
              for (const path of paths) {
                result[path] = [];
                for (const [kind, load] of Object.entries(loads)) {
                  await load(`${path}.${kind}`).catch(() => result[path].push(kind));
                }
              }
              return result;
            }</script>"""),
        **{f'{path}.{kind}': (200, {'Content-Type': mime, 'Cache-Control': 'no-store'}, body)
           # One loop: a second one doesn't see the class's names.
           for path, (kind, (mime, body)) in itertools.product(PATHS, KINDS.items())},
    }
    ID = 'resource-types@test-extension'
    MANIFEST = FirefoxRequestMethodsTest.MANIFEST
    BACKGROUND = FirefoxRequestMethodsTest.BACKGROUND
    call = FirefoxRequestMethodsTest.call
    BLOCK = {'type': 'block'}
    STATIC_RULES = [
        {'id': 1, 'action': BLOCK, 'condition': {'urlFilter': '/static', 'resourceTypes': ['json']}},
    ]
    DYNAMIC_RULES = [
        {'id': 11, 'priority': 1, 'action': BLOCK,
         'condition': {'urlFilter': '/scripts', 'resourceTypes': ['script']}},
        {'id': 12, 'priority': 1, 'action': BLOCK,
         'condition': {'urlFilter': '/excluded', 'excludedResourceTypes': ['json', 'xslt']}},
        {'id': 13, 'priority': 1, 'action': BLOCK,
         'condition': {'urlFilter': '/none',
                       'resourceTypes': ['object_subrequest', 'speculative', 'web_manifest',
                                         'xml_dtd', 'xslt']}},
        {'id': 14, 'priority': 1, 'action': BLOCK, 'condition': {'urlFilter': '/any'}},
        {'id': 15, 'priority': 1, 'action': BLOCK,
         'condition': {'urlFilter': '/beacon', 'resourceTypes': ['beacon']}},
    ]
    SESSION_RULES = [
        {'id': 21, 'priority': 1, 'action': BLOCK,
         'condition': {'regexFilter': '/sess', 'resourceTypes': ['json']}},
        {'id': 22, 'priority': 1, 'action': BLOCK,
         'condition': {'urlFilter': '/set', 'resourceTypes': ['imageset'],
                       'excludedResourceTypes': ['image']}},
        {'id': 24, 'priority': 1, 'action': BLOCK,
         'condition': {'urlFilter': '/image', 'resourceTypes': ['image']}},
    ]

    def blocked(self):
        page = self.open_tab('http://example.com/page')
        self.addCleanup(self.browser.close_target, page)
        return page.eval(f'blocked({json.dumps(self.PATHS)})')

    def test_firefox_add_on(self):
        extension = self.load_extension(
            use_addon_manager='permanent', background=self.BACKGROUND,
            manifest={**self.MANIFEST, 'browser_specific_settings': {'gecko': {'id': self.ID}}},
            files={'static.json': self.STATIC_RULES})
        extension.startup()
        extension.await_message('ready')
        self.assertIsNone(self.call(extension, 'updateDynamicRules',
                                    {'addRules': self.DYNAMIC_RULES}))
        self.assertIsNone(self.call(extension, 'updateSessionRules',
                                    {'addRules': self.SESSION_RULES}))
        self.assertEqual(self.call(extension, 'getDynamicRules'), self.DYNAMIC_RULES)
        self.assertEqual(self.call(extension, 'getSessionRules'), self.SESSION_RULES)
        self.assertEqual(self.call(extension, 'updateSessionRules', {'addRules': [
            {'id': 23, 'action': self.BLOCK,
             'condition': {'resourceTypes': ['json'], 'excludedResourceTypes': ['json']}}]}),
            'error')
        blocked = {
            '/static': ['json'],
            '/scripts': ['js'],
            '/excluded': ['js', 'svg'],
            '/none': [],
            '/any': ['json', 'js', 'svg'],
            '/session': ['json'],
            '/set': ['svg'],
            '/image': [],
        }
        self.assertEqual(self.blocked(), blocked)
        self.doCleanups()  # Close the tab while its browser still runs.
        for path, type_name, rules in (
                ('/static', 'json', [1]), ('/static', 'script', []),
                ('/scripts', 'json', []), ('/scripts', 'script', [11]),
                ('/excluded', 'json', []), ('/excluded', 'main_frame', [12]),
                ('/excluded', 'xslt', []), ('/excluded', 'beacon', [12]),
                ('/none', 'xslt', [13]), ('/none', 'stylesheet', []), ('/none', 'other', []),
                ('/none', 'speculative', [13]), ('/none', 'json', []), ('/none', 'beacon', []),
                ('/any', 'main_frame', []), ('/any', 'json', [14]), ('/any', 'web_manifest', [14]),
                ('/beacon', 'beacon', [15]), ('/beacon', 'ping', []), ('/beacon', 'xslt', []),
                ('/session', 'json', [21]), ('/set', 'imageset', [22]), ('/set', 'image', []),
                ('/image', 'imageset', []), ('/image', 'image', [24])):
            outcome = self.call(extension, 'testMatchOutcome',
                                {'url': f'http://example.com{path}', 'type': type_name})
            self.assertEqual([rule['ruleId'] for rule in outcome['matchedRules']], rules,
                             (path, type_name))

        self.restart_from_profile()
        extension.wakeup_background()
        extension.await_message('ready')
        self.assertEqual(self.call(extension, 'getDynamicRules'), self.DYNAMIC_RULES)
        self.assertEqual(self.blocked(), {**blocked, '/session': [], '/set': []})
        extension.unload()

    def test_chrome_extension(self):
        extension = self.load_extension(files={
            'manifest.json': {**self.MANIFEST, 'name': 'Chrome extension', 'version': '1',
                              'background': {'service_worker': 'background.js'}},
            'background.js': self.BACKGROUND,
            'static.json': self.STATIC_RULES,
        })
        extension.startup()
        extension.await_message('ready')
        self.assertEqual(self.call(extension, 'updateDynamicRules',
                                   {'addRules': self.DYNAMIC_RULES}), 'error')
        self.assertEqual(self.call(extension, 'testMatchOutcome',
                                   {'url': 'http://example.com/', 'type': 'json'}), 'error')
        self.assertIsNone(self.call(extension, 'updateDynamicRules',
                                    {'addRules': self.DYNAMIC_RULES[:1]}))
        self.assertEqual(self.blocked(),
                         {**{path: [] for path in self.PATHS}, '/scripts': ['json', 'js']})
        extension.unload()


class FirefoxRequestTypesTest(FirefoxTest):
    """webRequest and declarativeNetRequest name a request as Firefox does
    (dubna#453): a web app manifest, an XSLT style sheet, a beacon beside a
    link's ping, a worklet's script, a WebTransport connection, and an image of
    a srcset or <picture> beside another (dubna#552). A listener and a rule for
    a type get the requests of that type alone."""

    # Chromium has XSLT off, but for sites in its deprecation trial.
    browser_args = (*FirefoxTest.browser_args, '--enable-blink-features=XSLT')
    # Only keeps the WebTransport connection on this machine.
    hosts = ('example.com',)
    # The path of each kind of request, and its type.
    KINDS = {'beacon': 'beacon', 'ping': 'ping', 'manifest': 'web_manifest', 'xslt': 'xslt',
             'worklet': 'script', 'transport': 'other', 'image': 'image',
             'srcset': 'imageset', 'picture': 'imageset'}
    routes = {
        # A secure context, as it is on 127.0.0.1, for worklets and WebTransport.
        '/page': (200, {'Content-Type': 'text/html'}, b"""<!doctype html>
            <link rel="icon" href="data:,"><link rel="manifest" href="/kept/manifest">
            <a href="#there" ping="/kept/ping /blocked/ping">link</a>
            <script>
            function load() {
              document.querySelector("a").click();
              for (const path of ["kept", "blocked"]) {
                navigator.sendBeacon(`/${path}/beacon`, "data");
                new OfflineAudioContext(1, 1, 44100).audioWorklet.addModule(
                    `/${path}/worklet`).catch(() => {});
                const transport = new WebTransport(`https://example.com/${path}/transport`);
                transport.ready.catch(() => {});
                transport.closed.catch(() => {});
                document.body.insertAdjacentHTML("beforeend", `<img src="/${path}/image">
                    <img srcset="/${path}/srcset">
                    <picture><source srcset="/${path}/picture"><img src="data:,"></picture>`);
                const frame = document.createElement("iframe");
                frame.src = `/${path}.xml`;
                document.body.append(frame);
              }
            }</script>"""),
        **{f'/{path}.xml': (200, {'Content-Type': 'text/xml'},
                            f'<?xml version="1.0"?><?xml-stylesheet type="text/xsl" '
                            f'href="/{path}/xslt"?><data/>'.encode())
           for path in ('kept', 'blocked')},
        '/kept/manifest': (200, {'Content-Type': 'application/manifest+json'}, b'{}'),
        '/kept/worklet': (200, {'Content-Type': 'text/javascript'}, b''),
        **{f'/kept/{kind}': (200, {'Content-Type': 'image/svg+xml'},
                             b'<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>')
           for kind in ('image', 'srcset', 'picture')},
        '/kept/xslt': (200, {'Content-Type': 'text/xml'}, b"""<xsl:stylesheet version="1.0"
            xmlns:xsl="http://www.w3.org/1999/XSL/Transform"><xsl:template match="/">
            <html><body>made</body></html></xsl:template></xsl:stylesheet>"""),
    }

    def rules(self):
        """For each kind a rule of its own type, and one of every other type,
        which must not match."""
        for number, (kind, type_name) in enumerate(self.KINDS.items(), 1):
            for rule_id, path, types in (
                    (number, 'blocked', [type_name]),
                    (100 + number, 'kept', [name for name in RESOURCE_TYPES if name != type_name])):
                yield {'id': rule_id, 'action': {'type': 'block'},
                       'condition': {'urlFilter': f'/{path}/{kind}|', 'resourceTypes': types}}

    def test_types(self):
        rules = list(self.rules())
        extension = self.load_extension(
            manifest={
                'permissions': ['webRequest', 'declarativeNetRequest',
                                'declarativeNetRequestFeedback', 'privacy', '<all_urls>'],
            },
            background=JS(r"""async function(types, rules) {
      const state = {seen: {}, filtered: {}, matched: {}};
      const pathOf = url => /\/(?:kept|blocked)\/.*/.exec(url)?.[0];
      browser.webRequest.onBeforeRequest.addListener(({url, type}) => {
        if (pathOf(url)) {
          state.seen[pathOf(url)] = type;
        }
      }, {urls: ["<all_urls>"]});
      for (const name of types) {
        browser.webRequest.onBeforeRequest.addListener(({url}) => {
          if (pathOf(url)) {
            (state.filtered[pathOf(url)] ??= {})[name] = true;
          }
        }, {urls: ["<all_urls>"], types: [name]});
      }
      browser.declarativeNetRequest.onRuleMatchedDebug.addListener(({rule, request}) => {
        state.matched[rule.ruleId] = [pathOf(request.url), request.type];
      });
      browser.test.onMessage.addListener(() => browser.test.sendMessage("state", state));
      // This browser has a link's pings off.
      await browser.privacy.websites.hyperlinkAuditingEnabled.set({value: true});
      await browser.declarativeNetRequest.updateSessionRules({addRules: rules});
      browser.test.sendMessage("ready");
    }""", json.dumps(RESOURCE_TYPES), json.dumps(rules)))
        extension.startup()
        extension.await_message('ready')

        page = self.open_tab(self.server.url('/page'))
        self.addCleanup(self.browser.close_target, page)
        page.eval('load()')
        # The browser reads a manifest only when something asks for it.
        page.call('Page.getAppManifest')
        page.eval('document.querySelector("link[rel=manifest]").href = "/blocked/manifest"')
        page.call('Page.getAppManifest')

        def state():
            extension.send_message('state')
            return extension.await_message('state')

        seen = {f'/{path}/{kind}': type_name for path in ('kept', 'blocked')
                for kind, type_name in self.KINDS.items()}
        wait_for(lambda: len(state()['seen']) == len(seen)
                 and len(state()['matched']) >= len(self.KINDS), what='the requests and the rules')
        result = state()
        self.assertEqual(result['seen'], seen)
        self.assertEqual(result['filtered'], {path: {type_name: True}
                                              for path, type_name in seen.items()})
        self.assertEqual(result['matched'], {
            str(number): [f'/blocked/{kind}', type_name]
            for number, (kind, type_name) in enumerate(self.KINDS.items(), 1)})
        # The test's server has no WebTransport.
        kept = {f'/kept/{kind}' for kind in self.KINDS if kind != 'transport'}
        wait_for(lambda: kept <= set(self.server.requests), what='the requests that no rule blocks')
        self.assertFalse([path for path in self.server.requests if path.startswith('/blocked/')])
        extension.unload()


class FirefoxWorkerUrlTest(FirefoxTest):
    """A dedicated, a shared and a service worker's request to another site has
    the worker's script as its originUrl in webRequest, whatever the referrer
    says (dubna#552)."""

    hosts = ('example.com',)
    WORKERS = ('dedicated', 'shared', 'service')
    routes = {
        '/page': (200, {'Content-Type': 'text/html'}, b"""<!doctype html><script>
            new Worker("/dedicated.js");
            new SharedWorker("/shared.js");
            navigator.serviceWorker.register("/service.js");
            </script>"""),
        **{f'/{name}.js': (200, {'Content-Type': 'text/javascript'},
                           f"""fetch("http://example.com/{name}",
                                {{mode: "no-cors", referrerPolicy: "no-referrer"}});""".encode())
           for name in WORKERS},
        **{f'/{name}': (200, {'Content-Type': 'text/plain'}, b'') for name in WORKERS},
    }

    def test_worker_to_another_site(self):
        extension = self.load_extension(
            manifest={'permissions': ['webRequest', '<all_urls>']},
            background=JS("""function() {
      const origins = {};
      browser.webRequest.onBeforeRequest.addListener(({url, originUrl}) => {
        origins[new URL(url).pathname.slice(1)] = originUrl;
      }, {urls: ["http://example.com/*"]});
      browser.test.onMessage.addListener(() => browser.test.sendMessage("origins", origins));
      browser.test.sendMessage("ready");
    }"""))
        extension.startup()
        extension.await_message('ready')
        page = self.open_tab(self.server.url('/page'))
        self.addCleanup(self.browser.close_target, page)

        def origins():
            extension.send_message('get')
            return extension.await_message('origins')

        wait_for(lambda: len(origins()) == len(self.WORKERS), what="the workers' requests")
        self.assertEqual(origins(), {name: self.server.url(f'/{name}.js')
                                     for name in self.WORKERS})
        extension.unload()


class FirefoxLoginHeadersTest(FirefoxTest):
    """onBeforeSendHeaders comes again for the request with an add-on's login,
    as in Firefox. The headers have gone by then, so an answer that changes
    them changes nothing, and must not crash the browser."""

    def test_headers_after_login(self):
        login = 'Basic ' + base64.b64encode(b'user:pass').decode()

        def page(headers):
            if headers.get('Authorization') == login:
                return 200, {'Content-Type': 'text/html'}, b'<!doctype html><p>logged in'
            return 401, {'WWW-Authenticate': 'Basic realm="add-on"'}, b''

        server = Server({'/login': page})
        self.addCleanup(server.stop)
        extension = self.load_extension(
            manifest={'permissions': ['webRequest', 'webRequestBlocking', 'http://127.0.0.1/*']},
            background=JS(r"""function() {
    const filter = {urls: ["http://127.0.0.1/login"]};
    let count = 0;
    browser.webRequest.onBeforeSendHeaders.addListener(({requestHeaders}) => {
      count += 1;
      return {requestHeaders: [...requestHeaders, {name: "X-Count", value: `${count}`}]};
    }, filter, ["blocking", "requestHeaders"]);
    browser.webRequest.onAuthRequired.addListener(
      () => ({authCredentials: {username: "user", password: "pass"}}), filter, ["blocking"]);
    browser.webRequest.onCompleted.addListener(
      () => browser.test.sendMessage("completed", count), filter);
    browser.test.sendMessage("ready");
  }"""))
        extension.startup()
        extension.await_message('ready')
        tab = self.browser.new_tab(server.url('/login'))
        self.addCleanup(self.browser.close_target, tab)
        self.assertEqual(extension.await_message('completed'), 2)
        wait_for(lambda: tab.eval('document.body?.innerText') == 'logged in', what='the page')
        extension.unload()



class FirefoxLateRequestDetailsTest(FirefoxTest):
    """An add-on that listens to a request's end alone gets originUrl and the
    rest too: they are made for the first event that one of its listeners
    matches (dubna#427)."""
    hosts = ('example.com',)
    routes = {
        '/page': (200, {'Content-Type': 'text/html'},
                  b'<!doctype html><link rel="icon" href="data:,"><p>page'),
        '/data': (200, {'Content-Type': 'text/plain'}, b'data'),
    }

    def test_details_at_the_end(self):
        extension = self.load_extension(
            manifest={'permissions': ['webRequest', '*://example.com/*']},
            background=JS(r"""function() {
    browser.webRequest.onCompleted.addListener(
      details => browser.test.sendMessage("completed", details),
      {urls: ["*://example.com/data"], types: ["xmlhttprequest"]});
  }"""))
        extension.startup()
        tab = self.open_tab('http://example.com/page')
        self.addCleanup(self.browser.close_target, tab)
        tab.eval('fetch("/data").then(response => response.text())')
        details = extension.await_message('completed')
        page = 'http://example.com/page'
        self.assertEqual((details['originUrl'], details['documentUrl']), (page, page))
        self.assertEqual((details['type'], details['cookieStoreId'], details['incognito'],
                          details['thirdParty'], details['frameAncestors']),
                         ('xmlhttprequest', 'firefox-default', False, False, []))
        self.assertGreater(details['requestSize'], 0)
        self.assertGreater(details['responseSize'], 0)
        extension.unload()


class FirefoxTabPlacesTest(FirefoxTest):
    """What the ports of Firefox's tab, group and split view tests don't check
    (dubna#428). A tab manager's calls must not show a tab for a moment: a
    copy in the background and a tab or group that goes to another window
    leave the active tab as it is, and tell the add-on so. Chrome extensions
    keep Chromium's events."""

    hosts = ('mochi.test',)
    routes = {f'/{name}.html': (200, {'Content-Type': 'text/html'},
                                f'<!DOCTYPE html><title>{name}</title>'.encode())
              for name in ('first', 'second')}
    # What the checks below share: the events in the order in which they come.
    EVENTS = """
      const events = [];
      const note = (api, name, describe) => browser[api][name].addListener(
          (...args) => events.push([`${api}.${name}`, ...describe(...args)]));
      note("tabs", "onActivated", ({tabId, windowId}) => [tabId, windowId]);
      note("tabs", "onCreated", ({id, index, active}) => [id, index, active]);
      note("tabs", "onDetached", id => [id]);
      note("tabs", "onAttached", (id, {newPosition}) => [id, newPosition]);
      note("tabGroups", "onCreated", ({id}) => [id]);
      note("tabGroups", "onRemoved", ({id}) => [id]);
      note("tabGroups", "onMoved", ({id}) => [id]);
      note("tabGroups", "onUpdated", ({id}) => [id]);
      const activeTab = async windowId =>
          (await browser.tabs.query({windowId, active: true}))[0].id;
      // Late events get some time to come.
      const eventsSoFar = async () => {
        await new Promise(resolve => setTimeout(resolve, 300));
        return events.splice(0);
      };
    """

    def run_steps(self, steps, **options):
        extension = self.load_extension(
            manifest={'permissions': ['tabs', 'tabGroups']}, **options,
            background=JS('async function () {' + self.EVENTS + steps
                          + 'browser.test.sendMessage("done"); }'))
        extension.startup()
        extension.await_message('done')
        extension.unload()

    def test_duplicate_in_the_background(self):
        self.run_steps("""
          const {id: windowId, tabs: [first]} = await browser.windows.create(
              {url: "http://mochi.test:8888/first.html"});
          const last = await browser.tabs.create({windowId, active: false});
          await eventsSoFar();
          const copy = await browser.tabs.duplicate(first.id, {active: false});
          browser.test.assertEq(1, copy.index, "next to its original");
          browser.test.assertFalse(copy.active, "in the background");
          browser.test.assertDeepEq([["tabs.onCreated", copy.id, 1, false]],
                                    await eventsSoFar(), "one event, and no activation");
          browser.test.assertEq(first.id, await activeTab(windowId), "the active tab stays");
          browser.test.assertEq(2, (await browser.tabs.get(last.id)).index, "the last tab");
          let tab;
          for (let i = 0; i < 100 && tab?.title !== "first"; i++) {
            await new Promise(resolve => setTimeout(resolve, 100));
            tab = await browser.tabs.get(copy.id);
          }
          browser.test.assertEq("first", tab.title, "the copy loads in the background");
          await browser.windows.remove(windowId);
        """)

    def test_group_moves_between_private_windows(self):
        self.run_steps("""
          const {id: from} = await browser.windows.create({incognito: true});
          const {id: to} = await browser.windows.create({incognito: true});
          const {id} = await browser.tabs.create({windowId: from, active: false});
          const groupId = await browser.tabs.group(
              {tabIds: id, createProperties: {windowId: from}});
          await browser.tabGroups.move(groupId, {windowId: to, index: 0});
          browser.test.assertEq(to, (await browser.tabs.get(id)).windowId, "in the other window");
          await browser.windows.remove(from);
          await browser.windows.remove(to);
        """, incognito_override='spanning')

    def test_pinned_tab_keeps_its_pin_in_another_window(self):
        self.run_steps("""
          const {id: from} = await browser.windows.create({});
          const {id: to, tabs: [other]} = await browser.windows.create({});
          const {id} = await browser.tabs.create({windowId: from, pinned: true, active: false});
          await eventsSoFar();
          const [moved] = await browser.tabs.move(id, {windowId: to, index: 0});
          browser.test.assertDeepEq([true, 0, to], [moved.pinned, moved.index, moved.windowId],
                                    "pinned in the other window");
          browser.test.assertDeepEq([["tabs.onDetached", id], ["tabs.onAttached", id, 0]],
                                    await eventsSoFar(), "no activation");
          browser.test.assertEq(other.id, await activeTab(to), "the active tab stays");
          await browser.windows.remove(from);
          await browser.windows.remove(to);
        """)

    def test_move_into_the_middle_of_a_group_of_another_window(self):
        self.run_steps("""
          const {id: from} = await browser.windows.create({});
          const {id: to, tabs: [other]} = await browser.windows.create({});
          const tabIds = [];
          for (let i = 0; i < 2; i++) {
            tabIds.push((await browser.tabs.create({windowId: to, active: false})).id);
          }
          const groupId = await browser.tabs.group({tabIds, createProperties: {windowId: to}});
          const {id} = await browser.tabs.create({windowId: from, active: false});
          await eventsSoFar();
          const [moved] = await browser.tabs.move(id, {windowId: to, index: 2});
          browser.test.assertDeepEq([2, groupId], [moved.index, moved.groupId], "in the group");
          browser.test.assertDeepEq([["tabs.onDetached", id], ["tabs.onAttached", id, 2]],
                                    await eventsSoFar(), "no activation, and no group event");
          browser.test.assertEq(other.id, await activeTab(to), "the active tab stays");
          await browser.windows.remove(from);
          await browser.windows.remove(to);
        """)

    def test_refused_update_changes_nothing(self):
        self.run_steps("""
          const {id: windowId, tabs: [first]} = await browser.windows.create({});
          const {id} = await browser.tabs.create({windowId, active: false});
          await eventsSoFar();
          for (const wrong of [{openerTabId: 1000000000}, {openerTabId: id},
                               {successorTabId: 1000000000}, {url: "about:addons"}]) {
            await browser.test.assertRejects(
                browser.tabs.update(id, {active: true, pinned: true, ...wrong}), /./,
                `refuses ${JSON.stringify(wrong)}`);
            browser.test.assertDeepEq([], await eventsSoFar(), "nothing happened");
            browser.test.assertEq(first.id, await activeTab(windowId), "the active tab stays");
            browser.test.assertFalse((await browser.tabs.get(id)).pinned, "not pinned");
          }
          await browser.windows.remove(windowId);
        """)

    # A group with the active tab of its window goes to another window.
    MOVE_GROUP = """
      const {id: from, tabs: [stays]} = await browser.windows.create({});
      const {id: to, tabs: [other]} = await browser.windows.create({});
      const {id} = await browser.tabs.create({windowId: from});
      const groupId = await browser.tabs.group({tabIds: [id], createProperties: {windowId: from}});
      await eventsSoFar();
      await browser.tabGroups.move(groupId, {windowId: to, index: 0});
      const found = await eventsSoFar();
      const groupEvents = found.filter(([name]) => name.startsWith("tabGroups."));
    """

    def test_group_with_the_active_tab_moves_to_another_window(self):
        self.run_steps(self.MOVE_GROUP + """
          browser.test.assertDeepEq([["tabGroups.onMoved", groupId]], groupEvents,
                                    "the group lives on");
          browser.test.assertDeepEq(
              [["tabs.onActivated", stays.id, from]],
              found.filter(([name]) => name === "tabs.onActivated"),
              "only the old window has another active tab");
          browser.test.assertEq(other.id, await activeTab(to), "the active tab stays");
          await browser.windows.remove(from);
          await browser.windows.remove(to);
        """)

    def test_chrome_extension_keeps_chromiums_group_events(self):
        extension = self.load_extension(files={
            'manifest.json': {'manifest_version': 3, 'name': 'Chrome extension', 'version': '1',
                              'permissions': ['tabs', 'tabGroups'],
                              'background': {'service_worker': 'background.js'}},
            'background.js': JS('async function () { const browser = chrome;' + self.EVENTS
                                + self.MOVE_GROUP + """
              const names = groupEvents.map(([name]) => name);
              await browser.windows.remove(from);
              await browser.windows.remove(to);
              chrome.test.sendMessage("names", names);
            }"""),
        })
        extension.startup()
        self.assertEqual(extension.await_message('names'),
                         ['tabGroups.onRemoved', 'tabGroups.onCreated', 'tabGroups.onUpdated'])
        extension.unload()

    def test_chrome_extension_sees_chromiums_events_of_an_add_ons_move(self):
        listener = self.load_extension(files={
            'manifest.json': {'manifest_version': 3, 'name': 'Chrome extension', 'version': '1',
                              'permissions': ['tabs', 'tabGroups'],
                              'background': {'service_worker': 'background.js'}},
            'background.js': JS('async function () { const browser = chrome;' + self.EVENTS + """
              chrome.test.onMessage.addListener(async () => {
                const names = (await eventsSoFar()).map(([name]) => name)
                    .filter(name => name.startsWith("tabGroups."));
                // Without the events of the group's creation.
                chrome.test.sendMessage(
                    "names", names.slice(names.indexOf("tabGroups.onRemoved")));
              });
              chrome.test.sendMessage("listening");
            }"""),
        })
        listener.startup()
        listener.await_message('listening')
        add_on = self.load_extension(
            manifest={'permissions': ['tabs', 'tabGroups']},
            background=JS('async function () {' + self.EVENTS + self.MOVE_GROUP + """
              browser.test.onMessage.addListener(async () => {
                await browser.windows.remove(from);
                await browser.windows.remove(to);
                browser.test.sendMessage("closed");
              });
              browser.test.sendMessage("moved");
            }"""))
        add_on.startup()
        add_on.await_message('moved')
        listener.send_message('names')
        self.assertEqual(listener.await_message('names'),
                         ['tabGroups.onRemoved', 'tabGroups.onCreated', 'tabGroups.onUpdated'])
        add_on.send_message('close')
        add_on.await_message('closed')
        add_on.unload()
        listener.unload()

    # A group of two tabs, the left one active, goes to another window (dubna#437).
    MOVE_TWO_TABS = """
      const {id: from, tabs: [stays]} = await browser.windows.create({});
      const {id: to} = await browser.windows.create({});
      const {id: left} = await browser.tabs.create({windowId: from});
      const {id: right} = await browser.tabs.create({windowId: from, active: false});
      const groupId = await browser.tabs.group(
          {tabIds: [left, right], createProperties: {windowId: from}});
      await eventsSoFar();
      await browser.tabGroups.move(groupId, {windowId: to, index: 0});
      const moved = await eventsSoFar();
    """

    def test_group_of_two_tabs_moves_tab_by_tab(self):
        self.run_steps(self.MOVE_TWO_TABS + """
          browser.test.assertDeepEq([
            ["tabs.onDetached", right],
            ["tabs.onAttached", right, 0],
            ["tabs.onDetached", left],
            ["tabs.onAttached", left, 0],
            ["tabGroups.onMoved", groupId],
            ["tabs.onActivated", stays.id, from],
          ], moved, "the active tab moves last, then the old window has another active tab");
          await browser.windows.remove(from);
          await browser.windows.remove(to);
        """)

    def test_chrome_extension_sees_chromiums_order_of_an_add_ons_calls(self):
        listener = self.load_extension(files={
            'manifest.json': {'manifest_version': 3, 'name': 'Chrome extension', 'version': '1',
                              'permissions': ['tabs', 'tabGroups'],
                              'background': {'service_worker': 'background.js'}},
            'background.js': JS('async function () { const browser = chrome;' + self.EVENTS + """
              chrome.test.onMessage.addListener(async () =>
                  chrome.test.sendMessage("events", await eventsSoFar()));
              chrome.test.sendMessage("listening");
            }"""),
        })
        listener.startup()
        listener.await_message('listening')
        add_on = self.load_extension(
            manifest={'permissions': ['tabs', 'tabGroups']},
            background=JS('async function () {' + self.EVENTS + self.MOVE_TWO_TABS + """
              browser.test.onMessage.addListener(async msg => {
                if (msg === "regroup") {
                  const group = {tabIds: right, createProperties: {windowId: to}};
                  const first = await browser.tabs.group(group);
                  const second = await browser.tabs.group(group);
                  browser.test.sendMessage("regrouped", [first, second]);
                } else {
                  await browser.windows.remove(from);
                  await browser.windows.remove(to);
                  browser.test.sendMessage("closed");
                }
              });
              browser.test.sendMessage("moved", {left, right, stays: stays.id, from});
            }"""))
        add_on.startup()
        ids = add_on.await_message('moved')
        listener.send_message('events')
        events = [event for event in listener.await_message('events')
                  if event[0].startswith('tabs.')]
        # Without the events of the two windows and their tabs.
        first = next(i for i, event in enumerate(events) if event[0] == 'tabs.onDetached')
        self.assertEqual(events[first:], [
            ['tabs.onDetached', ids['right']],
            ['tabs.onDetached', ids['left']],
            ['tabs.onActivated', ids['stays'], ids['from']],
            ['tabs.onAttached', ids['left'], 0],
            ['tabs.onAttached', ids['right'], 1]])

        add_on.send_message('regroup')
        old, new = add_on.await_message('regrouped')
        listener.send_message('events')
        self.assertEqual([event for event in listener.await_message('events')
                          if event[0] in ('tabGroups.onCreated', 'tabGroups.onRemoved')],
                         [['tabGroups.onCreated', old],
                          ['tabGroups.onRemoved', old],
                          ['tabGroups.onCreated', new]])
        add_on.send_message('close')
        add_on.await_message('closed')
        add_on.unload()
        listener.unload()

    def test_add_on_sees_firefoxs_order_when_another_extension_moves_a_group(self):
        """A group that the user drags to another window takes the same way in
        the browser (dubna#440)."""
        listener = self.load_extension(
            manifest={'permissions': ['tabs', 'tabGroups']},
            background=JS('async function () {' + self.EVENTS + """
              browser.test.onMessage.addListener(async () =>
                  browser.test.sendMessage("events", await eventsSoFar()));
              browser.test.sendMessage("listening");
            }"""))
        listener.startup()
        listener.await_message('listening')
        mover = self.load_extension(files={
            'manifest.json': {'manifest_version': 3, 'name': 'Chrome extension', 'version': '1',
                              'permissions': ['tabs', 'tabGroups'],
                              'background': {'service_worker': 'background.js'}},
            'background.js': JS('async function () { const browser = chrome;' + self.EVENTS
                                + self.MOVE_TWO_TABS + """
              chrome.test.onMessage.addListener(async () => {
                await browser.windows.remove(from);
                await browser.windows.remove(to);
                chrome.test.sendMessage("closed");
              });
              chrome.test.sendMessage("moved", {left, right, stays: stays.id, from, groupId});
            }"""),
        })
        mover.startup()
        ids = mover.await_message('moved')
        listener.send_message('events')
        events = listener.await_message('events')
        # Without the events of the two windows and their tabs.
        first = next(i for i, event in enumerate(events) if event[0] == 'tabs.onDetached')
        self.assertEqual(events[first:first + 6], [
            ['tabs.onDetached', ids['right']],
            ['tabs.onAttached', ids['right'], 0],
            ['tabs.onDetached', ids['left']],
            ['tabs.onAttached', ids['left'], 0],
            ['tabGroups.onMoved', ids['groupId']],
            ['tabs.onActivated', ids['stays'], ids['from']]])
        mover.send_message('close')
        mover.await_message('closed')
        mover.unload()
        listener.unload()


class FirefoxBackgroundWaitTest(FirefoxTest):
    """A message or port to a persistent background page waits until the page
    has loaded, as in Firefox: Chromium drops it. As in Firefox the wait ends
    at the page's DOMContentLoaded, also for an event page (dubna#437)."""

    slow_image = threading.Event()

    def image(headers):
        def body():
            FirefoxBackgroundWaitTest.slow_image.wait(120)
            yield b''
        return 200, {'Cache-Control': 'no-cache', 'Content-Type': 'image/png'}, body()

    hosts = ('example.com',)
    routes = {'/': (200, {'Content-Type': 'text/html'}, b'<!doctype html><title>example</title>'),
              '/slow.png': image}

    def test_image_that_never_loads(self):
        self.addCleanup(self.slow_image.set)
        for persistent in (True, False):
            with self.subTest(persistent=persistent):
                extension = self.load_extension(
                    manifest={'background': {'scripts': ['background.js'],
                                             'persistent': persistent}},
                    files={
                        'background.js': JS(r"""function() {
    const image = new Image();
    image.src = "http://example.com/slow.png";
    browser.runtime.onMessage.addListener(
        async message => `${message} ${document.readyState}`);
    // startup() waits for this report, which comes with the load event: here
    // that event waits for the image.
    __fxtestReady();
    browser.test.sendMessage("listening");
  }"""),
                        'page.html': '<!doctype html><script src="page.js"></script>',
                        'page.js': JS(r"""async function() {
    browser.test.sendMessage("answer", await browser.runtime.sendMessage("message").catch(String));
  }"""),
                    })
                extension.startup()
                extension.await_message('listening')
                page = self.open_tab(f'chrome-extension://{extension.id}/page.html')
                # Not "complete": the background page still waits for its image.
                self.assertEqual(extension.await_message('answer'), 'message interactive')
                self.browser.close_target(page)
                extension.unload()

    def test_slow_background(self):
        # The content script runs in the open tab as soon as the add-on loads.
        tab = self.open_tab('http://example.com/')
        self.addCleanup(self.browser.close_target, tab)
        extension = self.load_extension(
            manifest={'content_scripts': [{'matches': ['http://example.com/*'],
                                           'js': ['content.js']}]},
            background=JS(r"""function() {
    const end = Date.now() + 3000;
    while (Date.now() < end) {}
    browser.runtime.onMessage.addListener(async message => `${message} pong`);
    browser.runtime.onConnect.addListener(port => {
      port.onMessage.addListener(message => port.postMessage(`${message} pong`));
    });
    browser.test.sendMessage("listening", Date.now());
  }"""),
            files={'content.js': JS(r"""async function() {
    const sent = Date.now();
    const ported = new Promise(resolve => {
      const port = browser.runtime.connect();
      port.onMessage.addListener(resolve);
      port.onDisconnect.addListener(() => resolve("disconnected"));
      port.postMessage("port");
    });
    const answer = await browser.runtime.sendMessage("message").catch(String);
    browser.test.sendMessage("answers", {sent, answers: [answer, await ported]});
  }""")})
        extension.startup()
        found = extension.await_message('answers')
        self.assertEqual(found['answers'], ['message pong', 'port pong'])
        self.assertLess(found['sent'], extension.await_message('listening'))
        extension.unload()


class FirefoxEarlyResponseTest(FirefoxTest):
    """The first answer of an API reaches a background's script after all of
    background.scripts have run, so code after an `await` finds what a later
    script defines (dubna#457). Between 200 files Chromium's answer came first."""

    def test_storage_answer(self):
        fillers = [f'filler{number}.js' for number in range(200)]
        scripts = ['first.js', *fillers, 'last.js']
        for version in (2, 3):
            with self.subTest(manifest_version=version):
                extension = self.load_extension(
                    manifest={'manifest_version': version, 'permissions': ['storage'],
                              'background': {'scripts': list(scripts)}},
                    files={
                        **{name: '// Nothing.' for name in fillers},
                        'first.js': JS(r"""async function() {
    browser.storage.local.get("early", () => {
      browser.test.sendMessage("callback", typeof later);
    });
    await browser.storage.local.get("early");
    const defined = typeof later;
    // An answer that comes after the page has loaded is not held back.
    await new Promise(resolve => setTimeout(resolve, 500));
    await browser.storage.local.set({early: 1});
    browser.test.sendMessage("promise", [defined, await browser.storage.local.get("early")]);
  }"""),
                        'last.js': 'function later() {}',
                    })
                extension.startup()
                self.assertEqual(extension.await_message('callback'), 'function')
                self.assertEqual(extension.await_message('promise'), ['function', {'early': 1}])
                extension.unload()


class FirefoxAboutBlankScriptTest(FirefoxTest):
    """A content script in a new tab's about:blank finds a finished document, whatever its run_at
    is, and imports a web-accessible module of its add-on, as in Firefox 162."""

    def test_document_and_import(self):
        scripts = [{'matches': ['http://*/*', 'https://*/*'], 'match_about_blank': True,
                    'js': [f'{run_at}.js'], 'run_at': run_at}
                   for run_at in ('document_start', 'document_end', 'document_idle')]
        extension = self.load_extension(
            manifest={'manifest_version': 3, 'content_scripts': scripts,
                      'host_permissions': ['<all_urls>'],
                      'web_accessible_resources': [
                          {'resources': ['module.js'], 'matches': ['<all_urls>']},
                          {'resources': ['one-site.js'], 'matches': ['https://one.example/*']}]},
            files={
                'module.js': 'export const x = 1;',
                'one-site.js': 'export const x = 1;',
                **{script['js'][0]: JS(r"""async function() {
    let loaded = 0;
    document.addEventListener("DOMContentLoaded", () => { loaded++; });
    const head = document.getElementsByTagName("head").length;
    const module = await import(browser.runtime.getURL("module.js"));
    const other = await import(browser.runtime.getURL("one-site.js")).then(
      () => "loaded", () => "refused");
    await new Promise(done => setTimeout(done, 200));
    browser.test.sendMessage("RUN_AT", {head, loaded, x: module.x, other});
  }""".replace('RUN_AT', script['run_at'])) for script in scripts}})
        extension.startup()
        self.open_tab('about:blank')
        for script in scripts:
            self.assertEqual(extension.await_message(script['run_at']),
                             {'head': 1, 'loaded': 0, 'x': 1, 'other': 'refused'},
                             script['run_at'])


class FirefoxSenderWindowTest(FirefoxTest):
    """The popup of an add-on in a private window sends a message to two other
    add-ons: only the one that the user allowed in private windows learns the
    window's ID. The popup is a page of the normal profile, so the message
    reaches both."""

    def receiver(self, gecko_id, incognito_override=None):
        extension = self.load_extension(
            manifest={'browser_specific_settings': {'gecko': {'id': gecko_id}}},
            incognito_override=incognito_override,
            background=JS(r"""function() {
    browser.runtime.onMessageExternal.addListener((message, sender) => {
      browser.test.sendMessage("sender", {
        windowId: "windowId" in sender ? sender.windowId : null,
        tab: "tab" in sender,
      });
    });
  }"""))
        extension.startup()
        return extension

    def test_private_window(self):
        allowed = self.receiver('allowed@tests.oganesson', incognito_override='spanning')
        denied = self.receiver('denied@tests.oganesson')
        window = head.window_of(self, head.open_private_window(self))
        sender = self.load_extension(
            manifest={'browser_action': {'default_popup': 'popup.html'}},
            incognito_override='spanning',
            background='',
            files={
                'popup.html': '<!doctype html><script src="popup.js"></script>',
                'popup.js': JS(r"""async function() {
    for (const id of ["allowed@tests.oganesson", "denied@tests.oganesson"]) {
      await browser.runtime.sendMessage(id, "hello").catch(() => {});
    }
    browser.test.sendMessage("sent");
  }"""),
            })
        sender.startup()
        background = self.browser.extension_background(sender.id)
        private_id = background.eval('browser.windows.getAll().then('
                                     'all => all.find(({incognito}) => incognito).id)')
        background.close()
        head_browserAction.open_browser_action_in(self, sender, private_id)
        sender.await_message('sent')
        self.assertEqual(allowed.await_message('sender'), {'windowId': private_id, 'tab': False})
        self.assertEqual(denied.await_message('sender'), {'windowId': None, 'tab': False})
        head_browserAction.close_browser_action(self, sender)
        head.close_window(self, window)
        for extension in (sender, allowed, denied):
            extension.unload()



class FirefoxSendResponseTest(FirefoxTest):
    """Each runtime.onMessage listener has its own sendResponse(), which
    answers later only when its listener returned true."""

    def answer(self, listeners):
        extension = self.load_extension(
            background=JS(listeners),
            files={
                'page.html': '<!doctype html><script src="page.js"></script>',
                'page.js': JS(r"""async function() {
    browser.test.sendMessage("answer", await browser.runtime.sendMessage("hello") ?? null);
  }"""),
            })
        extension.startup()
        page = self.open_tab(f'chrome-extension://{extension.id}/page.html')
        answer = extension.await_message('answer')
        self.browser.close_target(page)
        extension.unload()
        return answer

    def test_late_answer_of_another_listener(self):
        self.assertEqual(self.answer(r"""function() {
    browser.runtime.onMessage.addListener((message, sender, sendResponse) => {
      setTimeout(() => sendResponse("returned nothing"), 0);
    });
    browser.runtime.onMessage.addListener((message, sender, sendResponse) => {
      setTimeout(() => sendResponse("returned true"), 200);
      return true;
    });
  }"""), 'returned true')

    def test_promise_answers(self):
        self.assertEqual(self.answer(r"""function() {
    browser.runtime.onMessage.addListener(async (message, sender, sendResponse) => {
      sendResponse("sendResponse");
      return "promise";
    });
  }"""), 'promise')

    def test_answer_before_the_return(self):
        self.assertEqual(self.answer(r"""function() {
    browser.runtime.onMessage.addListener((message, sender, sendResponse) => {
      sendResponse("first");
      sendResponse("second");
    });
  }"""), 'first')


class FirefoxTabSharingTest(head_tabs.TabsTest):
    """tab.sharingState (dubna#439): the camera and the microphone that a page
    starts or stops together are one tabs.onUpdated, for a Firefox add-on."""

    browser_args = (*head_tabs.TabsTest.browser_args, '--use-fake-device-for-media-stream')
    prefs = {'profile': {'content_settings': {'exceptions': {
        name: {'https://example.com:443,*': {'setting': 1}}
        for name in ('media_stream_camera', 'media_stream_mic')}}}}

    def test_one_update_for_camera_and_microphone(self):
        extension = self.load_extension(background=JS("""function() {
    browser.tabs.onUpdated.addListener(
      (tabId, changeInfo, tab) => browser.test.sendMessage(
        "update", [changeInfo, tab.sharingState]),
      { properties: ["sharingState"] });
  }"""))
        extension.startup()
        tab = self.open_foreground_tab('https://example.com/')
        # A second update for a start or a stop would arrive as the next message.
        for _ in range(2):
            for script, on in (
                    ("""navigator.mediaDevices.getUserMedia({audio: true, video: true}).then(
                        stream => { globalThis.stream = stream; })""", True),
                    ('stream.getTracks().forEach(track => track.stop())', False)):
                tab.eval(script)
                state = {'camera': on, 'microphone': on}
                self.assertEqual(extension.await_message('update'),
                                 [{'sharingState': state}, state])
        extension.unload()


class FirefoxUserScriptsSwitchTest(FirefoxTest):
    """The user scripts of a Manifest V3 add-on and the user's "Allow User
    Scripts" switch (dubna#440)."""

    hosts = ('example.com',)
    routes = {'/': (200, {'Content-Type': 'text/html'}, b'<!doctype html><title>example</title>')}
    GECKO_ID = 'user-scripts-switch@test'

    def load_user_scripts_add_on(self, background):
        head_userScripts.grant_user_scripts(self, self.GECKO_ID)
        extension = self.load_extension(
            manifest={'manifest_version': 3,
                      'browser_specific_settings': {'gecko': {'id': self.GECKO_ID}},
                      'optional_permissions': ['userScripts'],
                      'host_permissions': ['http://example.com/*']},
            background=JS(background),
            files={'script.js': 'document.documentElement.dataset.ran = "yes";'})
        extension.startup()
        return extension

    def switch(self, extension, allowed):
        head_contentscript.developer_private(
            self, 'updateExtensionConfiguration',
            {'extensionId': extension.id, 'userScriptsAccess': allowed})

    def ran(self):
        """Whether the add-on's user script ran in a new page."""
        page = self.open_tab('http://example.com/')
        time.sleep(0.5)
        try:
            return page.eval('document.documentElement.dataset.ran ?? null') == 'yes'
        finally:
            self.browser.close_target(page)

    def test_scripts_survive_a_restart_with_the_switch_off(self):
        extension = self.load_user_scripts_add_on(r"""function() {
    browser.runtime.onInstalled.addListener(async () => {
      await browser.userScripts.register(
          [{id: "one", matches: ["http://example.com/*"], js: [{file: "script.js"}]}]);
      browser.test.sendMessage("registered");
    });
  }""")
        extension.await_message('registered')
        self.assertTrue(self.ran(), 'the switch is on')

        self.switch(extension, False)
        self.assertFalse(self.ran(), 'the switch is off')
        head_userScripts.keep_for_restart(self, extension)
        head_userScripts.restart(self, extension)
        extension.wakeup_background()
        self.wait_reports(lambda: extension.ready, 'the background to load again')
        self.assertFalse(self.ran(), 'the switch is off after the restart')

        self.switch(extension, True)
        self.assertTrue(self.ran(), 'the script is still registered')
        extension.unload()

    def test_worlds_wait_for_the_scripts_before_them(self):
        extension = self.load_user_scripts_add_on(r"""function() {
    browser.runtime.onInstalled.addListener(async () => {
      const {userScripts} = browser;
      const done = [];
      const note = (name, call) => call.then(() => done.push(name));
      const calls = [
        note("register", userScripts.register(
            [{id: "one", matches: ["http://example.com/*"], js: [{file: "script.js"}]}])),
        note("configureWorld", userScripts.configureWorld({worldId: "world", messaging: true})),
        note("getWorldConfigurations", userScripts.getWorldConfigurations()),
        note("resetWorldConfiguration", userScripts.resetWorldConfiguration("world")),
        note("getScripts", userScripts.getScripts()),
      ];
      await Promise.all(calls);
      browser.test.sendMessage("done", done);
    });
  }""")
        self.assertEqual(extension.await_message('done'),
                         ['register', 'configureWorld', 'getWorldConfigurations',
                          'resetWorldConfiguration', 'getScripts'])
        extension.unload()


class FirefoxEnumsTest(FirefoxTest):
    """The objects of constants that Firefox gives an add-on for its schemas'
    enum types (dubna#444): each value is there under itself in upper case."""

    GECKO_ID = 'enums@test'
    # At least one type of each namespace, each type that Chromium lacks or has
    # fewer values of, and keys that Chromium writes in another way.
    ENUMS = {
        'bookmarks.BookmarkTreeNodeType': 'bookmark folder separator',
        'browserSettings.ImageAnimationBehavior': 'normal none once',
        'browserSettings.ContextMenuMouseEvent': 'mouseup mousedown',
        'browserSettings.ColorManagementMode': 'off full tagged_only',
        'cookies.OnChangedCause': 'evicted expired explicit expired_overwrite overwrite',
        'declarativeNetRequest.ResourceType': """main_frame sub_frame stylesheet script image object
            object_subrequest xmlhttprequest xslt ping beacon xml_dtd font media websocket
            csp_report imageset web_manifest speculative json other""",
        'declarativeNetRequest.UnsupportedRegexReason': 'syntaxError memoryLimitExceeded',
        'downloads.FilenameConflictAction': 'uniquify overwrite prompt',
        'downloads.InterruptReason': 'FILE_FAILED USER_CANCELED CRASH',
        'downloads.State': 'in_progress interrupted complete',
        'extension.ViewType': 'tab popup sidebar',
        'extensionTypes.ImageFormat': 'jpeg png',
        'extensionTypes.RunAt': 'document_start document_end document_idle',
        'extensionTypes.CSSOrigin': 'user author',
        'history.TransitionType': 'link typed auto_bookmark auto_subframe reload',
        'idle.IdleState': 'active idle',
        'management.ExtensionType': 'extension theme',
        'menus.ContextType': 'all page password bookmark browser_action tab tools_menu',
        'menus.ItemType': 'normal checkbox radio separator',
        'notifications.TemplateType': 'basic image list progress',
        'omnibox.OnInputEnteredDisposition': 'currentTab newForegroundTab newBackgroundTab',
        'privacy.network.IPHandlingPolicy': """default default_public_and_private_interfaces
            default_public_interface_only disable_non_proxied_udp proxy_only""",
        'privacy.network.HTTPSOnlyModeOption': 'always private_browsing never',
        'privacy.websites.TrackingProtectionModeOption': 'always never private_browsing',
        'publicSuffix.DomainEncoding': 'punycode display',
        'runtime.OnInstalledReason': 'install update browser_update',
        'runtime.PlatformArch': 'arm x86-32 x86-64 ppc64 s390x sparc64 noarch',
        'scripting.ExecutionWorld': 'ISOLATED MAIN',
        'search.Disposition': 'CURRENT_TAB NEW_TAB NEW_WINDOW',
        'tabGroups.Color': 'blue cyan grey green orange pink purple red yellow',
        'tabs.TabStatus': 'loading complete',
        'tabs.UpdatePropertyName': """attention audible autoDiscardable discarded favIconUrl groupId
            hidden isArticle mutedInfo pinned sharingState splitViewId status title url""",
        'tabs.ZoomSettingsScope': 'per-origin per-tab',
        'types.SettingScope':
            'regular regular_only incognito_persistent incognito_session_only',
        'types.LevelOfControl': """not_controllable controlled_by_other_extensions
            controllable_by_this_extension controlled_by_this_extension""",
        'webNavigation.TransitionQualifier':
            'client_redirect server_redirect forward_back from_address_bar',
        'webRequest.CertificateTransparencyStatus': """not_applicable policy_compliant
            policy_not_enough_scts policy_not_diverse_scts""",
        'webRequest.OnAuthRequiredOptions': 'responseHeaders blocking asyncBlocking',
        'webRequest.OnBeforeRequestOptions': 'blocking requestBody',
        'webRequest.ResourceType': """main_frame sub_frame stylesheet script image object
            xmlhttprequest xslt ping beacon xml_dtd font media websocket csp_report imageset
            web_manifest speculative json other""",
        'webRequest.TransportWeaknessReasons': 'cipher',
        'windows.CreateType': 'normal popup panel detached_panel',
        'windows.WindowState': 'normal minimized maximized fullscreen docked',
        'windows.WindowType': 'normal popup panel app devtools',
    }
    # Gives the values of `enums` that `root` lacks, as paths.
    MISSING = """const missing = (root, enums) => {
      const paths = [];
      for (const [path, values] of Object.entries(enums)) {
        const object = path.split(".").reduce((o, name) => o?.[name], root);
        for (const value of values.trim().split(/\\s+/)) {
          if (object?.[value.toUpperCase()] !== value) {
            paths.push(`${path}.${value}`);
          }
        }
      }
      return paths;
    };"""

    def test_values(self):
        extension = self.load_extension(
            manifest={'omnibox': {'keyword': 'enums'},
                      'permissions': ['bookmarks', 'browserSettings', 'cookies',
                                      'declarativeNetRequest', 'downloads', 'history', 'idle',
                                      'management', 'menus', 'notifications', 'privacy',
                                      'publicSuffix', 'scripting', 'search', 'tabGroups', 'tabs',
                                      'webNavigation', 'webRequest']},
            background=JS("""async function background() {
              %s
              const enums = %s;
              browser.test.assertDeepEq([], missing(browser, enums), "browser's constants");
              browser.test.assertDeepEq([], missing(chrome, enums), "chrome's constants");

              // Chromium's keys stay.
              browser.test.assertEq("per-tab", browser.tabs.ZoomSettingsScope.PER_TAB);
              browser.test.assertEq("x86-64", browser.runtime.PlatformArch.X86_64);
              browser.test.assertEq("requestBody",
                                    browser.webRequest.OnBeforeRequestOptions.REQUEST_BODY);

              // Add-ons pass a whole object's values.
              const listener = () => {};
              browser.webRequest.onCompleted.addListener(
                listener, {urls: ["http://example.com/*"],
                           types: Object.values(browser.webRequest.ResourceType)});
              browser.test.assertTrue(browser.webRequest.onCompleted.hasListener(listener),
                                      "a filter with every type");
              const update = () => {};
              browser.tabs.onUpdated.addListener(
                update, {properties: Object.values(browser.tabs.UpdatePropertyName)});
              browser.test.assertTrue(browser.tabs.onUpdated.hasListener(update),
                                      "a filter with every property");
              await browser.declarativeNetRequest.updateSessionRules({addRules: [{
                id: 1,
                condition: {urlFilter: "never",
                            resourceTypes: Object.values(
                              browser.declarativeNetRequest.ResourceType)},
                action: {type: "block"},
              }]});
              browser.test.notifyPass("values");
            }""" % (self.MISSING, json.dumps(self.ENUMS))))
        extension.startup()
        extension.await_finish('values')
        extension.unload()

    def test_manifest_v3(self):
        """userScripts.ExecutionWorld is Manifest V3's alone."""
        head_userScripts.grant_user_scripts(self, self.GECKO_ID)
        enums = {'extensionTypes.RunAt': 'document_start document_end document_idle',
                 'menus.ContextType': 'all action tab',
                 'tabs.UpdatePropertyName': 'favIconUrl title',
                 'userScripts.ExecutionWorld': 'MAIN USER_SCRIPT'}
        extension = self.load_extension(
            manifest={'manifest_version': 3,
                      'browser_specific_settings': {'gecko': {'id': self.GECKO_ID}},
                      'optional_permissions': ['userScripts'],
                      'permissions': ['menus']},
            background=JS("""function background() {
              %s
              browser.test.assertDeepEq([], missing(browser, %s), "browser's constants");
              browser.test.notifyPass("values");
            }""" % (self.MISSING, json.dumps(enums))))
        extension.startup()
        extension.await_finish('values')
        extension.unload()


class FirefoxHomePageTest(FirefoxTest):
    """An add-on's home page (dubna#449): the permission names it, Linux takes it
    from Firefox add-ons only, and the last installed add-on's stays after a
    restart, also when another one had an update since."""
    routes = {'/': (200, {'Content-Type': 'text/html'}, b'<!DOCTYPE html>add-ons')}

    @classmethod
    def setUpClass(cls):
        cls.browser_args = (*cls.browser_args, signature_root_arg())
        super().setUpClass()

    def home_page(self):
        reader = self.load_extension(
            manifest={'permissions': ['browserSettings']},
            background=JS("""async function background() {
              const {value} = await browser.browserSettings.homepageOverride.get({});
              browser.test.sendMessage("homepage", value);
            }"""))
        reader.startup()
        value = reader.await_message('homepage')
        reader.unload()
        return value

    def test_permission(self):
        extension = self.load_extension(
            manifest={'chrome_settings_overrides': {'homepage': 'pages/home.html'}},
            files={'pages/home.html': '<!DOCTYPE html>home'})
        extension.startup()
        page = self.open_tab('chrome://extensions')
        warnings = page.eval(
            f'chrome.management.getPermissionWarningsById({json.dumps(extension.id)})')
        self.assertTrue(any('pages/home.html' in warning for warning in warnings), warnings)
        self.browser.close_target(page)
        extension.unload()

    def test_chrome_extension(self):
        folder = self.browser.root / 'chrome-home-page'
        folder.mkdir()
        (folder / 'manifest.json').write_text(json.dumps({
            'manifest_version': 3, 'name': 'Home page', 'version': '1',
            'chrome_settings_overrides': {'homepage': 'https://example.com/'}}))
        before = self.home_page()
        loaded = self.browser.pipe_call('Extensions.loadUnpacked', path=str(folder))['id']
        try:
            self.assertEqual(self.home_page(), before)
        finally:
            self.browser.pipe_call('Extensions.uninstall', id=loaded)

    def test_order_after_restart(self):
        # Installed from .xpi files: the browser keeps no manifest of an unpacked
        # add-on, so at its start it can't tell that one is Firefox's.
        ids = []
        for name in ('first', 'last'):
            gecko_id = f'{name}@oganesson.test'
            manifest = {'manifest_version': 2, 'name': name, 'version': '1',
                        'browser_specific_settings': {'gecko': {'id': gecko_id}},
                        'chrome_settings_overrides': {'homepage': f'https://{name}.example/'}}
            self.server.routes[f'/{name}.xpi'] = (
                200, {'Content-Type': 'application/x-xpinstall'},
                zipped(amo_signed({'manifest.json': json.dumps(manifest)}, gecko_id)))
            self.browser.download(self.server.url('/'), f'/{name}.xpi')
            self.browser.accept_install_prompt()
            wait_for(lambda url=f'https://{name}.example/': self.home_page() == url,
                     timeout=30, what=f"{name}'s home page")
            ids.append(gecko_extension_id(gecko_id))

        # `first` had an update an hour after both were installed.
        self.browser.quit()
        path = self.browser.profile / 'Default/Preferences'
        prefs = json.loads(path.read_text())
        first, last = (prefs['extensions']['settings'][add_on] for add_on in ids)
        first['last_update_time'] = str(int(last['last_update_time']) + 3600 * 10**6)
        path.write_text(json.dumps(prefs))
        self.browser.start()
        self.assertEqual(self.home_page(), 'https://last.example/')

        # The browser starts with the home page, once the user kept it.
        self.assertFalse(self.home_page_open())
        page = head.open_window(self)
        self.assertNotIn('last.example', head_page_overrides.location(page))
        head_page_overrides.answer(self, head_page_overrides.KEEP_HOME)
        self.browser.quit()
        self.browser.start()
        wait_for(self.home_page_open, what='the home page at the start')

    def home_page_open(self):
        return any(target['url'].startswith('https://last.example')
                   for target in self.browser.targets())

    def test_new_windows(self):
        """A window with a tab or a page of its own, and a private window, keep
        their page."""
        extension = self.load_extension(
            manifest={'chrome_settings_overrides': {'homepage': 'home.html'},
                      'permissions': ['tabs']},
            files={'home.html': '<!DOCTYPE html>home'}, incognito_override='spanning',
            background=JS("""function background() {
              let id;
              browser.test.onMessage.addListener(async (message, options) => {
                if (message === "close") {
                  await browser.windows.remove(id);
                  browser.test.sendMessage("closed");
                  return;
                }
                if (message === "move") {
                  const [tab] = await browser.tabs.query({url: options});
                  options = {tabId: tab.id};
                }
                const opened = await browser.windows.create(options);
                id = opened.id;
                browser.test.sendMessage("window");
              });
            }"""))
        extension.startup()
        home = f'moz-extension://{extension.id}/home.html'

        def opened(options):
            """The address of the page in the window that windows.create() opens."""
            before = {target['id'] for target in self.browser.targets()}
            extension.send_message('create', options)
            extension.await_message('window')
            page = Page(wait_for(lambda: next(
                (target for target in self.browser.targets()
                 if target['id'] not in before and target['type'] == 'page'), None),
                what='the window'))
            page.wait_loaded('the window')
            url = head_page_overrides.location(page)
            page.close()
            extension.send_message('close')
            extension.await_message('closed')
            return url

        self.assertNotEqual(opened({}), home, 'not kept yet')
        page = head.open_window(self)
        head_page_overrides.answer(self, head_page_overrides.KEEP_HOME)
        head.close_window(self, head.window_of(self, page))

        self.assertEqual(opened({}), home)
        self.assertEqual(opened({'type': 'popup'}), home)
        own = self.server.url('/')
        self.assertEqual(opened({'url': own}), own)
        self.assertNotEqual(opened({'incognito': True}), home)
        tab = self.open_tab(own)
        before = {target['id'] for target in self.browser.targets()}
        extension.send_message('move', own)
        extension.await_message('window')
        self.assertEqual({target['id'] for target in self.browser.targets()}, before,
                         'no home page beside the moved tab')
        self.browser.close_target(tab)
        page = head.open_private_window(self)
        self.assertNotEqual(head_page_overrides.location(page), home)
        head_page_overrides.check_no_dialog(self, head_page_overrides.KEEP_HOME, 'no dialog')
        head.close_window(self, head.window_of(self, page))
        extension.unload()


class FirefoxDataCollectionTest(FirefoxTest):
    """Firefox's data collection permissions. The browser asks for the
    optional ones that permissions.request() names, again after remove(), and
    the add-on keeps what the user allowed over a restart. (FirefoxXpiInstallTest
    checks the install prompt.)"""

    BACKGROUND = JS("""function background() {
      for (const name of ["onAdded", "onRemoved"]) {
        browser.permissions[name].addListener(permissions => {
          browser.test.sendMessage(name, permissions.data_collection);
        });
      }
      browser.test.onMessage.addListener(async (method, permissions) => {
        browser.test.sendMessage(`${method}:done`, await browser.permissions[method](permissions));
      });
    }""")

    def data(self, extension):
        extension.send_message('getAll')
        return extension.await_message('getAll:done')['data_collection']

    def test_request(self):
        extension = self.load_extension(
            use_addon_manager='permanent', background=self.BACKGROUND,
            manifest={
                'permissions': ['theme'],
                'browser_specific_settings': {'gecko': {
                    'id': 'data-collection@oganesson.test',
                    'data_collection_permissions': {
                        'required': ['searchTerms'],
                        'optional': ['technicalAndInteraction', 'healthInfo']}}}})
        extension.startup()
        self.assertEqual(self.data(extension), ['searchTerms'])
        # Nothing of the browser's own permission, and nothing for "theme".
        info = self.browser.extension_info(extension.id)
        self.assertEqual([p['message'] for p in info['permissions']['simplePermissions']],
                         [f'{DATA_WARNING}search terms'])

        asked = {'data_collection': ['technicalAndInteraction']}
        granted, prompted = head_permissions.request(
            self, extension, 'request:done', 'request', asked, accept=False)
        self.assertEqual((granted, prompted), (False, True))
        self.assertEqual(self.data(extension), ['searchTerms'])

        for _ in range(2):  # The user is asked again after remove().
            granted, prompted = head_permissions.request(
                self, extension, 'request:done', 'request', asked)
            self.assertEqual((granted, prompted), (True, True))
            self.assertEqual(extension.await_message('onAdded'), ['technicalAndInteraction'])
            extension.send_message('contains', asked)
            self.assertTrue(extension.await_message('contains:done'))
            extension.send_message('remove', asked)
            self.assertTrue(extension.await_message('remove:done'))
            self.assertEqual(extension.await_message('onRemoved'), ['technicalAndInteraction'])
            self.assertEqual(self.data(extension), ['searchTerms'])

        head_permissions.request(self, extension, 'request:done', 'request', asked)
        extension.await_message('onAdded')
        head_permissions.restart(self, extension)
        self.assertEqual(self.data(extension), ['searchTerms', 'technicalAndInteraction'])
        extension.unload()

    # The add-on's switches on its page in chrome://extensions.
    SWITCHES = '''[...(document.querySelector('extensions-manager')?.shadowRoot
        ?.querySelector('extensions-detail-view')?.shadowRoot
        ?.querySelectorAll('.firefox-data-permission') ?? [])]'''

    def test_switches(self):
        """chrome://extensions has a switch for each optional permission. It
        gives the permission without a prompt and takes it back, and the add-on
        hears of both."""
        extension = self.load_extension(
            background=self.BACKGROUND,
            manifest={'browser_specific_settings': {'gecko': {
                'id': 'data-switches@oganesson.test',
                'data_collection_permissions': {
                    'required': ['searchTerms'],
                    'optional': ['technicalAndInteraction', 'healthInfo']}}}})
        extension.startup()
        page = self.open_tab(f'chrome://extensions/?id={extension.id}')
        wait_for(lambda: page.eval(f'{self.SWITCHES}.length') == 2, what='the switches')
        self.assertEqual(
            page.eval(f'{self.SWITCHES}.map(s => [s.textContent.trim(), s.checked])'),
            [['Share technical and interaction data with extension developer', False],
             ['Share health information with extension developer', False]])
        click = f"{self.SWITCHES}[1].shadowRoot.querySelector('cr-toggle').click()"

        page.eval(click)
        self.assertEqual(extension.await_message('onAdded'), ['healthInfo'])
        self.assertEqual(self.data(extension), ['searchTerms', 'healthInfo'])
        page.eval(click)
        self.assertEqual(extension.await_message('onRemoved'), ['healthInfo'])
        self.assertEqual(self.data(extension), ['searchTerms'])
        self.browser.close_target(page)
        extension.unload()


class FirefoxPrivatePageTest(FirefoxTest):
    """An add-on's popup in a private window is a page of the normal profile
    that answers as Firefox's private page: it knows that it is private, it and
    the background don't see each other, and the cookies API uses the private
    store. Messages and storage.local are shared, as in Firefox."""

    routes = {'/': (200, {'Content-Type': 'text/html'}, b'<!doctype html><title>page</title>')}

    def test_popup(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['cookies', 'storage', 'http://localhost/*'],
                'browser_action': {'default_popup': 'popup.html'},
            },
            incognito_override='spanning',
            background=JS(r"""async function() {
    browser.runtime.onMessage.addListener(async message => {
      const cookies = await browser.cookies.getAll({url: "http://localhost/"});
      return {
        message,
        incognito: browser.extension.inIncognitoContext,
        views: browser.extension.getViews().length,
        cookies: cookies.map(({name}) => name),
      };
    });
    await browser.cookies.set({url: "http://localhost/", name: "normal", value: "1"});
    await browser.storage.local.set({from: "background"});
    browser.test.sendMessage("ready");
  }"""),
            files={
                'popup.html': '<!doctype html><script src="popup.js"></script>',
                'frame.html': '<!doctype html><script src="frame.js"></script>',
                'frame.js': 'parent.postMessage(browser.extension.inIncognitoContext, "*");',
                'popup.js': JS(r"""async function() {
    const frame = await new Promise(resolve => {
      addEventListener("message", ({data}) => resolve(data), {once: true});
      const iframe = document.createElement("iframe");
      iframe.src = "frame.html";
      document.documentElement.append(iframe);
    });
    const set = await browser.cookies.set({
      url: "http://localhost/", name: "private", value: "1"});
    const cookies = await browser.cookies.getAll({url: "http://localhost/"});
    browser.test.sendMessage("popup", {
      incognito: browser.extension.inIncognitoContext,
      frame,
      views: browser.extension.getViews().map(view => view === window),
      background: [browser.extension.getBackgroundPage(),
                   await browser.runtime.getBackgroundPage()],
      storeId: set.storeId,
      cookies: cookies.map(({name}) => name),
      storage: await browser.storage.local.get(),
      reply: await browser.runtime.sendMessage("hello"),
    });
  }"""),
            })
        extension.startup()
        extension.await_message('ready')
        window = head.window_of(self, head.open_private_window(self))
        background = self.browser.extension_background(extension.id)
        private_id = background.eval('browser.windows.getAll().then('
                                     'all => all.find(({incognito}) => incognito).id)')
        background.close()
        head_browserAction.open_browser_action_in(self, extension, private_id)
        self.assertEqual(extension.await_message('popup'), {
            'incognito': True,
            'frame': True,
            'views': [True],
            'background': [None, None],
            'storeId': 'firefox-private',
            'cookies': ['private'],
            'storage': {'from': 'background'},
            'reply': {'message': 'hello', 'incognito': False, 'views': 1, 'cookies': ['normal']},
        })
        head_browserAction.close_browser_action(self, extension)
        head.close_window(self, window)
        extension.unload()


class FirefoxFileAccessTest(FirefoxTest):
    """The user's switch for local files counts at once for an unpacked add-on,
    whose ID comes from its Gecko ID and not from its folder."""

    def test_switch(self):
        file = self.browser.root / 'page.html'
        file.write_text('<!DOCTYPE html><body>page')
        extension = self.load_extension(
            manifest={'permissions': ['<all_urls>', 'tabs'],
                      'browser_specific_settings': {'gecko': {'id': 'file-access@example.org'}},
                      'content_scripts': [{'matches': ['file:///*'], 'js': ['content.js']}]},
            files={'content.js': 'document.body.append(" script");'},
            background=JS("""function background() {
              browser.test.onMessage.addListener(async () => {
                browser.test.sendMessage("ran", await browser.tabs.executeScript(
                    {code: "document.body.append(' executed'); 1"}).then(() => true, () => false));
              });
            }"""))
        extension.startup()
        # An unpacked add-on starts with the switch on.
        for allowed in (True, False, True):
            with self.subTest(allowed=allowed):
                if self.browser.extension_info(extension.id)['fileAccess']['isActive'] != allowed:
                    extension.ready = False
                    head_contentscript.developer_private(self, 'updateExtensionConfiguration', {
                        'extensionId': extension.id, 'fileAccess': allowed})
                    self.wait_reports(lambda: extension.ready, 'the background to load again')
                page = self.open_tab(file.as_uri())
                extension.send_message('run')
                self.assertEqual(extension.await_message('ran'), allowed)
                self.assertEqual(page.eval('document.body.textContent'),
                                 'page script executed' if allowed else 'page')
                self.browser.close_target(page)
        extension.unload()


class FirefoxPrivateTabTest(FirefoxTest):
    """An add-on's page in a tab of a private window is a private page: what it
    stores itself goes with the private windows, while messages, storage.local
    and the APIs join it to the add-on's one background, as in Firefox. An
    add-on that the user didn't allow there gets no such tab."""

    routes = {'/': (200, {'Content-Type': 'text/html'},
                    b'<!doctype html><title>page</title>words and words')}
    MANIFEST = {'permissions': ['cookies', 'storage', 'tabs', 'http://localhost/*'],
                'web_accessible_resources': ['open.html']}
    BACKGROUND = JS(r"""async function() {
    const heard = [];
    browser.runtime.onMessage.addListener(async (message, sender) => {
      heard.push([message, sender.tab?.incognito]);
      return {message, incognito: browser.extension.inIncognitoContext};
    });
    const tasks = {
      open: url => browser.windows.create({url, incognito: true}).then(() => "opened", String),
      send: message => browser.runtime.sendMessage(message).catch(String),
      heard: () => heard,
      stored: async () => ({
        localStorage: {...localStorage},
        databases: (await indexedDB.databases()).map(({name}) => name),
        cookies: (await browser.cookies.getAll({url: "http://localhost/"})).map(({name}) => name),
      }),
      contexts: async () => (await browser.runtime.getContexts({}))
        .map(({contextType, incognito}) => [contextType, incognito]).sort(),
      download: async url => {
        const id = await browser.downloads.download({url, filename: "normal.html"});
        return new Promise(resolve => {
          const look = async () => {
            const [{state}] = await browser.downloads.search({id});
            state === "in_progress" ? setTimeout(look, 50) : resolve(state);
          };
          look();
        });
      },
    };
    browser.test.onMessage.addListener(async (task, ...args) => {
      browser.test.sendMessage(task, await tasks[task](...args));
    });
    localStorage.normal = "1";
    await browser.cookies.set({url: "http://localhost/", name: "normal", value: "1"});
    await browser.storage.local.set({from: "background"});
    browser.test.sendMessage("ready");
  }""")
    FILES = {
        'content.js': r"""
  browser.runtime.onMessage.addListener(async message => `${message} to the page`);
  browser.runtime.onConnect.addListener(port => port.onMessage.addListener(
    message => port.postMessage(`${message} to the page`)));
""",
        'open.html': '<!doctype html><title>open</title>',
        'tab.html': '<!doctype html><title>tab</title><script src="tab.js"></script>',
        'tab.js': r"""
  // The browser's log, which has the messages of browser.test, leaves out
  // private pages: the test reads the promise instead.
  globalThis.report = (async () => {
    browser.runtime.onMessage.addListener(async message => `${message} to the tab`);
    const stored = {...localStorage};
    localStorage.private = "1";
    await new Promise(resolve => {
      indexedDB.open("private").onsuccess = resolve;
    });
    const {storeId} = await browser.cookies.set({
      url: "http://localhost/", name: "private", value: "1"});
    const cookies = await browser.cookies.getAll({url: "http://localhost/"});
    return {
      incognito: [browser.extension.inIncognitoContext,
                  (await browser.tabs.getCurrent()).incognito,
                  (await browser.windows.getCurrent()).incognito],
      views: browser.extension.getViews().map(view => view === window),
      background: [browser.extension.getBackgroundPage(),
                   await browser.runtime.getBackgroundPage()],
      contexts: (await browser.runtime.getContexts({}))
        .map(({contextType, incognito}) => [contextType, incognito]).sort(),
      stored,
      storeId,
      cookies: cookies.map(({name}) => name),
      storage: await browser.storage.local.get(),
      reply: await browser.runtime.sendMessage("hello"),
    };
  })();""",
    }

    def run_task(self, extension, task, *args):
        extension.send_message(task, *args)
        return extension.await_message(task)

    def private_add_on(self, **manifest):
        extension = self.load_extension(
            manifest={**self.MANIFEST, **manifest}, background=self.BACKGROUND, files=self.FILES,
            incognito_override='spanning')
        extension.startup()
        extension.await_message('ready')
        return extension

    def assert_blocked(self, page, url):
        """`page` doesn't show `url`, as if it were typed."""
        page.call('Page.navigate', url=url)
        self.assertIn('Blocked', wait_for(
            lambda: page.eval('document.querySelector("#main-frame-error")?.innerText '
                              '&& "Blocked: " + document.body.innerText'),
            what='the error page'))

    def open_private_tab(self, extension):
        """The add-on opens tab.html in a new private window; the page and its
        report."""
        self.assertEqual(self.run_task(extension, 'open', 'tab.html'), 'opened')
        page = Page(wait_for(lambda: self.private_tabs(extension), what='the private tab')[0])
        wait_for(lambda: page.eval('!!globalThis.report'), what='tab.js')
        return page, page.eval('report')

    def private_tabs(self, extension):
        return [target for target in self.browser.targets() if target['type'] == 'page'
                and target['url'].endswith(f'{extension.id}/tab.html')]

    def test_tab(self):
        extension = self.private_add_on()
        page, report = self.open_private_tab(extension)
        contexts = [['BACKGROUND', False], ['TAB', True]]
        self.assertEqual(report, {
            'incognito': [True, True, True],
            'views': [True],
            'background': [None, None],
            'contexts': contexts,
            'stored': {},
            'storeId': 'firefox-private',
            'cookies': ['private'],
            'storage': {'from': 'background'},
            'reply': {'message': 'hello', 'incognito': False},
        })
        self.assertEqual(self.run_task(extension, 'heard'), [['hello', True]])
        self.assertEqual(self.run_task(extension, 'send', 'hi'), 'hi to the tab')
        self.assertEqual(self.run_task(extension, 'contexts'), contexts)
        # What the tab stored itself isn't in the normal profile.
        stored = {'localStorage': {'normal': '1'}, 'databases': [], 'cookies': ['normal']}
        self.assertEqual(self.run_task(extension, 'stored'), stored)

        # Nor in the private windows that open after the last one has closed.
        head.close_window(self, head.window_of(self, page))
        self.assertIn('Could not establish connection', self.run_task(extension, 'send', 'hi'))
        self.assertEqual(self.open_private_tab(extension)[1]['stored'], {})
        extension.unload()
        self.assertEqual(self.private_tabs(extension), [])

    def test_normal_tabs(self):
        """The add-on's private tab works on the normal windows too, as a tab
        manager does (dubna#496, dubna#512), and what it opens stays private."""
        extension = self.private_add_on(
            permissions=[*self.MANIFEST['permissions'], 'declarativeNetRequest',
                         'declarativeNetRequestFeedback', 'downloads', 'find', 'scripting',
                         'search', 'sessions', 'tabGroups', 'theme', 'webNavigation',
                         'http://127.0.0.1/*'],
            browser_action={}, sidebar_action={'default_panel': 'open.html'},
            content_scripts=[{'matches': ['http://127.0.0.1/*'], 'js': ['content.js']}])
        self.assertEqual(self.run_task(extension, 'download', self.server.url('/')), 'complete')
        page, _ = self.open_private_tab(extension)
        url = self.server.url('/')
        result = page.eval(f'''(async url => {{
          const normal = await browser.windows.create({{url, incognito: false}});
          const [tab] = normal.tabs;
          const own = await browser.tabs.getCurrent();
          const loaded = async id => {{
            while ((await browser.tabs.get(id)).status !== "complete") {{
              await new Promise(resolve => setTimeout(resolve, 50));
            }}
          }};
          await loaded(tab.id);
          const result = {{}};
          const check = async (name, call) => {{
            result[name] = await Promise.resolve().then(call).catch(String);
          }};
          const kinds = list => [...new Set(list.map(({{incognito}}) => incognito))].sort();
          await check("query", async () => kinds(await browser.tabs.query({{}})));
          await check("windows", async () => kinds(await browser.windows.getAll()));
          await check("current", async () => (await browser.tabs.query({{currentWindow: true}}))
            .map(({{id}}) => id === own.id));
          await check("getCurrent", async () =>
            (await browser.windows.getCurrent()).id === own.windowId);
          await check("get", async () => (await browser.tabs.get(tab.id)).incognito);
          await check("update", async () =>
            (await browser.tabs.update(tab.id, {{pinned: true}})).pinned);
          await check("group", async () => {{
            await browser.tabs.update(tab.id, {{pinned: false}});
            const groupId = await browser.tabs.group({{tabIds: tab.id,
              createProperties: {{windowId: normal.id}}}});
            const groups = await browser.tabGroups.query({{}});
            return groups.map(({{id, windowId}}) => id === groupId && windowId === normal.id);
          }});
          await check("script", async () => (await browser.scripting.executeScript(
            {{target: {{tabId: tab.id}}, func: () => document.title}})).map(({{result}}) => result));
          await check("frames", async () =>
            (await browser.webNavigation.getAllFrames({{tabId: tab.id}})).map(({{url}}) => url));
          await check("button", async () => {{
            await browser.browserAction.setTitle({{tabId: tab.id, title: "normal tab"}});
            return browser.browserAction.getTitle({{tabId: tab.id}});
          }});
          await check("message", () => browser.tabs.sendMessage(tab.id, "hello"));
          await check("port", () => new Promise((resolve, reject) => {{
            const port = browser.tabs.connect(tab.id);
            port.onMessage.addListener(resolve);
            port.onDisconnect.addListener(() => reject(port.error));
            port.postMessage("ping");
          }}));
          await check("find", async () =>
            (await browser.find.find("words", {{tabId: tab.id}})).count);
          await check("highlight", async () =>
            await browser.find.highlightResults({{tabId: tab.id}}) ?? "highlighted");
          await check("sidebar tab", async () => {{
            await browser.sidebarAction.setTitle({{tabId: tab.id, title: "of the tab"}});
            return browser.sidebarAction.getTitle({{tabId: tab.id}});
          }});
          await check("sidebar window", async () => {{
            await browser.sidebarAction.setTitle({{windowId: normal.id, title: "of the window"}});
            return [await browser.sidebarAction.getTitle({{windowId: normal.id}}),
                    await browser.sidebarAction.isOpen({{windowId: normal.id}})];
          }});
          await check("theme", async () => {{
            await browser.theme.update(normal.id, {{colors: {{frame: "red"}}}});
            return [(await browser.theme.getCurrent(normal.id)).colors?.frame,
                    (await browser.theme.getCurrent(own.windowId)).colors?.frame === "red"];
          }});
          await check("rules", () =>
            browser.declarativeNetRequest.getMatchedRules({{tabId: tab.id}}));
          await check("search", async () => {{
            const {{id}} = await browser.tabs.create({{url, windowId: normal.id}});
            await browser.search.search({{query: "words", tabId: id}});
            await new Promise(resolve => setTimeout(resolve, 500));
            const {{pendingUrl, url: now}} = await browser.tabs.get(id);
            await browser.tabs.remove(id);
            return (pendingUrl ?? now) !== url;
          }});
          // Without a tab, the results stay in the page's own window.
          await check("new search", async () => {{
            const known = (await browser.tabs.query({{}})).map(({{id}}) => id);
            await browser.search.search({{query: "words"}});
            const [found] = (await browser.tabs.query({{}})).filter(({{id}}) => !known.includes(id));
            await browser.tabs.remove(found.id);
            return [found.incognito, found.windowId === own.windowId];
          }});
          await check("downloads", async () =>
            (await browser.downloads.search({{}})).map(({{incognito}}) => incognito));
          await check("stores", async () =>
            (await browser.cookies.getAllCookieStores()).map(({{id}}) => id).sort());
          await check("create", async () => {{
            const {{id, incognito, windowId}} = await browser.tabs.create({{url, active: false}});
            await browser.tabs.remove(id);
            return [incognito, windowId === own.windowId];
          }});
          await check("move", () => browser.tabs.move(tab.id, {{windowId: own.windowId, index: -1}})
            .then(async () => (await browser.tabs.get(tab.id)).windowId === normal.id));
          await check("closed", async () => {{
            const other = await browser.tabs.create({{url, windowId: normal.id}});
            await loaded(other.id);
            await browser.tabs.remove(other.id);
            return (await browser.sessions.getRecentlyClosed()).some(({{tab}}) => tab?.url === url);
          }});
          await check("remove", async () => {{
            await browser.windows.remove(normal.id);
            return (await browser.windows.getAll()).some(({{id}}) => id === normal.id);
          }});
          return result;
        }})({json.dumps(url)})''')
        self.assertEqual(result, {
            'query': [False, True],
            'windows': [False, True],
            'current': [True],
            'getCurrent': True,
            'get': False,
            'update': True,
            'group': [True],
            'script': ['page'],
            'frames': [url],
            'button': 'normal tab',
            'message': 'hello to the page',
            'port': 'ping to the page',
            'find': 2,
            'highlight': 'highlighted',
            'sidebar tab': 'of the tab',
            'sidebar window': ['of the window', False],
            'theme': ['red', False],
            'rules': {'rulesMatchedInfo': []},
            'search': True,
            'new search': [True, True],
            'downloads': [False],
            'stores': ['firefox-default', 'firefox-private'],
            'create': [True, True],
            # As in Firefox, a tab doesn't move between normal and private windows.
            'move': True,
            'closed': True,
            'remove': False,
        })
        head.close_window(self, head.window_of(self, page))
        extension.unload()

    def test_service_worker(self):
        """The private tab's runtime.getContexts() lists a service worker background."""
        extension = self.load_extension(
            files={'manifest.json': {
                'manifest_version': 3, 'name': 'Service worker', 'version': '1',
                'background': {'service_worker': 'background.js'},
                'browser_specific_settings': {'gecko': {'id': 'private-worker@oganesson.test'}}},
                   'background.js': """
              browser.test.onMessage.addListener(async url => {
                await browser.windows.create({url, incognito: true});
                browser.test.sendMessage("opened");
              });""",
                   'tab.html': '<!doctype html><title>tab</title>'},
            incognito_override='spanning')
        extension.startup()
        extension.send_message('tab.html')
        extension.await_message('opened')
        page = Page(wait_for(lambda: self.private_tabs(extension), what='the private tab')[0])
        contexts = page.eval('''browser.runtime.getContexts({}).then(contexts => contexts
          .map(({contextType, incognito}) => [contextType, incognito]).sort())''')
        self.assertEqual(contexts, [['BACKGROUND', False], ['TAB', True]])
        head.close_window(self, head.window_of(self, page))
        extension.unload()

    def test_user_script(self):
        """A Manifest V3 add-on's private tab runs a user script in a normal tab."""
        gecko_id = 'private-user-script@oganesson.test'
        head_userScripts.grant_user_scripts(self, gecko_id)
        extension = self.load_extension(
            manifest={'manifest_version': 3, 'optional_permissions': ['userScripts'],
                      'permissions': ['tabs'], 'host_permissions': ['http://127.0.0.1/*'],
                      'granted_host_permissions': True,
                      'browser_specific_settings': {'gecko': {'id': gecko_id}}},
            background=JS("""function() {
              browser.test.onMessage.addListener(async url => {
                await browser.windows.create({url, incognito: true});
                browser.test.sendMessage("opened");
              });
            }"""),
            files={'tab.html': '<!doctype html><title>tab</title>'}, incognito_override='spanning')
        extension.startup()
        normal = self.open_tab(self.server.url('/'))
        extension.send_message('tab.html')
        extension.await_message('opened')
        page = Page(wait_for(lambda: self.private_tabs(extension), what='the private tab')[0])
        titles = page.eval('''(async () => {
          const [{id}] = await browser.tabs.query({title: "page"});
          return (await browser.userScripts.execute({
            target: {tabId: id}, js: [{code: "document.title"}]})).map(({result}) => result);
        })().catch(String)''')
        self.assertEqual(titles, ['page'])
        head.close_window(self, head.window_of(self, page))
        self.browser.close_target(normal)
        extension.unload()

    def test_windows_create(self):
        """The add-on's private tab opens a normal window only if it asks for
        one, and no container in a private window."""
        extension = self.private_add_on(
            permissions=[*self.MANIFEST['permissions'], 'contextualIdentities'])
        page, _ = self.open_private_tab(extension)

        def create(options):
            return page.eval(f'''(async options => {{
              const [{{cookieStoreId}}] = await browser.contextualIdentities.query({{}});
              if (options.container) {{
                delete options.container;
                options.cookieStoreId = cookieStoreId;
              }}
              const {{id, incognito, tabs}} = await browser.windows.create(options);
              const container = tabs?.[0].cookieStoreId === cookieStoreId;
              await browser.windows.remove(id).catch(() => {{}});
              return [incognito, container];
            }})({json.dumps(options)}).catch(String)''')

        url = self.server.url('/')
        refused = 'Illegal to set non-private cookieStoreId in a private window'
        self.assertEqual(create({'url': url}), [True, False])
        self.assertEqual(create({'url': url, 'incognito': True}), [True, False])
        self.assertEqual(create({'url': url, 'incognito': False})[0], False)
        self.assertIn(refused, create({'url': url, 'container': True}))
        self.assertIn(refused, create({'url': url, 'container': True, 'incognito': True}))
        self.assertEqual(create({'url': url, 'container': True, 'incognito': False})[0], False)
        extension.unload()

    def test_port_outlives_the_private_windows(self):
        """A website's port to the add-on, opened while a private window was
        open, still works after the last one has closed, and closes safely."""
        extension = self.load_extension(
            manifest={'content_scripts': [{'matches': ['http://127.0.0.1/*'],
                                           'js': ['connect.js']}]},
            background=JS(r"""function() {
    browser.runtime.onConnect.addListener(port => {
      port.onMessage.addListener(message => port.postMessage(message));
      port.onDisconnect.addListener(() => browser.test.sendMessage("disconnected"));
      browser.test.sendMessage("connected");
    });
    browser.test.sendMessage("ready");
  }"""),
            files={'connect.js': r"""
  const port = browser.runtime.connect();
  port.onMessage.addListener(message => { document.title = message; });
  addEventListener("click", () => port.postMessage("echo"));
"""},
            incognito_override='spanning')
        extension.startup()
        extension.await_message('ready')
        private = head.open_private_window(self)
        page = self.browser.new_tab(self.server.url('/'))
        extension.await_message('connected')
        head.close_window(self, head.window_of(self, private))
        # The private profile goes a little after its last window.
        time.sleep(3)
        page.eval('dispatchEvent(new Event("click"))')
        wait_for(lambda: page.eval('document.title') == 'echo', what='the answer over the port')
        self.browser.close_target(page)
        extension.await_message('disconnected')
        extension.unload()

    def test_not_allowed(self):
        extension = self.load_extension(manifest=self.MANIFEST, background=self.BACKGROUND,
                                        files=self.FILES)
        extension.startup()
        extension.await_message('ready')
        self.assertIn('not have permission for incognito',
                      self.run_task(extension, 'open', 'tab.html'))
        private = head.open_private_window(self)
        for file in ('tab.html', 'open.html'):
            self.assert_blocked(private, f'chrome-extension://{extension.id}/{file}')
        self.assertEqual(self.run_task(extension, 'contexts'), [['BACKGROUND', False]])
        self.assertEqual(self.run_task(extension, 'heard'), [])
        head.close_window(self, head.window_of(self, private))
        extension.unload()

    def test_permission_withdrawn(self):
        """The user takes the add-on out of private windows while its tab is
        open there: the tab goes, and doesn't open again."""
        extension = self.private_add_on()
        private = head.open_private_window(self)
        page, _ = self.open_private_tab(extension)
        window = head.window_of(self, page)
        settings = self.browser.new_tab('chrome://extensions')
        wait_for(lambda: settings.eval('!!chrome.developerPrivate'), what='chrome://extensions')
        settings.eval('chrome.developerPrivate.updateExtensionConfiguration('
                      f'{{extensionId: {json.dumps(extension.id)}, incognitoAccess: false}})')
        self.browser.close_target(settings)
        wait_for(lambda: not self.private_tabs(extension), what="the add-on's tab to go")
        self.assert_blocked(private, f'chrome-extension://{extension.id}/tab.html')
        # The new tab page took the place of its last tab.
        head.close_window(self, window)
        head.close_window(self, head.window_of(self, private))
        extension.unload(check=False)

    def test_website(self):
        """A website in a private window opens the add-on's web-accessible
        pages alone, as in a normal window."""
        extension = self.private_add_on()
        private = head.open_private_window(self)
        for file, title in (('open.html', 'open'), ('tab.html', 'tab')):
            self.load_url(private, self.server.url('/'))
            private.eval(f'location = "moz-extension://{extension.id}/{file}"')
            wait_for(lambda: 'localhost' not in private.eval('location.href')
                     and '127.0.0.1' not in private.eval('location.href')
                     and private.eval('document.readyState') == 'complete', what=file)
            self.assertEqual(private.eval('document.title') == title, file == 'open.html')
        self.assertEqual(self.run_task(extension, 'heard'), [])
        head.close_window(self, head.window_of(self, private))
        extension.unload()

    def test_chrome_extension(self):
        """Chromium's rule stays for a Chrome extension in spanning mode."""
        folder = self.browser.root / 'chrome-extension'
        folder.mkdir()
        (folder / 'manifest.json').write_text(json.dumps(
            {'manifest_version': 3, 'name': 'Chrome extension', 'version': '1'}))
        (folder / 'tab.html').write_text('<!doctype html><title>tab</title>')
        loaded = self.browser.pipe_call('Extensions.loadUnpacked', path=str(folder),
                                        enableInIncognito=True)['id']
        private = head.open_private_window(self)
        self.assert_blocked(private, f'chrome-extension://{loaded}/tab.html')
        head.close_window(self, head.window_of(self, private))
        self.browser.pipe_call('Extensions.uninstall', id=loaded)


if __name__ == '__main__':
    unittest.main()
