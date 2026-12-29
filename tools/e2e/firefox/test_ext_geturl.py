"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_geturl.js.

The add-ons use Firefox's scheme, with the installed ID in place of a UUID."""

from extension_test_utils import JS, FirefoxTest
from firefox.head_mochitest import HTML, PAGES
from harness import wait_for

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
                  history.replaceState({}, "", url + "?first");
                  const first = location.href;
                  history.pushState({}, "", url + "?second");
                  const second = navigation.currentEntry.url;
                  let destination;
                  navigation.addEventListener("navigate", e => {
                    destination = e.destination.url;
                  }, {once: true});
                  await navigation.navigate(location.href + "#third").finished;
                  history.replaceState({}, "", url);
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
                    first, second, destination, base: document.baseURI, request: new Request(url).url,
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
        self.assertEqual(data['first'], origin + '/page.html?first')
        self.assertEqual(data['second'], origin + '/page.html?second')
        self.assertEqual(data['destination'], origin + '/page.html?second#third')
        for key in ('href', 'document', 'sender', 'tab', 'base', 'request'):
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

    def test_injection_files(self):
        page = self.open_tab('http://example.com/data/file_sample.html')
        try:
            extension = self.load_extension(
                manifest={'permissions': ['tabs', 'scripting', 'http://example.com/*']},
                background=JS('''async function background() {
                  const [tab] = await browser.tabs.query({url: "http://example.com/*"});
                  const js = browser.runtime.getURL("injected.js");
                  const css = browser.runtime.getURL("injected.css");
                  const target = {tabId: tab.id};
                  await browser.tabs.insertCSS(tab.id, {file: css});
                  const [first] = await browser.tabs.executeScript(tab.id, {file: js});
                  await browser.tabs.removeCSS(tab.id, {file: css});
                  await browser.scripting.insertCSS({target, files: [css]});
                  const [second] = await browser.scripting.executeScript({target, files: [js]});
                  await browser.scripting.removeCSS({target, files: [css]});
                  const [last] = await browser.tabs.executeScript(tab.id, {file: js});
                  browser.test.sendMessage("styles", [first, second.result, last]);
                }'''),
                files={
                    'injected.css': ':root { --injected: yes; }',
                    'injected.js': 'getComputedStyle(document.documentElement).getPropertyValue("--injected").trim()',
                })
            extension.startup()
            self.assertEqual(extension.await_message('styles'), ['yes', 'yes', ''])
            extension.unload()
        finally:
            self.browser.close_target(page)


class ExtensionSourceTest(FirefoxTest):
    routes = {'/policy': (200, {**HTML, 'Permissions-Policy': 'geolocation=()'}, b'''<!DOCTYPE html>
        <script>
          window.sources = [];
          function fromPage() {
            return new Promise(resolve => {
              navigator.geolocation.getCurrentPosition(() => resolve(false),
                  () => setTimeout(() => resolve(sources), 150));
            });
          }
          new ReportingObserver(reports => {
            for (const report of reports) sources.push(report.body.sourceFile);
          }, {types: ["permissions-policy-violation"]}).observe();
        </script>''')}

    def test_content_script_reports_are_private(self):
        extension = self.load_extension(
            manifest={'content_scripts': [{'matches': ['http://127.0.0.1/*'], 'js': ['policy.js']}]},
            files={'policy.js': '''navigator.geolocation.getCurrentPosition(
                () => browser.test.fail("geolocation should be disabled"),
                error => browser.test.sendMessage("denied", error.code));'''})
        extension.startup()
        page = self.open_tab(self.server.url('/policy'))
        try:
            self.assertEqual(extension.await_message('denied'), 1)
            # A violation from the page itself must still reach the same observer.
            self.assertEqual(page.eval('fromPage()'), [self.server.url('/policy')])
        finally:
            self.browser.close_target(page)
            extension.unload()


