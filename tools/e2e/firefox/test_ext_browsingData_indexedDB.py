"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_browsingData_indexedDB.html.

https://example.org/, https://example.com/ and https://example.net/ are one
local HTTPS server here, with --ignore-certificate-errors for its own
certificate, which serves Firefox's file_indexedDB.html. The add-on's code
is Firefox's, but for the container: Firefox's container 1 is Personal, as
this browser's first, whose cookieStoreId is firefox-container-personal.

Firefox's test lists the origins that have data with Gecko's quota manager
(Services.qms.getUsage() in a chrome script), a Gecko internal. Here the
same list comes from the add-on's three tabs, one of each origin, each in
its own store: an origin has data when its page's indexedDB.databases()
lists a database.

The test turns on Firefox's pref privacy.userContext.enabled; this browser's
containers are always on, so the port has no such step. It skips the removal
by cookieStoreId on Android (Firefox's bug 1643740); this browser runs it,
as Firefox does on desktop."""

import tempfile
from pathlib import Path

from extension_test_utils import JS, FirefoxTest
from harness import Page, Server
from test_browser_traffic import certificate

HOSTS = ('example.org', 'example.com', 'example.net')
PAGE = '/tests/toolkit/components/extensions/test/mochitest/file_indexedDB.html'
# Firefox's file_indexedDB.html.
FILE_INDEXED_DB = rb'''<!DOCTYPE html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <script>
"use strict";

const objectStoreName = "Objects";

let test = {key: 0, value: "test"};

let request = indexedDB.open("WebExtensionTest", 1);
request.onupgradeneeded = event => {
  let db = event.target.result;
  let objectStore = db.createObjectStore(objectStoreName,
                                         {autoIncrement: 0});
  request = objectStore.add(test.value, test.key);
  request.onsuccess = () => {
    db.close();
    window.postMessage("indexedDBCreated", "*");
  };
};
    </script>
  </head>
  <body>
    This is a test page.
  </body>
<html>
'''
ROUTES = {PAGE: (200, {'Content-Type': 'text/html'}, FILE_INDEXED_DB)}

BACKGROUND = JS(r'''async function background() {
    const PAGE =
      "/tests/toolkit/components/extensions/test/mochitest/file_indexedDB.html";

    let tabs = [];

    browser.test.onMessage.addListener(async msg => {
      if (msg == "cleanup") {
        await Promise.all(tabs.map(tabId => browser.tabs.remove(tabId)));
        browser.test.sendMessage("done");
        return;
      }

      await browser.browsingData.remove(msg, { indexedDB: true });
      browser.test.sendMessage("indexedDBRemoved");
    });

    // Create two tabs.
    let tab = await browser.tabs.create({ url: `https://example.org${PAGE}` });
    tabs.push(tab.id);

    tab = await browser.tabs.create({ url: `https://example.com${PAGE}` });
    tabs.push(tab.id);

    // Create tab with cookieStoreId "firefox-container-1"
    tab = await browser.tabs.create({ url: `https://example.net${PAGE}`, cookieStoreId: 'firefox-container-personal' });
    tabs.push(tab.id);
  }''')

CONTENT_SCRIPT = JS(r'''function contentScript() {
    // eslint-disable-next-line mozilla/balanced-listeners
    window.addEventListener(
      "message",
      () => {
        browser.test.sendMessage("indexedDBCreated");
      },
      true
    );
  }''')


class BrowsingDataIndexedDBTest(FirefoxTest):

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-browsingdata-idb-'))
        cls.https = Server(ROUTES, tls=certificate(cls.folder, 'example.com'))
        cls.host_rules = tuple(f'MAP {host} 127.0.0.1:{cls.https.port}' for host in HOSTS)
        cls.browser_args = (*cls.browser_args, '--ignore-certificate-errors')
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.https.stop()

    def get_origins(self):
        """The origins of the add-on's tabs whose store has their
        indexedDB, sorted."""
        origins = []
        for target in self.browser.targets():
            if target['type'] != 'page' or not target['url'].endswith(PAGE):
                continue
            page = Page(target)
            try:
                if page.eval('indexedDB.databases().then(dbs => dbs.length > 0)', gesture=False):
                    origins.append(page.eval('location.origin', gesture=False))
            finally:
                page.close()
        return sorted(origins)

    def test_01_indexed_db(self):
        extension = self.load_extension(
            background=BACKGROUND,
            manifest={
                'permissions': ['browsingData', 'tabs', 'cookies'],
                'content_scripts': [{
                    'matches': [
                        'https://example.org/*/file_indexedDB.html',
                        'https://example.com/*/file_indexedDB.html',
                        'https://example.net/*/file_indexedDB.html',
                    ],
                    'js': ['script.js'],
                    'run_at': 'document_start',
                }],
            },
            files={'script.js': CONTENT_SCRIPT})

        extension.startup()

        extension.await_message('indexedDBCreated')
        extension.await_message('indexedDBCreated')
        extension.await_message('indexedDBCreated')

        origins = self.get_origins()
        self.is_(len(origins), 3, 'IndexedDB databases have been populated.')

        # Deleting private browsing mode data is silently ignored.
        extension.send_message({'cookieStoreId': 'firefox-private'})
        extension.await_message('indexedDBRemoved')

        origins = self.get_origins()
        self.is_(len(origins), 3, 'All indexedDB remains after clearing firefox-private')

        # Delete by hostname
        extension.send_message({'hostnames': ['example.com']})
        extension.await_message('indexedDBRemoved')

        origins = self.get_origins()
        self.is_(len(origins), 2, 'IndexedDB data only for only two domains left')
        self.check(len(origins) > 0 and origins[0].startswith('https://example.net'),
                   'example.net not deleted')
        self.check(len(origins) > 1 and origins[1].startswith('https://example.org'),
                   'example.org not deleted')

        # Delete by cookieStoreId
        extension.send_message({'cookieStoreId': 'firefox-container-personal'})
        extension.await_message('indexedDBRemoved')

        origins = self.get_origins()
        self.is_(len(origins), 1, 'IndexedDB data only for only one domain')
        self.check(len(origins) > 0 and origins[0].startswith('https://example.org'),
                   'example.org not deleted')

        # Delete all
        extension.send_message({})
        extension.await_message('indexedDBRemoved')

        origins = self.get_origins()
        self.is_(len(origins), 0, 'All IndexedDB data has been removed.')

        extension.send_message('cleanup')
        extension.await_message('done')

        extension.unload()
