#!/usr/bin/env python3
"""The WebExtensions climb's corpus runner (dubna's webextensions/README.md):
the level each add-on of dubna's webextensions/corpus.json, and of
corpus-extra.json beside it, reaches in oganesson.

  corpus.py [--only ID[,ID...]] [--dubna DIR] [--cache DIR] [--jobs N]

Each add-on gets the highest level it passes:

L0  Its manifest is JSON: the install fails, if it does, past that.
L1  It installs as a user's download does: a page of the runner's local
    server goes to the add-on's .xpi with a user gesture, the browser installs
    it packed (InstallUnpackedCrx, through the sandboxed unpacker), and the
    runner accepts the install prompt. Its ID comes from its Gecko ID, or
    without one from AMO's signature (META-INF/mozilla.rsa), as Firefox takes
    it (zakius/dubna#208). An add-on that doesn't install stays at L0 with
    the browser's error, its "Extension error:" line in the log. The levels
    above run on the installed add-on.
L2  Its background page or service worker starts, if it has one, and nothing
    names a missing API or manifest key: its manifest has no key that Firefox
    reads (FIREFOX_KEYS) and no permission that the feature files of the
    build's tree (_manifest_features.json, _permission_features.json) and its
    permission aliases (ALIASES, such as Firefox's "menus" for "contextMenus")
    leave out, and it throws no uncaught error in its first seconds. Such
    an error nearly always comes from an API that isn't there. Any uncaught
    error counts, so the score errs low, but for RACES, errors whose timing
    varies between runs, and FIREFOX_TOO, errors that Firefox gives too.
    Chromium's own warnings for unknown keys don't reach chrome://extensions
    here, hence the feature files. No sidebar is open then: an install opens
    the add-on's sidebar, as in Firefox, but one sidebar shows at a time, so
    the runner closes the last one and restarts the browser first. L3 checks
    the sidebars.
L3  A smoke check passes, with no new uncaught error from the add-on: its
    toolbar popup, if its browser_action or action has one in its manifest,
    opens on a real click with a web page active (a new page of the add-on
    that chrome.extension.getViews() counts as a popup, or else a new page
    of it in a tab, for an add-on that clears its popup at run time) and
    shows something, or closes itself at once, as one that opens a page in a
    tab instead does; its sidebar, if it has one, opens, shows something and
    takes a turn of the mouse wheel down and up; and its content
    scripts, if it has some, run on a page they match. That page is the
    runner's own small page, in a tab of the add-on's own, at an https: URL
    made from the first https: or *: pattern of the first entry that runs
    scripts in the isolated world without exclusions (example.com for every
    site; the browser upgrades http: pages), served to that tab alone, so a
    site's content scripts meet a page without the site's markup: the score
    errs low there. That the scripts ran is their isolated world in the
    page; a tab that left the page (another add-on may redirect or close
    it) doesn't count. Whether a script changes the page isn't checked:
    nothing tells which add-ons should. A page action's popup isn't checked, as the page
    action shows only where the add-on shows it. An add-on with neither
    reaches L3 at L2.
L4  The test written by hand for the add-on (HAND_TESTS) passes, on the same
    .xpi. An add-on without one stays at L3.

A full run writes <dubna>/webextensions/score/oganesson.json: the date, the
browser's version, how many add-ons reach each level (or a higher one), and
each add-on's level and the first error that kept it from the next one. With
--only, it runs those add-ons and writes nothing. Either way it prints each
add-on that changed level next to the score it found in the dubna tree before
the run (with --only, every add-on it ran), and exits 1 when one went down a
level. An add-on that went down is run once more first, and the better level
counts, up to its level in the score: some levels vary between runs, and a
level above the score that one run measured would stop the next. A drop of an add-on in VARIES, whose
level depends on its own servers, is printed but doesn't count.

The add-ons install in groups of GROUP to a browser start, so one bad add-on
doesn't stop the run, and one after another, so each install error is the
add-on's own. --jobs groups run at once, each in a browser of its own (by
default a quarter of the CPUs, at most 8). The run holds the builds lock, the file
$BUILDS_LOCK names. It reads the .xpi files from the cache of dubna's
`tools/amo_corpus.py fetch`, and the browser from OGANESSON_BINARY, by default
the release build in work/.
"""
import argparse
import base64
import datetime
import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import types
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
os.environ.setdefault('OGANESSON_BINARY',
                      str(ROOT / 'work/helium-linux/build/src/out/Release/oganesson'))
os.environ.setdefault('TMPDIR', str(ROOT / 'work/tmp'))
# pylint: disable=wrong-import-position
from harness import (BINARY, DEVELOPER_MODE, Browser, Page, Server, Session, gecko_id,
                     unpack_xpi, wait_for)
from run import failed_tests

# Add-ons whose level depends on their own servers' timing, alone too, so
# a run can't tell a drop from luck: a drop is printed but doesn't fail the
# run (zakius/oganesson#85). ZenMate reads its campaign settings before its
# server has sent them (L1, L3, L1 in three runs alone on one build).
# anonymoX reads its profiles and gateways from its server's answer: L3 in
# the score of 2026-11-19, L1 in five runs alone later that day, on the
# installed previous release too.
# Flash Player for Firefox's level follows when its server's answer comes, an
# HTML page where it expects JSON: L1 in most scores, L2 in some (#85).
# Repeek's background reads its announcements from extension-api.repeek.gg,
# which answered 500 on 2026-11-25: L3 in the score of 2026-11-24, L2 twice
# that evening, its uncaught FetchError the smoke check's error.
# User-Agent String Switcher's popup caches its agent lists from
# cdn.jsdelivr.net, with no catch: L3 in the score of 2026-12-11, L2 twice on
# 2026-12-12, when the machine's resolver didn't find cdn.jsdelivr.net, its
# "Failed to fetch" the smoke check's error.
# 腾讯翻译's background asks transmart.qq.com as it starts, with no catch: L2
# twice in the release run of 2026-12-18, its "Network Error" uncaught, and L3
# in ten runs alone that day. With that host blocked it gives the same error.
VARIES = {'firefox-webext@zenmate.com', 'client@anonymox.net',
          '{87e997f4-ae0e-42e6-a780-ff73977188c5}', '{e6fc2bbd-183e-4518-9ea5-04a8a913ab00}',
          '{a6c4a591-f1b2-4f03-b3ff-767e5bedf4e7}', '{386a2b8d-c7a2-457d-9882-983f17a4ad77}'}
