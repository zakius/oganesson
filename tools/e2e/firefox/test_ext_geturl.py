"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_geturl.js.

The add-ons use Firefox's scheme, with the installed ID in place of a UUID."""

import time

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
            for path, loads in (('public.txt', True), ('private.txt', False)):
                self.assertEqual(page.eval(
                    f'fetch("{origin}/{path}").then(() => true, () => false)'), loads, path)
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

    def test_coop_report_endpoint_disabled(self):
        # Both browsers build without network reporting. If that changes,
        # check the source address in DOMWindow::ReportCoopAccess before
        # allowing a page's endpoint to receive content script locations.
        page = self.open_tab(self.server.url('/policy'))
        try:
            page.call('Network.enable')
            with self.assertRaisesRegex(RuntimeError, 'Internal error'):
                page.call('Network.enableReportingApi', enable=True)
        finally:
            self.browser.close_target(page)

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
              for (const name of ["private", "public"]) {{
                const web = document.createElement("span");
                web.style.content = `url({origin}/${{name}}.svg)`;
                document.body.append(web);
              }}
            }})()''')
            # The spans: three with the public image and one with the private
            # one from the add-on, then the page's own private and public ones.
            wait_for(lambda: [page.eval(measure)[i] for i in (0, 1, 2, 3, 5)] == [37] * 5,
                     what="inline, style element, injected, private and the page's own images")
            # Give the page's private image the time a public one takes to load
            # and paint before checking that it stays blocked.
            page.call('Page.bringToFront')
            page.eval(f"""(async () => {{
              document.body.offsetWidth;
              const control = new Image();
              control.src = "chrome-extension://{extension.id}/public.svg";
              await control.decode();
              await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
            }})()""")
            self.assertNotEqual(37, page.eval(measure)[4])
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
                    holder.firstChild.origin, holder.firstChild.protocol,
                    new URL(url).origin, new URL(url).protocol, new URL(url).href,
                  ]);
                }'''),
            })
        extension.startup()
        page = self.open_tab(self.server.url('/resources'))
        try:
            root = f'moz-extension://{extension.id}/'
            image = root + 'public.svg'
            self.assertEqual(extension.await_message('result'), [image] * 5 + [
                True, True, True, root + 'mod.js', image] +
                [root[:-1], 'moz-extension:'] * 2 + [image])
            self.assertEqual(page.eval('document.querySelector("a").getAttribute("href")'),
                             f'moz-extension://{extension.id}/public.svg')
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
              for (const [name, condition] of Object.entries({
                scheme: {schemes: ["moz-extension"]},
                mixed: {schemes: ["https", "moz-extension"]},
                wrongHost: {schemes: ["https", "moz-extension"], hostEquals: "example.com"},
                wrongScheme: {schemes: ["http"], urlMatches: "^moz-extension://"},
                regex: {urlMatches: "^moz-extension://.*/own[.]html$"},
                path: {originAndPathMatches: "^" + base + "own[.]html$"},
              })) {
                browser.webNavigation.onCommitted.addListener(details => {
                  if (details.url === url) seen.add(name);
                }, {url: [condition]});
              }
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
                ['mixed', 'navigation', 'path', 'regex', 'scheme', 'tab'],
                [f'moz-extension://{extension.id}/own.html']])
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

    def test_page_state_is_independent_of_the_reading_world(self):
        # A page that guesses an ID must see the same whether or not a content
        # script of that add-on touches the page's elements.
        extension = self.load_extension(
            manifest={'content_scripts': [{'matches': ['http://127.0.0.1/*'], 'js': ['read.js']}],
                      'web_accessible_resources': ['public.svg']},
            files={'public.svg': self.image, 'read.js': '''
              window.addEventListener("touch", () => {
                document.body.offsetWidth;
                for (const el of document.querySelectorAll("#seen *")) {
                  getComputedStyle(el).backgroundImage;
                  getComputedStyle(el).getPropertyValue("--registered");
                  el.outerHTML;
                }
                document.querySelectorAll('[style*="x"]');
                document.body.innerHTML;
                const seen = document.querySelector("#seen");
                document.body.append(seen.cloneNode(true));
                document.body.append(document.querySelector("template").content);
                document.body.offsetWidth;
              });
            '''})
        extension.startup()
        observe = '''(async (id, touch) => {
          const real = "chrome-extension://" + id + "/public.svg";
          const alias = "moz-extension://" + id + "/public.svg";
          CSS.registerProperty({name: "--registered", syntax: "<url>", inherits: false,
                                initialValue: 'url("https://example.org/")'});
          document.body.innerHTML = '<div id="seen"></div><template></template>';
          const seen = document.querySelector("#seen");
          const pending = document.querySelector("template").content;
          for (const url of [real, alias]) {
            const variable = document.createElement("div");
            variable.style.setProperty("--x", "url(" + url + ")");
            variable.style.backgroundImage = "var(--x)";
            const registered = document.createElement("div");
            registered.style.setProperty("--registered", "url(" + url + ")");
            const inline = document.createElement("div");
            inline.style.backgroundImage = "url(" + url + ")";
            seen.append(variable, registered, inline);

            const name = "sheet" + url.split(":")[0];
            const sheet = document.createElement("style");
            sheet.textContent = "." + name + " { background-image: url(" + url + ") }";
            const styled = document.createElement("p");
            styled.className = name;
            const image = document.createElement("img");
            image.setAttribute("srcset", url + " 1x");
            const link = document.createElement("a");
            link.setAttribute("href", url);
            const picture = document.createElementNS("http://www.w3.org/2000/svg", "image");
            picture.setAttribute("href", url);
            pending.append(sheet, styled, image, link, picture);
          }
          if (touch) {
            dispatchEvent(new Event("touch"));
          } else {
            document.body.append(seen.cloneNode(true));
            document.body.append(pending);
          }
          document.body.offsetWidth;
          await new Promise(resolve => setTimeout(resolve, 300));
          return Array.from(document.querySelectorAll("body *"), el => [
            el.localName, el.getAttribute("style"), el.style.cssText,
            getComputedStyle(el).backgroundImage,
            getComputedStyle(el).getPropertyValue("--registered"),
            el.currentSrc, el.offsetWidth === 37, el.outerHTML,
            el.sheet?.cssRules[0].cssText]);
        })("%s", %s)'''
        try:
            seen = []
            for touch in ('false', 'true'):
                page = self.open_tab(self.server.url('/resources'))
                seen.append(page.eval(observe % (extension.id, touch)))
                self.browser.close_target(page)
            for before, after in zip(*seen, strict=True):
                self.assertEqual(before, after)
        finally:
            extension.unload()

    def test_written_back(self):
        # A content script that writes back what it read changes nothing that
        # the page wrote, whichever name of the add-on's address it holds.
        extension = self.load_extension(
            manifest={'content_scripts': [{'matches': ['http://127.0.0.1/*'], 'js': ['write.js']}],
                      'web_accessible_resources': ['public.svg']},
            files={'public.svg': self.image, 'write.js': '''
              window.addEventListener("write", () => {
                const all = selector => document.querySelectorAll(selector);
                const computed = [];
                document.querySelector("#written base").href = document.baseURI;
                for (const link of all("#written a")) {
                  link.href = link.href;
                  link.href = new URL(link.href).href;
                  link.href = URL.parse("", link.href);
                  link.href = new URL("#part", link.href);
                  link.protocol = link.protocol;
                  link.hash = link.hash;
                }
                for (const image of all("#written img")) {
                  image.src = image.src;
                  image.srcset = image.srcset;
                }
                for (const form of all("#written form")) form.action = form.action;
                for (const link of all("#written image")) link.href.baseVal = link.href.baseVal;
                for (const styled of all("#written [style]")) {
                  const {style} = styled;
                  style.setProperty("--x", style.getPropertyValue("--x"));
                  style.backgroundImage = style.backgroundImage;
                  style.cssText = style.cssText;
                  const map = styled.attributeStyleMap;
                  map.set("background-image", map.get("background-image"));
                  map.set("--x", map.get("--x"));
                  computed.push(getComputedStyle(styled).backgroundImage);
                }
                for (const el of all("#written *")) {
                  for (const {name} of [...el.attributes]) el.setAttribute(name, el.getAttribute(name));
                  for (const attribute of el.attributes) attribute.value = attribute.value;
                }
                for (const {sheet} of all("#written style")) {
                  const {cssText} = sheet.cssRules[0];
                  sheet.deleteRule(0);
                  sheet.insertRule(cssText);
                }
                const written = document.querySelector("#written");
                written.dataset.rules = Array.from(all("#written style"),
                    style => style.sheet.cssRules[0].cssText).join();
                written.dataset.computed = computed.join();
                for (const style of all("#written style")) style.textContent = style.textContent;
                written.innerHTML = written.innerHTML;
              });
            '''})
        extension.startup()
        page = self.open_tab(self.server.url('/resources'))
        try:
            before, after, rules, computed = page.eval('''(id => {
              const written = document.createElement("div");
              written.id = "written";
              for (const scheme of ["chrome-extension", "moz-extension"]) {
                const url = scheme + "://" + id + "/public.svg#part";
                written.innerHTML += `<base href="${url}"><a href="${url}"></a><img src="${url}" srcset="${url} 1x">
                  <form action="${url}"></form><svg><image href="${url}"></image></svg>
                  <p style='background-image: url("${url}"); --x: url("${url}");'></p>
                  <style>.${scheme} { background-image: url("${url}"); }</style>`;
              }
              document.body.append(written);
              // A later write could hide what an earlier one changed.
              const observer = new MutationObserver(() => {});
              const other = value => !value?.includes("moz-extension:") + 2 * !value?.includes("chrome-extension:");
              const first = new Map(Array.from(written.querySelectorAll("*"), el => [el,
                  new Map(Array.from(el.attributes, ({name, value}) => [name, other(value)]))]));
              observer.observe(written, {subtree: true, attributes: true, attributeOldValue: true});
              const rules = () => Array.from(document.querySelectorAll("#written style"),
                  style => style.sheet.cssRules[0].cssText).join();
              const computed = Array.from(document.querySelectorAll("#written p"),
                  styled => getComputedStyle(styled).backgroundImage).join();
              const before = [written.innerHTML, rules()];
              dispatchEvent(new Event("write"));
              const records = observer.takeRecords();
              const changed = records.filter(({target, attributeName, oldValue}) =>
                  first.get(target)?.has(attributeName) &&
                  first.get(target).get(attributeName) !== other(oldValue))
                  .map(({target, attributeName, oldValue}) => [target.localName, attributeName, oldValue]);
              if (records.length < 20 || changed.length) throw new Error(JSON.stringify(changed) + records.length);
              return [before, [written.innerHTML, rules()], written.dataset.rules,
                      written.dataset.computed === computed];
            })("%s")''' % extension.id)
            self.assertEqual(after, before)
            self.assertEqual(rules, before[1])
            self.assertTrue(computed, 'the computed styles that the page reads')
        finally:
            self.browser.close_target(page)
            extension.unload()

    def test_resolved_addresses_in_a_page(self):
        # What the browser resolves from the page's elements has the scheme that
        # was written, for the page and for the content script that wrote it.
        read = '''(async () => {
          const get = selector => document.querySelector(selector);
          await get("img").decode();
          const rows = {
            currentSrc: get("img").currentSrc, src: get("img").src, link: get("link").href,
            sheet: get("link").sheet?.href, imported: get("style").sheet.cssRules[0].href,
            importedSheet: get("style").sheet.cssRules[0].styleSheet?.href,
            script: get("script[src]").src, frame: get("iframe").src, form: get("form").action,
            media: get("video").currentSrc, computed: getComputedStyle(get("form")).backgroundImage,
          };
          return Object.entries(rows).map(([name, value]) => name + " " + value);
        })()'''
        write = JS('''async function write(root) {
          const holder = document.createElement("div");
          holder.innerHTML = `<link rel="stylesheet" href="${root}own.css"><img src="${root}public.svg">
            <style>@import url("${root}own.css");</style><iframe src="${root}frame.html"></iframe>
            <form action="${root}frame.html" style="background: url(${root}public.svg)"></form>
            <video src="${root}none.webm"></video>`;
          const script = document.createElement("script");
          script.src = root + "own.js";
          const loaded = Promise.all([script, ...holder.querySelectorAll("link, style, iframe")]
              .map(el => new Promise(resolve => { el.onload = resolve; })));
          document.body.append(holder, script);
          await loaded;
        }''')
        extension = self.load_extension(
            manifest={'content_scripts': [{'matches': ['http://127.0.0.1/*'], 'js': ['main.js']}],
                      'web_accessible_resources': ['*']},
            files={'public.svg': self.image, 'own.css': 'p {}', 'own.js': '', 'frame.html': '',
                   'main.js': f'''(async () => {{
                     if (location.hash) return;
                     await ({write.source})(browser.runtime.getURL(""));
                     browser.test.sendMessage("read", await {read});
                   }})()'''})
        extension.startup()
        root = f'moz-extension://{extension.id}/'
        page = self.open_tab(self.server.url('/resources'))
        own = self.open_tab(self.server.url('/resources') + '#page')
        try:
            shown = extension.await_message('read')
            for row in shown:
                self.assertIn(root, row)
            self.assertEqual(page.eval(read), shown)
            own.eval(f'({write.source})("{root}")')
            self.assertEqual(own.eval(read), shown)
            # They stay when the elements change.
            self.assertEqual(own.eval('''(async () => {
              const base = document.createElement("base");
              base.href = document.querySelector("link").href;
              document.head.append(base);
              const relative = new Image();
              relative.src = "public.svg";
              await relative.decode();
              base.remove();
              const image = document.querySelector("img"), link = document.querySelector("link");
              const {sheet} = link, [rule] = document.querySelector("style").sheet.cssRules;
              const imported = rule.styleSheet;
              image.src = "/other.svg";
              link.remove();
              document.querySelector("style").sheet.deleteRule(0);
              return [relative.currentSrc, image.currentSrc, sheet.href, imported.href];
            })()'''), [root + 'public.svg'] * 2 + [root + 'own.css'] * 2)
        finally:
            self.browser.close_target(own)
            self.browser.close_target(page)
            extension.unload()

    def test_elements_from_content_script(self):
        # What the browser decides from an element's address before the load
        # resolves it: a frame's permissions, a module's identity and whether
        # an image is in the cache.
        extension = self.load_extension(
            manifest={'content_scripts': [{'matches': ['http://127.0.0.1/*'], 'js': ['main.js']}],
                      'web_accessible_resources': ['*']},
            files={'public.svg': self.image, 'frame.html': '<script src="frame.js"></script>',
                   'frame.js': '''navigator.wakeLock.request("screen").then(() => "allowed", String)
                                   .then(result => parent.postMessage(result, "*"));''',
                   'module.js': 'import "./dependency.js";',
                   'dependency.js': 'document.body.append(document.createElement("hr"));',
                   'other.js': 'document.body.append(document.createElement("wbr"));',
                   'main.js': JS('''async function main() {
                     const url = path => browser.runtime.getURL(path);
                     const frame = async allow => {
                       const el = document.createElement("iframe");
                       el.allow = allow;
                       el.src = url("frame.html");
                       const said = new Promise(resolve => addEventListener("message",
                           event => resolve(event.data), {once: true}));
                       document.body.append(el);
                       return (await said).includes("permissions policy");
                     };
                     const refused = [await frame("screen-wake-lock"), await frame("")];
                     for (const path of ["module.js", "dependency.js"]) {
                       const script = document.createElement("script");
                       script.type = "module";
                       script.src = url(path);
                       const loaded = new Promise(resolve => { script.onload = resolve; });
                       document.body.append(script);
                       await loaded;
                     }
                     const image = new Image();
                     image.src = url("public.svg");
                     await image.decode();
                     document.body.append(image);
                     const cached = new Image();
                     cached.src = url("public.svg");
                     browser.test.sendMessage("result", [
                         refused, document.querySelectorAll("hr").length, cached.complete]);
                   }''')})
        extension.startup()
        page = self.open_tab(self.server.url('/resources'))
        try:
            self.assertEqual(extension.await_message('result'), [[False, True], 1, True])
            # One file imported under both of its addresses.
            real = f'chrome-extension://{extension.id}/'
            self.assertEqual(page.eval('''(async (shown, real) => {
              const script = document.createElement("script");
              script.type = "module";
              script.textContent = `import "${shown}other.js"; import "${real}other.js";
                  dispatchEvent(new Event("ran"));`;
              const ran = new Promise((resolve, reject) => {
                addEventListener("ran", resolve, {once: true});
                setTimeout(reject, 5000, new Error("the import hangs"));
              });
              document.body.append(script);
              await ran;
              return document.querySelectorAll("wbr").length;
            })("%s", "%s")''' % (real.replace('chrome', 'moz'), real)), 1)
            # A saved page has its files at the addresses as written.
            archive = self.browser.root / 'saved.mhtml'
            archive.write_text(page.call('Page.captureSnapshot', format='mhtml')['data'])
            self.assertIn('moz-extension://', archive.read_text())
            saved = self.open_tab(archive.as_uri())
            self.assertEqual(saved.eval('''Array.from(document.querySelectorAll("img"),
                                                    image => image.naturalWidth)'''), [37])
            self.browser.close_target(saved)
        finally:
            self.browser.close_target(page)
            extension.unload()

    def test_elements_of_a_removed_frame(self):
        # Their document has no window left whose origin could be asked.
        page = self.open_tab(self.server.url('/resources'))
        try:
            self.assertTrue(page.eval('''(() => {
              for (const url of ["/a", "moz-extension://abcdefghijklmnopabcdefghijklmnop/a"]) {
                const frame = document.createElement("iframe");
                document.body.append(frame);
                const inner = frame.contentDocument;
                inner.body.innerHTML = "<style>p {}</style><img><iframe></iframe><script></script>";
                const {sheet} = inner.querySelector("style");
                const [image, nested, script, base] =
                    ["img", "iframe", "script", "base"].map(name => inner.createElement(name));
                frame.remove();
                sheet.insertRule(`@import url("${url}")`);
                image.src = url;
                nested.allow = "fullscreen";
                nested.src = url;
                script.type = "module";
                script.src = url;
                base.href = url;
                inner.head.append(image, nested, script, base);
                [image.currentSrc, sheet.href, inner.baseURI];
              }
              return true;
            })()'''))
        finally:
            self.browser.close_target(page)

    def test_own_page_with_a_base_and_blobs(self):
        extension = self.load_extension(files={
            'page.html': '<!doctype html><head></head><body>', 'public.svg': self.image,
            'app/worker.js': 'postMessage(location.href)'})
        extension.startup()
        root = f'moz-extension://{extension.id}/'
        page = self.open_tab(f'chrome-extension://{extension.id}/page.html')
        try:
            self.assertEqual(page.eval('''(async root => {
              const base = document.createElement("base");
              base.href = root + "app/";
              document.head.append(base);
              const worker = new Worker("worker.js");
              const address = await new Promise(resolve => {
                worker.onmessage = event => resolve(event.data);
              });
              worker.terminate();
              history.replaceState({}, "", "other");
              const image = new Image();
              image.src = URL.createObjectURL(await (await fetch(root + "public.svg")).blob());
              await image.decode();
              const link = document.createElement("link");
              link.rel = "stylesheet";
              link.href = URL.createObjectURL(new Blob(["p {}"], {type: "text/css"}));
              await new Promise(resolve => { link.onload = resolve; document.head.append(link); });
              return [address, location.href, document.baseURI,
                      image.currentSrc === image.src, link.sheet.href === link.href,
                      link.href.startsWith("blob:" + root), new URL(root.slice(0, -1)).href];
            })("%s")''' % root), [root + 'app/worker.js', root + 'app/other', root + 'app/',
                                True, True, True, root])
        finally:
            self.browser.close_target(page)
            extension.unload()

    def test_css_from_content_script(self):
        # Every way a content script hands CSS or markup text to its page. The
        # image has to load, and the add-on has to read its own address back.
        extension = self.load_extension(
            manifest={'content_scripts': [{'matches': ['http://127.0.0.1/*'], 'js': ['write.js']}],
                      'web_accessible_resources': ['public.svg']},
            files={'public.svg': self.image, 'write.js': JS('''async function main() {
              const url = browser.runtime.getURL("public.svg");
              const image = 'url("' + url + '")';
              const content = "content: " + image;
              const add = id => {
                const el = document.createElement("span");
                el.id = id;
                document.body.append(el);
                return el;
              };
              const read = {};

              let el = add("variable");
              el.style.setProperty("--icon", image);
              const style = document.createElement("style");
              style.textContent = "#variable { content: var(--icon) } #late { color: red }";
              document.head.append(style);
              read.variable = el.style.getPropertyValue("--icon");

              el = add("property");
              el.style.content = image;
              read.property = el.style.content;
              read.computed = getComputedStyle(el).content;

              el = add("cssText");
              el.style.cssText = content;
              read.cssText = el.style.cssText;

              el = add("attribute");
              el.setAttribute("style", content);
              read.attribute = el.getAttribute("style");
              read.selected = document.querySelector('#attribute[style*="' + url + '"]') ? url : "";

              const holder = document.createElement("div");
              holder.innerHTML = '<span id="markup" style="content: url(' + url + ')"></span>';
              document.body.append(holder);
              read.markup = holder.innerHTML;

              add("text");
              const later = document.createElement("style");
              document.head.append(later);
              later.append(document.createTextNode("#text { " + content + " }"));
              read.text = later.sheet.cssRules[0].cssText;

              add("inserted");
              style.sheet.insertRule("#inserted { " + content + " }");
              read.inserted = style.sheet.cssRules[0].style.content;

              add("rule");
              style.sheet.cssRules[2].style.setProperty("--late", image);
              add("late").style.content = "var(--late)";

              add("grouped");
              style.sheet.insertRule("@media all {}");
              style.sheet.cssRules[0].insertRule("#grouped { " + content + " }");

              for (const id of ["replaced", "replacedSync"]) {
                add(id);
                const sheet = new CSSStyleSheet();
                const text = "#" + id + " { " + content + " }";
                if (id === "replaced") {
                  await sheet.replace(text);
                } else {
                  sheet.replaceSync(text);
                }
                document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet];
              }

              el = add("typed");
              el.attributeStyleMap.set("content", image);
              read.typed = String(el.attributeStyleMap.get("content"));
              el.style.setProperty("--icon", image);
              const unparsed = el.attributeStyleMap.get("--icon");
              read.unparsed = String(unparsed);
              read.segment = unparsed[0];
              read.iterated = [...unparsed].join("");
              unparsed[0] = unparsed[0];
              el.attributeStyleMap.set("--assigned", unparsed);
              el.attributeStyleMap.set("--copied", new CSSUnparsedValue([...unparsed]));
              el.attributeStyleMap.set("background", new CSSUnparsedValue([...unparsed]));
              read.background = el.style.backgroundImage;
              read.assigned = el.style.getPropertyValue("--assigned");
              read.copied = el.style.getPropertyValue("--copied");
              el = document.createElement("i");
              el.attributeStyleMap.set("background", image);
              read.typedShorthand = el.style.backgroundImage;
              if (!el.style.cssText.includes(url)) read.typedShorthand = "";
              add("parsed").attributeStyleMap.set("content", CSSStyleValue.parse("content", image));
              add("animated").animate([{content: image}, {content: image}],
                                      {duration: 1, fill: "forwards"});

              el = document.createElement("img");
              el.id = "srcset";
              el.srcset = url + " 1x";
              document.body.append(el);
              await el.decode();
              read.srcset = el.srcset;
              read.currentSrc = el.currentSrc;
              read.node = el.getAttributeNode("srcset").nodeValue;

              const svg = "http://www.w3.org/2000/svg";
              el = document.createElementNS(svg, "image");
              el.href.baseVal = url;
              read.svg = el.href.baseVal;

              // These two have to load as well.
              const picture = document.createElementNS(svg, "svg");
              document.body.append(picture);
              const loaded = image => new Promise((resolve, reject) => {
                image.onload = resolve;
                image.onerror = () => reject(new Error("no image: " + image.outerHTML));
              });
              for (const [ns, name] of [[null, "href"], ["http://www.w3.org/1999/xlink", "xlink:href"]]) {
                el = document.createElementNS(svg, "image");
                const written = loaded(el);
                el.setAttributeNS(ns, name, url);
                picture.append(el);
                await written;
                read[name] = el.getAttribute(name);
                read[name + " property"] = el.href.baseVal;
                picture.insertAdjacentHTML("beforeend", `<image ${name}="${url}"/>`);
                await loaded(picture.lastElementChild);
                read[name + " markup"] = picture.innerHTML;
              }

              el = document.createElement("i");
              el.style.content = image;
              read.keyframes = el.animate([{content: image}], 1).effect.getKeyframes()[0].content;
              read.removed = el.style.removeProperty("content");

              browser.test.sendMessage("wrote", [url, read]);
            }''')})
        extension.startup()
        page = self.open_tab(self.server.url('/resources'))
        try:
            url, read = extension.await_message('wrote')
            self.assertEqual(url, f'moz-extension://{extension.id}/public.svg')
            for name, value in read.items():
                self.assertIn(url, value, name)
            self.assertEqual(page.eval("""(() => {
              const el = document.getElementById("typed");
              const values = el.attributeStyleMap;
              return [el.style.backgroundImage, String(values.get("content")), String(values.get("--icon")),
                      values.get("--icon")[0], el.style.getPropertyValue("--assigned"),
                      el.style.getPropertyValue("--copied")].every(s => s.includes("moz-extension://"));
            })()"""), True)
            narrow = '''Array.from(document.querySelectorAll("[id]"))
                .filter(el => el.offsetWidth !== 37 && el.id !== "rule").map(el => el.id)'''
            deadline = time.monotonic() + 5
            while page.eval(narrow) and time.monotonic() < deadline:
                time.sleep(0.05)
            self.assertEqual(page.eval(narrow), [])
        finally:
            self.browser.close_target(page)
            extension.unload()

    def test_theme_images_and_removed_visits(self):
        extension = self.load_extension(
            manifest={'permissions': ['theme', 'history']},
            files={'public.svg': self.image}, background=JS('''async function background() {
              const url = browser.runtime.getURL("public.svg");
              const next = event => new Promise(resolve => event.addListener(resolve));
              const updated = next(browser.theme.onUpdated);
              await browser.theme.update({images: {theme_frame: "public.svg",
                                                   additional_backgrounds: ["public.svg"]}});
              const read = {updated: (await updated).theme.images,
                            current: (await browser.theme.getCurrent()).images};
              await browser.theme.reset();
              await browser.history.addUrl({url});
              const removed = next(browser.history.onVisitRemoved);
              await browser.history.deleteUrl({url});
              read.removed = (await removed).urls;
              browser.test.sendMessage("read", [url, read]);
            }'''))
        extension.startup()
        try:
            url, read = extension.await_message('read')
            images = {'theme_frame': url, 'additional_backgrounds': [url]}
            self.assertEqual(read, {'updated': images, 'current': images, 'removed': [url]})
        finally:
            extension.unload()

    def test_no_page_property_has_the_real_scheme(self):
        # A new Chromium API shows an add-on its real address until its getter
        # goes through dubna's firefox_url.h. Look at every string that the
        # page's objects hold, so that such an API fails here.
        extension = self.load_extension(
            manifest={'permissions': ['bookmarks']},
            files={'page.html': '''<!doctype html><link rel="stylesheet" href="own.css">
                <body background="public.svg"><script src="page.js"></script>
                <a href="next.html">Next</a><img src="public.svg" srcset="public.svg 1x">
                <map name="map"><area href="next.html" shape="default"></map>
                <form action="next.html"><button formaction="other.html">Go</button>
                <input type="image" src="public.svg" formaction="other.html"></form>
                <video src="none.webm" poster="public.svg"></video><audio src="none.ogg"></audio>
                <iframe src="next.html"></iframe><embed src="next.html"><object data="next.html"></object>
                <blockquote cite="next.html"></blockquote><ins cite="next.html"></ins>
                <svg><image href="public.svg"/><a href="next.html"></a></svg>
                <div style="background-image: url(public.svg)"></div>''',
                   'own.css': 'p { background: url(public.svg) }', 'next.html': '<!doctype html>',
                   'other.html': '', 'page.js': '', 'public.svg': self.image})
        extension.startup()
        page = self.open_tab(f'chrome-extension://{extension.id}/page.html')
        try:
            found = page.eval('''(async real => {
              // Absolute addresses as well, written by the page's script.
              const url = browser.runtime.getURL("public.svg");
              const own = document.createElement("div");
              own.innerHTML = `<img src="${url}" srcset="${url} 1x"><a href="${url}"></a>
                <iframe srcdoc="<img src='${url}'>"></iframe><video><source srcset="${url} 1x"></video>
                <svg><image href="${url}"/></svg><link imagesrcset="${url} 1x">
                <div style="background-image: url(${url})"></div>`;
              document.body.append(own);
              own.lastElementChild.style.setProperty("--image", `url(${url})`);
              // Changing a part of an address writes all of it back.
              for (const link of document.querySelectorAll("a[href], svg a")) link.search = "?part";
              history.replaceState({}, "", browser.runtime.getURL("page.html") + "?a");
              let parentId;
              for (let depth = 0; depth < 6; depth++) {
                parentId = (await browser.bookmarks.create({parentId, title: "folder"})).id;
              }
              await browser.bookmarks.create({parentId, title: "deep", url});
              const extra = {
                bookmarks: await browser.bookmarks.getTree(),
                entries: performance.getEntries().map(e => e.toJSON()),
                computed: Array.from(document.querySelectorAll("*"), el => getComputedStyle(el).cssText),
                background: getComputedStyle(own.lastElementChild).backgroundImage,
                variable: getComputedStyle(own.lastElementChild).getPropertyValue("--image"),
                request: new Request(url), response: await fetch(url), url: new URL(url),
                blob: URL.createObjectURL(new Blob([])),
                animation: own.animate([{backgroundImage: `url(${url})`}, {}], 1).effect.getKeyframes(),
                stack: new Error().stack,
              };
              const found = [], seen = new Set();
              let queue = [["window", window], ["extra", extra]];
              for (let depth = 0; depth < 7 && queue.length; depth++) {
                const next = [];
                for (const [path, object] of queue) {
                  const names = new Set();
                  for (let o = object; o && o !== Object.prototype; o = Object.getPrototypeOf(o)) {
                    Object.getOwnPropertyNames(o).forEach(name => names.add(name));
                  }
                  for (const name of names) {
                    let value;
                    try {
                      value = object[name];
                    } catch {
                      continue;
                    }
                    if (typeof value === "string") {
                      if (value.includes(real)) found.push(path + "." + name + ": " + value.slice(0, 200));
                    } else if (value && typeof value === "object" && !seen.has(value) &&
                               !(ArrayBuffer.isView(value))) {
                      seen.add(value);
                      next.push([path + "." + name, value]);
                    }
                  }
                }
                queue = next;
              }
              return [seen.size, found];
            })("chrome-extension://%s")''' % extension.id)
            self.assertGreater(found[0], 1000)
            self.assertEqual(found[1], [], "\n".join(found[1]))
        finally:
            self.browser.close_target(page)
            extension.unload()
