"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_protocolHandlers.html.

Read the registered web handlers and their default in Settings.
Keep Firefox's MV2 manifests. Chromium requires MV3 (dubna#510).
The command line opens a URL in the running browser. Check the
disabled entry in the private window's chooser. Chromium asks the user
to allow a handler at its first use, which the test does. For an unregistered
scheme, onUpdated completes at about:blank instead of ext+missing:test.
Firefox's harness fails on schema warnings, so check the two target
manifests for install warnings even when startup succeeds.
Left out Gecko's nsIHandlerApp classes, preferredAction and
alwaysAskBeforeHandling flags, its XUL dialog URIs and the
NS_ERROR_FILE_NOT_FOUND console diagnostic."""

import json
import subprocess

from extension_test_utils import JS, FirefoxTest

FOO = {
    'protocol': 'ext+foo',
    'name': 'a foo protocol handler',
    'uriTemplate': 'foo.html?val=%s',
}


class ProtocolHandlersTest(FirefoxTest):

    def handlers(self, protocol, preferred=None):
        page = self.open_tab('chrome://settings/handlers')
        try:
            if preferred:
                page.eval(f"chrome.send('setDefault', {json.dumps([protocol, preferred])})")
            groups = page.eval('''import('chrome://resources/js/cr.js').then(cr =>
              new Promise(resolve => {
                cr.addWebUiListener("setProtocolHandlers", resolve);
                chrome.send("observeProtocolHandlers");
              }))''')
            return [entry for group in groups if group['protocol'] == protocol
                    for entry in group['handlers']]
        finally:
            self.browser.close_target(page)

    def await_handler(self, extension, what):
        """Waits for the handler's page, and allows the handler when Chromium asks at its first use."""
        def opened():
            if extension.messages:
                return True
            for button in self.browser.views('MdTextButton'):
                if button.visible and button['Enabled'] == 'true' and button['Text'] == 'Allow':
                    self.browser.click_view(button)
                    break
            return False

        self.wait_reports(opened, what)

    def check_handlers(self, extension, protocol, count, preferred=None):
        handlers = self.handlers(protocol, preferred)
        self.assertEqual(len(handlers), count, f'{protocol} handlers, install warnings: '
                         f'{self.browser.install_warnings(extension.id)}')
        defaults = [entry for entry in handlers if entry['is_default']]
        self.assertEqual(len(defaults), 1, 'Preferred web handler is set')
        return defaults[0]['spec'].replace('chrome-extension://', 'moz-extension://', 1)

    def test_protocol_handler(self):
        private = self.load_extension(
            background=JS('''function background() {
      browser.test.onMessage.addListener(async (msg, arg) => {
        if (msg == "open") {
          let win = await browser.windows.create({ url: arg, incognito: true });
          browser.test.sendMessage("opened", {
            windowId: win.id,
            tabId: win.tabs[0].id,
          });
        } else if (msg == "nav") {
          await browser.tabs.update(arg.tabId, { url: arg.url });
          browser.test.sendMessage("navigated");
        } else if (msg == "close") {
          await browser.windows.remove(arg);
          browser.test.sendMessage("closed");
        }
      });
    }'''), incognito_override='spanning')
        private.startup()
        extension = self.load_extension(
            manifest={'protocol_handlers': [FOO]},
            background=JS('''function background() {
      browser.test.onMessage.addListener(async (msg, arg) => {
        if (msg == "open") {
          let tab = await browser.tabs.create({ url: arg });
          browser.test.sendMessage("opened", tab.id);
        } else if (msg == "close") {
          await browser.tabs.remove(arg);
          browser.test.sendMessage("closed");
        }
      });
      browser.test.sendMessage("test-url", browser.runtime.getURL("foo.html"));
    }'''),
            files={
                'foo.js': JS('''function () {
        browser.test.sendMessage("test-query", location.search);
        browser.tabs.getCurrent().then(tab => browser.test.sendMessage("test-tab", tab.id));
      }'''),
                'foo.html': '''<!DOCTYPE html>
        <html>
          <head>
            <meta charset="utf-8">
            <script src="foo.js"></script>
          </head>
        </html>''',
            })
        extension.startup()
        url = extension.await_message('test-url')
        self.assertEqual(self.check_handlers(extension, 'ext+foo', 1), url + '?val=%s')
        extension.send_message('open', 'ext+foo:test')
        tab = extension.await_message('opened')
        self.await_handler(extension, "the handler's tab")
        self.assertEqual(extension.await_message('test-query'), '?val=ext%2Bfoo%3Atest')
        self.assertEqual(extension.await_message('test-tab'), tab)
        extension.send_message('close', tab)
        extension.await_message('closed')

        subprocess.run([str(self.browser.binary), f'--user-data-dir={self.browser.profile}',
                        f'--ozone-platform={"wayland" if self.browser.labwc else "x11"}',
                        'ext+foo:cmdline'], env=self.browser.env(), timeout=60, check=True)
        self.await_handler(extension, 'command-line navigation')
        self.assertEqual(extension.await_message('test-query'), '?val=ext%2Bfoo%3Acmdline')
        extension.send_message('close', extension.await_message('test-tab'))
        extension.await_message('closed')

        private.send_message('open', 'ext+foo:test')
        window = private.await_message('opened')
        private.send_message('nav', {'url': 'ext+foo:test', 'tabId': window['tabId']})
        private.await_message('navigated')
        entry = self.browser.wait_view('Label', Text=FOO['name'])
        self.assertEqual(entry['Enabled'], 'false', 'Private handler disabled')
        self.browser.key('Escape')
        private.send_message('close', window['windowId'])
        private.await_message('closed')
        private.unload()
        extension.unload()  # No test-query or test-tab from the private window.
        self.assertEqual(self.handlers('ext+foo'), [], 'No handler or default after uninstall')

    def test_protocol_handler_two(self):
        second = {**FOO, 'name': 'another foo protocol handler', 'uriTemplate': 'foo2.html?val=%s'}
        extension = self.load_extension(manifest={'protocol_handlers': [FOO, second]})
        extension.startup()
        self.check_handlers(extension, 'ext+foo', 2)
        extension.unload()

    def target(self, scheme):
        handler = {**FOO, 'name': 'http target', 'uriTemplate': f'{scheme}://example.com/foo.html?val=%s'}
        extension = self.load_extension(manifest={'protocol_handlers': [handler]})
        extension.startup()
        self.assertEqual(self.browser.install_warnings(extension.id), [], f'{scheme} uriTemplate accepted')
        extension.unload()

    def test_protocol_handler_https_target(self):
        self.target('https')

    def test_protocol_handler_http_target(self):
        self.target('http')

    def refused(self, protocol, template, key):
        handler = {'protocol': protocol, 'name': 'take over the http protocol', 'uriTemplate': template}
        result = self.normalize_manifest({'protocol_handlers': [handler]})
        self.check(bool(result['error']), 'A restricted handler must prevent startup')
        self.assertIn(f'processing protocol_handlers.0.{key}', ' '.join(result['errors']))

    def test_protocol_handler_restricted_protocol(self):
        self.refused('http', 'http.html?val=%s', 'protocol')

    def test_protocol_handler_restricted_uri_template(self):
        self.refused('ext+foo', 'ftp://example.com/file.txt', 'uriTemplate')

    def test_protocol_handler_duplicate(self):
        handler = {**FOO, 'name': 'foo protocol'}
        extension = self.load_extension(manifest={'protocol_handlers': [handler, handler]})
        extension.startup()
        self.assertEqual(len(self.handlers('ext+foo')), 1, 'Cannot register the same handler twice')
        extension.unload()

    def test_protocol_handler_on_updated_missing_handler(self):
        extension = self.load_extension(
            manifest={'permissions': ['tabs']},
            background=JS('''function background() {
      let urlSeen = false;
      let tabPromise = Promise.withResolvers();
      const updateListener = async (tabId, changeInfo) => {
        let tab = await tabPromise.promise;
        if (tab.id != tabId) {
          return;
        }
        browser.test.log(`tabs.onUpdated fired with changeInfo ${JSON.stringify(changeInfo)}`);
        if (!urlSeen && changeInfo.url == "ext+missing:test") {
            urlSeen = true;
        }
        if (urlSeen && changeInfo.status == "complete") {
            browser.tabs.onUpdated.removeListener(updateListener);
            await browser.tabs.remove(tabId);
            browser.test.notifyPass();
        }
      };
      browser.tabs.onUpdated.addListener(updateListener);

      browser.test.log("Waiting for tabs.onUpdated event for 'ext+missing:test' with `complete` status.");
      browser.tabs.create({ url: "ext+missing:test" }).then(
        tab => tabPromise.resolve(tab)
      );
    }'''))
        extension.startup()
        extension.await_finish(timeout=10)
        extension.unload()

    def test_ftp_protocol_handler(self):
        handler = {'protocol': 'ftp', 'name': 'an ftp protocol handler', 'uriTemplate': 'ftp.html?val=%s'}
        extension = self.load_extension(
            manifest={'protocol_handlers': [handler]},
            background=JS('''async function background() {
      let url = "ftp://example.com/file.txt";
      browser.test.onMessage.addListener(async () => {
        await browser.tabs.create({ url });
      });
    }'''),
            files={
                'ftp.js': JS('''function () {
        browser.test.sendMessage("test-query", location.search);
      }'''),
                'ftp.html': '''<!DOCTYPE html>
        <html>
          <head>
            <meta charset="utf-8">
            <script src="ftp.js"></script>
          </head>
        </html>''',
            })
        extension.startup()
        template = f'chrome-extension://{extension.id}/ftp.html?val=%s'
        choices = self.handlers('ftp')
        self.assertIn(template, [h['spec'] for h in choices], 'FTP handler registered')
        self.assertEqual(self.check_handlers(extension, 'ftp', 1, template),
                         f'moz-extension://{extension.id}/ftp.html?val=%s')
        extension.send_message('run')
        self.await_handler(extension, "the FTP handler's tab")
        self.assertEqual(extension.await_message('test-query'),
                         '?val=ftp%3A%2F%2Fexample.com%2Ffile.txt')
        extension.unload()
