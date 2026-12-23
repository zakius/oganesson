"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_dns.js.

The add-on's code is Firefox's, as it is. No name but localhost resolves here,
so that test.example asks no DNS server. Of the prefs that Firefox's test reads
after proxy.settings.set(), this browser's proxy pref holds the kind of proxy,
its address, and socks5://, for which the proxy looks up the names
(network.proxy.socks_remote_dns and socks5_remote_dns).

Left out, as Gecko internals: network.dns.disableIPv6 (the test looks for
127.0.0.1 among the addresses), and AddonTestUtils' start of Gecko's add-on
manager and overrideCertDB()."""

import re

from extension_test_utils import JS, FirefoxTest

BACKGROUND = JS('''function background() {
      browser.test.onMessage.addListener(async (msg, data) => {
        if (msg == "proxy") {
          await browser.proxy.settings.set({ value: data });
          browser.test.sendMessage("proxied");
          return;
        }
        browser.test.log(`=== dns resolve test ${JSON.stringify(data)}`);
        browser.dns
          .resolve(data.hostname, data.flags)
          .then(result => {
            browser.test.log(
              `=== dns resolve result ${JSON.stringify(result)}`
            );
            browser.test.sendMessage("resolved", result);
          })
          .catch(e => {
            browser.test.log(`=== dns resolve error ${e.message}`);
            browser.test.sendMessage("resolved", { message: e.message });
          });
      });
      browser.test.sendMessage("ready");
    }''')

TESTS = [
    ({'hostname': 'localhost'}, {'addresses': ['127.0.0.1']}),
    ({'hostname': 'localhost', 'flags': ['offline']}, {'addresses': ['127.0.0.1']}),
    ({'hostname': 'test.example'}, {'error': r'NS_ERROR_UNKNOWN_HOST|NS_ERROR_OFFLINE'}),
    ({'hostname': '127.0.0.1', 'flags': ['canonical_name']},
     {'canonicalName': '127.0.0.1', 'addresses': ['127.0.0.1']}),
    ({'hostname': 'localhost', 'flags': ['disable_ipv6']}, {'addresses': ['127.0.0.1']}),
]


class DnsTest(FirefoxTest):
    host_rules = ('MAP * ~NOTFOUND', 'EXCLUDE localhost', 'EXCLUDE 127.0.0.1')

    def get_extension(self):
        extension = self.load_extension(
            manifest={'permissions': ['dns', 'proxy']},
            background=BACKGROUND,
            incognito_override='spanning',
            use_addon_manager='temporary')
        extension.startup()
        extension.await_message('ready')
        return extension

    def test_01_dns_resolve(self):
        extension = self.get_extension()

        for request, expect in TESTS:
            extension.send_message('resolve', request)
            result = extension.await_message('resolved')
            if 'error' in expect:
                self.check(re.search(expect['error'], result.get('message', '')),
                           f'expected error {result}')
                continue
            self.is_(result.get('canonicalName'), expect.get('canonicalName'),
                     'canonicalName match')
            addresses = result.get('addresses', [])
            self.check(len(addresses) >= len(expect['addresses']),
                       f'expected number of addresses returned: {result}')
            self.check(expect['addresses'][0] in addresses,
                       f'got expected ip address: {result}')

        extension.unload()

    def test_02_dns_resolve_socks(self):
        extension = self.get_extension()
        extension.send_message('proxy', {
            'proxyType': 'manual',
            'socks': '127.0.0.1',
            'socksVersion': 5,
            'proxyDNS': True,
        })
        extension.await_message('proxied')
        proxy = self.browser.profile_prefs()['proxy']['value']
        self.is_(proxy['mode'], 'fixed_servers', 'manual proxy')
        self.is_(proxy['server'], 'socks=socks5://127.0.0.1:1080', 'socks proxy, remote dns')
        extension.send_message('resolve', {'hostname': 'mozilla.org'})
        result = extension.await_message('resolved')
        self.check('NS_ERROR_UNKNOWN_PROXY_HOST' in result.get('message', ''),
                   f'expected error {result}')
        extension.unload()