LEVELS = ('L0', 'L1', 'L2', 'L3', 'L4')
# The add-ons with a test written by hand (L4), each with its module here.
HAND_TESTS = {'pouch@smartrss': 'test_pouch'}
GROUP = 20
# The manifest keys that Firefox reads (MDN's manifest.json keys that Firefox
# supports, and experiment_apis from Firefox's schemas), less its metadata,
# which no add-on needs Chromium to read. Firefox does nothing with other keys:
# it warns about an unknown one, such as a "//1" comment, and accepts
# minimum_opera_version without using it. So they don't count.
FIREFOX_KEYS = (
    'action', 'author', 'background', 'browser_action', 'chrome_settings_overrides',
    'chrome_url_overrides', 'commands', 'content_scripts', 'content_security_policy',
    'dark_theme', 'declarative_net_request', 'default_locale', 'description', 'devtools_page',
    'dictionaries', 'experiment_apis', 'homepage_url', 'host_permissions', 'icons',
    'incognito', 'manifest_version', 'name', 'omnibox', 'optional_host_permissions',
    'optional_permissions', 'options_page', 'options_ui', 'page_action', 'permissions',
    'protocol_handlers', 'sandbox', 'short_name', 'sidebar_action', 'theme',
    'theme_experiment', 'user_scripts', 'version', 'web_accessible_resources',
)
# The build's tree, with the feature files.
TREE = BINARY.parents[2]
FEATURES = ('chrome/common/extensions/api/_{}_features.json',
            'extensions/common/api/_{}_features.json')
# Where Chromium names other names for permissions: Alias("alias", "name").
ALIASES = ('chrome/common/extensions/permissions/chrome_api_permissions.cc',
           'extensions/common/permissions/extensions_api_permissions.cc')
# How long the add-ons of a group get to start their backgrounds, and then
# to report errors from their start.
START = 10
SETTLE = 2
# How long an install gets to show its prompt, and then to finish.
INSTALL = 30
# The longest error a score keeps.
ERROR_LENGTH = 300
# Uncaught errors that name no missing API and come and go between runs: a
# message sent at the start before the page that listens for it is up, a
# reply whose page went away before it answered, and a tab gone by the time
# the add-on asks for it (the runner's own tabs), which a Firefox add-on gets
# in Firefox's text, "Invalid tab ID" (zakius/dubna#278).
RACES = ('Receiving end does not exist', 'message channel closed before a response',
         'No tab with id', 'Invalid tab ID')
# Uncaught errors that Firefox gives too: no add-on may script the browser's
# own pages or another add-on's, and Firefox refuses its about: and other
# moz-extension: pages as well ("Missing host permission for the tab"). An
# add-on that scripts every open tab at its start meets the runner's start
# tab and the other add-ons' pages. Chromium gives the same messages for the
# zoom and debugger calls on such a page, which this can't tell apart: for
# those the score errs high. A Firefox add-on's tabs.executeScript() and
# insertCSS() give Firefox's text here too (zakius/dubna#278), also for a web
# page without the host permission, which Firefox refuses as well; on the
# add-on's own pages, which Firefox lets it script, they keep Chromium's. A
# content script registered with scripting.registerContentScripts() persists
# across a restart by default, in Firefox too, so registering its ID again at
# the next start is refused there as well ("is already registered"); 7TV does
# it at every start, uncaught. storage.managed.get() rejects for an add-on
# that nobody manages, in Firefox's text: IE View WE asks at every start
# without a handler.
# Eagle's popup asks the Eagle desktop app on localhost and, when none
# answers, calls eagle.dialog, which its popup page doesn't load: the popup
# throws in every browser without the app, a moment after it opens, so the
# runner saw it only when the popup was still open (zakius/dubna#268).
FIREFOX_TOO = ('Cannot access a chrome:// URL',
               'Cannot access a chrome-extension:// URL of different extension',
               'Missing host permission for the tab',
               'Duplicate script ID', "reading 'showEagleNotOpenedDialog'",
               'Managed storage manifest not found')
REGISTERED_TWICE = re.compile('Content script with id ".*" is already registered')
# The same for one add-on, as its text is too common to let off for all.
# LibRedirect's popup reads the service of the active tab's page without
# checking that there is one, so it throws in every browser on a page of no
# service it knows, such as the runner's, and the runner misses it only when
# the popup closes first.
# Steamcito's cart script waits for its exchange rates from Steam's store,
# then reads the cart's markup without checking that the page has it, so it
# throws on the runner's page in every browser; whether that falls inside the
# smoke check depends on how fast Steam answers.
# ColorfulTabs asks for each tab that changes and reads the answer without
# checking that there is one, so it throws in every browser when the tab has
# closed meanwhile, as the runner's do.
# MetaMask's script for connect.trezor.io calls `new Compartment()`, which
# no browser has: only MetaMask's own pages load the library that adds it.
# Privacy Pass calls chrome.alarms.clear() at every browser start without the
# alarms permission, so chrome.alarms is undefined in Firefox too.
# Yoroi stores the postPurchaseUrls of its cashback server's answer without
# checking that it has some, and since January 2027 it has none.
# New Tongwentang stores an object with a promise in it in storage.session at
# its start, which no browser can clone.
# Offline QR Code's popup rejects a promise when its option to read the selection
# is off, as it is at first, and when it shows no tip, which chance decides.
# YouTube NonStop's script observes an element of YouTube's page without
# checking that the page has it.
# Norton Safe Web asks for chrome.declarativeNetRequest without its permission.
# Yahoo's new tab page reads a setting that its background sets 2 seconds after
# its start, and the runner's browser opens that page sooner.
# Quick Dial's page, when it opens with the browser, reads what its background
# has not loaded yet. AdBlock Ultimate's script in about:blank asks for the
# page's cookie rules, and its background refuses that address. UI.Vision
# rejects with an error of its own while its native application is missing.
# {da2b93f0-...} stores an object with a function in it.
# {87e997f4-...} parses its server's answer as JSON, and got a page in January 2027.
OWN_ERRORS = {'tongwen@softcup': ('DataCloneError',),
              'offline-qr-code@rugk.github.io': ('randomize did not pass', 'using selection is disabled'),
              '{0d7cafdd-501c-49ca-8ebb-e3341caaa55e}': ("'observe' on 'MutationObserver'",),
              'nortonsafeweb@symantec.com': ('chrome.declarativeNetRequest is null',),
              'jid1-16aeif9OQIRKxA@jetpack': ("reading 'spaceid'",),
              'quickdial@matmoul.com': ("reading 'title'", "reading 'grid'"),
              'adblockultimate@adblockultimate.net': ('Invalid request url: about:blank',),
              '{190d04a6-e387-4f5b-9751-e0d222cf8275}': ('Uncaught (in promise) Error',),
              '{da2b93f0-35d5-461e-9bc7-6ba10aef1af4}': ('DataCloneError',),
              '{87e997f4-ae0e-42e6-a780-ff73977188c5}': ('is not valid JSON',),
              '7esoorv3@alefvanoon.anonaddy.me': ("reading 'service'",),
              '{4ee0a760-13e0-4ee5-af22-03099a45936d}': ("reading 'nextElementSibling'",),
              '{0545b830-f0aa-4d7e-8820-50a4629a56fe}': ("reading 'url'",),
              '{48748554-4c01-49e8-94af-79662bf34d50}': ("reading 'clear'",),
              '{530f7c6c-6077-4703-8f71-cb368c663e35}': ('t is not iterable',),
              'webextension@metamask.io': ('Compartment is not defined',)}
