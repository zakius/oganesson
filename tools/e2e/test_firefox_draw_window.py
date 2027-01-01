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

# Ways to paint a link's colour, some of which Blink works out before it paints. Each shows
# nothing else, in a row of 50 px.
LINKS = {
    'text': '<a href="%s">link</a>',
    'underline': '<a href="%s" style="text-decoration: underline 20px">link</a>',
    'background': '<a href="%s" class="block" style="display: block; height: 30px"></a>',
    'border': '<a href="%s" style="border: 12px solid">link</a>',
    'child': '<a href="%s"><b style="background: linear-gradient(currentcolor, red)">child</b></a>',
    'text shadow': '<a href="%s" style="text-shadow: 90px 0 currentcolor">shadow</a>',
    'box shadow': '<a href="%s" style="box-shadow: 120px 0 currentcolor">box</a>',
    'filter': '<a href="%s" style="display: inline-block; '
              'filter: drop-shadow(150px 0 currentcolor)">filter</a>',
    'table': '<a href="%s" style="display: table; border-collapse: collapse">'
             '<i style="display: table-cell; border: 10px solid currentcolor">t</i></a>',
    'SVG gradient': '<svg width="300" height="40"><a href="%s"><linearGradient id="g">'
                    '<stop stop-color="currentcolor"/></linearGradient></a>'
                    '<rect width="250" height="30" fill="url(#g)"/></svg>',
    'SVG filter': '<svg width="300" height="40"><a href="%s"><rect width="100" height="20" '
                  'style="filter: drop-shadow(120px 0 currentcolor)"/></a></svg>',
    'SVG flood': '<svg width="300" height="40"><a href="%s"><filter id="f">'
                 '<feFlood flood-color="currentcolor"/></filter></a>'
                 '<rect width="200" height="20" filter="url(#f)"/></svg>',
    'SVG use': '<svg width="300" height="40"><defs><circle id="c" r="12" cx="12" cy="12"/></defs>'
               '<a href="%s" fill="currentcolor"><use href="#c" x="40"/></a></svg>',
    'border image': '<a href="%s" style="border: 8px solid; '
                    'border-image: linear-gradient(currentcolor, blue) 1">image</a>',
    'marker': '<a href="%s" style="display: list-item; margin-left: 60px"></a>',
    'columns': '<a href="%s" style="display: block; width: 200px; height: 20px; columns: 2; '
               'column-rule: 15px solid"><br><br></a>',
    'emphasis': '<a href="%s" style="text-emphasis: filled">mark</a>',
    'first letter': '<a href="%s" class="letter" style="display: inline-block">first</a>',
    'transition': '<a href="%s" style="transition: all 60s; outline: 9px solid">moving</a>',
}
# The pixels of each row of a canvas, as text.
ROWS = '''
    function rows(canvas) {
      const ctx = canvas.getContext("2d");
      const texts = [];
      for (let y = 0; y < canvas.height; y += 50) {
        const pixels = new Uint32Array(ctx.getImageData(0, y, canvas.width, 50).data.buffer);
        let hash = 0;
        for (const pixel of pixels) hash = (Math.imul(hash, 31) + pixel) | 0;
        texts.push(`${hash} of ${new Set(pixels).size} colours`);
      }
      return texts;
    }'''


def links(url, colour='rgb(0,128,0)'):
    """A page with each of LINKS, to `url`, in `colour` until they are visited."""
    return html('''<!DOCTYPE html><style>
        body { margin: 0; font: 16px sans-serif }
        div { height: 50px; overflow: hidden; padding: 10px; box-sizing: border-box }
        a { color: COLOUR }
        a:visited { color: rgb(255,0,0) }
        .letter::first-letter { text-decoration: underline 9px; font-size: 20px }
        .block { background-color: COLOUR }
        .block:visited { background-color: rgb(255,0,0) }
        </style>'''.replace('COLOUR', colour) + ''.join(f'<div>{link % url}</div>' for link in LINKS.values()))


