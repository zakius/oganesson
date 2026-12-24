"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_web_accessible_workers.js.

The page is on https://example.com/, a local server (head_mochitest.py), since
Chromium has service workers only there. It makes the workers itself, where
Firefox's test uses a content script's window.eval(). A worker that the browser
refuses throws in its constructor here, or fires "error", and never sends a
message: the test takes both.

What differs from Firefox's test:

- The frame with the add-on's page is one of its web_accessible_resources: in
  Chromium a content script can't load another page of its add-on.
- The error of serviceWorker.register() is Chromium's.
- The page registers a service worker of its own, /service-worker.js: the
  script of the other workers throws in one, which has no self.postMessage().

Left out: a nested worker in a SharedWorker, which has no Worker in Chromium,
and the redirects through protocol handlers (ext+foo:, web+bar: and ftp:): the
page can't make a worker from another origin.
"""

from extension_test_utils import JS
from firefox.head_contentscript import html
from firefox.head_mochitest import MochitestTest

SCRIPT = {'Content-Type': 'application/javascript'}

# Whether the page's worker from `url` is refused.
IS_REFUSED = '''((type, url, message) => new Promise(resolve => {
  let worker;
  try {
    worker = new globalThis[type](url);
  } catch (error) {
    resolve(true);
    return;
  }
  worker.onerror = () => resolve(true);
  const port = worker.port ?? worker;
  port.onmessage = event => resolve(event.data);
  if (message) {
    port.postMessage(message);
  }
}))'''

# Makes the worker that the page names, and answers whether it is refused.
NESTED_WORKER = f'''
onmessage = async ({{ data }}) => {{
  postMessage(await {IS_REFUSED}("Worker", data));
}};
'''

# Says in both kinds of worker that it runs: refused is false.
WORKER = JS('''function () {
        if ("onconnect" in self) {
          self.onconnect = evt => {
            evt.ports[0].postMessage(false);
          };
        } else {
          self.postMessage(false);
        }
      }''')


class WebAccessibleWorkersTest(MochitestTest):
    routes = {
        '/worker.html': html('<!DOCTYPE html><html><body></body></html>'),
        '/worker-redirected.js': (200, SCRIPT, str(WORKER).encode()),
        '/service-worker.js': (200, SCRIPT, b'// a service worker'),
        '/test-nested-webworker.js': (200, SCRIPT, NESTED_WORKER.encode()),
    }

    def check_worker(self, worker_url, refused, message):
        page = self.open_tab('https://example.com/worker.html')
        for worker_type in ('Worker', 'SharedWorker'):
            self.is_(page.eval(f'{IS_REFUSED}({worker_type!r}, {worker_url!r})'), refused,
                     f'{message}: {worker_type}')
        self.is_(page.eval(f'{IS_REFUSED}("Worker", "/test-nested-webworker.js", {worker_url!r})'),
                 refused, f'{message}: nested Worker')
        self.browser.close_target(page)

    # Tests that if a webpage tries to load a webaccessible extension url as a
    # webpage worker, then it would fail (like it does when the url isn't web
    # accessible), and the same for a nested worker.
    def test_01_webaccessible_url_as_webpage_worker(self):
        extension = self.load_extension(
            manifest={'web_accessible_resources': ['worker.js']}, files={'worker.js': WORKER})
        extension.startup()

        # The page's own worker runs.
        self.check_worker('https://example.com/worker-redirected.js', False, 'own worker')
        self.check_worker(f'chrome-extension://{extension.id}/worker.js', True, 'extension url')

        extension.unload()

    # Tests that the same expectations from the previous test task are also met
    # when the webpage creates a worker with a same origin url and it is the
    # extension that redirects it to a webaccessible url.
    def test_02_worker_redirected_to_ext_webaccessible(self):
        extension = self.load_extension(
            manifest={
                'web_accessible_resources': ['worker.js'],
                'permissions': ['webRequest', 'webRequestBlocking', '*://example.com/*'],
            },
            background=JS('''function background() {
      const redirectUrl = browser.runtime.getURL("worker.js");
      browser.webRequest.onBeforeRequest.addListener(
        () => ({ redirectUrl }),
        { urls: ["*://example.com/worker-redirected.js"] },
        ["blocking"]
      );
    }'''),
            files={'worker.js': WORKER})
        extension.startup()

        self.check_worker('https://example.com/worker-redirected.js', True, 'redirected worker')

        extension.unload()

    # This test confirms that:
    # - if a content script creates a webpage Worker instance with an extension
    #   url it fails like it would if the webpage was trying to do the same.
    # - if the content script creates a extension subframe, then the subframe will
    #   be able to successfully create a worker instance with an extension url.
    def test_03_create_extension_worker_from_contentscript(self):
        extension = self.load_extension(
            manifest={
                'content_scripts': [{
                    'matches': ['*://example.com/worker.html'],
                    'js': ['contentscript.js'],
                }],
                'web_accessible_resources': ['worker.js', 'extpage.html'],
            },
            files={
                'worker.js': WORKER,
                'contentscript.js': JS('''async function contentScript() {
        const isRefused = %s;
        for (const type of ["Worker", "SharedWorker"]) {
          browser.test.assertEq(
            true,
            await isRefused(type, browser.runtime.getURL("/worker.js")),
            `${type} from a content script`
          );
        }
        const frame = document.createElement("iframe");
        frame.setAttribute("src", browser.runtime.getURL("/extpage.html"));
        document.body.appendChild(frame);
        browser.test.sendMessage("contentscript-create-worker:done");
      }''' % IS_REFUSED),
                'extpage.html': '<!DOCTYPE html><script src="extpage.js"></script>',
                'extpage.js': JS('''async function extPage() {
        const isRefused = %s;
        for (const type of ["Worker", "SharedWorker"]) {
          browser.test.assertEq(
            false,
            await isRefused(type, browser.runtime.getURL("/worker.js")),
            `${type} from an extension subframe`
          );
        }
        browser.test.sendMessage("extsubframe-create-worker:done");
      }''' % IS_REFUSED),
            })
        extension.startup()

        page = self.open_tab('https://example.com/worker.html')
        extension.await_message('contentscript-create-worker:done')
        extension.await_message('extsubframe-create-worker:done')

        self.browser.close_target(page)
        extension.unload()

    def test_04_webcontent_sw_register_webaccessible_url(self):
        extension = self.load_extension(
            manifest={'web_accessible_resources': ['worker.js']},
            files={'worker.js': '// a service worker'})
        extension.startup()

        register = '''(url => navigator.serviceWorker.register(url).then(
          async registration => {
            await registration.unregister();
            return "registered";
          },
          error => error.name
        ))'''
        page = self.open_tab('https://example.com/worker.html')
        # Sanity check: confirm we got the expected behavior on successfully
        # registered service worker.
        self.is_(page.eval(f'{register}("https://example.com/service-worker.js")'), 'registered',
                 'Got the expected success on serviceWorker.register called with a same-origin url')
        self.check(page.eval(f'{register}("chrome-extension://{extension.id}/worker.js")')
                   in ('SecurityError', 'TypeError'),
                   'serviceWorker.register refuses a web_accessible extension url')

        self.browser.close_target(page)
        extension.unload()