# The runner installs no native messaging hosts, so an add-on's
# runtime.connectNative() port disconnects at once; an add-on that posts to it
# afterwards throws, in Firefox too, with the same text, and how often depends
# on timing: Plasma Integration posts its settings once storage answers, before
# or after the disconnect. Only an add-on with the nativeMessaging permission
# is let off, since for any other port a disconnect this early is the browser's
# fault. runtime.sendNativeMessage() rejects with Firefox's text for an absent
# host: PWAs for Firefox asks its host at every start.
NATIVE_HOST_GONE = ('Attempt to postMessage on disconnected port', 'No such native application')
# Chromium's other message for another add-on's page, which names it.
OTHER_ADD_ON_PAGE = re.compile(r'Cannot access contents of url "chrome-extension://([a-p]{32})/')
# The smoke check's page for content scripts that run on every site, and the
# page served at every URL of its tabs.
EVERY_SITE = 'https://example.com/'
# With a <script>, as nearly every page has: ClearURLs' Yandex script puts its
# own before the page's first one, and throws on a page without one, in Firefox
# too (zakius/oganesson#149).
PAGE = (b'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Corpus page</title>'
        b'<script></script></head><body><h1>Corpus page</h1>'
        b'<p>The corpus runner\'s page for content scripts.'
        b' <a href="/">A link</a></p></body></html>')
# Popups pinned to the toolbar at a time, so that their buttons fit.
PINNED = 8
# How long a click gets to open a popup, and a popup to show something.
POPUP = 5


def counts(message, extension, manifest):
    """Whether an uncaught error counts against the level of the add-on
    `extension`, whose manifest is `manifest`."""
    other_page = OTHER_ADD_ON_PAGE.search(message)
    native = 'nativeMessaging' in (manifest.get('permissions') or []) + (
        manifest.get('optional_permissions') or [])
    own = OWN_ERRORS.get(gecko_id(manifest), ())
    return ('Uncaught' in message and not any(text in message for text in RACES + FIREFOX_TOO)
            and not REGISTERED_TWICE.search(message)
            and not (other_page and other_page[1] != extension)
            and not (native and any(text in message for text in NATIVE_HOST_GONE))
            and not any(text in message for text in own))


def feature_file(path):
    """A feature file: JSON with // comments."""
    text = path.read_text()
    kept, in_string, i = [], False, 0
    while i < len(text):
        char = text[i]
        if in_string and char == '\\':
            kept.append(text[i:i + 2])
            i += 2
            continue
        if char == '"':
            in_string = not in_string
        elif not in_string and text.startswith('//', i):
            end = text.find('\n', i)
            i = len(text) if end < 0 else end
            continue
        kept.append(char)
        i += 1
    return json.loads(''.join(kept))


def known(kind):
    """The names Chromium has for `kind`: 'manifest', the top-level keys of a
    manifest, or 'permission', the permissions (some dotted, as
    downloads.open)."""
    names = set()
    for pattern in FEATURES:
        for name in feature_file(TREE / pattern.format(kind)):
            names.add(name.split('.')[0] if kind == 'manifest' else name)
    if kind == 'permission':
        for path in ALIASES:
            text = (TREE / path).read_text()
            for alias, name in re.findall(r'Alias\("([^"]+)", "([^"]+)"\)', text):
                if name in names:
                    names.add(alias)
    return names


def unknown(manifest, keys, permissions):
    """What `manifest` asks for that isn't among `keys` and `permissions`."""
    found = [f"unknown manifest key '{key}'" for key in manifest
             if key in FIREFOX_KEYS and key not in keys]
    for listed in ('permissions', 'optional_permissions'):
        for name in manifest.get(listed) or []:
            if (isinstance(name, str) and '://' not in name and name != '<all_urls>'
                    and name not in permissions):
                found.append(f"unknown permission '{name}'")
    return found


def level(install_error, background, missing, uncaught):
    """The level and the error that kept it from the next one, from what the
    browser showed: `install_error`, its error for a failed install, or None;
    `background`, whether its background started (None: it has none);
    `missing`, what its manifest asks for that Chromium doesn't know
    (unknown()); `uncaught`, its uncaught errors."""
    if install_error:
        return 'L0', install_error
    if background is False:
        return 'L1', uncaught[0] if uncaught else 'the background did not start'
    named = missing + uncaught
    if named:
        return 'L1', named[0]
    return 'L2', None


def content_url(manifest):
    """The URL of a page that the add-on's content scripts run on, for the
    smoke check (L3), or None."""
    for entry in manifest.get('content_scripts') or []:
        if (not isinstance(entry, dict) or not entry.get('js') or entry.get('world') == 'MAIN'
                or any(entry.get(key) for key in ('exclude_matches', 'include_globs',
                                                  'exclude_globs'))):
            continue
        for pattern in entry.get('matches') or []:
            if pattern == '<all_urls>':
                return EVERY_SITE
            # Only https: the browser upgrades a page from http: to https:.
            found = re.fullmatch(r'(\*|https)://([^/:]+)(/.*)', str(pattern))
            if not found:
                continue
            host, path = found[2], found[3].replace('*', '')
            if host == '*':
                host = EVERY_SITE.split('/')[2]
            elif host.startswith('*.'):
                host = 'www.' + host[2:]
            if '*' not in host:
                return f'https://{host}{path}'
    return None


