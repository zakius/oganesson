"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_webRequest_startup.js.

The add-ons' code is Firefox's, as it is. Firefox's restart of the add-on
manager is a restart of the browser. Firefox's early request, which it makes
while it holds the background page back, is one that a page makes as the
browser opens it at its start, from its command line. A page of example.com
makes Firefox's fetches after the start.

Left out, as Gecko internals: assertPersistentListeners() (which listeners are
persisted and primed), the events background-script-event and
start-background-script, notifyEarlyStartup() and notifyLateStartup(). With
them go:
- the early requests of the two tasks with a listener that doesn't block. They
  check that such a request doesn't start the background; here the browser
  starts it anyway, so the request may or may not come before the listener.
- test_persistent_listener_after_sideload_upgrade,
  test_persistent_listener_after_builtin_location_upgrade,
  test_persistent_listener_after_staged_upgrade and
  test_persistent_listener_after_permission_removal, which check only what an
  upgrade persists.
An event page with webRequest is a persistent page here, so it runs already
when the request comes that starts it in Firefox."""

from extension_test_utils import JS, FirefoxTest

HTML = {'Content-Type': 'text/html', 'Cache-Control': 'no-store'}
SAMPLE = 'http://example.com/data/file_sample.html'


class WebRequestStartupTest(FirefoxTest):
    hosts = ('example.com', 'test1.example.com')
    routes = {
        '/': (200, HTML, b'<!DOCTYPE html>ok'),
        '/early': (200, HTML, b"""<!DOCTYPE html><script>
const fetched = fetch("http://example.com/data/file_sample.html").then(r => r.status);
</script>"""),
        '/data/file_sample.html': (200, HTML, b'<!DOCTYPE HTML><div id="test">Sample text</div>'),
    }

    def restart(self, extension, *urls):
        """promiseRestartManager(), and the background's start."""
        extension.ready = False
        self.restart_browser(*urls)
        self.wait_reports(lambda: extension.ready, 'the background to load after the restart')

    def fetch_sample(self):
        """ExtensionTestUtils.fetch("http://example.com/", SAMPLE)."""
        page = self.open_tab('http://example.com/')
        try:
            self.is_(page.eval(f'fetch("{SAMPLE}").then(r => r.status)'), 200, 'fetched')
        finally:
            self.browser.close_target(page)

    # Test that a non-blocking listener works after startup.
    def test_01_nonblocking(self):
        extension = self.load_extension(
            use_addon_manager='permanent',
            manifest={'permissions': ['webRequest', 'http://example.com/']},
            background=JS(r'''function background() {
      browser.webRequest.onBeforeRequest.addListener(
        () => {
          browser.test.sendMessage("got-request");
        },
        { urls: ["http://example.com/data/file_sample.html"] }
      );
      browser.test.sendMessage("ready");
    }'''))
        extension.startup()
        extension.await_message('ready')

        self.restart(extension)
        extension.await_message('ready')

        # Test an event after startup
        self.fetch_sample()
        extension.await_message('got-request')
        extension.unload()

    # The same for an event page.
    def test_02_eventpage_nonblocking(self):
        extension = self.load_extension(
            use_addon_manager='permanent',
            manifest={
                'browser_specific_settings': {'gecko': {'id': 'event-nonblocking@test'}},
                'permissions': ['webRequest', 'http://example.com/'],
                'background': {'persistent': False},
            },
            background=JS(r'''function background() {
      browser.webRequest.onBeforeRequest.addListener(
        () => {
          browser.test.sendMessage("got-request");
        },
        { urls: ["http://example.com/data/file_sample.html"] }
      );
    }'''))
        extension.startup()

        self.restart(extension)

        # Test an event after startup
        self.fetch_sample()
        extension.await_message('got-request')
        extension.unload()

    # Tests that filters are handled properly: a request that does not match
    # the filter of a blocking listener goes on, and doesn't reach it.
    def test_03_persistent_blocking(self):
        extension = self.load_extension(
            use_addon_manager='permanent',
            manifest={
                'permissions': ['webRequest', 'webRequestBlocking', 'http://test1.example.com/'],
            },
            background=JS(r'''function background() {
      browser.webRequest.onBeforeRequest.addListener(
        () => {
          browser.test.fail("Listener should not have been called");
        },
        { urls: ["http://test1.example.com/*"] },
        ["blocking"]
      );
    }'''))
        extension.startup()

        self.restart(extension, 'http://example.com/early')
        page = self.browser.page('http://example.com/early')
        page.wait_loaded('http://example.com/early')
        self.is_(page.eval('fetched'), 200, 'the early request went on')
        extension.unload()
