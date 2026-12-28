"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_geturl.js.

The add-ons use Firefox's scheme, with the installed ID in place of a UUID."""

from extension_test_utils import JS, FirefoxTest
from firefox.head_mochitest import HTML, PAGES

BACKGROUND = JS(r'''function background() {
  const origin = location.origin;
  function checkURL(input, expectedOutput, extraDescription = "") {
    browser.test.assertEq(
      expectedOutput,
      browser.runtime.getURL(input),
      `Expected result for runtime.getURL(${input}) : ${extraDescription}`
    );
  }

  // Common cases: leading / is optional.
  checkURL("test.txt", `${origin}/test.txt`, "Leading / is optional");
  checkURL("/test.txt", `${origin}/test.txt`, "With leading /");

  // Test cases from https://github.com/w3c/webextensions/issues/281

  // Case 1: "passing non-string parameter"
  browser.test.assertThrows(
    () => browser.runtime.getURL(200),
    "Incorrect argument types for runtime.getURL.",
    "getURL() with non-string should throw"
  );
  browser.test.assertThrows(
    () => browser.runtime.getURL(),
    "Incorrect argument types for runtime.getURL.",
    "getURL() requires a parameter"
  );

  // Case 2: "passing lesser known utf-8 characters"
  checkURL("Ω", `${origin}/Ω`, "Lesser known utf-8 character");

  // Case 3: "passing a full external URL"
  checkURL("https://example.com/", `${origin}/https://example.com/`);

  // Case 4: "passing a full extension-owned URL"
  // Note: Firefox has historically returned the parsed URL when the input is
  // the moz-extension:-URL. To minimize the odds of regressions, we preserve
  // the behavior. Note: Chrome returns `${origin}/${origin}`.
  checkURL(`${origin}/`, `${origin}/`, "");
  checkURL(location.href, location.href, "Full moz-extension URL");

  // Case 5: "passing URL which is exactly //"
  checkURL("//", `${origin}//`);

  // Case 6: "passing URL which starts with or is three slashes ///"
  checkURL("///", `${origin}///`);

  // Case 7: "passing URL which starts with exactly two slashes and at least
  //          one non-slash character"
  checkURL("//example", `${origin}//example`);

  // Case 8: "passing URL which is exactly ."
  checkURL(".", `${origin}/.`);

  // Case 9: "passing URL which starts with ./"
  checkURL("././/example", `${origin}/././/example`);

  // Case 10: "passing URL which contains ../"
  checkURL("../../example/..//test/", `${origin}/../../example/..//test/`);

  // Case 11: "../ artifact edge-cases"
  checkURL("../", `${origin}/../`);
  checkURL("..", `${origin}/..`);
  checkURL("/.././", `${origin}/.././`);

  // More edge cases not covered above.

  // moz-extension:-URL, not this extension.
  checkURL("moz-extension://uuid/", `${origin}/moz-extension://uuid/`);
  // moz-extension:-origin (missing trailing slash, not a URL).
  checkURL(origin, `${origin}/${origin}`, "moz-extension without path slash");

  browser.test.sendMessage("check_origin", origin);
}''')

CONTENT_SCRIPT_BACKGROUND = JS(r'''function background() {
  browser.runtime.onMessage.addListener(([url1, url2]) => {
    let url3 = browser.runtime.getURL("test_file.html");
    let url4 = browser.extension.getURL("test_file.html");

    browser.test.assertTrue(url1 !== undefined, "url1 defined");

    browser.test.assertTrue(
      url1.startsWith("moz-extension://"),
      "url1 has correct scheme"
    );
    browser.test.assertTrue(
      url1.endsWith("test_file.html"),
      "url1 has correct leaf name"
    );

    browser.test.assertEq(url1, url2, "url2 matches");
    browser.test.assertEq(url1, url3, "url3 matches");
    browser.test.assertEq(url1, url4, "url4 matches");

    browser.test.notifyPass("geturl");
  });
}''')

