"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_userScripts.js.

Left out: the process counts that Firefox's test sets; a page in a new tab
stands for the one in a new process. The user allows the prompt that the
add-on's permissions.request() shows, where Firefox grants it without one.
test_userScripts_are_unregistered_on_unload counts the registered scripts in
Gecko's Extension object; here its user script, which is empty in Firefox,
marks a page, and the test loads one with the add-on's page open and one after
it has closed. The add-on's api_script, which that test's files don't have in
Firefox, is an empty file here: Chromium refuses to register a missing one.
The rest of the add-ons' code is Firefox's, as it is."""

import json

from extension_test_utils import JS, FirefoxTest
from harness import wait_for

HTML = {'Content-Type': 'text/html'}
SAMPLE = b"""<!DOCTYPE HTML>

<html>
<head>
<meta charset="utf-8">
</head>
<body>

<div id="test">Sample text</div>

</body>
</html>
"""


class UserScriptsTest(FirefoxTest):
    routes = {'/data/file_sample.html': (200, HTML, SAMPLE)}

    def setUp(self):
        super().setUp()
        self.base_url = self.server.url('/data', host='localhost')

    def test_01_userScripts_manifest_property_required(self):
        extension = self.load_extension(
            background=JS(r'''function background() {
  browser.test.assertEq(
    undefined,
    browser.userScripts,
    "userScripts API namespace should be undefined in the extension page"
  );
  browser.test.sendMessage("background-page:done");
}'''),
            manifest={
                'permissions': ['http://*/*/file_sample.html'],
                'content_scripts': [
                    {
                        'matches': ['http://*/*/file_sample.html'],
                        'js': ['content_script.js'],
                        'run_at': 'document_start',
                    },
                ],
            },
            files={'content_script.js': JS(r'''async function contentScript() {
  browser.test.assertEq(
    undefined,
    browser.userScripts,
    "userScripts API namespace should be undefined in the content script"
  );
  browser.test.sendMessage("content-script:done");
}''')})

        extension.startup()
        extension.await_message('background-page:done')

        content_page = self.open_tab(f'{self.base_url}/file_sample.html')

        extension.await_message('content-script:done')

        extension.unload()
        self.browser.close_target(content_page)

    def with_handling_user_input(self, extension, msg):
        """withHandlingUserInput(): `msg` reaches the background with a user
        gesture, and the user allows the prompt that the add-on's request
        shows."""
        page = self.browser.extension_background(extension.id)
        try:
            page.eval(f'__fxtestDeliver({json.dumps([msg])})')
        finally:
            page.close()

        # The prompt ignores clicks for a moment after it shows (Chromium's
        # InputEventActivationProtector), so Allow is clicked until the
        # request settles.
        def answered():
            self.read_reports()
            if any(m and m[0] == f'{msg}:done' for m in extension.messages):
                return True
            buttons = [view for view in self.browser.views('MdTextButton', Text='Allow')
                       if view.visible]
            if buttons:
                self.browser.click_view(buttons[0])
            return False

        wait_for(answered, timeout=30, interval=0.5, what='the request to settle')
        extension.await_message(f'{msg}:done')

    def test_02_userScripts_matches_denied(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['http://localhost/*'],
                'optional_permissions': ['<all_urls>'],
                'user_scripts': {},
            },
            background=JS(r'''async function background() {
  async function registerUserScriptWithMatches(matches) {
    const scripts = await browser.userScripts.register({
      js: [{ code: "" }],
      matches,
    });
    await scripts.unregister();
  }

  // These matches are supposed to be denied until the extension has been granted the
  // <all_urls> origin permission.
  const testMatches = [
    "<all_urls>",
    "file://*/*",
    "https://localhost/*",
    "http://example.com/*",
  ];

  browser.test.onMessage.addListener(async msg => {
    if (msg === "test-denied-matches") {
      for (let testMatch of testMatches) {
        await browser.test.assertRejects(
          registerUserScriptWithMatches([testMatch]),
          /Permission denied to register a user script for/,
          "Got the expected rejection when the extension permission does not subsume the userScript matches"
        );
      }
    } else if (msg === "grant-all-urls") {
      await browser.permissions.request({ origins: ["<all_urls>"] });
    } else if (msg === "test-allowed-matches") {
      for (let testMatch of testMatches) {
        try {
          await registerUserScriptWithMatches([testMatch]);
        } catch (err) {
          browser.test.fail(
            `Unexpected rejection ${err} on matching ${JSON.stringify(
              testMatch
            )}`
          );
        }
      }
    } else {
      browser.test.fail(`Received an unexpected ${msg} test message`);
    }

    browser.test.sendMessage(`${msg}:done`);
  });

  browser.test.sendMessage("background-ready");
}'''))

        extension.startup()

        extension.await_message('background-ready')

        # Test that the matches not subsumed by the extension permissions are
        # being denied.
        extension.send_message('test-denied-matches')
        extension.await_message('test-denied-matches:done')

        # Grant the optional <all_urls> permission.
        self.with_handling_user_input(extension, 'grant-all-urls')

        # Test that all the matches are now subsumed by the extension
        # permissions.
        extension.send_message('test-allowed-matches')
        extension.await_message('test-allowed-matches:done')

        extension.unload()

    def check_page(self, url, text_content):
        page = self.open_tab(url)
        result = page.eval("""({
            textContent: document.body.textContent,
            url: location.href,
            readyState: document.readyState,
        })""")
        self.is_(result, {'textContent': text_content, 'url': url, 'readyState': 'complete'},
                 'The userScript executed on the expected url and no access to the '
                 'WebExtensions APIs')
        return page

    def test_03_userScripts_no_webext_apis(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['http://localhost/*/file_sample.html'],
                'user_scripts': {},
            },
            background=JS(r'''async function background() {
  const matches = ["http://localhost/*/file_sample.html*"];

  const sharedCode = {
    code: 'console.log("js code shared by multiple userScripts");',
  };

  const userScriptOptions = {
    js: [
      sharedCode,
      {
        code: `
        window.addEventListener("load", () => {
          const webextAPINamespaces = this.browser ? Object.keys(this.browser) : undefined;
          document.body.innerHTML = "userScript loaded - " + JSON.stringify(webextAPINamespaces);
        }, {once: true});
      `,
      },
    ],
    runAt: "document_start",
    matches,
    scriptMetadata: {
      name: "test-user-script",
      arrayProperty: ["el1"],
      objectProperty: { nestedProp: "nestedValue" },
      nullProperty: null,
    },
  };

  let script = await browser.userScripts.register(userScriptOptions);

  // Unregister and then register the same js code again, to verify that the last registered
  // userScript doesn't get assigned a revoked blob url (otherwise Extensioncontent.sys.mjs
  // ScriptCache raises an error because it fails to compile the revoked blob url and the user
  // script will never be loaded).
  script.unregister();
  script = await browser.userScripts.register(userScriptOptions);

  browser.test.onMessage.addListener(async msg => {
    if (msg !== "register-new-script") {
      return;
    }

    await script.unregister();
    await browser.userScripts.register({
      ...userScriptOptions,
      scriptMetadata: { name: "test-new-script" },
      js: [
        sharedCode,
        {
          code: `
        window.addEventListener("load", () => {
          const webextAPINamespaces = this.browser ? Object.keys(this.browser) : undefined;
          document.body.innerHTML = "new userScript loaded - " + JSON.stringify(webextAPINamespaces);
        }, {once: true});
      `,
        },
      ],
    });

    browser.test.sendMessage("script-registered");
  });

  const scriptToRemove = await browser.userScripts.register({
    js: [
      sharedCode,
      {
        code: `
        window.addEventListener("load", () => {
          document.body.innerHTML = "unexpected unregistered userScript loaded";
        }, {once: true});
      `,
      },
    ],
    runAt: "document_start",
    matches,
    scriptMetadata: {
      name: "user-script-to-remove",
    },
  });

  browser.test.assertTrue(
    "unregister" in script,
    "Got an unregister method on the userScript API object"
  );

  // Remove the last registered user script.
  await scriptToRemove.unregister();

  browser.test.sendMessage("background-ready");
}'''))

        extension.startup()

        extension.await_message('background-ready')

        content_page = self.check_page(f'{self.base_url}/file_sample.html?testpage=1',
                                       'userScript loaded - undefined')

        # Test content script are correctly created on a new page.
        extension.send_message('register-new-script')
        extension.await_message('script-registered')

        content_page2 = self.check_page(f'{self.base_url}/file_sample.html?testpage=2',
                                        'new userScript loaded - undefined')

        self.browser.close_target(content_page)
        self.browser.close_target(content_page2)

        extension.unload()

    def test_04_cached_userScript_on_document_start(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['http://localhost/*/file_sample.html'],
                'user_scripts': {
                    'api_script': 'api-script.js',
                    # The following is an unexpected manifest property, that we
                    # expect to be ignored and to not prevent the test
                    # extension from being installed and run as expected.
                    'unexpected_manifest_key': 'test-unexpected-key',
                },
            },
            background=JS(r'''async function background() {
  function userScript() {
    this.sendTestMessage("user-script-loaded", {
      url: window.location.href,
      documentReadyState: document.readyState,
    });
  }

  await browser.userScripts.register({
    js: [
      {
        code: `(${userScript})();`,
      },
    ],
    runAt: "document_start",
    matches: ["http://localhost/*/file_sample.html"],
  });

  browser.test.sendMessage("user-script-registered");
}'''),
            files={'api-script.js': JS(r'''function apiScript() {
  browser.userScripts.onBeforeScript.addListener(script => {
    script.defineGlobals({
      sendTestMessage(name, params) {
        return browser.test.sendMessage(name, params);
      },
    });
  });
}''')})

        extension.startup()
        extension.await_message('user-script-registered')

        url = f'{self.base_url}/file_sample.html'
        content_page = self.open_tab(url)

        msg = extension.await_message('user-script-loaded')
        self.is_(msg, {'url': url, 'documentReadyState': 'loading'},
                 'Got the expected url and document.readyState from a non cached user script')

        # Reload the page and check that the cached content script is still
        # able to run on document_start.
        self.load_url(content_page, url)

        msg_from_cached = extension.await_message('user-script-loaded')
        self.is_(msg_from_cached, {'url': url, 'documentReadyState': 'loading'},
                 'Got the expected url and document.readyState from a cached user script')

        self.browser.close_target(content_page)
        extension.unload()

    def test_05_user_script_api_script_required(self):
        extension = self.load_extension(
            manifest={
                'content_scripts': [
                    {
                        'matches': ['http://localhost/*/file_sample.html'],
                        'js': ['content_script.js'],
                        'run_at': 'document_start',
                    },
                ],
                'user_scripts': {},
            },
            files={'content_script.js': JS(r'''function () {
  browser.test.assertEq(
    undefined,
    browser.userScripts && browser.userScripts.onBeforeScript,
    "Got an undefined onBeforeScript property as expected"
  );
  browser.test.sendMessage("no-onBeforeScript:done");
}''')})

        extension.startup()

        content_page = self.open_tab(f'{self.base_url}/file_sample.html')

        extension.await_message('no-onBeforeScript:done')

        extension.unload()
        self.browser.close_target(content_page)

    def test_06_scriptMetaData(self):
        extension = self.load_extension(
            background=r'''function getTestCases(isUserScriptsRegister) {
  return [
    // When scriptMetadata is not set (or undefined), it is treated as if it were null.
    // In the API script, the metadata is then expected to be null.
    isUserScriptsRegister ? undefined : null,

    // Falsey
    null,
    "",
    false,
    0,

    // Truthy
    true,
    1,
    "non-empty string",

    // Objects
    ["some array with value"],
    { "some object": "with value" },
  ];
};(async function background() {
  for (let scriptMetadata of getTestCases(true)) {
    await browser.userScripts.register({
      js: [{ file: "userscript.js" }],
      runAt: "document_end",
      matches: ["http://localhost/*/file_sample.html"],
      scriptMetadata,
    });
  }

  browser.test.sendMessage("background-page:done");
})()''',
            manifest={
                'permissions': ['http://*/*/file_sample.html'],
                'user_scripts': {'api_script': 'apiscript.js'},
            },
            files={
                'apiscript.js': r'''function getTestCases(isUserScriptsRegister) {
  return [
    // When scriptMetadata is not set (or undefined), it is treated as if it were null.
    // In the API script, the metadata is then expected to be null.
    isUserScriptsRegister ? undefined : null,

    // Falsey
    null,
    "",
    false,
    0,

    // Truthy
    true,
    1,
    "non-empty string",

    // Objects
    ["some array with value"],
    { "some object": "with value" },
  ];
};(function apiScript() {
  let testCases = getTestCases(false);
  let i = 0;

  browser.userScripts.onBeforeScript.addListener(script => {
    script.defineGlobals({
      checkMetadata() {
        let expectation = testCases[i];
        let metadata = script.metadata;
        if (typeof expectation === "object" && expectation !== null) {
          // Non-primitive values cannot be compared with assertEq,
          // so serialize both and just verify that they are equal.
          expectation = JSON.stringify(expectation);
          metadata = JSON.stringify(script.metadata);
        }

        browser.test.assertEq(
          expectation,
          metadata,
          `Expected metadata at call ${i}`
        );
        if (++i === testCases.length) {
          browser.test.sendMessage("apiscript:done");
        }
      },
    });
  });
})()''',
                'userscript.js': 'checkMetadata();',
            })

        extension.startup()

        extension.await_message('background-page:done')

        page = self.open_tab(f'{self.base_url}/file_sample.html')

        extension.await_message('apiscript:done')

        self.browser.close_target(page)

        extension.unload()

    def test_07_userScriptOptions_js_property_required(self):
        extension = self.load_extension(
            background=JS(r'''function background() {
  const userScriptOptions = {
    runAt: "document_start",
    matches: ["http://*/*/file_sample.html"],
  };

  browser.test.assertThrows(
    () => browser.userScripts.register(userScriptOptions),
    /Type error for parameter userScriptOptions \(Property \"js\" is required\)/,
    "Got the expected error from userScripts.register when js property is missing"
  );

  browser.test.sendMessage("done");
}'''),
            manifest={
                'permissions': ['http://*/*/file_sample.html'],
                'user_scripts': {},
            })

        extension.startup()
        extension.await_message('done')
        extension.unload()

    def script_runs(self):
        """Whether the user script ran in a new page, a while after the page's
        load."""
        page = self.open_tab(f'{self.base_url}/file_sample.html')
        try:
            return page.eval("""new Promise(resolve => setTimeout(
                () => resolve(document.documentElement.dataset.ran === 'yes'), 500))""")
        finally:
            self.browser.close_target(page)

    def test_08_userScripts_are_unregistered_on_unload(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['http://*/*/file_sample.html'],
                'user_scripts': {'api_script': 'api_script.js'},
            },
            files={
                'api_script.js': '',
                'userscript.js': "document.documentElement.dataset.ran = 'yes';",
                'extpage.html': '<!DOCTYPE html><script src="extpage.js"></script>',
                'extpage.js': JS(r'''async function extPage() {
  await browser.userScripts.register({
    js: [{ file: "userscript.js" }],
    matches: ["http://localhost/*/file_sample.html"],
  });

  browser.test.sendMessage("user-script-registered");
}'''),
            })

        extension.startup()

        self.check(not self.script_runs(), 'no user scripts registered yet')

        page = self.open_tab(f'chrome-extension://{extension.id}/extpage.html')
        extension.await_message('user-script-registered')

        self.check(self.script_runs(), "the extension page's user script is registered")

        self.browser.close_target(page)

        wait_for(lambda: not self.script_runs(), what='the user script to go with its page')

        extension.unload()