def popup_url(extension, manifest):
    """The URL of the toolbar popup in the `manifest` of the add-on
    `extension`, or None without one."""
    for key in ('browser_action', 'action'):
        action = manifest.get(key)
        if isinstance(action, dict) and action.get('default_popup'):
            # urljoin() joins only the schemes it knows.
            url = urllib.parse.urljoin(f'https://{extension}/', action['default_popup'])
            return url.replace('https:', 'chrome-extension:', 1)
    return None


def serve(browser, url):
    """A new tab at `url`, where the runner serves PAGE, with the tab's
    execution contexts kept in its `events`. Later navigations of the tab go
    to the network."""
    page = browser.new_tab('about:blank')
    try:
        page.call('Runtime.enable')
        page.call('Fetch.enable', patterns=[{'urlPattern': '*', 'resourceType': 'Document'}])
        page.next_id += 1
        navigation = page.next_id
        page.ws.send(json.dumps({'id': navigation, 'method': 'Page.navigate',
                                 'params': {'url': url}}))
        while True:
            message = json.loads(page.ws.recv())
            if message.get('method') == 'Fetch.requestPaused':
                page.next_id += 1
                page.ws.send(json.dumps({'id': page.next_id, 'method': 'Fetch.fulfillRequest',
                                         'params': {
                    'requestId': message['params']['requestId'], 'responseCode': 200,
                    'responseHeaders': [{'name': 'Content-Type', 'value': 'text/html'}],
                    'body': base64.b64encode(PAGE).decode()}}))
            elif message.get('id') == navigation:
                break
            elif 'method' in message:
                page.events.append(message)
        page.call('Fetch.disable')
        # As the browser writes it, to tell later whether the tab left it.
        page.served = page.eval('location.href')
    except Exception:
        close(browser, page)
        raise
    return page


def set_pinned(browser, extensions, pinned):
    page = browser.new_tab('chrome://extensions')
    try:
        wait_for(lambda: page.eval('!!chrome.developerPrivate'), what='chrome://extensions')
        for extension in extensions:
            # An add-on may have removed itself since (management.uninstallSelf).
            page.eval('chrome.developerPrivate.updateExtensionConfiguration('
                      f'{{extensionId: {json.dumps(extension)}, '
                      f'pinnedToToolbar: {json.dumps(pinned)}}}).catch(() => {{}})')
    finally:
        close(browser, page)


def is_popup(target):
    """Whether the page `target` is its add-on's toolbar popup, or None while
    it can't tell."""
    try:
        page = Page(target)
    except OSError:
        return None
    page.ws.sock.settimeout(POPUP)
    try:
        # Vimium C's pages set their `chrome` to null.
        return page.eval("document.readyState == 'complete' ? "
                         "!!(window.browser ?? chrome).extension?.getViews?.({type: 'popup'}).includes(window) : null",
                         gesture=False)
    except (OSError, AssertionError):
        return None
    finally:
        page.close()


def shows_something(target, what='popup'):
    """None when the popup or sidebar (`what`) `target` shows something, else
    why not."""
    try:
        popup = Page(target)
    except OSError:
        return None  # It closed itself at once (window.close()).
    # A popup that a dialog (alert()) holds never answers.
    popup.ws.sock.settimeout(POPUP)
    shows = ("[...document.querySelectorAll('body *')].some(e => {"
             " const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; })"
             " || !!document.body?.innerText.trim()")
    try:
        wait_for(lambda: popup.eval(shows, gesture=False), timeout=POPUP)
        return None
    except AssertionError:
        return f'the {what} shows nothing'
    except ConnectionError:
        # It closed itself while the check ran, as WebToEpub's does once it
        # has opened its page in a tab: a closed popup has shown what it
        # meant to, as one that closes at once above.
        return None
    except OSError:
        return f'the {what} does not answer'
    finally:
        popup.close()


def closed_pages(watcher):
    """The URLs, without fragments, that pages which opened and closed again
    had, among the events of `watcher`, a browser session that discovers
    targets."""
    watcher.call('Browser.getVersion')  # Any call reads the events so far.
    urls, closed = {}, set()
    for event in watcher.events:
        info = event['params'].get('targetInfo')
        if info and info['type'] == 'page':
            urls.setdefault(info['targetId'], set()).add(info['url'].split('#')[0])
        elif event['method'] == 'Target.targetDestroyed':
            closed |= urls.get(event['params']['targetId'], set())
    return closed


def open_popups(browser, extensions):
    """Clicks the toolbar buttons of the add-ons `extensions` {extension: the
    URL of its popup in its manifest}, and returns {extension: None, or why its popup failed} for
    the popups that opened."""
    found = {}
    watcher = Session(browser._browser_ws())
    watcher.call('Target.setDiscoverTargets', discover=True)
    open_before = {t['id'] for t in browser.targets()}
    windows = len(browser.views('BrowserView'))
    for start in range(0, len(extensions), PINNED):
        batch = list(extensions)[start:start + PINNED]
        set_pinned(browser, batch, True)
        # Which button is which shows only by the popup a click opens: the
        # tooltips are the add-ons' titles, which only the browser has
        # localized, and the bundled uBlock Origin's button is there too.
        views = browser.wait_settled(lambda: [v for v in browser.views('ToolbarActionView')
                                              if v.visible] or None, what='the toolbar buttons')
        for view in views:
            # Pages opened since the check began are closed: a window, such as
            # the one that Hide My IP's popup opens, would take the click. It
            # goes a little after its page.
            for target in browser.targets():
                if target['type'] == 'page' and target['id'] not in open_before:
                    close(browser, types.SimpleNamespace(id=target['id']))
            wait_for(lambda: len(browser.views('BrowserView')) <= windows,
                     what='the windows that add-ons opened to close')
            # The last popup's bubble goes a little after its page too, and
            # takes a click that comes before.
            wait_for(lambda: not browser.views('ExtensionPopup'),
                     what='the last popup to close')
            before = {t['id'] for t in browser.targets()}
            closed_pages(watcher)
            watcher.events.clear()  # Only what opens from here on counts.
            browser.click_view(view)
            # A new page of an add-on of the batch that is its popup, not
            # another page that an add-on opened meanwhile.
            checked = {}

            def popup(before=before, checked=checked):
                for target in browser.targets():
                    extension = target['url'].split('/')[2] if '://' in target['url'] else ''
                    if (target['id'] in before or target['type'] != 'page'
                            or extension not in batch or extension in found):
                        continue
                    if checked.get(target['id']) is None:
                        checked[target['id']] = is_popup(target)
                    if checked[target['id']]:
                        return target
                # One that closed itself before it could be asked has shown
                # what it meant to (shows_something()): LanguageTool's opens
                # its welcome page in a tab and closes after 10 ms. Only the
                # manifest's popup: an add-on may open and close other pages.
                closed = closed_pages(watcher)
                return next(({'id': None, 'url': extensions[e]} for e in batch
                             if e not in found and extensions[e].split('#')[0] in closed), None)

            try:
                target = wait_for(popup, timeout=POPUP, what='a popup')
            except AssertionError:
                # Another popup, the bundled uBlock Origin's, may be open: it
                # would take the next click.
                browser.key('Escape')
                # An add-on that clears its popup at run time opens its page in
                # a tab instead.
                target = next((t for t in browser.targets() if t['id'] not in before
                               and t['type'] == 'page' and '://' in t['url']
                               and t['url'].split('/')[2] in batch
                               and t['url'].split('/')[2] not in found), None)
                if not target:
                    continue
            extension = target['url'].split('/')[2]
            if not target['id']:
                found[extension] = None
                continue
            found[extension] = shows_something(target)
            # OneTab's button closes every other tab, and the browser quits with
            # its last one.
            if not any(t['type'] == 'page' and t['id'] != target['id'] for t in browser.targets()):
                browser.new_tab('about:blank')
            close(browser, types.SimpleNamespace(id=target['id']))
        set_pinned(browser, batch, False)
    watcher.close()
    return found


