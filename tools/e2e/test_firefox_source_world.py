"""Whose load it is that a Firefox add-on's content script causes in a page with
a strict CSP: its own, which the page's CSP doesn't stop, only when the content
script wrote the whole address or the whole <style> itself (dubna's
firefox_source_world.h). Firefox 162 gives the same results.

The server's paths tell whose: /cs-… must load, /page-… must not."""

import struct
import time
import unittest

from extension_test_utils import JS, FirefoxTest
from harness import wait_for

CSP = "default-src 'none'; script-src 'nonce-n'; style-src 'nonce-n'"
PAGE = b"""<!DOCTYPE html><html><body>
<img id="own" src="http://example.com/page-own">
<svg><rect id="mask" width="9" height="9"/></svg>
<div id="sheets"><style nonce="n">
  @font-face { font-family: F; src: url(http://example.com/page-font) }
  .waits { background: url(http://example.com/page-waits); font-family: F }
</style></div>
<picture id="picture"><source srcset="http://example.com/page-source"></picture>
<script nonce="n">
  // What a hostile page does with the content script's elements.
  const url = name => "http://example.com/page-" + name;
  window.results = {};
  window.reports = [];
  document.addEventListener("securitypolicyviolation", e => reports.push(
      [e.blockedURI.split("/").pop(), e.sourceFile, e.lineNumber, e.columnNumber]));
  const steps = {
    src: e => e.src = url("src"),
    srcset: e => e.srcset = url("srcset"),
    attribute: e => e.attributes.src.value = url("attribute"),
    clone: e => document.body.append(e.cloneNode()),
    move: e => document.body.append(e),
    append: e => e.append(`#own { background: url(${url("append")}) }`),
    data: e => e.firstChild.data = `#own { background: url(${url("data")}) }`,
    poster: e => e.poster = url("poster"),
    srcdoc: e => e.srcdoc = `<img src="${url("srcdoc")}">`,
    mark: e => { e.setAttribute("src", "x"); document.body.append(e); },
    // Styles that wait until something needs them.
    wait(e) {
      e.className = "waits";
      document.getElementById("mask").setAttribute("mask", `url(${url("mask")})`);
    },
    style: e => e.style.listStyleImage = `url(${url("style")})`,
    rules(e) {
      const tries = {
        read: () => e.sheet.cssRules.length,
        insert: () => e.sheet.insertRule(`#own { cursor: url(${url("insert")}), auto }`),
        delete: () => e.sheet.deleteRule(0),
      };
      for (const [name, f] of Object.entries(tries)) {
        try { results[name] = f(); } catch (error) { results[name] = error.name + ": " + error.message; }
      }
    },
    audio(e) {
      const own = new Audio(e.src);
      own.onerror = () => results.audio = "error";
      own.onloadstart = () => results.started = own.networkState;
      own.load();
    },
  };
  document.addEventListener("step", e => steps[e.target.dataset.step](e.target));
</script></body></html>"""

CSS = '''
@import "http://example.com/cs-import-link";
#own { background: url(http://example.com/cs-manifest) }
'''
HELPERS = '''
    const url = name => "http://example.com/cs-" + name;
    const make = (tag, properties = {}) => {
      const element = document.createElement(tag);
      Object.assign(element, properties);
      document.body.append(element);
      return element;
    };
    const page = (element, step) => {
      element.dataset.step = step;
      element.dispatchEvent(new Event("step", {bubbles: true}));
    };
'''


def sound(headers):
    """Over an hour of silence, so that a seek needs a request of its own."""
    size = 32_000_000
    start = 0
    if headers.get('Range'):
        start = int(headers['Range'].split('=')[1].split('-')[0])
    header = struct.pack('<4sI4s4sIHHIIHH4sI', b'RIFF', size + 36, b'WAVE', b'fmt ', 16,
                         1, 1, 8000, 8000, 1, 8, b'data', size)
    body = (header + b'\x80' * size)[start:]
    return 206, {'Content-Type': 'audio/wav', 'Accept-Ranges': 'bytes',
                 'Content-Range': f'bytes {start}-{size + 43}/{size + 44}'}, body