CONTENT_SCRIPT = JS(r'''function () {
  let url1 = browser.runtime.getURL("test_file.html");
  let url2 = browser.extension.getURL("test_file.html");
  browser.runtime.sendMessage([url1, url2]);
}''')


class GeturlTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/data/file_sample.html': (200, HTML, PAGES['file_sample.html'].encode())}

    def test_01_runtime_getURL(self):
        extension = self.load_extension(background=BACKGROUND)
        extension.startup()
        self.is_(extension.await_message('check_origin'), f'moz-extension://{extension.id}',
                 'Got expected base URL (origin)')
        extension.unload()

    def test_02_contentscript(self):
        extension = self.load_extension(
            background=CONTENT_SCRIPT_BACKGROUND,
            manifest={
                'content_scripts': [{
                    'matches': ['http://example.com/data/file_sample.html'],
                    'js': ['content_script.js'],
                    'run_at': 'document_idle',
                }],
            },
            files={
                'content_script.js': CONTENT_SCRIPT,
            })
        extension.startup()

        content_page = self.open_tab('http://example.com/data/file_sample.html')

        extension.await_finish('geturl')

        self.browser.close_target(content_page)

        extension.unload()

    def test_address_round_trip(self):
        # A browser-specific check across APIs. Keep a literal URL inside
        # message data so that a recursive string rewrite cannot pass.
        extension = self.load_extension(
            manifest={'permissions': ['tabs'], 'web_accessible_resources': ['public.txt']},
            background=JS('''async function background() {
              browser.runtime.onMessage.addListener((data, sender) => {
                browser.test.sendMessage("addresses", {
                  ...data, sender: sender.url, senderOrigin: sender.origin, tab: sender.tab.url,
                });
              });
              await browser.tabs.create({url: browser.runtime.getURL("page.html")});
            }'''),
            files={
                'page.html': '<script src="page.js"></script>',
                'page.js': JS('''async function page() {
                  const url = browser.runtime.getURL("page.html");
                  const event = new Promise(resolve => addEventListener("message", resolve,
                                                                      {once: true}));
                  postMessage("hello", location.origin);
                  const text = await (await fetch(browser.runtime.getURL("private.txt"))).text();
                  const worker = new Worker(browser.runtime.getURL("worker.js"));
                  const workerURL = await new Promise(resolve => {
                    worker.onmessage = e => resolve(e.data);
                  });
                  worker.terminate();
                  browser.runtime.sendMessage({
                    href: location.href, protocol: location.protocol, document: document.URL,
                    origin, parsed: new URL(url).origin, messageOrigin: (await event).origin,
                    stack: new Error().stack, workerURL, text,
                    literal: url.replace("moz-extension:", "chrome-extension:"),
                  });
                }'''),
                'worker.js': 'postMessage(location.href)',
                'private.txt': 'private',
                'public.txt': 'public',
            })
        extension.startup()
        data = extension.await_message('addresses', timeout=10)
        origin = f'moz-extension://{extension.id}'
        for key in ('href', 'document', 'sender', 'tab'):
            self.assertEqual(data[key], origin + '/page.html', key)
        for key in ('origin', 'senderOrigin', 'parsed', 'messageOrigin'):
            self.assertEqual(data[key], origin, key)
        self.assertEqual(data['protocol'], 'moz-extension:')
        self.assertEqual(data['workerURL'], origin + '/worker.js')
        self.assertIn(origin + '/page.js', data['stack'])
        self.assertEqual(data['literal'], f'chrome-extension://{extension.id}/page.html')
        self.assertEqual(data['text'], 'private')
        page = self.open_tab('http://example.com/data/file_sample.html')
        try:
            for path in ('public.txt', 'private.txt'):
                self.assertFalse(page.eval(
                    f'fetch("{origin}/{path}").then(() => true, () => false)'))
        finally:
            self.browser.close_target(page)
        extension.unload()
