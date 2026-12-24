"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_runtime_openOptionsPage.js.

The add-ons' code is Firefox's, but for one URL: this browser shows an options
page without open_in_tab in a dialog of chrome://extensions, where Firefox
shows it in about:addons."""

from extension_test_utils import JS, FirefoxTest

OPTIONS_HTML = '''<!DOCTYPE html>
        <html>
          <head>
            <meta charset="utf-8">
            <script src="options.js" type="text/javascript"></script>
          </head>
        </html>'''

OPTIONS_SCRIPT = JS(r'''function () {
  window.iAmOption = true;
  browser.runtime.sendMessage("options.html");
  browser.runtime.onMessage.addListener((msg, sender, respond) => {
    if (msg == "ping") {
      respond("pong");
    } else if (msg == "connect") {
      let port = browser.runtime.connect();
      port.postMessage("ping-from-options-html");
      port.onMessage.addListener(msg => {
        if (msg == "ping-from-bg") {
          browser.test.log("Got outbound options.html pong");
          browser.test.sendMessage("options-html-outbound-pong");
        }
      });
    }
  });

  browser.runtime.onConnect.addListener(port => {
    browser.test.log("Got inbound options.html port");

    port.postMessage("ping-from-options-html");
    port.onMessage.addListener(msg => {
      if (msg == "ping-from-bg") {
        browser.test.log("Got inbound options.html pong");
        browser.test.sendMessage("options-html-inbound-pong");
      }
    });
  });
}''')

INLINE_OPTIONS_BACKGROUND = JS(r'''async function () {
  let addonsURL =
    "chrome://extensions/?options=" +
    new URL(browser.runtime.getURL("")).hostname;
  let _optionsPromise;
  let awaitOptions = () => {
    browser.test.assertFalse(
      _optionsPromise,
      "Should not be awaiting options already"
    );

    return new Promise(resolve => {
      _optionsPromise = { resolve };
    });
  };

  browser.runtime.onMessage.addListener((msg, sender) => {
    if (msg == "options.html") {
      if (_optionsPromise) {
        _optionsPromise.resolve(sender.tab);
        _optionsPromise = null;
      } else {
        browser.test.fail("Saw unexpected options page load");
      }
    }
  });

  try {
    let [firstTab] = await browser.tabs.query({
      currentWindow: true,
      active: true,
    });

    browser.test.log("Open options page. Expect fresh load.");

    let [, optionsTab] = await Promise.all([
      browser.runtime.openOptionsPage(),
      awaitOptions(),
    ]);

    browser.test.assertEq(
      addonsURL,
      optionsTab.url,
      "Tab contains AddonManager"
    );
    browser.test.assertTrue(optionsTab.active, "Tab is active");
    browser.test.assertTrue(
      optionsTab.id != firstTab.id,
      "Tab is a new tab"
    );

    browser.test.assertEq(
      0,
      browser.extension.getViews({ type: "popup" }).length,
      "viewType is not popup"
    );
    browser.test.assertEq(
      1,
      browser.extension.getViews({ type: "tab" }).length,
      "viewType is tab"
    );
    browser.test.assertEq(
      1,
      browser.extension.getViews({ windowId: optionsTab.windowId }).length,
      "windowId matches"
    );

    let views = browser.extension.getViews();
    browser.test.assertEq(
      2,
      views.length,
      "Expected the options page and the background page"
    );
    browser.test.assertTrue(
      views.includes(window),
      "One of the views is the background page"
    );
    browser.test.assertTrue(
      views.some(w => w.iAmOption),
      "One of the views is the options page"
    );

    browser.test.log("Switch tabs.");
    await browser.tabs.update(firstTab.id, { active: true });

    browser.test.log(
      "Open options page again. Expect tab re-selected, no new load."
    );

    await browser.runtime.openOptionsPage();
    let [tab] = await browser.tabs.query({
      currentWindow: true,
      active: true,
    });

    browser.test.assertEq(
      optionsTab.id,
      tab.id,
      "Tab is the same as the previous options tab"
    );
    browser.test.assertEq(
      addonsURL,
      tab.url,
      "Tab contains AddonManager"
    );

    browser.test.log("Ping options page.");
    let pong = await browser.runtime.sendMessage("ping");
    browser.test.assertEq("pong", pong, "Got pong.");

    let done = new Promise(resolve => {
      browser.test.onMessage.addListener(msg => {
        if (msg == "ports-done") {
          resolve();
        }
      });
    });

    browser.runtime.onConnect.addListener(port => {
      browser.test.log("Got inbound background port");

      port.postMessage("ping-from-bg");
      port.onMessage.addListener(msg => {
        if (msg == "ping-from-options-html") {
          browser.test.log("Got inbound background pong");
          browser.test.sendMessage("bg-inbound-pong");
        }
      });
    });

    browser.runtime.sendMessage("connect");

    let port = browser.runtime.connect();
    port.postMessage("ping-from-bg");
    port.onMessage.addListener(msg => {
      if (msg == "ping-from-options-html") {
        browser.test.log("Got outbound background pong");
        browser.test.sendMessage("bg-outbound-pong");
      }
    });

    await done;

    browser.test.log("Remove options tab.");
    await browser.tabs.remove(optionsTab.id);

    browser.test.log("Open options page again. Expect fresh load.");
    [, tab] = await Promise.all([
      browser.runtime.openOptionsPage(),
      awaitOptions(),
    ]);
    browser.test.assertEq(
      addonsURL,
      tab.url,
      "Tab contains AddonManager"
    );
    browser.test.assertTrue(tab.active, "Tab is active");
    browser.test.assertTrue(tab.id != optionsTab.id, "Tab is a new tab");

    await browser.tabs.remove(tab.id);

    browser.test.notifyPass("options-ui");
  } catch (error) {
    browser.test.fail(`Error: ${error} :: ${error.stack}`);
    browser.test.notifyFail("options-ui");
  }
}''')

TAB_OPTIONS_BACKGROUND = JS(r'''async function () {
  let _optionsPromise;
  let awaitOptions = () => {
    browser.test.assertFalse(
      _optionsPromise,
      "Should not be awaiting options already"
    );

    return new Promise(resolve => {
      _optionsPromise = { resolve };
    });
  };

  browser.runtime.onMessage.addListener((msg, sender) => {
    if (msg == "options.html") {
      if (_optionsPromise) {
        _optionsPromise.resolve(sender.tab);
        _optionsPromise = null;
      } else {
        browser.test.fail("Saw unexpected options page load");
      }
    }
  });

  let optionsURL = browser.runtime.getURL("options.html");

  try {
    let [firstTab] = await browser.tabs.query({
      currentWindow: true,
      active: true,
    });

    browser.test.log("Open options page. Expect fresh load.");
    let [, optionsTab] = await Promise.all([
      browser.runtime.openOptionsPage(),
      awaitOptions(),
    ]);
    browser.test.assertEq(
      optionsURL,
      optionsTab.url,
      "Tab contains options.html"
    );
    browser.test.assertTrue(optionsTab.active, "Tab is active");
    browser.test.assertTrue(
      optionsTab.id != firstTab.id,
      "Tab is a new tab"
    );

    browser.test.assertEq(
      0,
      browser.extension.getViews({ type: "popup" }).length,
      "viewType is not popup"
    );
    browser.test.assertEq(
      1,
      browser.extension.getViews({ type: "tab" }).length,
      "viewType is tab"
    );
    browser.test.assertEq(
      1,
      browser.extension.getViews({ windowId: optionsTab.windowId }).length,
      "windowId matches"
    );

    let views = browser.extension.getViews();
    browser.test.assertEq(
      2,
      views.length,
      "Expected the options page and the background page"
    );
    browser.test.assertTrue(
      views.includes(window),
      "One of the views is the background page"
    );
    browser.test.assertTrue(
      views.some(w => w.iAmOption),
      "One of the views is the options page"
    );

    browser.test.log("Switch tabs.");
    await browser.tabs.update(firstTab.id, { active: true });

    browser.test.log(
      "Open options page again. Expect tab re-selected, no new load."
    );

    await browser.runtime.openOptionsPage();
    let [tab] = await browser.tabs.query({
      currentWindow: true,
      active: true,
    });

    browser.test.assertEq(
      optionsTab.id,
      tab.id,
      "Tab is the same as the previous options tab"
    );
    browser.test.assertEq(optionsURL, tab.url, "Tab contains options.html");

    // Unfortunately, we can't currently do this, since onMessage doesn't
    // currently support responses when there are multiple listeners.
    //
    // browser.test.log("Ping options page.");
    // return new Promise(resolve => browser.runtime.sendMessage("ping", resolve));

    browser.test.log("Remove options tab.");
    await browser.tabs.remove(optionsTab.id);

    browser.test.log("Open options page again. Expect fresh load.");
    [, tab] = await Promise.all([
      browser.runtime.openOptionsPage(),
      awaitOptions(),
    ]);
    browser.test.assertEq(optionsURL, tab.url, "Tab contains options.html");
    browser.test.assertTrue(tab.active, "Tab is active");
    browser.test.assertTrue(tab.id != optionsTab.id, "Tab is a new tab");

    await browser.tabs.remove(tab.id);

    browser.test.notifyPass("options-ui-tab");
  } catch (error) {
    browser.test.fail(`Error: ${error} :: ${error.stack}`);
    browser.test.notifyFail("options-ui-tab");
  }
}''')

NO_OPTIONS_BACKGROUND = JS(r'''async function background() {
  browser.test.log(
    "Try to open options page when not specified in the manifest."
  );

  await browser.test.assertRejects(
    browser.runtime.openOptionsPage(),
    /No `options_ui` declared/,
    "Expected error from openOptionsPage()"
  );

  browser.test.notifyPass("options-no-manifest");
}''')


class RuntimeOpenOptionsPageTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/': (200, {'Content-Type': 'text/html'}, b'<!DOCTYPE html><title>example</title>')}

    def load(self, manifest, background):
        extension = self.load_extension(
            use_addon_manager='temporary',
            manifest={
                'permissions': ['tabs'],
                **manifest,
            },
            files={
                'options.html': OPTIONS_HTML,
                'options.js': OPTIONS_SCRIPT,
            },
            background=background)
        extension.startup()
        return extension

    def test_01_inline_options(self):
        tab = self.open_tab('http://example.com/')

        extension = self.load(
            manifest={
                'browser_specific_settings': {
                    'gecko': {'id': 'inline_options@tests.mozilla.org'},
                },
                'options_ui': {
                    'page': 'options.html',
                },
            },
            background=INLINE_OPTIONS_BACKGROUND)

        extension.await_message('options-html-inbound-pong')
        extension.await_message('options-html-outbound-pong')
        extension.await_message('bg-inbound-pong')
        extension.await_message('bg-outbound-pong')

        extension.send_message('ports-done')

        extension.await_finish('options-ui')

        extension.unload()

        self.browser.close_target(tab)

    def test_02_tab_options(self):
        tab = self.open_tab('http://example.com/')

        extension = self.load(
            manifest={
                'browser_specific_settings': {
                    'gecko': {'id': 'tab_options@tests.mozilla.org'},
                },
                'options_ui': {
                    'page': 'options.html',
                    'open_in_tab': True,
                },
            },
            background=TAB_OPTIONS_BACKGROUND)

        extension.await_finish('options-ui-tab')
        extension.unload()

        self.browser.close_target(tab)

    def test_03_options_no_manifest(self):
        extension = self.load(
            manifest={
                'browser_specific_settings': {
                    'gecko': {'id': 'no_options@tests.mozilla.org'},
                },
            },
            background=NO_OPTIONS_BACKGROUND)

        extension.await_finish('options-no-manifest')
        extension.unload()