class FirefoxDrawWindowTest(FirefoxTest):
    hosts = ('example.com', 'other.example')
    routes = {
        '/': html('<!DOCTYPE html><canvas id="canvas"></canvas>'),
        '/bands.html': html(f'<!DOCTYPE html><body style="margin:0">{BANDS}'),
        '/links.html': links('/visited.html'),
        '/links-unvisited.html': links('/never.html'),
        # As the visited ones look, without being visited.
        '/links-red.html': links('/never.html', 'rgb(255,0,0)'),
        '/visited.html': html('<!DOCTYPE html>visited'),
        '/frame.html': html('''<!DOCTYPE html><body style="margin:0;background:rgb(0,0,255)">
            <style>iframe { border: 0; display: block; width: 100px; height: 100px }</style>
            <iframe src="http://other.example/bands.html"></iframe>
            <iframe src="/bands.html"></iframe>'''),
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
        """The picture of a page with visited links is the one it had before they were visited."""
        page = self.open_tab(SITE + '/links.html')
        page.eval('document.querySelector("a").click()')
        wait_for(lambda: page.eval('location.pathname') == '/visited.html', what='the visited page')
        extension = self.add_on(f'''{ROWS}
            browser.test.onMessage.addListener(() => {{
              const canvas = document.createElement("canvas");
              canvas.width = 400;
              canvas.height = {len(LINKS) * 50};
              canvas.getContext("2d").drawWindow(window, 0, 0, 400, canvas.height, "white");
              browser.test.sendMessage("rows", rows(canvas));
            }});
            browser.test.sendMessage("ready", location.pathname);''')
        self.assertEqual(extension.await_message('ready'), '/visited.html', 'the page already open')

        def shown():
            """The rows of the window itself."""
            data = page.call('Page.captureScreenshot', format='png', clip={
                'x': 0, 'y': 0, 'width': 400, 'height': len(LINKS) * 50, 'scale': 1},
                captureBeyondViewport=True)['data']
            return page.eval(f'''(async () => {{ {ROWS}
                const image = new Image();
                image.src = "data:image/png;base64,{data}";
                await image.decode();
                const canvas = document.createElement("canvas");
                canvas.width = image.width;
                canvas.height = image.height;
                canvas.getContext("2d").drawImage(image, 0, 0);
                return rows(canvas);
            }})()''')

        def open_links(path):
            self.load_url(page, SITE + path)
            self.assertEqual(extension.await_message('ready'), path)

        def draw():
            extension.send_message('draw')
            return extension.await_message('rows')

        open_links('/links-unvisited.html')
        unvisited_window, unvisited_picture = shown(), draw()
        open_links('/links-red.html')
        for name, red, unvisited in zip(LINKS, draw(), unvisited_picture, strict=True):
            self.assertNotEqual(red, unvisited, f'The picture shows the colour: {name}')
        open_links('/links.html')
        # The browser tells the page a moment after it loads.
        wait_for(lambda: shown()[0] != unvisited_window[0], what='the links painted as visited')
        window = shown()
        for name, visited, unvisited in zip(LINKS, window, unvisited_window, strict=True):
            self.assertNotEqual(visited, unvisited, f'The window shows the visit: {name}')
        self.assertEqual(dict(zip(LINKS, draw())), dict(zip(LINKS, unvisited_picture)))
        self.assertEqual(shown(), window, 'The window itself keeps its colours')
        self.browser.close_target(page)
        extension.unload()

    def test_frame_of_another_site(self):
        """Another site's frame is in another process, which isn't asked for its picture."""
        extension = self.add_on(f'''{PIXEL}
            const draw = () => browser.test.sendMessage("pixels",
                [pixel(window, 20, 20), pixel(window, 20, 120), pixel(window, 20, 220)]);
            // By then the frames have loaded.
            if (document.readyState == "complete") draw();
            else addEventListener("load", draw);''')
        page = self.open_tab(SITE + '/frame.html')
        self.assertEqual(extension.await_message('pixels'), ['0,0,255', '255,0,0', '0,0,255'])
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