class FirefoxResourceTest(FirefoxTest):
    routes = {'/resources': (200, HTML, b'<!DOCTYPE html><body>')}
    image = '<svg xmlns="http://www.w3.org/2000/svg" width="37" height="23"/>'

    def test_css_urls(self):
        extension = self.load_extension(
            manifest={'permissions': ['tabs', 'http://127.0.0.1/*'],
                      'web_accessible_resources': ['public.svg'],
                      'content_scripts': [{'matches': ['http://127.0.0.1/*'], 'js': ['styles.js']}]},
            background=JS('''function background() {
              browser.runtime.onMessage.addListener((message, sender) => {
                browser.tabs.insertCSS(sender.tab.id, {
                  code: '#injected { content: url(' + browser.runtime.getURL("public.svg") + ') }'
                }).then(() => browser.test.sendMessage("injected"));
              });
            }'''),
            files={
                'styles.js': '''
                  for (const id of ["inline", "style", "injected", "private"]) {
                    const el = document.createElement("span");
                    el.id = id;
                    document.body.append(el);
                  }
                  const image = "url(" + browser.runtime.getURL("public.svg") + ")";
                  document.querySelector("#inline").style.content = image;
                  document.querySelector("#private").style.content =
                    "url(" + browser.runtime.getURL("private.svg") + ")";
                  const style = document.createElement("style");
                  style.textContent = "#style {content:" + image + "}";
                  document.head.append(style);
                  browser.runtime.sendMessage("inject");
                ''',
                'private.svg': self.image,
                'public.svg': self.image,
                'test.html': '<!DOCTYPE html><link rel="stylesheet" href="own.css"><span id="own"></span>',
            })
        extension.startup()
        origin = f'moz-extension://{extension.id}'
        (extension.folder / 'own.css').write_text('#own {content: url(' + origin + '/private.svg)}')
        page = self.open_tab(self.server.url('/resources'))
        own = self.open_tab(f'chrome-extension://{extension.id}/test.html')
        try:
            extension.await_message('injected')
            # Check the intrinsic image width, not just how CSS serializes the URL.
            measure = 'Array.from(document.querySelectorAll("span"), e => e.offsetWidth)'
            self.assertEqual(own.eval(measure), [37])
            page.eval(f'''(() => {{
              const web = document.createElement("span");
              web.style.content = "url({origin}/public.svg)";
              document.body.append(web);
            }})()''')
            wait_for(lambda: page.eval(measure)[:3] == [37, 37, 37],
                     what='inline, style element and injected images')
            # Force style resolution, then wait for the same public resource
            # through its real address and a paint before checking the two
            # blocked images. The success above can predate the page's write.
            page.call('Page.bringToFront')
            page.eval(f"""(async () => {{
              document.body.offsetWidth;
              const control = new Image();
              control.src = "chrome-extension://{extension.id}/public.svg";
              await control.decode();
              await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
            }})()""")
            self.assertNotIn(37, page.eval(measure)[3:])
        finally:
            self.browser.close_target(own)
            self.browser.close_target(page)
            extension.unload()

    def test_request_response_url(self):
        extension = self.load_extension(
            background=JS('''function background() {
              const request = new XMLHttpRequest();
              request.open("GET", browser.runtime.getURL("file.txt#fragment"));
              request.onloadend = () => browser.test.sendMessage("loaded",
                  [request.responseURL, request.responseText]);
              request.send();
            }'''),
            files={'file.txt': 'loaded'})
        extension.startup()
        self.assertEqual(extension.await_message('loaded'),
                         [f'moz-extension://{extension.id}/file.txt', 'loaded'])
        extension.unload()

    def test_content_script_error_console(self):
        extension = self.load_extension(
            manifest={'content_scripts': [{'matches': ['http://127.0.0.1/*'], 'js': ['error.js']}]},
            files={'error.js': 'throw new Error("Firefox diagnostic marker");'})
        extension.startup()
        self.browser.extension_info(extension.id, collect_errors=True)
        page = self.open_tab(self.server.url('/resources'))
        try:
            def reports():
                errors = self.browser.extension_info(extension.id)['runtimeErrors']
                return [error for error in errors if 'Firefox diagnostic marker' in error['message']]
            report = wait_for(reports, timeout=5, what='content script error on chrome://extensions')[0]
            self.assertEqual(report['source'], f'chrome-extension://{extension.id}/error.js')
            self.assertEqual(report['stackTrace'][0]['url'], report['source'])
        finally:
            self.browser.close_target(page)
            extension.unload()

    def test_fragment_and_module(self):
        extension = self.load_extension(
            manifest={'web_accessible_resources': ['public.svg', 'mod.js'],
                      'content_scripts': [{'matches': ['http://127.0.0.1/*'], 'js': ['main.js']}]},
            files={
                'public.svg': self.image,
                'mod.js': 'export default [import.meta.url, import.meta.resolve("./public.svg")];',
                'main.js': JS('''async function main() {
                  const url = browser.runtime.getURL("public.svg");
                  const holder = document.createElement("div");
                  holder.innerHTML = '<a href="' + url + '">Open</a><img src="' + url + '">';
                  document.body.append(holder);
                  const image = holder.lastChild;
                  const other = new Image();
                  other.src = url;
                  await image.decode();
                  const mod = await import("./mod.js");
                  browser.test.sendMessage("result", [
                    image.currentSrc, image.getAttribute("src"), other.getAttribute("src"),
                    other.getAttributeNS(null, "src"), holder.firstChild.href,
                    holder.outerHTML.includes(url), image.matches('[src="' + url + '"]'),
                    document.querySelector('[src="' + url + '"]') === image, ...mod.default,
                  ]);
                }'''),
            })
        extension.startup()
        page = self.open_tab(self.server.url('/resources'))
        try:
            root = f'moz-extension://{extension.id}/'
            image = root + 'public.svg'
            self.assertEqual(extension.await_message('result'), [image] * 5 + [
                True, True, True, root + 'mod.js', image])
            self.assertEqual(page.eval('document.querySelector("a").getAttribute("href")'),
                             f'chrome-extension://{extension.id}/public.svg')
        finally:
            self.browser.close_target(page)
            extension.unload()

    def test_address_filters(self):
        extension = self.load_extension(
            manifest={'permissions': ['tabs', 'webNavigation']},
            background=JS('''async function background() {
              const base = browser.runtime.getURL("");
              const url = base + "own.html";
              const seen = new Set();
              browser.tabs.onUpdated.addListener((id, change, tab) => {
                if (tab.url === url) seen.add("tab");
              }, {urls: [base + "*"]});
              browser.webNavigation.onCommitted.addListener(details => {
                if (details.url === url) seen.add("navigation");
              }, {url: [{urlPrefix: base}]});
              browser.tabs.onUpdated.addListener(async (id, change, tab) => {
                if (tab.url !== url || change.status !== "complete") return;
                const tabs = await browser.tabs.query({url: "moz-extension://*/*"});
                browser.test.sendMessage("result", [Array.from(seen).sort(), tabs.map(t => t.url)]);
              });
              await browser.tabs.create({url});
            }'''),
            files={'own.html': '<!doctype html><title>Own page</title>'})
        extension.startup()
        try:
            self.assertEqual(extension.await_message('result'), [
                ['navigation', 'tab'], [f'moz-extension://{extension.id}/own.html']])
        finally:
            extension.unload()

    def test_resource_addresses(self):
        extension = self.load_extension(
            files={'page.html': '''<!doctype html><link rel="stylesheet" href="own.css">
                <form action="next.html"></form><img src="public.svg"><iframe></iframe>''',
                   'public.svg': self.image, 'imported.css': 'form { width: 133px; }'})
        extension.startup()
        root = f'moz-extension://{extension.id}/'
        (extension.folder / 'own.css').write_text(
            f'@import url("{root}imported.css"); form {{background-image:url(public.svg)}}')
        page = self.open_tab(f'chrome-extension://{extension.id}/page.html')
        try:
            self.assertEqual(page.eval('''(() => {
              const form = document.forms[0];
              // Package files don't get Resource Timing entries. The
              // document itself has a Navigation Timing entry.
              const entries = performance.getEntriesByName(location.href, "navigation");
              return [form.offsetWidth, form.action, document.styleSheets[0].href,
                      frames[0].origin, frames[0].location.ancestorOrigins[0],
                      getComputedStyle(form).backgroundImage, entries[0]?.name,
                      entries[0]?.toJSON().name];
            })()'''), [133, root + 'next.html', root + 'own.css', root[:-1], root[:-1],
                       f'url("{root}public.svg")', root + 'page.html', root + 'page.html'])
        finally:
            self.browser.close_target(page)
            extension.unload()

    def test_post_message_to_another_window(self):
        extension = self.load_extension(files={
            'page.html': '<!doctype html><body>',
            'child.html': '<!doctype html><script src="child.js"></script>',
            'child.js': '''addEventListener("message", e => {
              parent.postMessage(e.data, e.origin);
            });''',
        })
        extension.startup()
        page = self.open_tab(f'chrome-extension://{extension.id}/page.html')
        try:
            # The target can still be its initial empty document when
            # iframeResizer sends its first message (ZeroOmega).
            self.assertEqual(page.eval('''(async () => {
              const frame = document.createElement("iframe");
              const ready = new Promise(resolve => frame.onload = resolve);
              frame.src = "child.html";
              document.body.append(frame);
              frame.contentWindow.postMessage("early", location.origin);
              await ready;
              const answer = new Promise(resolve => addEventListener("message",
                e => resolve([e.data, e.origin]), {once: true}));
              frame.contentWindow.postMessage("ready", location.origin);
              return answer;
            })()'''), ['ready', f'moz-extension://{extension.id}'])
        finally:
            self.browser.close_target(page)
            extension.unload()
