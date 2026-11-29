"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_browsingData_serviceWorkers.html.

The add-on's code is Firefox's, as it is. http://mochi.test:8888/ is a local
HTTP server here and https://example.com/ a local HTTPS server, both with
Firefox's file_serviceWorker.html and its empty serviceWorker.js.

Firefox's setup task sets three prefs; this browser has them in another form:
- dom.serviceWorkers.testing.enabled lets a page on plain HTTP register a
  service worker. Chromium registers them only on secure origins, and
  --unsafely-treat-insecure-origin-as-secure=http://mochi.test:8888 makes
  mochi.test's one. https://example.com/ is secure, with
  --ignore-certificate-errors for the server's own certificate.
- dom.serviceWorkers.enabled: Chromium's service workers are always on.
- dom.serviceWorkers.exemptFromPerDomainMax: Chromium has no limit of
  service workers per domain.

SpecialPowers.registeredServiceWorkers(), the profile's registrations, is
here navigator.serviceWorker.getRegistrations() in a tab of each of the two
origins (registered_service_workers()): a page sees only its own origin's
registrations, and the test's service workers are on these two. Each
registration's scriptSpec is its worker's scriptURL."""

import tempfile
from pathlib import Path

from extension_test_utils import JS, FirefoxTest
from harness import Server, wait_for
from test_browser_traffic import certificate

DIR = '/tests/toolkit/components/extensions/test/mochitest/'
HTML = {'Content-Type': 'text/html'}

# Firefox's file_serviceWorker.html, as it is.
FILE_SERVICE_WORKER_HTML = b'''<!DOCTYPE html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <script>
      "use strict";

      navigator.serviceWorker.register("serviceWorker.js").then(() => {
        window.postMessage("serviceWorkerRegistered", "*");
      });
    </script>
  </head>
  <body>
    This is a test page.
  </body>
<html>
'''

ROUTES = {
    '/': (200, HTML, b'<!DOCTYPE html><title>index</title><p>index'),
    f'{DIR}file_serviceWorker.html': (200, HTML, FILE_SERVICE_WORKER_HTML),
    f'{DIR}serviceWorker.js': (200, {'Content-Type': 'text/javascript'}, b''),
}

# The pages whose origins have the test's service workers.
ORIGIN_PAGES = ('http://mochi.test:8888/', 'https://example.com/')

BACKGROUND = JS(r'''async function background() {
    const PAGE =
      "/tests/toolkit/components/extensions/test/mochitest/file_serviceWorker.html";

    browser.runtime.onMessage.addListener(() => {
      browser.test.sendMessage("serviceWorkerRegistered");
    });

    let tabs = [];

    browser.test.onMessage.addListener(async msg => {
      if (msg == "cleanup") {
        await browser.tabs.remove(tabs.map(tab => tab.id));
        browser.test.sendMessage("done");
        return;
      }

      await browser.browsingData.remove(
        { hostnames: msg.hostnames },
        { serviceWorkers: true }
      );
      browser.test.sendMessage("serviceWorkersRemoved");
    });

    // Create two serviceWorkers.
    let tab = await browser.tabs.create({ url: `http://mochi.test:8888${PAGE}` });
    tabs.push(tab);

    tab = await browser.tabs.create({ url: `https://example.com${PAGE}` });
    tabs.push(tab);
  }''')

CONTENT_SCRIPT = JS(r'''function contentScript() {
    // eslint-disable-next-line mozilla/balanced-listeners
    window.addEventListener(
      "message",
      msg => {
        if (msg.data == "serviceWorkerRegistered") {
          browser.runtime.sendMessage("serviceWorkerRegistered");
        }
      },
      true
    );
  }''')


class BrowsingDataServiceWorkersTest(FirefoxTest):
    # http://mochi.test:8888/ is `server`, and https://example.com/ `https`.
    hosts = ('mochi.test',)
    routes = ROUTES

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-browsingdata-sw-'))
        cls.https = Server(ROUTES, tls=certificate(cls.folder, 'example.com'))
        cls.host_rules = (f'MAP example.com 127.0.0.1:{cls.https.port}',)
        cls.browser_args = (*cls.browser_args, '--ignore-certificate-errors',
                            '--unsafely-treat-insecure-origin-as-secure=http://mochi.test:8888')
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.https.stop()

    def registered_service_workers(self, pages):
        """SpecialPowers.registeredServiceWorkers(): the scriptSpec of each
        registration of the origins of `pages`."""
        specs = []
        for page in pages:
            specs += page.eval(
                'navigator.serviceWorker.getRegistrations().then(registrations =>'
                ' registrations.map(r => (r.active || r.waiting || r.installing).scriptURL))',
                gesture=False)
        return specs

    def get_registrations(self, pages, count):
        # Even though we await the registrations by waiting for the messages,
        # sometimes the serviceWorkers are still not registered at this point.
        wait_for(lambda: len(self.registered_service_workers(pages)) == count,
                 what=f'Wait for {count} service workers to be registered')
        return self.registered_service_workers(pages)

    def test_01_service_workers(self):
        pages = [self.open_tab(url) for url in ORIGIN_PAGES]
        for page in pages:
            self.addCleanup(self.browser.close_target, page)

        extension = self.load_extension(
            background=BACKGROUND,
            manifest={
                'permissions': ['browsingData', 'tabs'],
                'content_scripts': [{
                    'matches': [
                        'http://mochi.test/*/file_serviceWorker.html',
                        'https://example.com/*/file_serviceWorker.html',
                    ],
                    'js': ['script.js'],
                    'run_at': 'document_start',
                }],
            },
            files={'script.js': CONTENT_SCRIPT})

        extension.startup()
        extension.await_message('serviceWorkerRegistered')
        extension.await_message('serviceWorkerRegistered')

        service_workers = self.get_registrations(pages, 2)
        self.is_(len(service_workers), 2, 'ServiceWorkers have been registered.')

        extension.send_message({'hostnames': ['example.com']})
        extension.await_message('serviceWorkersRemoved')

        service_workers = self.get_registrations(pages, 1)
        self.is_(len(service_workers), 1, 'ServiceWorkers for example.com have been removed.')

        script_spec = service_workers[0]
        self.check(script_spec.startswith('http://mochi.test:8888/'),
                   f'ServiceWorkers for example.com have been removed. ({script_spec})')

        extension.send_message({})
        extension.await_message('serviceWorkersRemoved')

        service_workers = self.get_registrations(pages, 0)
        self.is_(len(service_workers), 0, 'All ServiceWorkers have been removed.')

        extension.send_message('cleanup')
        extension.await_message('done')
        extension.unload()
