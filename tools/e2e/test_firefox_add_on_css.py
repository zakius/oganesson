"""The style sheets of a Firefox add-on in a web page with a strict CSP: what a
file of the add-on imports and shows is found from the file's address and is the
add-on's own, in web_accessible_resources or not, and the page gets none of it.
Firefox 162 gives the same results."""

import struct
import unittest

from extension_test_utils import JS, FirefoxTest
from harness import wait_for

CSP = "default-src 'none'; script-src 'nonce-n'; style-src 'nonce-n'"
PAGE = b"""<!DOCTYPE html><html><head><style nonce="n">p { display: inline-block; }</style></head><body>
<p id="sheet"></p><p id="import"></p><p id="nested"></p><p id="layer"></p><p id="print"></p>
<p id="web"></p><p id="inserted"></p><p id="link"></p>
<script nonce="n">
  const load = (tag, properties) => new Promise(done => {
    const element = document.createElement(tag);
    element.onload = () => done("load");
    element.onerror = () => done("error");
    Object.assign(element, properties);
    document.body.append(element);
  });
</script></body></html>"""


def svg(width):
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="5"/>'


FILES = {
    'css/content.css': '''
        @import "parts/one.css";
        @import "/css/print.css" print;
        @import url(layer.css) layer(x);
        #sheet { content: url(../images/11.svg); -moz-box-sizing: content-box; }
        #web { background: url(http://example.com/cs-sheet); }''',
    'css/parts/one.css': '@import "two.css"; #import { content: url(../../images/12.svg); -moz-appearance: none }',
    'css/parts/two.css': '#nested { content: url(../../images/13.svg); background: url(http://example.com/cs-nested) }',
    'css/print.css': '#print { width: 99px }',
    'css/layer.css': '#layer { content: url(../images/14.svg) }',
    'css/inserted.css': '@import "parts/three.css"; #web { border-image: url(http://example.com/cs-inserted) }',
    'css/parts/three.css': '#inserted { content: url(../../images/15.svg) }',
    'css/link.css': '#link { content: url(../images/16.svg) }',
    **{f'images/{width}.svg': svg(width) for width in range(11, 19)},
    'sound.wav': struct.pack('<4sI4s4sIHHIIHH4sI', b'RIFF', 8036, b'WAVE', b'fmt ', 16,
                             1, 1, 8000, 8000, 1, 8, b'data', 8000) + b'\x80' * 8000,
    'script.js': 'document.documentElement.dataset.ran = 1;',
}


class AddOnCssTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/page.html': (200, {'Content-Type': 'text/html', 'Content-Security-Policy': CSP}, PAGE)}

    def start(self, version, script='', listed=(), insert=None):
        """The page, in which an add-on with the content CSS above runs `script`."""
        manifest = {
            'manifest_version': version,
            'content_scripts': [{'matches': ['http://example.com/page.html'], 'run_at': 'document_idle',
                                 'css': ['css/content.css'], 'js': ['content.js']}],
            'web_accessible_resources':
                [{'resources': list(listed), 'matches': ['<all_urls>']}] if version == 3 else list(listed),
        }
        if version == 3:
            manifest |= {'permissions': ['scripting'], 'host_permissions': ['http://example.com/*']}
        else:
            manifest['permissions'] = ['http://example.com/*', 'scripting']
        background = JS('''function () {
          browser.runtime.onMessage.addListener(({api, cssOrigin}, {tab}) => api == "tabs"
              ? browser.tabs.insertCSS(tab.id, {file: "css/inserted.css", cssOrigin})
              : browser.scripting.insertCSS({target: {tabId: tab.id}, files: ["css/inserted.css"], origin: cssOrigin.toUpperCase()}));
        }''')
        extension = self.load_extension(
            manifest=manifest, background=background,
            files={**FILES, 'content.js': JS('''async function () {
              const url = browser.runtime.getURL;
              const width = id => document.getElementById(id).offsetWidth;
              const load = (tag, properties) => new Promise(done => {
                const element = document.createElement(tag);
                element.onload = () => done("load");
                element.onerror = () => done("error");
                Object.assign(element, properties);
                document.body.append(element);
              });
              const until = async check => { while (!check()) await new Promise(done => setTimeout(done, 20)); };
              %s
              browser.test.sendMessage("done");
            }''' % script)})
        self.server.requests.clear()
        extension.startup()
        page = self.open_tab('http://example.com/page.html')
        self.addCleanup(self.browser.close_target, page)
        extension.await_message('done')
        return extension, page

    def finish(self, extension):
        """Before the next add-on, whose content script would run in this one's
        page too."""
        extension.unload()
        self.doCleanups()

    def check_manifest_css(self, version):
        self.start(version, '''
          const sizes = () => ["sheet", "import", "nested", "layer", "print"].map(width).join();
          await until(() => sizes() == "11,12,13,14,0" || performance.now() > 5000);
          browser.test.assertEq("11,12,13,14,0", sizes(), "sizes");
          for (const [id, image] of [["sheet", "images/11.svg"], ["nested", "images/13.svg"]]) {
            browser.test.assertEq(`url("${url(image)}")`, getComputedStyle(document.getElementById(id)).content, id);
          }
          await until(() => performance.now() > 1000);''')
        self.assertLessEqual({'/cs-sheet', '/cs-nested'}, set(self.server.requests))

    def test_manifest_css(self):
        self.check_manifest_css(2)

    def test_manifest_css_of_version_3(self):
        self.check_manifest_css(3)

    def check_inserted_css(self, version, api):
        for origin in 'author', 'user':
            with self.subTest(origin):
                extension, _ = self.start(version, f'''
                  await browser.runtime.sendMessage({{api: "{api}", cssOrigin: "{origin}"}});
                  await until(() => width("inserted") || performance.now() > 5000);
                  browser.test.assertEq(15, width("inserted"), "inserted");
                  await new Promise(done => setTimeout(done, 300));''')
                self.assertIn('/cs-inserted', self.server.requests)
                self.finish(extension)

    def test_inserted_file(self):
        self.check_inserted_css(2, 'tabs')

    def test_inserted_file_of_scripting(self):
        self.check_inserted_css(2, 'scripting')

    def test_inserted_file_of_version_3(self):
        self.check_inserted_css(3, 'scripting')

    def test_css_without_a_script(self):
        """Nothing else of the add-on ever runs in the page's process."""
        for version in 2, 3:
            with self.subTest(version):
                hosts = ['http://example.com/*']
                extension = self.load_extension(
                    manifest={'manifest_version': version,
                              'content_scripts': [{'matches': hosts, 'css': ['css/content.css']}],
                              **({'permissions': ['scripting', 'tabs'], 'host_permissions': hosts} if version == 3
                                 else {'permissions': ['scripting', 'tabs', *hosts]})},
                    background=JS('''function () {
                      browser.test.onMessage.addListener(async () => {
                        const [{id: tabId}] = await browser.tabs.query({url: "http://example.com/page.html"});
                        await browser.scripting.insertCSS({target: {tabId}, files: ["css/inserted.css"]});
                        browser.test.sendMessage("inserted");
                      });
                    }'''), files=FILES)
                extension.startup()
                page = self.open_tab('http://example.com/page.html')
                self.addCleanup(self.browser.close_target, page)
                extension.send_message('insert')
                extension.await_message('inserted')
                widths = '["sheet", "nested", "inserted"].map(id => document.getElementById(id).offsetWidth)'
                wait_for(lambda: page.eval(widths) == [11, 13, 15], what=f'the images, not {page.eval(widths)}')
                self.finish(extension)

    def check_elements(self, version, expected):
        """A content script's own elements."""
        self.start(version, '''
          const results = {
            image: await load("img", {src: url("images/17.svg")}),
            srcset: await load("img", {srcset: url("images/18.svg")}),
            input: await load("input", {type: "image", src: url("images/17.svg")}),
            script: await load("script", {src: url("script.js")}),
            link: await load("link", {rel: "stylesheet", href: url("css/link.css")}),
            sound: await new Promise(done => {
              const sound = new Audio(url("sound.wav"));
              sound.oncanplay = () => done("load");
              sound.onerror = () => done("error");
            }),
            styled: 0,
          };
          await new Promise(done => setTimeout(done, 300));
          results.styled = width("link");
          browser.test.assertDeepEq(%s, results, "results");''' % expected)

    def test_elements_of_a_content_script(self):
        self.check_elements(2, '{image: "load", srcset: "load", input: "load", script: "load", link: "load", sound: "error", styled: 16}')

    def test_elements_of_a_content_script_of_version_3(self):
        # The list counts there.
        self.check_elements(
            3, '{image: "error", srcset: "error", input: "error", script: "error", link: "error", sound: "error", styled: 0}')

    def test_listed_link(self):
        self.start(3, '''
          browser.test.assertEq("load", await load("link", {rel: "stylesheet", href: url("css/link.css")}), "link");
          await until(() => width("link") || performance.now() > 5000);
          browser.test.assertEq(16, width("link"), "link");''', listed=['css/link.css'])

    def test_page_gets_none(self):
        for version in 2, 3:
            with self.subTest(version):
                extension, page = self.start(version, 'await until(() => width("nested"));')
                for scheme in 'moz-extension', 'chrome-extension':
                    base = f'{scheme}://{extension.id}/'
                    for tag, properties in (
                            ('img', f'src: "{base}images/11.svg"'), ('img', f'src: "{base}images/13.svg"'),
                            ('link', f'rel: "stylesheet", nonce: "n", href: "{base}css/parts/two.css"'),
                            ('script', f'nonce: "n", src: "{base}script.js"')):
                        with self.subTest(scheme + tag + properties):
                            self.assertEqual('error', page.eval(f'load("{tag}", {{{properties}}})'))
                self.finish(extension)


if __name__ == '__main__':
    unittest.main()
