"""A PAC script of the user's or of an add-on's proxy.settings, with Firefox
add-ons that listen to requests (dubna#550)."""
import unittest
import urllib.parse

from extension_test_utils import JS, FirefoxTest
from firefox.head_proxy import ProxyServer

BACKGROUND = '''function background(port) {
    const events = {};
    for (const name of ["onBeforeRequest", "onSendHeaders", "onCompleted", "onErrorOccurred"]) {
        browser.webRequest[name].addListener(({url, proxyInfo}) => {
            (events[url] ??= []).push([name, proxyInfo === undefined ? "missing" : proxyInfo?.port]);
        }, {urls: ["<all_urls>"]});
    }
    const answers = {
        "add-on.test": {type: "http", host: "127.0.0.1", port},
        "default.test": {type: "direct"},  // The browser's own proxy, in Firefox too.
    };
    const asked = [];
    const listener = ({url}) => {
        asked.push(url);
        return answers[new URL(url).hostname];
    };
    const calls = {
        listen() { browser.proxy.onRequest.addListener(listener, {urls: ["<all_urls>"]}); },
        ignore() { browser.proxy.onRequest.removeListener(listener); },
        async fetch(url) {
            const text = await fetch(url, {cache: "no-store"}).then(r => r.text(), () => "failed");
            // The last event may come after the text.
            while (!["onCompleted", "onErrorOccurred"].includes(events[url]?.at(-1)[0])) {
                await new Promise(resolve => setTimeout(resolve, 20));
            }
            return {text, events: events[url], asked: asked.filter(other => other == url).length};
        },
        pac: script => browser.proxy.settings.set({value: {
            proxyType: "autoConfig",
            autoConfigUrl: "data:application/x-ns-proxy-autoconfig," + encodeURIComponent(script)}}),
    };
    browser.test.onMessage.addListener(async (name, ...args) => {
        browser.test.sendMessage("result", await calls[name](...args));
    });
    browser.test.sendMessage("ready");
}'''


def pac_setting(script, mandatory=False):
    return {'proxy': {'mode': 'pac_script', 'pac_mandatory': mandatory,
                      'pac_url': 'data:application/x-ns-proxy-autoconfig,'
                                 + urllib.parse.quote(script)}}


class AutomaticProxyTest(FirefoxTest):
    hosts = ('open.test', 'pac.test', 'add-on.test', 'default.test')
    routes = {'/page': (200, {'Content-Type': 'text/plain'}, b'direct')}

    @classmethod
    def setUpClass(cls):
        cls.start_proxy()
        super().setUpClass()

    @classmethod
    def start_proxy(cls):
        cls.proxy = ProxyServer(answer=(200, {'Content-Type': 'text/plain'}, b'proxied'))

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.proxy.stop()

    def load(self):
        extension = self.load_extension(
            incognito_override='spanning',
            manifest={'permissions': ['proxy', 'webRequest', '<all_urls>']},
            background=JS(BACKGROUND, str(self.proxy.port)))
        extension.startup()
        extension.await_message('ready')
        return extension

    def call(self, extension, *args):
        extension.send_message(*args)
        return extension.await_message('result')

    def check(self, extension, url, text, port, last='onCompleted', asked=1):
        """`url` answers with `text`, and each event names the proxy's `port`."""
        names = ['onBeforeRequest', 'onSendHeaders', last]
        self.assertEqual(self.call(extension, 'fetch', url),
                         {'text': text, 'asked': asked, 'events': [[name, port] for name in names]})


class FirefoxAutomaticProxyTest(AutomaticProxyTest):
    """A request that no proxy.onRequest listener answers goes by the PAC
    script, and webRequest's proxyInfo names its proxy from onBeforeRequest on."""

    @classmethod
    def start_proxy(cls):
        super().start_proxy()
        cls.prefs = pac_setting(cls.script('pac.test'))

    @classmethod
    def script(cls, host):
        """A PAC script that sends `host` and default.test to the proxy."""
        return ('function FindProxyForURL(url, host) {'
                f' return host == "{host}" || host == "default.test"'
                f' ? "PROXY 127.0.0.1:{cls.proxy.port}" : "DIRECT"; }}')

    def test_users_script(self):
        extension = self.load()
        self.check(extension, 'http://pac.test/page?1', 'proxied', self.proxy.port, asked=0)
        self.check(extension, 'http://open.test/page?1', 'direct', None, asked=0)
        self.call(extension, 'listen')
        self.check(extension, 'http://pac.test/page?2', 'proxied', self.proxy.port)
        self.check(extension, 'http://open.test/page?2', 'direct', None)
        self.check(extension, 'http://default.test/page?2', 'proxied', self.proxy.port)
        # The add-on's answer wins.
        self.check(extension, 'http://add-on.test/page?2', 'proxied', self.proxy.port)
        self.call(extension, 'ignore')
        self.check(extension, 'http://pac.test/page?3', 'proxied', self.proxy.port, asked=0)
        extension.unload()

    def test_add_ons_script(self):
        extension = self.load()
        self.call(extension, 'listen')
        self.check(extension, 'http://pac.test/page?4', 'proxied', self.proxy.port)
        # A new script counts at once.
        self.call(extension, 'pac', self.script('open.test'))
        self.check(extension, 'http://open.test/page?4', 'proxied', self.proxy.port)
        self.check(extension, 'http://pac.test/page?5', 'direct', None)
        extension.unload()


class FirefoxMandatoryProxyScriptTest(AutomaticProxyTest):
    """When the settings forbid requests without the PAC script, which fails
    here, a request that the add-on doesn't answer fails too."""

    prefs = pac_setting('no script', mandatory=True)

    def test_failing_script(self):
        extension = self.load()
        self.assertEqual(self.call(extension, 'fetch', 'http://open.test/page')['text'], 'failed')
        self.call(extension, 'listen')
        self.assertEqual(self.call(extension, 'fetch', 'http://open.test/page')['text'], 'failed')
        self.assertEqual(self.call(extension, 'fetch', 'http://add-on.test/page')['text'], 'proxied')
        extension.unload()


if __name__ == '__main__':
    unittest.main()