# The middle of the page's largest element that scrolls, or of the page.
SCROLLER = """(() => {
  const area = e => e.clientWidth * e.clientHeight;
  const scrollers = [...document.querySelectorAll('body *')].filter(
      e => e.scrollHeight > e.clientHeight && /auto|scroll/.test(getComputedStyle(e).overflowY));
  const largest = scrollers.sort((a, b) => area(b) - area(a))[0] ?? document.documentElement;
  const r = largest.getBoundingClientRect();
  return {x: Math.max(0, r.left) + Math.min(r.width, innerWidth) / 2,
          y: Math.max(0, r.top) + Math.min(r.height, innerHeight) / 2};
})()"""


def check_sidebar(browser, extension):
    """Opens the sidebar of the add-on `extension` and scrolls it, for the
    errors that its page throws. None, or why the sidebar failed."""
    # A page of the add-on's own with its APIs and none of its scripts.
    opener = browser.new_tab(f'chrome-extension://{extension}/manifest.json')
    try:
        wait_for(lambda: opener.eval('!!self.browser?.sidebarAction'), what="the add-on's APIs")
        before = {t['id'] for t in browser.targets()}
        opener.eval('browser.sidebarAction.open()')
        target = wait_for(lambda: next(
            (t for t in browser.targets() if t['id'] not in before
             and t['url'].startswith(f'chrome-extension://{extension}/')), None),
                          timeout=POPUP, what='the sidebar')
    except (OSError, AssertionError, RuntimeError):
        return 'the sidebar did not open'
    finally:
        close(browser, opener)
    error = shows_something(target, 'sidebar')
    if error:
        return error
    try:
        page = Page(target)
    except OSError:
        return None  # It closed itself.
    page.ws.sock.settimeout(POPUP)
    try:
        point = page.eval(SCROLLER, gesture=False)
        for delta in (600, -600):
            page.call('Input.dispatchMouseEvent', type='mouseWheel', **point, deltaX=0, deltaY=delta)
        time.sleep(1)  # What it does after a scroll.
    except (OSError, AssertionError, RuntimeError):
        return 'the sidebar does not answer'
    finally:
        page.close()
    return None


def smoke_check(browser, extensions, manifests):
    """The smoke check (L3) of the add-ons `extensions` {item: extension ID},
    with their `manifests`: {item: error or None}, from what they did in it.
    Their uncaught errors are read afterwards."""
    errors = {}
    tabs = {}
    try:
        # A tab for each add-on, so that one that takes a tab elsewhere (a
        # redirect) doesn't take another's. The page for every site last, so
        # that it is the active tab for the popups, as a web page where a
        # user opens one.
        urls = {item: content_url(manifests[item]) for item in extensions}
        for item, url in sorted(urls.items(), key=lambda pair: pair[1] == EVERY_SITE):
            if url:
                try:
                    tabs[item] = serve(browser, url)
                except (OSError, AssertionError, RuntimeError):
                    pass  # Another add-on closed it: it doesn't tell.
        popups = {e: popup_url(e, manifests[i]) for i, e in extensions.items()
                  if popup_url(e, manifests[i])}
        opened = open_popups(browser, popups) if popups else {}
        for item, extension in extensions.items():
            if extension in popups:
                errors[item] = opened.get(extension, 'the popup did not open')
            if 'sidebar_action' in manifests[item]:
                errors[item] = errors.get(item) or check_sidebar(browser, extension)
        time.sleep(SETTLE)
        for item, tab in tabs.items():
            # A tab that left the page doesn't tell: another add-on may have
            # taken it, or closed it.
            try:
                if errors.get(item) or tab.eval('location.href') != tab.served:
                    continue
            except (OSError, AssertionError, RuntimeError):
                continue
            worlds = {e['params']['context'].get('origin') for e in tab.events
                      if e['method'] == 'Runtime.executionContextCreated'
                      and e['params']['context'].get('auxData', {}).get('type') == 'isolated'}
            if f'chrome-extension://{extensions[item]}' not in worlds:
                errors[item] = f'its content scripts did not run on {tab.served}'
    finally:
        for tab in tabs.values():
            close(browser, tab)
    return {item: errors.get(item) for item in extensions}


def close(browser, page):
    """Closes `page`, which may have closed itself (window.close())."""
    try:
        browser.close_target(page)
    except (OSError, AssertionError):
        pass