class SourceWorldTest(FirefoxTest):
    hosts = ('example.com',)
    browser_args = (*FirefoxTest.browser_args, '--autoplay-policy=no-user-gesture-required')
    routes = {'/page.html': (200, {'Content-Type': 'text/html', 'Content-Security-Policy': CSP}, PAGE),
              '/cs-moved': (302, {'Location': '/cs-sound'}, b''), '/cs-sound': sound}

    def run_script(self, script, expected, page_script='results', **content_script):
        """Runs `script` in a content script until the paths `expected` loaded,
        and returns what `page_script` gives in the page. No other path loads
        but the page's."""
        extension = self.load_extension(
            manifest={'content_scripts': [{'matches': ['http://example.com/page.html'], 'js': ['cs.js'],
                                           **content_script}],
                      'permissions': ['http://example.com/*']},
            background=JS("""function () {
              browser.runtime.onMessage.addListener(
                  (code, sender) => browser.tabs.insertCSS(sender.tab.id, {code}));
            }"""),
            files={'cs.css': CSS, 'cs.js': JS('function () {%s %s; browser.test.sendMessage("ran"); }' % (HELPERS, script))})
        self.server.requests.clear()
        extension.startup()
        page = self.open_tab('http://example.com/page.html')
        self.addCleanup(self.browser.close_target, page)
        extension.await_message('ran')

        def loaded():
            return {path for path in self.server.requests if path.startswith(('/cs-', '/page-'))}

        wait_for(lambda: loaded() >= set(expected), what=f'{expected}, not only {loaded()}')
        time.sleep(0.5)  # What must not load would have by now.
        self.assertEqual(loaded(), set(expected))
        result = page.eval(page_script)
        extension.unload()
        return result

    def test_whole_addresses_are_the_content_scripts(self):
        self.run_script('''
            make("img", {src: url("img")});
            make("img", {srcset: url("srcset") + " 1x"});
            make("input", {type: "image", src: url("input")});
            make("audio", {src: url("audio")});
            make("iframe", {src: url("iframe")});
            make("script", {src: url("script")});
            make("link", {rel: "stylesheet", href: url("link")});
            make("div").setAttribute("style", `background: url(${url("attribute")})`);
            make("div").style.background = `url(${url("property")})`;
            make("div").style.cssText = `background: url(${url("text")})`;
            make("div", {id: "styled"});
            make("style", {textContent: `#styled { background: url(${url("style")}) }`})
                .sheet.insertRule(`#styled { border-image: url(${url("rule")}) }`);
            ''', [f'/cs-{name}' for name in (
                'img srcset input audio iframe script link attribute property text style rule').split()])

    def test_page_moves_a_frame(self):
        # The page moves it before the first load reaches the server.
        self.run_script('''
            page(make("iframe", {src: url("frame")}), "move");
            ''', ['/cs-frame'])

    def test_what_the_page_decides_is_the_pages(self):
        reports = self.run_script('''
            make("img", {src: "/page-relative"});
            make("link", {rel: "stylesheet", href: "page-relative-link"});
            make("iframe", {src: "//example.com/page-scheme"});
            make("div").innerHTML = `<img src="http://example.com/page-html">
                <iframe src="http://example.com/page-html-frame"></iframe>
                <link rel="stylesheet" href="http://example.com/page-html-link">`;
            make("style").append(`#own { background: url("http://example.com/page-appended") }`);
            make("img", {src: url("last")});
            ''', ['/cs-last'], 'reports')
        # The page hears of them, but not that an add-on's script did it.
        reports = [report for report in reports if report[0] not in ('page-own', 'page-font')]
        self.assertEqual({report[0] for report in reports}, {
            'page-relative', 'page-relative-link', 'page-scheme', 'page-html', 'page-html-frame',
            'page-html-link', 'inline'})
        self.assertEqual({tuple(report[1:]) for report in reports}, {('', 0, 0)})

    def test_page_changes_the_content_scripts_elements(self):
        self.run_script('''
            page(make("img", {src: url("one")}), "src");
            page(make("img", {src: url("two")}), "attribute");
            page(make("iframe"), "src");
            page(make("audio", {src: url("four")}), "src");
            const div = make("div");
            div.style.background = `url(${url("five")})`;
            page(div, "style");
            make("img", {src: url("last")});
            ''', ['/cs-five', '/cs-last'])

    def test_page_shares_an_image_with_the_content_script(self):
        # Whoever wrote the one of the two addresses that the browser picks.
        self.run_script('''
            page(make("img", {src: url("one")}), "srcset");
            document.getElementById("own").srcset = url("two");
            document.getElementById("picture").append(
                Object.assign(document.createElement("img"), {src: url("three")}));
            make("img", {src: url("last")});
            ''', ['/cs-two', '/cs-last'])

    def test_clone_is_the_pages(self):
        self.run_script('''
            const frame = make("iframe", {src: url("frame")});
            page(frame, "clone");
            document.body.append(frame.cloneNode());
            make("img", {src: url("last")});
            ''', ['/cs-frame', '/cs-last'])
        self.assertEqual(self.server.requests.count('/cs-frame'), 1)

    def test_page_changes_a_style(self):
        self.run_script('''
            const css = name => `#own { background: url(${url(name)}) }`;
            page(make("style", {textContent: css("one")}), "append");
            page(make("style", {innerHTML: css("two")}), "data");
            make("img", {src: url("last")});
            ''', ['/cs-last'])

    def test_page_cannot_reach_the_rules_of_a_style(self):
        results = self.run_script('''
            const style = make("style", {textContent: `#own { background: url(${url("style")}) }`});
            page(style, "rules");
            if (style.sheet.cssRules.length !== 1) browser.test.fail("the content script's own rules");
            ''', ['/cs-style'])
        refused = 'SecurityError: '
        self.assertEqual(sorted(results), ['delete', 'insert', 'read'])
        for name, result in results.items():
            self.assertTrue(str(result).startswith(refused) and 'cross-origin stylesheet' in result, (name, result))

    def test_page_uses_the_elements_other_loads(self):
        self.run_script('''
            const video = make("video", {src: url("audio")});
            page(video, "poster");
            page(make("iframe", {src: url("frame")}), "srcdoc");
            page(make("link", {rel: "stylesheet", href: url("link")}), "mark");
            make("img", {src: url("last")});
            ''', ['/cs-audio', '/cs-link', '/cs-last'])

    def test_content_script_makes_the_page_lay_out(self):
        # The page's own loads start while the content script runs.
        self.run_script('''
            const div = make("div", {textContent: "text"});
            page(div, "wait");
            div.offsetWidth;
            document.getElementById("mask").getBoundingClientRect();
            document.getElementById("sheets").append(document.querySelector("style"));
            div.offsetWidth;
            make("img", {src: url("last")});
            ''', ['/cs-last'])

    def test_lazy_frame(self):
        self.run_script('''
            make("iframe", {loading: "lazy", src: url("frame")}).scrollIntoView();
            ''', ['/cs-frame'])

    def test_redirected_audio(self):
        # A player asks the last address for the rest of the file.
        self.run_script('''
            make("audio", {src: url("moved") + "#t=3000", preload: "auto"});
            ''', ['/cs-moved', '/cs-sound'])
        self.assertGreater(self.server.requests.count('/cs-sound'), 1)

    def test_css_of_the_manifest(self):
        self.run_script('', ['/cs-import-link', '/cs-manifest'], css=['cs.css'])

    def test_inserted_css_is_the_pages(self):
        self.run_script('''
            browser.runtime.sendMessage(`body { background: url("http://example.com/page-inserted") }`)
                .then(() => make("img", {src: url("last")}));
            ''', ['/cs-last'])

    def test_page_reuses_the_address_of_an_audio(self):
        self.run_script('''
            page(make("audio", {src: url("audio")}), "audio");
            ''', ['/cs-audio'], 'new Promise(done => { (function check() {'
            ' results.audio ? done(1) : setTimeout(check, 50); })(); })')


if __name__ == '__main__':
    unittest.main()
