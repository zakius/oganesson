"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_dnr_cache.js.

The add-ons' code is Firefox's, as it is. The class's server stands for its
HTTPS server.

Firefox runs each task without and with its cache of parsed scripts
(dom.script_loader.experimental.navigation_cache), and counts how often the
rules' changes empty it (extensions.dnr.invalidateCacheTimeout). Here each task
runs once, with the browser's own caches, and checks what the test sees in the
page: which script it ran after each reload. Before the first one, the tasks
with a static ruleset wait for getEnabledRulesets(), which answers once the
ruleset works.
"""

from extension_test_utils import JS, FirefoxTest
from harness import wait_for

TEST_URL = 'http://example.com/'
ORIGINAL_JS_URL = TEST_URL + 'original.js'
REDIRECT_JS_URL = TEST_URL + 'redirected.js'
JAVASCRIPT = {'Content-Type': 'text/javascript', 'Cache-Control': 'max-age=10000'}
RULESET = {
    'manifest': {
        'declarative_net_request': {
            'rule_resources': [{'id': 'ruleset_1', 'enabled': True, 'path': 'ruleset_1.json'}],
        },
    },
    'files': {
        'ruleset_1.json': [{
            'id': 1,
            'condition': {'urlFilter': ORIGINAL_JS_URL},
            'action': {'type': 'redirect', 'redirect': {'url': REDIRECT_JS_URL}},
        }],
    },
}


class DnrCacheTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {
        '/': (200, {'Content-Type': 'text/html'}, b'''<!DOCTYPE html>
<html>
  <head>
    <meta charset="utf-8">
    <title>Test declarativeNetRequest behavior with in-memory cache</title>
  </head>
  <body>
    <h1>Test declarativeNetRequest behavior with in-memory cache</h1>
    <script src="/original.js"></script>
  </body>
</html>
'''),
        '/original.js': (200, JAVASCRIPT, b'document.body.append("original.js loaded");'),
        '/redirected.js': (200, JAVASCRIPT, b'document.body.append("redirected.js loaded");'),
    }

    def do_test(self, background, enabled_at_start=False, can_enable=True, manifest=None, files=None):
        content_page = self.open_tab(TEST_URL)

        def reload(bypass_cache=False):
            content_page.eval('window.beforeReload = true')
            content_page.call('Page.reload', ignoreCache=bypass_cache)
            wait_for(lambda: content_page.eval(
                '!window.beforeReload && document.readyState == "complete"'), what='the reload')

        def check_result(expected, message):
            text = content_page.eval('document.body.textContent')
            result = next((name for name in ('original', 'redirected')
                           if f'{name}.js loaded' in text), '?')
            self.is_(result, expected, message)

        def call(message):
            extension.send_message(message)
            extension.await_message(f'{message}:done')

        check_result('original', 'Original js should be used before enabling')

        extension = self.load_extension(
            manifest={
                'manifest_version': 3,
                'permissions': ['declarativeNetRequest'],
                'host_permissions': [TEST_URL + '*'],
                **(manifest or {}),
            },
            background=background,
            files=files)
        extension.startup()
        call('test:wait-ready')
        reload()

        if enabled_at_start:
            check_result('redirected',
                         'Redirected js should be used after starting up with enabled rule')
        else:
            check_result('original',
                         'Original js should be used after starting up without enabled rule')

        if can_enable:
            if not enabled_at_start:
                call('test:enable')
                reload()
                check_result('redirected', 'Redirected js should be used after enabling')

            reload(bypass_cache=True)
            check_result('redirected', 'Redirected js should be used with force reload')

            call('test:disable')
            reload()
            check_result('original', 'Original js should be used after disabling the rule')

            call('test:enable-disable')
            reload()
            check_result('original', 'Original js should be used after enabling/disabling the rule')

            call('test:enable')
            reload()
            check_result('redirected', 'Redirected js should be used after re-enabling the rule')

        extension.unload()
        reload()
        check_result('original', 'Original js should be used after unloading')

        self.browser.close_target(content_page)

    def test_01_testStaticRuleset(self):
        self.do_test(JS('''function background() {
  browser.test.onMessage.addListener(async msg => {
    if (msg === "test:wait-ready") {
      await browser.declarativeNetRequest.getEnabledRulesets();
      browser.test.sendMessage("test:wait-ready:done");
      return;
    }

    if (msg === "test:enable") {
      await browser.declarativeNetRequest.updateEnabledRulesets({
        enableRulesetIds: ["ruleset_1"],
      });
      browser.test.sendMessage("test:enable:done");
      return;
    }

    if (msg === "test:disable") {
      await browser.declarativeNetRequest.updateEnabledRulesets({
        disableRulesetIds: ["ruleset_1"],
      });
      browser.test.sendMessage("test:disable:done");
      return;
    }

    if (msg === "test:enable-disable") {
      for (let i = 0; i < 10; i++) {
        await browser.declarativeNetRequest.updateEnabledRulesets({
          enableRulesetIds: ["ruleset_1"],
        });
        await browser.declarativeNetRequest.updateEnabledRulesets({
          disableRulesetIds: ["ruleset_1"],
        });
      }
      browser.test.sendMessage("test:enable-disable:done");
      return;
    }

    browser.test.fail(`Unexpected test message: ${msg}`);
  });
}'''), enabled_at_start=True, **RULESET)

    def test_02_testStaticRule(self):
        self.do_test(JS('''function background() {
  browser.test.onMessage.addListener(async msg => {
    if (msg === "test:wait-ready") {
      await browser.declarativeNetRequest.getEnabledRulesets();
      browser.test.sendMessage("test:wait-ready:done");
      return;
    }

    if (msg === "test:enable") {
      await browser.declarativeNetRequest.updateStaticRules({
        rulesetId: "ruleset_1",
        enableRuleIds: [1],
      });
      browser.test.sendMessage("test:enable:done");
      return;
    }

    if (msg === "test:disable") {
      await browser.declarativeNetRequest.updateStaticRules({
        rulesetId: "ruleset_1",
        disableRuleIds: [1],
      });
      browser.test.sendMessage("test:disable:done");
      return;
    }

    if (msg === "test:enable-disable") {
      for (let i = 0; i < 10; i++) {
        await browser.declarativeNetRequest.updateStaticRules({
          rulesetId: "ruleset_1",
          enableRuleIds: [1],
        });
        await browser.declarativeNetRequest.updateStaticRules({
          rulesetId: "ruleset_1",
          disableRuleIds: [1],
        });
      }
      browser.test.sendMessage("test:enable-disable:done");
      return;
    }

    browser.test.fail(`Unexpected test message: ${msg}`);
  });
}'''), enabled_at_start=True, **RULESET)

    def test_03_testDynamicRule(self):
        self.do_test(JS('''function background() {
  const TEST_URL = browser.runtime.getManifest().description;
  const ORIGINAL_JS_URL = TEST_URL + "original.js";
  const REDIRECT_JS_URL = TEST_URL + "redirected.js";

  browser.test.onMessage.addListener(async msg => {
    if (msg === "test:wait-ready") {
      browser.test.sendMessage("test:wait-ready:done");
      return;
    }

    if (msg === "test:enable") {
      await browser.declarativeNetRequest.updateDynamicRules({
        addRules: [
          {
            id: 1,
            condition: {
              urlFilter: ORIGINAL_JS_URL,
            },
            action: {
              type: "redirect",
              redirect: { url: REDIRECT_JS_URL },
            },
          },
        ],
      });
      browser.test.sendMessage("test:enable:done");
      return;
    }

    if (msg === "test:disable") {
      await browser.declarativeNetRequest.updateDynamicRules({
        removeRuleIds: [1],
      });
      browser.test.sendMessage("test:disable:done");
      return;
    }

    if (msg === "test:enable-disable") {
      for (let i = 2; i < 10; i++) {
        await browser.declarativeNetRequest.updateDynamicRules({
          addRules: [
            {
              id: i,
              condition: {
                urlFilter: ORIGINAL_JS_URL,
              },
              action: {
                type: "redirect",
                redirect: { url: REDIRECT_JS_URL },
              },
            },
          ],
        });
        await browser.declarativeNetRequest.updateDynamicRules({
          removeRuleIds: [i],
        });
      }
      browser.test.sendMessage("test:enable-disable:done");
      return;
    }

    browser.test.fail(`Unexpected test message: ${msg}`);
  });
}'''), manifest={'description': TEST_URL})

    def test_04_testSessionRule(self):
        self.do_test(JS('''function background() {
  const TEST_URL = browser.runtime.getManifest().description;
  const ORIGINAL_JS_URL = TEST_URL + "original.js";
  const REDIRECT_JS_URL = TEST_URL + "redirected.js";

  browser.test.onMessage.addListener(async msg => {
    if (msg === "test:wait-ready") {
      browser.test.sendMessage("test:wait-ready:done");
      return;
    }

    if (msg === "test:enable") {
      await browser.declarativeNetRequest.updateSessionRules({
        addRules: [
          {
            id: 1,
            condition: {
              urlFilter: ORIGINAL_JS_URL,
            },
            action: {
              type: "redirect",
              redirect: { url: REDIRECT_JS_URL },
            },
          },
        ],
      });
      browser.test.sendMessage("test:enable:done");
      return;
    }

    if (msg === "test:disable") {
      await browser.declarativeNetRequest.updateSessionRules({
        removeRuleIds: [1],
      });
      browser.test.sendMessage("test:disable:done");
      return;
    }

    if (msg === "test:enable-disable") {
      for (let i = 2; i < 10; i++) {
        await browser.declarativeNetRequest.updateSessionRules({
          addRules: [
            {
              id: i,
              condition: {
                urlFilter: ORIGINAL_JS_URL,
              },
              action: {
                type: "redirect",
                redirect: { url: REDIRECT_JS_URL },
              },
            },
          ],
        });
        await browser.declarativeNetRequest.updateSessionRules({
          removeRuleIds: [i],
        });
      }
      browser.test.sendMessage("test:enable-disable:done");
      return;
    }

    browser.test.fail(`Unexpected test message: ${msg}`);
  });
}'''), manifest={'description': TEST_URL})

    def test_05_testNoRule(self):
        self.do_test(JS('''function background() {
  browser.test.onMessage.addListener(async msg => {
    if (msg === "test:wait-ready") {
      // Just use the API without adding any rule.
      browser.declarativeNetRequest
        .isRegexSupported({
          regex: "a.*b",
        })
        .then(() => {
          browser.test.sendMessage("test:wait-ready:done");
        });
    }
  });
}'''), can_enable=False)
