"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_proxy_config.js.

The add-on's code is Firefox's, as it is. After each set(), Firefox's test
reads Gecko's network.proxy.* prefs. Here they are read from the browser's
proxy pref (chrome://prefs-internals), in Firefox's form (firefox_prefs()).
The checks of those that this browser's proxy settings have no equal of are
left out: share_proxy_settings (the http and ssl proxies are checked) and
network.http.proxy.respect-be-conservative.

Firefox's add-on is privileged in that test, as every temporary add-on is in
xpcshell. Here none is, so get() has no respectBeConservative, set() rejects
false for it, as in Firefox (test_02), and the cases that set it to false leave
it out.

Firefox's extensions.webextOptionalPermissionPrompts turns its prompt off: in
test_proxy_settings_permissions the user allows the prompt of
permissions.request() here.

Left out: Android's part of test_bad_value_proxy_config, since these tests run
on desktop; test_proxy_socks_remote_dns, which sets Gecko prefs only; and
ExtensionPermissions._uninit(), a Gecko internal, before the restart."""

import json

from extension_test_utils import JS, FirefoxTest
from harness import wait_for

# nsIProtocolProxyService's network.proxy.type.
PROXYCONFIG_DIRECT = 0
PROXYCONFIG_MANUAL = 1
PROXYCONFIG_PAC = 2
PROXYCONFIG_WPAD = 4
PROXYCONFIG_SYSTEM = 5
TYPES = {'direct': PROXYCONFIG_DIRECT, 'fixed_servers': PROXYCONFIG_MANUAL,
         'pac_script': PROXYCONFIG_PAC, 'auto_detect': PROXYCONFIG_WPAD,
         'system': PROXYCONFIG_SYSTEM}


def firefox_prefs(proxy):
    """Gecko's network.proxy.* prefs from the browser's proxy pref: {"mode",
    "server": "http=host:port;socks=socks4://host:port", "bypass_list",
    "pac_url", "firefox": the add-on's value, or missing without one}."""
    value = proxy.get('firefox', {'autoLogin': False, 'proxyDNS': True})
    prefs = {
        'network.proxy.type': TYPES[proxy['mode']],
        # Chromium writes the URL with its path, "/".
        'network.proxy.autoconfig_url': proxy.get('pac_url', '').removesuffix('/'),
        'network.proxy.no_proxies_on': proxy.get('bypass_list', ''),
        'network.proxy.socks_version': 5,
        # The browser reads these from the add-on's value.
        'signon.autologin.proxy': value['autoLogin'],
        'network.proxy.socks_remote_dns': value['proxyDNS'],
        'network.proxy.socks5_remote_dns': value['proxyDNS'],
    }
    servers = dict(entry.split('=', 1) for entry in proxy.get('server', '').split(';') if entry)
    for key, scheme in (('http', 'http'), ('ssl', 'https'), ('socks', 'socks')):
        kind, _, address = servers.get(scheme, '').rpartition('://')
        host, _, port = address.rpartition(':')
        prefs[f'network.proxy.{key}'] = host
        prefs[f'network.proxy.{key}_port'] = int(port or 0)
        if kind == 'socks4':
            prefs['network.proxy.socks_version'] = 4
    return prefs


class ProxyConfigTest(FirefoxTest):
    # The PAC script's server, which serves none.
    hosts = ('pac.example.com',)

    def test_01_browser_settings(self):
        extension = self.load_extension(
            incognito_override='spanning',
            manifest={'permissions': ['proxy']},
            background=JS('''async function background() {
    browser.test.onMessage.addListener(async (msg, value) => {
      let apiObj = browser.proxy.settings;
      let result = await apiObj.set({ value });
      if (msg === "set") {
        browser.test.assertTrue(result, "set returns true.");
        browser.test.sendMessage("settingData", await apiObj.get({}));
      } else {
        browser.test.assertFalse(result, "set returns false for a no-op.");
        browser.test.sendMessage("no-op set");
      }
    });
  }'''))
        extension.startup()

        def test_proxy(config, expected_prefs, expected_config=None):
            expected = {
                'proxyType': 'none',
                'autoConfigUrl': '',
                'autoLogin': False,
                'proxyDNS': True,
                'httpProxyAll': False,
                'socksVersion': 5,
                'passthrough': '',
                'http': '',
                'ssl': '',
                'socks': '',
                **(expected_config or config),
            }
            expected['proxyType'] = (expected_config or config).get('proxyType') or 'system'
            expected.pop('respectBeConservative', None)

            extension.send_message('set', config)
            data = extension.await_message('settingData')
            self.is_(data['value'], expected, 'The setting has the expected value.')
            self.is_(data['levelOfControl'], 'controlled_by_this_extension',
                     'The setting has the expected levelOfControl.')
            prefs = firefox_prefs(self.browser.profile_prefs()['proxy']['value'])
            for pref, value in expected_prefs.items():
                self.is_(prefs[pref], value, f'{pref} set correctly for {config}')

        test_proxy({'proxyType': 'none'}, {'network.proxy.type': PROXYCONFIG_DIRECT})

        test_proxy({
            'proxyType': 'autoDetect',
            'autoLogin': True,
            'proxyDNS': True,
        }, {
            'network.proxy.type': PROXYCONFIG_WPAD,
            'signon.autologin.proxy': True,
            'network.proxy.socks_remote_dns': True,
            'network.proxy.socks5_remote_dns': True,
        })

        test_proxy({
            'proxyType': 'system',
            'autoLogin': False,
            'proxyDNS': False,
        }, {
            'network.proxy.type': PROXYCONFIG_SYSTEM,
            'signon.autologin.proxy': False,
            'network.proxy.socks_remote_dns': False,
            'network.proxy.socks5_remote_dns': False,
        })

        # Verify that proxyType is optional and it defaults to "system".
        test_proxy({
            'autoLogin': False,
            'proxyDNS': False,
        }, {
            'network.proxy.type': PROXYCONFIG_SYSTEM,
            'signon.autologin.proxy': False,
            'network.proxy.socks_remote_dns': False,
            'network.proxy.socks5_remote_dns': False,
        })

        test_proxy({
            'proxyType': 'autoConfig',
            'autoConfigUrl': 'http://pac.example.com',
        }, {
            'network.proxy.type': PROXYCONFIG_PAC,
            'network.proxy.autoconfig_url': 'http://pac.example.com',
        })

        test_proxy({
            'proxyType': 'manual',
            'http': 'http://www.mozilla.org',
            'autoConfigUrl': '',
        }, {
            'network.proxy.type': PROXYCONFIG_MANUAL,
            'network.proxy.http': 'www.mozilla.org',
            'network.proxy.http_port': 80,
            'network.proxy.autoconfig_url': '',
        }, {
            'proxyType': 'manual',
            'http': 'www.mozilla.org:80',
            'autoConfigUrl': '',
        })

        # When using proxyAll, we expect all proxies to be set to
        # be the same as http.
        test_proxy({
            'proxyType': 'manual',
            'http': 'http://www.mozilla.org:8080',
            'httpProxyAll': True,
        }, {
            'network.proxy.type': PROXYCONFIG_MANUAL,
            'network.proxy.http': 'www.mozilla.org',
            'network.proxy.http_port': 8080,
            'network.proxy.ssl': 'www.mozilla.org',
            'network.proxy.ssl_port': 8080,
        }, {
            'proxyType': 'manual',
            'http': 'www.mozilla.org:8080',
            'ssl': 'www.mozilla.org:8080',
            'socks': '',
            'httpProxyAll': True,
        })

        test_proxy({
            'proxyType': 'manual',
            'http': 'www.mozilla.org:8080',
            'httpProxyAll': False,
            'ftp': 'www.mozilla.org:8081',
            'ssl': 'www.mozilla.org:8082',
            'socks': 'mozilla.org:8083',
            'socksVersion': 4,
            'passthrough': '.mozilla.org',
            'respectBeConservative': True,
        }, {
            'network.proxy.type': PROXYCONFIG_MANUAL,
            'network.proxy.http': 'www.mozilla.org',
            'network.proxy.http_port': 8080,
            'network.proxy.ssl': 'www.mozilla.org',
            'network.proxy.ssl_port': 8082,
            'network.proxy.socks': 'mozilla.org',
            'network.proxy.socks_port': 8083,
            'network.proxy.socks_version': 4,
            'network.proxy.no_proxies_on': '.mozilla.org',
        }, {
            'proxyType': 'manual',
            'http': 'www.mozilla.org:8080',
            'httpProxyAll': False,
            # ftp: "www.mozilla.org:8081", // This line should not be sent back
            'ssl': 'www.mozilla.org:8082',
            'socks': 'mozilla.org:8083',
            'socksVersion': 4,
            'proxyDNS': False,
            'passthrough': '.mozilla.org',
        })

        for given, ports in (
                ({'http': 'http://www.mozilla.org', 'ssl': 'https://www.mozilla.org',
                  'socks': 'mozilla.org'}, (80, 443, 1080)),
                ({'http': 'http://www.mozilla.org:80', 'ssl': 'https://www.mozilla.org:443',
                  'socks': 'mozilla.org:1080', 'respectBeConservative': True}, (80, 443, 1080)),
                ({'http': 'http://www.mozilla.org:80', 'ssl': 'https://www.mozilla.org:80',
                  'socks': 'mozilla.org:80'}, (80, 80, 80))):
            test_proxy({
                'proxyType': 'manual',
                **given,
                'socksVersion': 4,
                'passthrough': '.mozilla.org',
            }, {
                'network.proxy.type': PROXYCONFIG_MANUAL,
                'network.proxy.http': 'www.mozilla.org',
                'network.proxy.http_port': ports[0],
                'network.proxy.ssl': 'www.mozilla.org',
                'network.proxy.ssl_port': ports[1],
                'network.proxy.socks': 'mozilla.org',
                'network.proxy.socks_port': ports[2],
                'network.proxy.socks_version': 4,
                'network.proxy.no_proxies_on': '.mozilla.org',
            }, {
                'proxyType': 'manual',
                'http': f'www.mozilla.org:{ports[0]}',
                'httpProxyAll': False,
                'ssl': f'www.mozilla.org:{ports[1]}',
                'socks': f'mozilla.org:{ports[2]}',
                'socksVersion': 4,
                'proxyDNS': False,
                'passthrough': '.mozilla.org',
            })

        # Test resetting values.
        test_proxy({
            'proxyType': 'none',
            'http': '',
            'ssl': '',
            'socks': '',
            'socksVersion': 5,
            'passthrough': '',
            'respectBeConservative': True,
        }, {
            'network.proxy.type': PROXYCONFIG_DIRECT,
            'network.proxy.http': '',
            'network.proxy.http_port': 0,
            'network.proxy.ssl': '',
            'network.proxy.ssl_port': 0,
            'network.proxy.socks': '',
            'network.proxy.socks_port': 0,
            'network.proxy.socks_version': 5,
            'network.proxy.no_proxies_on': '',
        })

        extension.unload()

    def test_02_bad_value_proxy_config(self):
        extension = self.load_extension(
            incognito_override='spanning',
            manifest={'permissions': ['proxy']},
            background=JS('''async () => {
          await browser.test.assertRejects(
            browser.proxy.settings.set({
              value: {
                proxyType: "abc",
              },
            }),
            /abc is not a valid value for proxyType/,
            "proxy.settings.set rejects with an invalid proxyType value."
          );

          await browser.test.assertRejects(
            browser.proxy.settings.set({
              value: {
                proxyType: "autoConfig",
              },
            }),
            /undefined is not a valid value for autoConfigUrl/,
            "proxy.settings.set for type autoConfig rejects with an empty autoConfigUrl value."
          );

          await browser.test.assertRejects(
            browser.proxy.settings.set({
              value: {
                proxyType: "autoConfig",
                autoConfigUrl: "abc",
              },
            }),
            /abc is not a valid value for autoConfigUrl/,
            "proxy.settings.set rejects with an invalid autoConfigUrl value."
          );

          await browser.test.assertRejects(
            browser.proxy.settings.set({
              value: {
                proxyType: "manual",
                socksVersion: "abc",
              },
            }),
            /abc is not a valid value for socksVersion/,
            "proxy.settings.set rejects with an invalid socksVersion value."
          );

          await browser.test.assertRejects(
            browser.proxy.settings.set({
              value: {
                proxyType: "manual",
                socksVersion: 3,
              },
            }),
            /3 is not a valid value for socksVersion/,
            "proxy.settings.set rejects with an invalid socksVersion value."
          );

          // Not in Firefox's test, whose add-on is privileged.
          await browser.test.assertRejects(
            browser.proxy.settings.set({
              value: {
                proxyType: "manual",
                respectBeConservative: false,
              },
            }),
            /respectBeConservative can be set by privileged extensions only/,
            "proxy.settings.set rejects respectBeConservative."
          );

          browser.test.sendMessage("done");
        }'''))
        extension.startup()
        extension.await_message('done')
        extension.unload()

    def request(self, extension, value):
        """extension.sendMessage("request", value) in withHandlingUserInput(),
        until the add-on sends "set"."""
        page = self.browser.extension_background(extension.id)
        try:
            page.eval(f'__fxtestDeliver({json.dumps(["request", value])}), 0')
        finally:
            page.close()

        # The prompt ignores clicks for a moment after it shows (Chromium's
        # InputEventActivationProtector), so Allow is clicked until the
        # request settles. A permission the user allowed before has no prompt.
        def answered():
            self.read_reports()
            if any(message and message[0] == 'set' for message in extension.messages):
                return True
            buttons = [view for view in self.browser.views('MdTextButton', Text='Allow')
                       if view.visible]
            if buttons:
                self.browser.click_view(buttons[0])
            return False
        wait_for(answered, interval=0.5, what='the proxy settings')
        extension.await_message('set')

    def test_03_proxy_settings_permissions(self):
        no_proxy = firefox_prefs(self.browser.profile_prefs()['proxy']['value'])

        def check_settings(msg, expect_user_value=False):
            prefs = firefox_prefs(self.browser.profile_prefs()['proxy']['value'])
            for pref in ('network.proxy.type', 'network.proxy.http', 'network.proxy.http_port',
                         'network.proxy.ssl', 'network.proxy.ssl_port', 'network.proxy.socks',
                         'network.proxy.socks_port', 'network.proxy.socks_version',
                         'network.proxy.no_proxies_on'):
                self.is_(prefs[pref] != no_proxy[pref], expect_user_value,
                         f'{msg}: {pref} set as expected {prefs[pref]}')

        extension = self.load_extension(
            background=JS('''async function background() {
    const permObj = { permissions: ["proxy"] };
    browser.test.onMessage.addListener(async (msg, value) => {
      if (msg === "request") {
        browser.test.log("requesting proxy permission");
        await browser.permissions.request(permObj);
        browser.test.log("setting proxy values");
        await browser.proxy.settings.set({ value });
        browser.test.sendMessage("set");
      } else if (msg === "remove") {
        await browser.permissions.remove(permObj);
        browser.test.sendMessage("removed");
      }
    });
  }'''),
            manifest={'optional_permissions': ['proxy']},
            incognito_override='spanning',
            use_addon_manager='permanent')
        extension.startup()
        check_settings('setting is not set after startup')

        value = {
            'proxyType': 'manual',
            'http': 'www.mozilla.org:8080',
            'httpProxyAll': False,
            'ssl': 'www.mozilla.org:8082',
            'socks': 'mozilla.org:8083',
            'socksVersion': 4,
            'passthrough': '.mozilla.org',
        }
        self.request(extension, value)
        check_settings('setting was set after request', True)

        extension.send_message('remove')
        extension.await_message('removed')
        check_settings('setting is reset after remove')

        # Set again to test after restart
        self.request(extension, value)
        check_settings('setting was set after request', True)

        self.restart_browser()
        page = self.browser.extension_background(extension.id)
        wait_for(lambda: page.eval('typeof __fxtestDeliver') == 'function',
                 what='the background script')
        page.close()

        extension.send_message('remove')
        extension.await_message('removed')
        check_settings('setting is reset after remove')

        extension.unload()