def read_manifest(folder):
    """The add-on's manifest, or {} when it doesn't parse."""
    try:
        manifest = json.loads((folder / 'manifest.json').read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return {}
    return manifest if isinstance(manifest, dict) else {}


def signature_id(folder):
    """The ID in the add-on's AMO signature: the first common name of the
    certificates in META-INF/mozilla.rsa that is a Gecko ID, the signing
    certificate's, which dubna's firefox_xpi_signature.cc takes, or None."""
    signature = folder / 'META-INF' / 'mozilla.rsa'
    if not signature.is_file():
        return None
    certificates = subprocess.run(
        ['openssl', 'pkcs7', '-inform', 'DER', '-in', str(signature), '-print_certs', '-noout'],
        capture_output=True, text=True, check=False).stdout
    for name in re.findall(r'^subject=.*?CN ?= ?([^,/\n]+)', certificates, re.M):
        if gecko_id({'browser_specific_settings': {'gecko': {'id': name.strip()}}}):
            return name.strip()
    return None


def installed_id(folder, manifest):
    """The ID of the add-on installed from its .xpi, which dubna's
    firefox_xpi_installer.cc makes from its Gecko ID (the key in the manifest
    doesn't count), or from its AMO signature's ID, or None: without either it
    doesn't install."""
    found = gecko_id(manifest) or signature_id(folder)
    if not found:
        return None
    digest = hashlib.sha256(found.encode()).hexdigest()[:32]
    return digest.translate(str.maketrans('0123456789abcdef', 'abcdefghijklmnop'))


def has_background(manifest):
    """Whether the add-on has a background to start. One with an empty list of
    scripts has nothing to run: Firefox makes an empty page for it."""
    background = manifest.get('background')
    return bool(background) and background != {'scripts': []}


def backgrounds(browser):
    """The add-ons whose background page or service worker runs."""
    return {t['url'].split('/')[2] for t in browser.targets()
            if t['type'] in ('background_page', 'service_worker')
            and t['url'].startswith('chrome-extension://')}


def install(browser, server, path, extension, extensions_page, started):
    """Installs the add-on `extension` from its .xpi at `path` of `server` as
    a user's download does, accepting the install prompt, and returns None,
    or else the browser's error. `extensions_page` is a chrome://extensions
    tab. The add-ons whose backgrounds run meanwhile join `started`."""
    log_start = len(browser.log_path.read_text(errors='replace'))

    def error():
        log = browser.log_path.read_text(errors='replace')[log_start:]
        found = next((line.split('Extension error: ', 1)[1] for line in log.splitlines()
                      if 'Extension error: ' in line), None)
        # "Failed to load extension from: <the download's path>. <error>"
        return found and found.split('.xpi. ', 1)[-1]

    def installed():
        # A background seen once counts: an add-on may remove itself after
        # its start (management.uninstallSelf).
        started.update(backgrounds(browser))
        return extension in started or extensions_page.eval(
            'new Promise(r => chrome.developerPrivate.getExtensionsInfo('
            '{includeDisabled: true, includeTerminated: true}, '
            f'all => r(all.some(e => e.id === {json.dumps(extension)}))))')

    def prompt():
        return [v for v in browser.views('MdTextButton', Text='Add extension') if v.visible]

    tab = browser.download(server.url('/'), path)
    try:
        # A theme installs without a prompt, and a broken add-on fails before it.
        wait_for(lambda: error() or installed() or prompt(), timeout=INSTALL,
                 what='the install prompt')
        if not (error() or installed()):
            browser.accept_install_prompt()
            wait_for(lambda: error() or installed(), timeout=INSTALL, what='the install')
        return error()
    finally:
        close(browser, tab)


def console_message(line):
    """A console line of browser.log, as `"<message>", source: <url> (<line>)`,
    as the message and the file and line it came from."""
    found = re.search(r'"(.*)", source: (?:chrome|moz)-extension://[^/]+/(\S*) \((\d+)\)', line)
    return f'{found[1]} ({found[2]}:{found[3]})' if found else line.split('CONSOLE', 1)[1]


def installed_info(browser):
    """What chrome://extensions knows of each add-on: {ID: ExtensionInfo}."""
    page = browser.new_tab('chrome://extensions')
    try:
        # The new tab is blank until the page commits, without the API.
        wait_for(lambda: page.eval('!!chrome.developerPrivate'), what='chrome://extensions')
        return {e['id']: e for e in page.eval(
            'new Promise(r => chrome.developerPrivate.getExtensionsInfo('
            '{includeDisabled: true, includeTerminated: true}, r))')}
    finally:
        browser.close_target(page)


def uncaught_errors(extension, manifest, log, info):
    """The uncaught errors that count against the add-on `extension`, whose
    manifest is `manifest`: its console lines in the browser's `log`, and its
    runtime errors in `info`, its ExtensionInfo, if it has one."""
    # Its own console lines: another add-on's error may name this one's page
    # in its message ("Cannot access contents of url").
    found = [console_message(line) for line in log.splitlines()
             if 'CONSOLE' in line
             and (f'", source: chrome-extension://{extension}/' in line
                  or f'", source: moz-extension://{extension}/' in line)
             and counts(line, extension, manifest)]
    if info:
        found += [e['message'] for e in info.get('runtimeErrors', [])
                  if counts(e['message'], extension, manifest)]
    return found


def smoke_levels(browser, at_l2, manifests, installed, log):
    """The levels {item: (level, error)} of the add-ons at L2 `at_l2`
    {item: extension ID} after the smoke check, from what chrome://extensions
    knew of them (`installed`) and the browser's `log` when L2 was read."""
    checked = smoke_check(browser, at_l2, manifests)
    later = installed_info(browser)
    new_log = browser.log_path.read_text(errors='replace')[len(log):]
    levels = {}
    for item_id, extension in at_l2.items():
        # Only what the add-on threw since L2 was read.
        seen = len((installed.get(extension) or {}).get('runtimeErrors', []))
        info = later.get(extension)
        if info:
            info = {**info, 'runtimeErrors': info.get('runtimeErrors', [])[seen:]}
        uncaught = uncaught_errors(extension, manifests[item_id], new_log, info)
        error = checked[item_id] or next(iter(uncaught), None)
        levels[item_id] = ('L2', error[:ERROR_LENGTH]) if error else ('L3', None)
    return levels


def close_side_panel(browser):
    """Closes the sidebar that an install opened, as Firefox opens one."""
    def closed():
        # An add-on's dialog, such as its search engine prompt, takes every
        # click in the window, and another can wait behind it.
        browser.key('Escape')
        for button in browser.views('ImageButton', TooltipText='Close side panel'):
            if button.visible:
                browser.click_view(button)
        return not any(panel.visible for panel in browser.views('SidePanel'))
    wait_for(closed, what='the side panel to close')


def run_group(items, xpis, work, args=()):
    """Installs the add-ons `items` (corpus entries) from their .xpi files
    `xpis` in one browser, with more of its arguments `args`, and returns
    {id: (level, error)}."""
    folders = {}
    for item, xpi in zip(items, xpis):
        folder = work / item['sha256']
        try:
            folders[item['id']] = unpack_xpi(xpi, folder)
        except Exception as error:  # pylint: disable=broad-except
            folders[item['id']] = None
            print(f"{item['id']}: {error}", file=sys.stderr)
    results = {i: (None, 'the .xpi does not unpack') for i, f in folders.items() if not f}
    if not any(folders.values()):
        return results
    keys, permissions = known('manifest'), known('permission')
    routes = {'/': (200, {'Content-Type': 'text/html'}, b'<p>Add-ons</p>')}
    for number, xpi in enumerate(xpis):
        routes[f'/{number}.xpi'] = (200, {'Content-Type': 'application/x-xpinstall'},
                                    xpi.read_bytes())
    # --noerrdialogs: a failed install would hold the run with a message box.
    # Add-on updates only on request: the corpus names each add-on's version, and
    # the browser would take a newer one from AMO while the checks run, which
    # reloads the add-on, or disables it for the permissions the update adds.
    browser = Browser(args=['--noerrdialogs', *args], prefs=DEVELOPER_MODE,
                      local_state={'browser_traffic': {'firefox_extensions': {'download': 1}}})
    server = Server(routes)
    try:
        manifests = {i: read_manifest(f) for i, f in folders.items() if f}
        ids = {i: installed_id(folders[i], m) for i, m in manifests.items()}
        started = set()
        extensions_page = browser.new_tab('chrome://extensions')
        wait_for(lambda: extensions_page.eval('!!chrome.developerPrivate'),
                 what='chrome://extensions')
        install_errors = {}
        for number, item in enumerate(items):
            if folders[item['id']]:
                install_errors[item['id']] = install(browser, server, f'/{number}.xpi',
                                                     ids[item['id']], extensions_page, started)
        close(browser, extensions_page)
        # An install pins its add-on, so a group's buttons overflow the
        # toolbar: the smoke check pins a few at a time.
        set_pinned(browser, [ids[i] for i, error in install_errors.items() if not error], False)
        # L2 and L3 run on a browser that starts with the add-ons installed,
        # as they did with --load-extension: while they installed, their
        # content scripts met the runner's own pages, and their errors there
        # would count at L2. A background seen during the installs counts.
        # The restart would bring back the sidebar of the group's last install
        # that opened one, so an add-on's level would depend on its group.
        close_side_panel(browser)
        browser.quit()
        restart = len(browser.log_path.read_text(errors='replace'))
        browser.start()
        expected = {ids[i] for i, error in install_errors.items()
                    if not error and has_background(manifests[i])}
        # Every background that will start, or the end of START.
        deadline = time.monotonic() + START
        while time.monotonic() < deadline:
            started |= backgrounds(browser)
            if expected <= started:
                break
            time.sleep(0.5)
        time.sleep(SETTLE)
        installed = installed_info(browser)
        log = browser.log_path.read_text(errors='replace')
        for item_id, install_error in install_errors.items():
            if install_error and not manifests[item_id]:
                # Not JSON: the browser refuses it for want of a Gecko ID.
                results[item_id] = (None, 'its manifest does not parse')
                continue
            extension = ids[item_id]
            info = installed.get(extension)
            uncaught = uncaught_errors(extension, manifests[item_id], log[restart:], info)
            background = (extension in started) if has_background(manifests[item_id]) else None
            found, error = level(install_error, background,
                                 unknown(manifests[item_id], keys, permissions), uncaught)
            results[item_id] = (found, error and error[:ERROR_LENGTH])
        at_l2 = {i: ids[i] for i, (found, _) in results.items() if found == 'L2'}
        if at_l2:
            try:
                results.update(smoke_levels(browser, at_l2, manifests, installed, log))
            except Exception as error:  # pylint: disable=broad-except
                # The runner's failure, not the add-ons': they stay at L2.
                for item_id in at_l2:
                    results[item_id] = ('L2', f'the smoke check failed: {error}'[:ERROR_LENGTH])
    finally:
        server.stop()
        browser.stop()
    return results


def run_safely(items, xpis, work):
    """run_group(), and when the browser fails with a group, each add-on of it
    alone: one that the browser still fails with gets L0 and the failure. So
    too for each add-on whose smoke check failed, or whose popup or sidebar did not open,
    in a group."""
    try:
        results = run_group(items, xpis, work)
    except Exception as error:  # pylint: disable=broad-except
        if len(items) == 1:
            return {items[0]['id']: ('L0', f'the browser failed: {error}'[:ERROR_LENGTH])}
        results = {}
        for number, (item, xpi) in enumerate(zip(items, xpis)):
            results.update(run_safely([item], [xpi], work / f'alone-{number}'))
        return results
    # One add-on's popup can end its group's smoke check, as OneTab's, which
    # closes every tab, or keep the others' buttons from a click, as
    # AutoFullscreen, which hides the toolbar at every start: the add-ons it
    # stopped are checked again alone.
    if len(items) > 1:
        for number, (item, xpi) in enumerate(zip(items, xpis)):
            error = results.get(item['id'], (None, None))[1] or ''
            if error.startswith(('the smoke check failed', 'the popup did not open',
                                 'the sidebar did not open')):
                alone = run_safely([item], [xpi], work / f'alone-{number}')[item['id']]
                # Alone, an install can fail by itself: the better level counts.
                if LEVELS.index(alone[0] or 'L0') >= LEVELS.index(results[item['id']][0]):
                    results[item['id']] = alone
    return results


def hand_test(module, xpi):
    """The level and error of an add-on at L3 whose test is `module`, run on
    its .xpi at `xpi`."""
    done = subprocess.run([sys.executable, '-m', 'unittest', '-v', module],
                          cwd=Path(__file__).parent,
                          env={**os.environ, 'OGANESSON_E2E_XPI': str(xpi.resolve())},
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, check=False)
    if done.returncode == 0:
        return 'L4', None
    print(done.stdout, file=sys.stderr, flush=True)
    failed = ', '.join(failed_tests(done.stdout)) or f'exit {done.returncode}'
    return 'L3', f'its test failed: {failed}'[:ERROR_LENGTH]


def run_with_hand_tests(items, xpis, work):
    """run_safely(), then the hand-written tests of the add-ons at L3."""
    results = run_safely(items, xpis, work)
    for item, xpi in zip(items, xpis):
        if item['id'] in HAND_TESTS and results[item['id']][0] == 'L3':
            results[item['id']] = hand_test(HAND_TESTS[item['id']], xpi)
    return results


def version():
    out = subprocess.run([str(BINARY), '--version'], capture_output=True, text=True, check=False)
    return out.stdout.strip()


def at_least(found, name):
    return found is not None and LEVELS.index(found) >= LEVELS.index(name)


def went_down(before, now):
    """Whether an add-on at `before` in the score is lower `now`."""
    return at_least(before, 'L0') and not at_least(now, before)


def after_rerun(first, again, before):
    """The result of an add-on that went down from `before`, its score entry,
    in the `first` run and was run `again`: the better of the two, but no
    higher than the score. The rerun only decides whether the drop counts."""
    if at_least(again[0], before['level']):
        if again[0] == before['level']:
            return again
        return before['level'], before['error']
    if LEVELS.index(again[0] or 'L0') > LEVELS.index(first[0] or 'L0'):
        return again
    return first


def run_all(corpus, xpis, work, jobs, report):
    """run_with_hand_tests() for each group of the corpus, `jobs` groups at once:
    {id: (level, error)}. With `report`, prints the counts after each group,
    in the corpus's order."""
    starts = range(0, len(corpus), GROUP)
    results = {}
    with ThreadPoolExecutor(jobs) as pool:
        groups = pool.map(lambda start: run_with_hand_tests(corpus[start:start + GROUP],
                                                            xpis[start:start + GROUP],
                                                            work / str(start)), starts)
        try:
            for group in groups:
                results.update(group)
                if report:
                    l2 = sum(1 for r in results.values() if at_least(r[0], 'L2'))
                    l3 = sum(1 for r in results.values() if at_least(r[0], 'L3'))
                    print(f'{len(results)} of {len(corpus)} add-ons, {l2} at L2 or higher, '
                          f'{l3} at L3 or higher', flush=True)
        except BaseException:
            # An interrupt reaches this thread alone: start no more groups.
            # The running ones end by themselves, a few minutes at most.
            pool.shutdown(wait=False, cancel_futures=True)
            raise
    return results


def hold_builds_lock():
    if 'BUILDS_LOCK' not in os.environ:
        sys.exit('set BUILDS_LOCK to the machine-wide builds lock file')
    lock = open(os.environ['BUILDS_LOCK'], 'a')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print('corpus.py: waiting for the builds lock', file=sys.stderr, flush=True)
        fcntl.flock(lock, fcntl.LOCK_EX)
    return lock  # held until the process exits


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--only', help='the Gecko IDs of the add-ons to run, comma-separated')
    parser.add_argument('--dubna', type=Path, default=ROOT / 'dubna',
                        help='the dubna checkout: its corpus, and the score it gets')
    parser.add_argument('--cache', type=Path, default=Path.home() / '.cache/dubna-amo-corpus',
                        help='the .xpi files of amo_corpus.py fetch')
    parser.add_argument('-j', '--jobs', type=int, default=max(1, min(8, os.cpu_count() // 4)),
                        help='how many groups run at once')
    args = parser.parse_args()
    if not BINARY.is_file():
        sys.exit(f'no browser binary at {BINARY}; run ./oganesson.py build --release')
    corpus = [item for name in ('corpus.json', 'corpus-extra.json')
              for item in json.loads((args.dubna / 'webextensions' / name).read_text())]
    score_path = args.dubna / 'webextensions/score/oganesson.json'
    if args.only:
        only = set(args.only.split(','))
        corpus = [item for item in corpus if item['id'] in only]
        if len(corpus) != len(only):
            sys.exit(f"not in the corpus: {only - {item['id'] for item in corpus}}")
    xpis = [args.cache / f"{item['sha256']}.xpi" for item in corpus]
    absent = [x for x in xpis if not x.is_file()]
    if absent:
        sys.exit(f'{len(absent)} .xpi files are not in {args.cache}; '
                 'run dubna/tools/amo_corpus.py fetch')
    # Read first: a full run writes the file.
    old = json.loads(score_path.read_text())['addons'] if score_path.is_file() else {}
    lock = hold_builds_lock()  # noqa: F841 (held until exit)
    with tempfile.TemporaryDirectory(prefix='oganesson-corpus-') as work:
        results = run_all(corpus, xpis, Path(work) / 'run', args.jobs, True)
        dropped = [n for n, item in enumerate(corpus)
                   if went_down(old.get(item['id'], {}).get('level'), results[item['id']][0])]
        if dropped:
            print(f'{len(dropped)} add-ons went down: running them once more', flush=True)
            again = run_all([corpus[n] for n in dropped], [xpis[n] for n in dropped],
                            Path(work) / 'again', args.jobs, False)
            for item_id, result in again.items():
                results[item_id] = after_rerun(results[item_id], result, old[item_id])
    addons = {item['id']: {'level': results[item['id']][0], 'error': results[item['id']][1]}
              for item in corpus}
    down = False
    for item_id, result in addons.items():
        before = old.get(item_id, {}).get('level')
        lower = went_down(before, result['level'])
        down = down or (lower and item_id not in VARIES)
        if args.only or before != result['level']:
            mark = ''
            if lower:
                mark = '  DOWN (varies)' if item_id in VARIES else '  DOWN'
            print(f"{item_id}: {before or '-'} -> {result['level'] or '-'}{mark}"
                  f"  {result['error'] or ''}")
    if args.only:
        return 1 if down else 0
    score = {
        'date': datetime.date.today().isoformat(),
        'browser': version(),
        'levels': {name: sum(1 for a in addons.values() if at_least(a['level'], name))
                   for name in LEVELS},
        'addons': addons,
    }
    score_path.parent.mkdir(exist_ok=True)
    score_path.write_text(json.dumps(score, indent=1, ensure_ascii=False) + '\n')
    print(f"{score_path}: {', '.join(f'{k} {v}' for k, v in score['levels'].items())}")
    return 1 if down else 0


if __name__ == '__main__':
    sys.exit(main())
