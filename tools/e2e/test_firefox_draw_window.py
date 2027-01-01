"""canvas.drawWindow() (dubna#517): who has it, and what it must not give away.

Firefox's own test of it is firefox/test_ext_contentscript_canvas.py. That a
Chrome extension doesn't have it is in test_firefox_add_ons_only.py."""

import json
import unittest

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import html
from harness import wait_for

SITE = 'http://example.com'
# Bands of 1000 px, each of one colour, in a page of 3000 px.
BANDS = ''.join(f'<div style="height:1000px;background:{colour}"></div>'
                for colour in ('rgb(255,0,0)', 'rgb(0,255,0)', 'rgb(0,0,255)'))
# Draws one place of a window and reads its middle pixel, as "r,g,b".
PIXEL = '''
    function pixel(win, x, y, flags = 0) {
      const ctx = document.createElement("canvas").getContext("2d");
      ctx.drawWindow(win, x, y, 20, 20, "white", flags);
      return ctx.getImageData(10, 10, 1, 1).data.slice(0, 3).join();
    }'''


class FirefoxDrawWindowTest(FirefoxTest):
    hosts = ('example.com', 'other.example')
    routes = {
        '/': html('<!DOCTYPE html><canvas id="canvas"></canvas>'),
        '/bands.html': html(f'<!DOCTYPE html><body style="margin:0">{BANDS}'),
        '/links.html': html('''<!DOCTYPE html><style>
            body { margin: 0 }
            a { display: block; height: 100px; background-color: rgb(0,255,0); color: rgb(0,255,0) }
            a:visited { background-color: rgb(255,0,0); color: rgb(255,0,0) }
            </style><a id="link" href="/visited.html">link</a>'''),
        '/visited.html': html('<!DOCTYPE html>visited'),
        '/frame.html': html('''<!DOCTYPE html><body style="margin:0;background:rgb(0,0,255)">
            <iframe src="http://other.example/bands.html"
                    style="border:0;display:block;width:100px;height:100px"></iframe>'''),
    }

    def add_on(self, content, permissions=('<all_urls>',), **manifest):
        """Loads an add-on with the content script `content` on every site."""
        extension = self.load_extension(
            manifest={'permissions': list(permissions),
                      'content_scripts': [{'matches': [SITE + '/*'], 'js': ['content.js']}],
                      **manifest},
            files={'content.js': JS(f'() => {{ {content} }}')})
        extension.startup()
        return extension

    def test_who_has_it(self):
        content = 'browser.test.sendMessage("has", "drawWindow" in CanvasRenderingContext2D.prototype);'
        for version in (2, 3):
            # Manifest V3 has its sites apart.
            def sites(pattern, version=version):
                if version == 2:
                    return {'permissions': [pattern]}
                return {'permissions': [], 'manifest_version': 3, 'host_permissions': [pattern]}
            for pattern, expected in (('<all_urls>', True), ('http://example.com/*', False)):
                with self.subTest(version=version, pattern=pattern):
                    extension = self.add_on(content, **sites(pattern))
                    page = self.open_tab(SITE + '/')
                    self.assertEqual(extension.await_message('has'), expected)
                    self.assertFalse(page.eval('"drawWindow" in CanvasRenderingContext2D.prototype'),
                                     'the page')
                    self.assertFalse(page.eval('"DRAWWINDOW_DRAW_VIEW" in CanvasRenderingContext2D'),
                                     'the page')
                    self.browser.close_target(page)
                    extension.unload()

    def test_user_script(self):
        extension = self.load_extension(
            manifest={'permissions': ['<all_urls>'], 'user_scripts': {}},
            background=JS('''async () => {
              await browser.userScripts.register({
                matches: ["http://example.com/*"],
                js: [{code: `document.documentElement.setAttribute(
                    "has", "drawWindow" in CanvasRenderingContext2D.prototype);`}],
              });
              browser.test.sendMessage("registered");
            }'''))
        extension.startup()
        extension.await_message('registered')
        page = self.open_tab(SITE + '/')
        self.assertEqual(wait_for(lambda: page.eval('document.documentElement.getAttribute("has")'),
                                  what='the user script'), 'false')
        self.browser.close_target(page)
        extension.unload()

    def test_page_cannot_read(self):
        extension = self.add_on('''
            const canvas = document.getElementById("canvas");
            canvas.getContext("2d").drawWindow(window, 0, 0, 10, 10, "red");
            browser.test.sendMessage("read", canvas.toDataURL().slice(0, 22));''')
        page = self.open_tab(SITE + '/')
        self.assertEqual(extension.await_message('read'), 'data:image/png;base64,')
        for name, read in {
                'toDataURL': 'canvas.toDataURL()',
                'toBlob': 'canvas.toBlob(() => {})',
                'getImageData': 'canvas.getContext("2d").getImageData(0, 0, 1, 1)',
                'copied': '''(() => {
                    const copy = document.createElement("canvas");
                    copy.getContext("2d").drawImage(canvas, 0, 0);
                    return copy.toDataURL();
                })()''',
                'captureStream': 'canvas.captureStream()'}.items():
            with self.subTest(read=name):
                self.assertEqual(page.eval(f'''(() => {{
                    try {{ {read}; return "read"; }} catch (e) {{ return e.name; }}
                }})()'''), 'SecurityError')
        self.browser.close_target(page)
        extension.unload()

    def test_place(self):
        extension = self.add_on(f'''{PIXEL}
            window.scrollTo(0, 1500);
            const view = CanvasRenderingContext2D.DRAWWINDOW_DRAW_VIEW;
            browser.test.sendMessage("pixels", [
              pixel(window, 0, 0), pixel(window, 50, 1400), pixel(window, 0, 2900),
              pixel(window, 0, 0, view), window.scrollY]);''')
        page = self.open_tab(SITE + '/bands.html')
        self.assertEqual(extension.await_message('pixels'),
                         ['255,0,0', '0,255,0', '0,0,255', '0,255,0', 1500])
        self.browser.close_target(page)
        extension.unload()

    def test_no_scrollbar(self):
        extension = self.add_on('''
            window.scrollTo(0, 100);
            const ctx = document.createElement("canvas").getContext("2d");
            ctx.drawWindow(window, innerWidth - 20, 0, 20, 100, "white");
            const pixels = new Uint32Array(ctx.getImageData(0, 0, 20, 100).data.buffer);
            browser.test.sendMessage("colours", new Set(pixels).size);''')
        page = self.open_tab(SITE + '/bands.html')
        self.assertEqual(extension.await_message('colours'), 1)
        self.browser.close_target(page)
        extension.unload()

    def test_visited_link(self):
        page = self.open_tab(SITE + '/links.html')
        page.eval('document.getElementById("link").click()')
        wait_for(lambda: page.eval('location.pathname') == '/visited.html', what='the visited page')
        extension = self.add_on(f'''{PIXEL}
            browser.test.onMessage.addListener(() =>
                browser.test.sendMessage("pixel", pixel(window, 200, 50)));
            browser.test.sendMessage("ready", location.pathname);''')
        self.assertEqual(extension.await_message('ready'), '/visited.html', 'the page already open')
        self.load_url(page, SITE + '/links.html')
        self.assertEqual(extension.await_message('ready'), '/links.html')

        def painted():
            data = page.call('Page.captureScreenshot', format='png',
                             clip={'x': 200, 'y': 50, 'width': 1, 'height': 1, 'scale': 1})['data']
            return page.eval(f'''(async () => {{
                const image = new Image();
                image.src = "data:image/png;base64,{data}";
                await image.decode();
                const ctx = document.createElement("canvas").getContext("2d");
                ctx.drawImage(image, 0, 0);
                return ctx.getImageData(0, 0, 1, 1).data.slice(0, 3).join();
            }})()''')
        wait_for(lambda: painted() == '255,0,0', what='the link painted as visited')
        extension.send_message('draw')
        self.assertEqual(extension.await_message('pixel'), '0,255,0')
        self.assertEqual(painted(), '255,0,0', 'The window itself keeps its colour')
        self.browser.close_target(page)
        extension.unload()

    def test_frame_of_another_site(self):
        """Another site's frame is in another process, which isn't asked for its picture."""
        extension = self.add_on(f'''{PIXEL}
            browser.test.sendMessage("pixels", [pixel(window, 20, 20), pixel(window, 20, 200)]);''')
        page = self.open_tab(SITE + '/frame.html')
        self.assertEqual(extension.await_message('pixels'), ['0,0,255', '0,0,255'])
        self.browser.close_target(page)
        extension.unload()

    def test_own_page(self):
        """As Quick Dial draws a site: a frame with its own document on the background page."""
        extension = self.load_extension(
            manifest={'permissions': ['<all_urls>']},
            background=JS('''() => {
              const frame = document.createElement("iframe");
              frame.width = 400;
              frame.height = 300;
              frame.srcdoc = %s;
              frame.onload = () => {
                const canvas = document.createElement("canvas");
                canvas.width = canvas.height = 20;
                const ctx = canvas.getContext("2d");
                ctx.drawWindow(frame.contentWindow, 0, 0, 20, 20, "white");
                browser.test.sendMessage("drawn", [
                  ctx.getImageData(10, 10, 1, 1).data.slice(0, 3).join(),
                  canvas.toDataURL("image/jpeg").slice(0, 23)]);
              };
              document.body.append(frame);
            }''' % json.dumps('<body style="margin:0;background:rgb(0,0,255)">')))
        extension.startup()
        self.assertEqual(extension.await_message('drawn'), ['0,0,255', 'data:image/jpeg;base64,'])
        extension.unload()

    def test_refusals(self):
        extension = self.add_on('''
            const ctx = document.createElement("canvas").getContext("2d");
            const errors = [[window, 0, 0, 10, 10], [{}, 0, 0, 10, 10, "red"],
                            [window, NaN, 0, 10, 10, "red"], [window, 0, 0, 70000, 10, "red"],
                            [window, 0, 0, 10, 10, "no colour"]].map(args => {
              try { ctx.drawWindow(...args); return "drawn"; } catch (e) { return e.name; }
            });
            try { ctx.drawWindow.call({}, window, 0, 0, 1, 1, "red"); } catch (e) { errors.push(e.name); }
            browser.test.sendMessage("errors", errors);''')
        page = self.open_tab(SITE + '/')
        self.assertEqual(extension.await_message('errors'),
                         ['TypeError', 'TypeError', 'TypeError', 'Error', 'Error', 'TypeError'])
        self.browser.close_target(page)
        extension.unload()


if __name__ == '__main__':
    unittest.main()
