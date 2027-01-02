"""What a Firefox add-on finds in Firefox outside the WebExtensions APIs, and
what Firefox's APIs do that its own tests don't check: Gecko's members of the DOM
(dubna#524) and of CSS (#529), a request without cookies (#526), the clipboard without focus
(#527), the new tab page's address (#528), a tab's icon (#531), how often
storage.sync may be written (#533), the commands that commands.getAll() lists, what
executeScript() returns and the addresses in getManifest() (#457). Add-ons of the
corpus need them.

Every expected value is what Firefox 162 gives for the same page and add-on,
but for the sizes that depend on the window.
"""

import base64
import json
import struct
import unittest
import zlib

from extension_test_utils import JS, FirefoxTest
from firefox import head
from harness import wait_for

HTML = {'Content-Type': 'text/html'}
MATCHES = ['http://example.com/*']


def png(size, pixel=b'\xff\0\0\xff'):
    def chunk(kind, data):
        return (struct.pack('>I', len(data)) + kind + data
                + struct.pack('>I', zlib.crc32(kind + data)))
    row = b'\0' + pixel * size
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', size, size, 8, 6, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(row * size)) + chunk(b'IEND', b''))


PAGE = b"""<!DOCTYPE html><html><head><link rel="icon" href="/icon.png"><style>
  body { margin: 0; width: 3000px; height: 3000px; }
  .box { width: 100px; height: 100px; overflow: auto; scrollbar-width: none; }
  .box div { width: 300px; height: 500px; }
  u { -moz-user-select: none; }
</style></head><body>
<div id="box" class="box"><div></div></div>
<div id="visible" class="box" style="overflow: visible"><div></div></div>
<div id="hidden" class="box" style="overflow: hidden"><div style="height: 500.6px"></div></div>
<div id="rtl" class="box" dir="rtl"><div></div></div>
<p id="p">Some <b>text</b></p>
<div id="open"></div><div id="closed"></div>
<script>
  // The page clicks inside its shadow roots when it gets `hit`.
  for (const mode of ["open", "closed"]) {
    const host = document.getElementById(mode);
    const root = host.attachShadow({mode});
    root.innerHTML = '<i id="in">In</i>';
    host.addEventListener("hit", () => root.firstChild.click());
  }
</script></body></html>"""


class GeckoTest(FirefoxTest):
    hosts = ('example.com',)

    def setUp(self):
        super().setUp()
        self.cookies = []

        def xhr(headers):
            self.cookies.append(headers.get('Cookie', ''))
            return 200, {'Content-Type': 'text/plain',
                         'Access-Control-Allow-Origin': 'http://example.com',
                         'Access-Control-Allow-Credentials': 'true'}, b'x'
        self.server.routes.update({
            '/page.html': (200, {**HTML, 'Set-Cookie': 'a=1'}, PAGE),
            '/icon.png': (200, {'Content-Type': 'image/png'}, png(32)),
            '/xhr': xhr,
        })

    def content_script(self, script):
        """What the function `script` returns in a content script of the page."""
        extension = self.load_extension(
            manifest={'permissions': MATCHES,
                      'content_scripts': [{'matches': MATCHES, 'js': ['content.js']}]},
            files={'content.js': f'''(async () => {{
              browser.test.sendMessage("result", await ({script})());
            }})()'''})
        extension.startup()
        page = self.open_tab('http://example.com/page.html')
        result = extension.await_message('result')
        extension.unload()
        self.browser.close_target(page)
        return result


class DomTest(GeckoTest):

    def test_scroll_max(self):
        result = self.content_script(r'''() => {
          const max = e => [e.scrollTopMax, e.scrollLeftMax];
          const boxes = ["box", "visible", "hidden", "rtl", "p"].map(
            id => max(document.getElementById(id)));
          // 400.6 in Firefox. Chromium scrolls by whole pixels.
          const hidden = document.getElementById("hidden");
          hidden.scrollTop = 1e6;
          const reached = hidden.scrollTop === hidden.scrollTopMax;
          const html = document.documentElement;
          scrollTo(1e6, 1e6);
          const thrown = f => { try { f(); } catch (e) { return e.name; } };
          const page = [scrollMaxX === Math.round(scrollX), scrollMaxY === Math.round(scrollY),
                        scrollMaxY > 0, html.scrollTopMax === scrollMaxY,
                        html.scrollLeftMax === scrollMaxX];
          const fixed = thrown(() => { "use strict"; html.scrollTopMax = 1; });
          const wrong = thrown(() => Object.getOwnPropertyDescriptor(Element.prototype, "scrollTopMax")
                                           .get.call({}));
          window.scrollMaxY = 1;
          return {boxes, reached, page, fixed, wrong, replaced: scrollMaxY,
                  body: max(document.body), detached: max(document.createElement("div")),
                  screen: [typeof mozInnerScreenX, mozInnerScreenY >= screenY]};
        }''')
        self.assertEqual(result, {
            'boxes': [[400, 200], [0, 0], [401, 200], [400, 0], [0, 0]],
            'reached': True,
            'page': [True] * 5, 'fixed': 'TypeError', 'wrong': 'TypeError', 'replaced': 1,
            'body': [0, 0], 'detached': [0, 0], 'screen': ['number', True]})

    def test_original_target(self):
        result = self.content_script(r'''() => {
          const name = n => n === null ? null : n === window ? "window" : n.id || n.nodeName;
          const seen = [];
          const record = e => seen.push([name(e.target), name(e.originalTarget),
                                         name(e.explicitOriginalTarget)]);
          for (const type of ["click", "x"]) {
            addEventListener(type, record);
          }
          const fresh = new Event("x");
          seen.push([fresh.originalTarget, fresh.explicitOriginalTarget]);
          document.querySelector("b").click();
          for (const id of ["open", "closed"]) {
            document.getElementById(id).dispatchEvent(new Event("hit"));
          }
          document.querySelector("b").firstChild.dispatchEvent(new Event("x", {bubbles: true}));
          window.dispatchEvent(fresh);
          return seen;
        }''')
        self.assertEqual(result, [
            [None, None], ['B', 'B', 'B'], ['open', 'in', 'open'], ['closed', 'in', 'closed'],
            ['#text', '#text', '#text'], ['window', 'window', 'window']])

    def test_original_target_inside_a_control(self):
        """The browser's own parts of an element aren't the add-on's to see."""
        result = self.content_script(r'''() => new Promise(resolve => {
          const input = document.createElement("input");
          document.body.prepend(input);
          input.addEventListener("focus", e => resolve(e.originalTarget === input));
          input.focus();
        })''')
        self.assertIs(result, True)

    def test_key_codes(self):
        result = self.content_script(r'''() => {
          const event = new KeyboardEvent("keydown", {keyCode: 13});
          const {writable, enumerable, configurable} =
            Object.getOwnPropertyDescriptor(KeyboardEvent, "DOM_VK_RETURN");
          return [event.keyCode === event.DOM_VK_RETURN, KeyboardEvent.DOM_VK_ESCAPE,
                  KeyboardEvent.DOM_VK_A, KeyboardEvent.DOM_VK_F12, KeyboardEvent.DOM_VK_DELETE,
                  writable, enumerable, configurable];
        }''')
        self.assertEqual(result, [True, 27, 65, 123, 46, False, True, False])

    def test_anonymous_request(self):
        result = self.content_script(r'''async () => {
          for (const options of [undefined, {mozAnon: true}, {mozAnon: false}, {mozSystem: true}]) {
            const request = new XMLHttpRequest(options);
            request.open("GET", "http://example.com/xhr");
            await new Promise(resolve => { request.onloadend = resolve; request.send(); });
          }
        }''')
        self.assertIsNone(result)
        self.assertEqual(self.cookies, ['a=1', '', 'a=1', ''])

    def test_page_has_none(self):
        """The page's own objects have none of it."""
        page = self.open_tab('http://example.com/page.html')
        self.assertEqual(page.eval(r'''(async () => {
          const request = new XMLHttpRequest({mozAnon: true});
          request.open("GET", "/xhr");
          await new Promise(resolve => { request.onloadend = resolve; request.send(); });
          return ["scrollTopMax" in document.body, "scrollMaxY" in window,
                  "mozInnerScreenX" in window, "originalTarget" in Event.prototype,
                  "DOM_VK_RETURN" in KeyboardEvent];
        })()'''), [False] * 5)
        self.assertEqual(self.cookies, ['a=1'])
        self.browser.close_target(page)


class CssTest(GeckoTest):
    """Gecko's own names in CSS (dubna#529). A name that Blink has a counterpart
    for reads back as that, where Firefox keeps some of its own."""

    SUPPORTS = r'''[
      ["-moz-appearance", "none"], ["-moz-user-select", "none"], ["-moz-tab-size", "4"],
      ["-moz-box-sizing", "border-box"], ["-moz-margin-start", "1px"], ["-moz-text-size-adjust", "none"],
      ["width", "-moz-available"], ["width", "-moz-fit-content"], ["cursor", "-moz-grab"],
      ["cursor", "url(a.png), -moz-zoom-in"], ["color", "-moz-fieldText"], ["color", "-moz-dialog"],
      ["background-image", "-moz-linear-gradient(top, red, blue)"],
      ["image-rendering", "-moz-crisp-edges"], ["text-align", "-moz-center"],
    ].map(([name, value]) => CSS.supports(name, value) && CSS.supports(`(${name}: ${value})`))'''
    REFUSED = r'''[
      ["-moz-osx-font-smoothing", "grayscale"], ["-moz-border-radius", "1px"], ["display", "-moz-box"],
      ["color", "-moz-sidebar"], ["-moz-column-count", "2"],
    ].map(([name, value]) => CSS.supports(name, value))'''

    def test_own_page(self):
        extension = self.load_extension(
            manifest={},
            files={'page.html': '''<!DOCTYPE html><html><head><meta charset="utf-8">
<link rel="stylesheet" href="page.css"><style>
  #inline { -moz-appearance: none; }
  #variable { --color: -moz-dialog; background-color: var(--color); }
</style></head><body>
<input type="checkbox" id="linked"><input type="checkbox" id="inline"><p id="variable">A</p>
<p id="attribute" style="cursor: -moz-grab; width: 50px">B</p><p id="script">C</p>
<div style="width: 300px"><p id="available">D</p></div>
<button id="focus">E</button>
</body></html>''', 'page.css': '''
/* -moz-grab */
#linked { -moz-appearance: none; }
#linked::before { content: "-moz-grab"; }
#script { -moz-user-select: none; }
#available { display: inline-block; width: -moz-available; }
button:-moz-focusring, ::-moz-selection { color: rgb(1, 2, 3); }
@-moz-keyframes fade { from { opacity: 0; } }
@supports (-moz-appearance: none) { #focus { -moz-animation: fade 1s; } }
.-moz-none { color: rgb(4, 5, 6); }
'''})
        extension.startup()
        page = self.open_tab(f'chrome-extension://{extension.id}/page.html')
        self.assertEqual(page.eval(self.SUPPORTS), [True] * 15)
        self.assertEqual(page.eval(self.REFUSED), [False] * 5)
        self.assertEqual(page.eval(r'''(() => {
          const style = (id, pseudo) => getComputedStyle(document.getElementById(id), pseudo);
          const script = document.getElementById("script").style;
          script.cursor = "-moz-grabbing";
          script.setProperty("-moz-tab-size", "3");
          document.getElementById("variable").style.cssText = "color: -moz-fieldText";
          return [style("linked").appearance, style("inline").appearance,
                  style("linked", "::before").content, style("variable").backgroundColor,
                  style("attribute").cursor, style("script").userSelect, style("script").cursor,
                  script.getPropertyValue("-moz-tab-size"), style("available").width,
                  style("focus").animationName,
                  document.getElementById("variable").style.color,
                  [...document.styleSheets[0].cssRules].length,
                  document.styleSheets[0].cssRules[7].selectorText,
                  document.styleSheets[0].cssRules[document.styleSheets[0].insertRule(
                      "::-moz-selection { color: red }", 8)].selectorText];
        })()'''), ['none', 'none', '"-moz-grab"', 'rgb(240, 240, 240)', 'grab', 'none', 'grabbing',
                     '3', '300px', 'fade', 'fieldtext', 8, '.-moz-none', '::selection'])
        extension.unload()

    def test_injected_sheet(self):
        """A content script's sheet has the names, and the page's own hasn't."""
        extension = self.load_extension(
            manifest={'content_scripts': [{'matches': MATCHES, 'css': ['content.css'],
                                           'run_at': 'document_start'}]},
            files={'content.css': '#p { cursor: -moz-grab; } #box { cursor: -moz-zoom-in; }'})
        extension.startup()
        page = self.open_tab('http://example.com/page.html')
        self.assertEqual(page.eval(self.SUPPORTS), [False] * 15)
        # A page doesn't learn that an add-on is installed by taking its address.
        for scheme in ('chrome-extension', 'moz-extension'):
            self.assertEqual(page.eval(f'''(() => {{
              const base = document.head.appendChild(document.createElement("base"));
              base.href = "{scheme}://{extension.id}/";
              const probe = document.createElement("p");
              probe.style.cssText = "-moz-user-select: none";
              const found = [{self.SUPPORTS}.some(Boolean), probe.style.length];
              base.remove();
              return found;
            }})()'''), [False, 0])
        self.assertEqual(page.eval(r'''(() => {
          const sheet = document.head.appendChild(document.createElement("style"));
          sheet.textContent = "b { cursor: -moz-grab; -moz-user-select: none; }";
          const b = document.querySelector("b");
          b.style.cursor = "-moz-grab";
          return [...["#p", "#box"].map(name => getComputedStyle(document.querySelector(name)).cursor),
                  getComputedStyle(b).userSelect, b.style.cursor, sheet.sheet.cssRules[0].style.length];
        })()'''), ['grab', 'zoom-in', 'auto', '', 0])
        extension.unload()

    def test_content_script(self):
        '''What a content script puts in the page has the names too, and what
        the page does itself hasn't, in the same elements too.'''
        extension = self.load_extension(
            manifest={'content_scripts': [{'matches': MATCHES, 'js': ['content.js']}]},
            files={'content.js': r'''
const {style} = document.querySelector("#p");
const found = {};
found.supports = ''' + self.SUPPORTS + r''';
found.refused = ''' + self.REFUSED + r''';
style.MozUserSelect = "none";
found.camel = [style.userSelect, style.MozUserSelect, "MozUserSelect" in style, style["-moz-user-select"]];
style.MozUserSelect = "";
found.cleared = style.userSelect;
style.MozNothing = "1";
found.unknown = [style.MozNothing, "MozOsxFontSmoothing" in style];
style.setProperty("-moz-tab-size", "3");
found.set = [style.getPropertyValue("-moz-tab-size"), style.tabSize, style.removeProperty("-moz-tab-size"), style.tabSize];
style.cursor = "-moz-grab";
style.setProperty("width", "-moz-fit-content");
found.values = [style.cursor, style.width];
found.computed = getComputedStyle(document.querySelector("#p")).MozBoxSizing;
document.querySelector("#box").style.cssText = "-moz-user-select: none; cursor: -moz-zoom-in";
const add = fill => {
  const element = document.createElement("style");
  fill(element);
  document.head.append(element);
  return [...element.sheet.cssRules].map(rule => rule.style.length);
};
const css = "b { -moz-user-select: none; cursor: -moz-grab }";
found.sheets = {
  text: add(element => { element.textContent = css; }),
  html: add(element => { element.innerHTML = css; }),
  node: add(element => element.append(document.createTextNode(css))),
  string: add(element => element.append(css)),
  two: add(element => element.append("i { -moz-user-select: none }", css)),
};
document.querySelectorAll("style")[1].id = "scripted";
const inserted = document.head.appendChild(document.createElement("style"));
inserted.sheet.insertRule("i { -moz-user-select: none }");
found.sheets.rule = [inserted.sheet.cssRules[0].style.length];
const made = new CSSStyleSheet();
made.replaceSync(css);
found.sheets.replaced = [made.cssRules[0].style.length];
// The page's own <style>, to which the script adds.
document.querySelector("style").append("#p { -moz-user-select: none }");
// A clone is as its original, whose text may be the page's.
const clone = style => document.head.appendChild(style.cloneNode(true)).sheet;
found.sheets.cloned = [clone(document.querySelector("#scripted")).cssRules[0].style.length,
                       [...clone(document.querySelector("style")).cssRules].at(-1).style.length];
found.sheets.mixed = [[...document.querySelector("style").sheet.cssRules].at(-1).style.length];
inserted.id = "inserted";
made.replace(css).then(() => {
  found.sheets.late = [made.cssRules[0].style.length];
  browser.test.sendMessage("found", found);
});'''})
        extension.startup()
        page = self.open_tab('http://example.com/page.html')
        found = extension.await_message('found')
        self.assertEqual(found, {
            'supports': [True] * 15, 'refused': [False] * 5,
            'camel': ['none', 'none', True, 'none'], 'cleared': '', 'unknown': ['1', False],
            'set': ['3', '3', '3', ''], 'values': ['grab', 'fit-content'], 'computed': 'content-box',
            # Not translated, as in the page's <style>: 'two', texts added in one go.
            'sheets': {'text': [2], 'html': [2], 'node': [2], 'string': [2], 'two': [0, 0], 'rule': [1],
                       'replaced': [2], 'late': [2], 'mixed': [0], 'cloned': [2, 0]}})
        self.assertEqual(page.eval(self.SUPPORTS), [False] * 15)
        self.assertEqual(page.eval(r'''(() => {
          const {style} = document.querySelector("#p");
          const box = getComputedStyle(document.querySelector("#box"));
          const before = [box.userSelect, box.cursor, "MozUserSelect" in style, style.MozUserSelect === undefined];
          style.cssText = "-moz-user-select: none";
          const inserted = document.querySelector("#inserted");
          try { inserted.sheet.insertRule("u { -moz-user-select: none }"); } catch {}
          const rule = inserted.sheet.cssRules[0].style.length;
          // The page adds to what the script wrote.
          const written = [...document.querySelectorAll("style")].find(e => e.textContent.startsWith("b { -moz"));
          written.append("u { -moz-user-select: none }");
          return [...before, style.length, rule, [...written.sheet.cssRules].map(rule => rule.style.length)];
        })()'''), ['none', 'zoom-in', False, True, 0, 0, [0, 0]])
        self.browser.close_target(page)
        extension.unload()

    # What an SVG draws, and the colour of its middle in Firefox 162.
    PAINTS = {
        '<rect fill="context-fill"/>': '0,0,0,255',
        '<rect fill="context-fill #ff0000"/>': '255,0,0,255',
        '<rect fill="context-fill light-dark(red, blue)" fill-opacity="context-fill-opacity"/>': '255,0,0,255',
        '<rect fill="context-fill none"/>': '0,0,0,0',
        '<g fill="context-fill" color="#0a0b0c"><rect/><rect fill="context-stroke currentColor"/></g>': '10,11,12,255',
        '<style>rect { fill: context-fill rgb(1, 2, 3) }</style><rect/>': '1,2,3,255',
        '<rect fill="none" stroke="context-stroke" stroke-width="30"/>': '0,0,0,0',
        '<rect fill="none" stroke="context-fill red" stroke-width="30"/>': '255,0,0,255',
        '<defs><rect id="r" fill="context-fill"/></defs><use href="#r" fill="#00ff00"/>': '0,0,0,255',
        '''<marker id="m" markerWidth="40" markerHeight="40" refX="8" refY="8" markerUnits="userSpaceOnUse">
           <rect fill="context-stroke red"/></marker>
           <path d="M8 8 L9 9" stroke="#00f" stroke-width=".1" fill="none" marker-start="url(#m)"/>''': '0,0,255,255',
        '''<marker id="m" markerWidth="40" markerHeight="40" refX="8" refY="8" markerUnits="userSpaceOnUse"
                   fill="context-stroke"><rect/></marker>
           <path d="M8 8 L9 9" stroke="#00f" stroke-width=".1" fill="none" marker-start="url(#m)"/>''': '0,0,255,255',
    }
    PAINT = r'''async url => {
      const image = new Image();
      image.src = url;
      await image.decode();
      const context = new OffscreenCanvas(16, 16).getContext("2d");
      context.drawImage(image, 0, 0);
      return [...context.getImageData(8, 8, 1, 1).data].join();
    }'''

    def test_context_paint(self):
        """An icon's context-fill, in an add-on's file and in what its page
        makes. A web page's own images keep Chromium's rule."""
        images = ['''<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16">%s</svg>'''
                  % drawing.replace('<rect', '<rect width="16" height="16"') for drawing in self.PAINTS]
        names = [f'{number}.svg' for number in range(len(images))]
        extension = self.load_extension(
            manifest={'permissions': MATCHES, 'content_scripts': [{'matches': MATCHES, 'js': ['content.js']}]},
            files={**dict(zip(names, images)), 'page.html': '<!DOCTYPE html><meta charset="utf-8">',
                   'content.js': f'''(async () => {{
                     const found = [];
                     for (const name of {json.dumps(names)}) {{
                       found.push(await ({self.PAINT})(browser.runtime.getURL(name)));
                     }}
                     browser.test.sendMessage("found", found);
                   }})()'''})
        extension.startup()
        page = self.open_tab(f'chrome-extension://{extension.id}/page.html')
        data = 'text => "data:image/svg+xml," + encodeURIComponent(text)'

        def paint(page, urls):
            return page.eval(f'(async () => {{ const found = []; for (const url of {urls}) '
                             f'found.push(await ({self.PAINT})(url)); return found; }})()')
        expected = list(self.PAINTS.values())
        self.assertEqual(paint(page, json.dumps(names)), expected)
        self.assertEqual(paint(page, f'{json.dumps(images)}.map({data})'), expected)
        self.assertEqual(page.eval('''(() => {
          document.body.innerHTML = '<svg><rect fill="context-fill red"/><rect fill="context-fill"/></svg>';
          return [...document.querySelectorAll("rect")].map(rect => getComputedStyle(rect).fill);
        })()'''), ['rgb(255, 0, 0)', 'rgb(0, 0, 0)'])
        web = self.open_tab('http://example.com/page.html')
        self.assertEqual(extension.await_message('found'), expected)
        self.assertEqual(paint(web, f'{json.dumps(images[:2])}.map({data})'), ['0,0,0,0', '0,0,0,255'])
        self.assertFalse(web.eval('CSS.supports("fill", "context-fill red")'))
        extension.unload()

    def test_document_rule(self):
        """@-moz-document url-prefix(), which sheets use to address Firefox. In
        an author's sheet Firefox takes no other condition."""
        css = '''
            #p { display: block; @-moz-document url-prefix() { width: 11px } }
            @-MOZ-DOCUMENT/* Firefox */
                URL-prefix("" ) /* only */ { #p { height: 12px } @media print { #p { width: 13px } } }
            @-moz-document url-prefix("http") { #p { width: 14px } }
            @-moz-document url-prefix(), domain(example.com) { #p { width: 15px } }
            @-moz-document url-prefix( ) { #p { width: 16px } }
            @-moz-documenturl-prefix() { #p { width: 17px } }
            #p { margin-left: 18px }'''
        extension = self.load_extension(
            manifest={'content_scripts': [{'matches': MATCHES, 'css': ['content.css'], 'js': ['content.js'],
                                           'run_at': 'document_start'}]},
            files={'content.css': css,
                   'content.js': '''document.documentElement.appendChild(document.createElement("style")).textContent =
                       "@-moz-document url-prefix() { #p { cursor: -moz-grab } }";''',
                   'page.html': '<!DOCTYPE html><link rel="stylesheet" href="content.css"><p id="p">'})
        extension.startup()
        style = '''(() => {
          const {width, height, marginLeft, cursor} = getComputedStyle(document.getElementById("p"));
          return [width, height, marginLeft, cursor];
        })()'''
        page = self.open_tab(f'chrome-extension://{extension.id}/page.html')
        self.assertEqual(page.eval(style), ['11px', '12px', '18px', 'auto'])
        page = self.open_tab('http://example.com/page.html')
        self.assertEqual(page.eval(style), ['11px', '12px', '18px', 'grab'])
        # The page's own sheet stays as it is.
        page.eval('''document.head.appendChild(document.createElement("style")).textContent =
            "@-moz-document url-prefix() { #p { margin-left: 19px !important } }"''')
        self.assertEqual(page.eval(style)[2], '18px')
        extension.unload()


class ApiTest(GeckoTest):

    def background(self, script, permissions, files=None, **manifest):
        """What the function `script` returns in the add-on's background page."""
        extension = self.load_extension(
            manifest={'permissions': permissions, **manifest},
            background=f'''(async () => {{
              browser.test.sendMessage("result", await ({script})());
            }})()''', files=files or {})
        extension.startup()
        result = extension.await_message('result')
        extension.unload()
        return result

    CLIPBOARD = r'''async () => {
      const tried = async f => { try { return await f(); } catch (e) { return e.name; } };
      const image = new Blob([Uint8Array.from(atob("%s"), c => c.charCodeAt(0))],
                             {type: "image/png"});
      return [
        document.hasFocus(),
        await tried(() => navigator.clipboard.writeText("from the background")),
        await tried(() => navigator.clipboard.readText()),
        await tried(() => navigator.clipboard.write([new ClipboardItem({"image/png": image})])),
        await tried(async () => (await navigator.clipboard.read())[0].types),
      ];
    }''' % base64.b64encode(png(2)).decode()

    def test_clipboard_without_focus(self):
        page = self.open_tab('http://example.com/page.html')
        self.assertEqual(
            self.background(self.CLIPBOARD, ['clipboardRead', 'clipboardWrite']),
            [False, None, 'from the background', None, ['image/png']])
        self.assertEqual(
            self.background(self.CLIPBOARD, ['clipboardWrite']),
            [False, None, 'NotAllowedError', None, 'NotAllowedError'])
        self.assertEqual(self.background(self.CLIPBOARD, []), [False] + ['NotAllowedError'] * 4)
        self.browser.close_target(page)

    def test_rules_before_the_page_s_first_script(self):
        """NoScript's way to a page's rules (dubna#525): a synchronous request at
        document_start, which the background answers with a redirect to data:."""
        self.server.routes['/first.html'] = (
            200, HTML,
            b'<!DOCTYPE html><script>document.title = `${document.documentElement.dataset.rules}`;</script>')
        extension = self.load_extension(
            manifest={'permissions': ['webRequest', 'webRequestBlocking', '<all_urls>'],
                      'content_scripts': [{'matches': MATCHES, 'js': ['content.js'],
                                           'run_at': 'document_start'}]},
            background=JS(r'''() => {
              const asked = new Map();
              const question = id => {
                if (!asked.has(id)) {
                  asked.set(id, Promise.withResolvers());
                }
                return asked.get(id);
              };
              browser.runtime.onMessage.addListener(({id, url}) => {
                setTimeout(() => question(id).resolve({rules: url.split("?")[1]}), 20);
              });
              browser.webRequest.onBeforeRequest.addListener(async ({url}) => {
                const rules = await question(new URL(url).searchParams.get("id")).promise;
                return {redirectUrl: `data:application/json,${encodeURIComponent(JSON.stringify(rules))}`};
              }, {urls: ["https://[ff00::]/*"], types: ["xmlhttprequest"]}, ["blocking"]);
            }'''),
            files={'content.js': r'''(() => {
              const id = crypto.getRandomValues(new Uint32Array(1))[0];
              browser.runtime.sendMessage({id: `${id}`, url: location.href});
              const request = new XMLHttpRequest();
              request.open("GET", `https://[ff00::]/rules.json?id=${id}`, false);
              request.send();
              document.documentElement.dataset.rules = JSON.parse(request.responseText).rules;
            })()'''})
        extension.startup()
        titles = []
        for i in range(20):
            page = self.open_tab(f'http://example.com/first.html?{i}')
            titles.append(page.eval('document.title'))
            self.browser.close_target(page)
        self.assertEqual(titles, [str(i) for i in range(20)])
        extension.unload()

    def test_window_chrome_for_gnome_shell(self):
        """GNOME Shell integration gives its site chrome.runtime.sendMessage()
        only if window.chrome is undefined (dubna#532)."""
        add_on = {
            'manifest': {'permissions': ['storage'],
                         'browser_specific_settings': {'gecko': {'id': 'chrome-gnome-shell@gnome.org'}},
                         'content_scripts': [{'matches': MATCHES, 'js': ['bridge.js', 'content.js']}]},
            'background': """
              browser.runtime.onMessage.addListener(async message => `got ${message}`);""",
            'files': {
                'bridge.js': """
                  if (!window.chrome) {
                    window.wrappedJSObject.chrome = cloneInto({
                      send: message => chrome.runtime.sendMessage(message).then(
                        answer => window.postMessage(answer, "*")),
                    }, window, {cloneFunctions: true});
                  }""",
                'content.js': """
                  browser.test.sendMessage("result", [
                    typeof window.chrome, typeof window.browser, chrome === browser,
                    typeof chrome.storage.local.get]);"""}}
        extension = self.load_extension(**add_on)
        extension.startup()
        page = self.open_tab('http://example.com/page.html')
        self.assertEqual(extension.await_message('result'),
                         ['undefined', 'undefined', True, 'function'])
        self.assertEqual(page.eval("""new Promise(resolve => {
          addEventListener("message", event => resolve(event.data));
          chrome.send("this");
        })"""), 'got this')
        self.browser.close_target(page)
        extension.unload()

    def test_own_files_in_web_request(self):
        """NoScript answers no request before its own scripts have loaded
        (dubna#525): <all_urls> has no extension's files, and only a filter
        with the add-on's own address does."""
        extension = self.load_extension(
            manifest={'permissions': ['webRequest', 'webRequestBlocking', '<all_urls>']},
            files={'own.js': 'globalThis.loaded = true;'},
            background=JS(r'''async () => {
              const seen = [];
              browser.webRequest.onBeforeRequest.addListener(
                () => new Promise(() => {}), {urls: ["<all_urls>"]}, ["blocking"]);
              browser.webRequest.onBeforeRequest.addListener(
                ({url}) => { seen.push(url === browser.runtime.getURL("own.js")); },
                {urls: [browser.runtime.getURL("*")]}, ["blocking"]);
              // The browser may take the listener later than the first request.
              while (!seen.length) {
                await fetch("own.js");
              }
              seen.length = 0;
              const script = document.createElement("script");
              script.src = "own.js";
              await new Promise(resolve => {
                script.onload = resolve;
                document.head.append(script);
              });
              const text = await (await fetch("own.js")).text();
              browser.test.sendMessage("result", [loaded, text.length > 0, seen]);
            }'''))
        extension.startup()
        self.assertEqual(extension.await_message('result'), [True, True, [True, True]])
        extension.unload()

    def test_link_handlers(self):
        """A link of a web page opens the add-on's handler, which no page may
        open itself. The scheme may have digits, or be gopher: (dubna#546). One
        handler that the browser can't have doesn't keep the add-on from
        loading, and its page's address can be translated."""
        extension = self.load_extension(
            manifest={'default_locale': 'en',
                      'protocol_handlers': [
                          {'protocol': 'ext+made', 'name': 'made', 'uriTemplate': '__MSG_page__?url=%s'},
                          {'protocol': 'gopher', 'name': 'gopher', 'uriTemplate': 'handler.html?url=%s'},
                          {'protocol': 'web+made-2', 'name': 'digit', 'uriTemplate': 'handler.html?url=%s'},
                          {'protocol': 'ext+none', 'name': 'none', 'uriTemplate': 'handler.html'}]},
            files={'_locales/en/messages.json': '{"page": {"message": "handler.html"}}',
                   'handler.html': '<!DOCTYPE html><script src="handler.js"></script>',
                   'handler.js': 'browser.test.sendMessage("handled", location.search);'})
        extension.startup()
        address = f'chrome-extension://{extension.id}/handler.html?url=x'
        page = self.open_tab('http://example.com/page.html')
        page.eval(f'location.href = {json.dumps(address)}')
        wait_for(lambda: 'ERR_BLOCKED_BY_CLIENT' in page.eval('document.body?.innerText ?? ""'),
                 what='the handler to be refused to the page')
        self.browser.close_target(page)

        for link, query in (('ext+made:thing', '?url=ext%2Bmade%3Athing'),
                            ('gopher://example.com/1/menu', '?url=gopher%3A%2F%2Fexample.com%2F1%2Fmenu'),
                            ('web+made-2:thing', '?url=web%2Bmade-2%3Athing')):
            page = self.open_tab('http://example.com/page.html')
            page.eval(f'location.href = {json.dumps(link)}')
            self.allow_until_message(extension, 'handled')
            self.assertEqual(extension.await_message('handled'), query)
            self.browser.close_target(page)
        extension.unload()

    def test_storage_sync_writes(self):
        self.assertEqual(self.background(r'''async () => {
          for (let i = 0; i < 300; i++) {
            await browser.storage.sync.set({i});
          }
          return browser.storage.sync.get();
        }''', ['storage']), {'i': 299})

    def test_commands_of_the_manifest_alone(self):
        """FoxReplace has a toolbar button, and looks up each command that it gets."""
        self.assertEqual(self.background("""async () =>
          (await browser.commands.getAll()).map(c => c.name)""", [], browser_action={},
            commands={'replace': {'suggested_key': {'default': 'Alt+Shift+9'}}}), ['replace'])

    def test_addresses_in_the_manifest(self):
        """Simple Tab Groups and Multithreaded Download Manager look for their
        background page by its address in getManifest(), and others inject the
        files of their content scripts by it."""
        page = self.open_tab('http://example.com/')
        files = {'cs.js': 'document.documentElement.dataset.ran = "yes";', 'cs.css': '',
                 'popup.html': '', 'icon.svg': '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16"/>'}
        result = self.background("""async () => {
          const m = browser.runtime.getManifest();
          const short = a => a.replace(browser.runtime.getURL(""), "<own>/");
          const [tab] = await browser.tabs.query({url: "http://example.com/*"});
          const ran = async () => (await browser.tabs.executeScript(tab.id, {
            code: "var was = document.documentElement.dataset.ran; "
              + "delete document.documentElement.dataset.ran; was"}))[0];
          const js = m.content_scripts[0].js.at(-1);  // The first is browser.test's.
          await ran();
          await browser.tabs.executeScript(tab.id, {file: js});
          const both = [await ran()];
          await browser.scripting.executeScript({target: {tabId: tab.id}, files: [js]});
          both.push(await ran());
          await browser.browserAction.setIcon({path: m.icons});
          await browser.browserAction.setPopup({popup: m.browser_action.default_popup});
          return {
            background: m.background.scripts.every(s => s.startsWith(location.origin)),
            js: short(js), css: short(m.content_scripts[0].css[0]), icon: short(m.icons[16]),
            popup: short(m.browser_action.default_popup), default_icon: short(m.browser_action.default_icon[16]),
            sidebar: short(m.sidebar_action.default_panel), options: short(m.options_ui.page),
            accessible: m.web_accessible_resources, again: short(browser.runtime.getURL(m.icons[16])),
            set: short(await browser.browserAction.getPopup({})), ran: both};
        }""", ['<all_urls>', 'tabs', 'scripting'], files=files, icons={'16': 'icon.svg'},
            browser_action={'default_popup': 'popup.html#a', 'default_icon': {'16': '/icon.svg'}},
            sidebar_action={'default_panel': 'popup.html', 'open_at_install': False},
            options_ui={'page': 'popup.html'}, web_accessible_resources=['cs.js'],
            content_scripts=[{'matches': ['http://example.com/*'], 'js': ['cs.js'], 'css': ['cs.css']}])
        self.browser.close_target(page)
        self.assertEqual(result, {
            'background': True, 'js': '<own>/cs.js', 'css': '<own>/cs.css', 'icon': '<own>/icon.svg',
            'popup': '<own>/popup.html#a', 'default_icon': '<own>/icon.svg', 'sidebar': '<own>/popup.html',
            'options': '<own>/popup.html', 'accessible': ['cs.js'], 'again': '<own>/icon.svg',
            'set': '<own>/popup.html#a', 'ran': ['yes', 'yes']})

    def test_badge_colours(self):
        """Simple Tab Groups gives its button's badge a transparent colour."""
        result = self.background("""async () => {
          const found = {};
          for (const color of ["transparent", "red", "#f008", "rgba(1, 2, 3, .5)", "rgb(1 2 3)",
                               "hsl(120 100% 50%)", "Red ", "oklch(50% 0.1 20)", "ButtonText", "", "nope"]) {
            await browser.browserAction.setBadgeTextColor({color}).catch(() => {});
            found[color] = await browser.browserAction.setBadgeBackgroundColor({color}).then(
              () => browser.browserAction.getBadgeBackgroundColor({}), e => e.message);
          }
          return found;
        }""", [], browser_action={})
        self.assertEqual(result, {
            'transparent': [0, 0, 0, 0], 'red': [255, 0, 0, 255], '#f008': [255, 0, 0, 136],
            'rgba(1, 2, 3, .5)': [1, 2, 3, 128], 'rgb(1 2 3)': [1, 2, 3, 255],
            'hsl(120 100% 50%)': [0, 255, 0, 255], 'Red ': [255, 0, 0, 255],
            'oklch(50% 0.1 20)': [148, 74, 75, 255],
            **{c: f'Invalid badge background color: "{c}"' for c in ('ButtonText', '', 'nope')}})

    def test_transparent_badge(self):
        """A transparent colour hides the badge's text, or its background and
        the gap around it, on the button."""
        icon = (0, 0, 255)
        extension = self.load_extension(
            manifest={'browser_action': {'default_area': 'navbar'}, 'icons': {'32': 'icon.png'}},
            files={'icon.png': png(32, bytes((*icon, 255)))},
            background=JS("""() => {
              browser.test.onMessage.addListener(async (background, text) => {
                await browser.browserAction.setBadgeText({text: "88"});
                await browser.browserAction.setBadgeBackgroundColor({color: background});
                await browser.browserAction.setBadgeTextColor({color: text});
                browser.test.sendMessage("set");
              });
            }"""))
        extension.startup()

        def button(background, text):
            extension.send_message(background, text)
            extension.await_message('set')
            return head.action_button_state(self, {'icon.png': icon})

        red = (255, 0, 0)
        wait_for(lambda: button('red', 'lime')['badge_background'] == red, what='the red badge')
        self.assertNotEqual(button('red', 'lime')['badge_text_color'], red)
        hidden = button('red', 'transparent')
        self.assertEqual(hidden['badge_background'], red)
        # The text is there with the least alpha: 1 of 255.
        self.assertGreaterEqual(hidden['badge_text_color'], (254, 0, 0))
        wait_for(lambda: not button('transparent', 'lime')['badge'], what='no background')
        left, top = (head.action_button(self).bounds[side] for side in 'xy')
        pixels = head.screen_pixels(self, left, top, 28, 28)
        self.assertEqual(pixels[13][20], icon)
        self.assertTrue(any(g > 200 and r < 100 and b < 100 for row in pixels for r, g, b in row),
                        'the text shows')
        extension.unload()

    def test_answers_without_functions(self):
        """Group Speed Dial answers its content script with objects that have functions."""
        extension = self.load_extension(
            manifest={'content_scripts': [{'matches': ['http://example.com/*'], 'js': ['cs.js']}]},
            background="""
              const ring = {a: 1, f() {}};
              ring.self = ring;
              const answers = {
                nested: () => ({a: {g() {}, n: 1}, n: 2}),
                list: () => [1, () => 2, 3],
                accessor: () => ({get x() { return 5; }, f() {}, y: 1}),
                map: () => ({m: new Map([["a", {f() {}, n: 1}]])}),
                instance: () => Object.assign(new (class { x = 1; })(), {f: () => 1}),
                proxy: () => ({p: new Proxy({a: 1}, {}), n: 1}),
                ring: () => ring,
                typed: () => ({bytes: new Uint8Array([1, 2]), f() {}}),
                function: () => () => 1,
                symbol: () => ({s: Symbol("a"), n: 1}),
                element: () => ({e: document.createElement("p"), n: 1}),
              };
              addEventListener("unhandledrejection", e => browser.test.fail(`${e.reason}`));
              browser.runtime.onMessage.addListener(async name => name ? answers[name]() : Object.keys(answers));""",
            files={'cs.js': """(async () => {
              const describe = v => {
                if (v instanceof Map) return {map: [...v].map(([k, e]) => [k, describe(e)])};
                if (v instanceof Uint8Array) return {bytes: [...v]};
                if (Array.isArray(v)) return {length: v.length, ...v};
                if (v?.self) return v.self === v ? {...v, self: "itself"} : "another";
                return v && typeof v == "object"
                  ? Object.fromEntries(Object.entries(v).map(([k, e]) => [k, describe(e)])) : v;
              };
              const found = {};
              for (const name of await browser.runtime.sendMessage("")) {
                found[name] = await browser.runtime.sendMessage(name).then(describe, e => e.message);
              }
              browser.test.sendMessage("result", found);
            })()"""})
        extension.startup()
        page = self.open_tab('http://example.com/')
        nobody = 'Could not establish connection. Receiving end does not exist.'
        self.assertEqual(extension.await_message('result'), {
            'nested': {'a': {'n': 1}, 'n': 2}, 'list': {'length': 3, '0': 1, '2': 3}, 'accessor': {'y': 1},
            'map': {'m': {'map': [['a', {'n': 1}]]}}, 'instance': {'x': 1}, 'proxy': {'n': 1},
            'ring': {'a': 1, 'self': 'itself'}, 'typed': {'bytes': {'bytes': [1, 2]}},
            'function': nobody, 'symbol': nobody, 'element': nobody})
        self.browser.close_target(page)
        extension.unload()

    def test_script_results_are_clones(self):
        """SoundFixer's popup gets a Map from each frame."""
        page = self.open_tab('http://example.com/')
        script = """(() => ({
          map: new Map([["a", {n: 1}]]), date: new Date(5), list: [undefined, NaN, 3n],
          bytes: new Uint8Array([1, 2]), own: {"dubna-structured-clone": "AAAA"}}))()"""
        check = """r => [
          r.map instanceof Map && r.map.get("a").n, r.date instanceof Date && r.date.getTime(),
          r.list[0] === undefined, Number.isNaN(r.list[1]), r.list[2] === 3n,
          r.bytes instanceof Uint8Array && r.bytes[1], r.own["dubna-structured-clone"]]"""
        results = self.background("""async () => {
          const check = %s;
          const [tab] = await browser.tabs.query({url: "http://example.com/*"});
          const run = code => browser.tabs.executeScript(tab.id, {code});
          const [result] = await run(%s);
          const [list] = await run("[1, [2]]");
          const [text] = await run("'text'");
          const [{result: injected}] = await browser.scripting.executeScript(
            {target: {tabId: tab.id}, func: () => new Map([["b", 2]])});
          return [check(result), list, text, injected instanceof Map && injected.get("b")];
        }""" % (check, json.dumps(script)), ['<all_urls>', 'tabs', 'scripting'])
        self.assertEqual(results, [[1, 5, True, True, True, 2, 'AAAA'], [1, [2]], 'text', 2])
        self.browser.close_target(page)

    def test_tab_icon(self):
        extension = self.load_extension(
            manifest={'permissions': ['tabs']},
            background=JS(r'''() => {
              browser.tabs.onUpdated.addListener((id, {favIconUrl}) => {
                if (favIconUrl) {
                  browser.test.sendMessage("icon", [id, favIconUrl]);
                }
              });
              browser.test.onMessage.addListener(async id => {
                const image = new Image();
                image.src = (await browser.tabs.get(id)).favIconUrl;
                await image.decode();
                browser.test.sendMessage("tab", [image.src, image.width]);
              });
            }'''))
        extension.startup()
        page = self.open_tab('http://example.com/page.html')
        tab, icon = extension.await_message('icon')
        self.assertTrue(icon.startswith('data:image/png;base64,'), icon[:80])
        extension.send_message(tab)
        src, width = extension.await_message('tab')
        self.assertEqual(src, icon)
        self.assertGreaterEqual(width, 16)

        # Another picture behind the same address.
        self.server.routes['/icon.png'] = (200, {'Content-Type': 'image/png'}, png(32, b'\0\0\xff\xff'))
        page.eval("location.reload()")
        # First the icon that the browser kept, then the new one.
        while extension.await_message('icon') == [tab, icon]:
            pass
        extension.unload()
        self.browser.close_target(page)

    def test_new_tab_address(self):
        """One address in every API, so that an add-on can compare them."""
        result = self.background(r'''async () => {
          const seen = {};
          const load = new Promise(resolve => {
            browser.webNavigation.onCompleted.addListener(({tabId, url, frameId}) => {
              if (!frameId) {
                resolve([tabId, url]);
              }
            });
          });
          const {id} = await browser.tabs.create({});
          const [loaded, address] = await load;
          const tab = await browser.tabs.get(id);
          const [frame] = await browser.webNavigation.getAllFrames({tabId: id});
          const refused = await browser.tabs.update(id, {url: "about:newtab"}).then(
            () => null, error => error.message);
          await browser.tabs.remove(id);
          return [loaded === id, address, tab.url, frame.url, refused];
        }''', ['tabs', 'webNavigation'])
        self.assertEqual(result, [True, 'about:newtab', 'about:newtab', 'about:newtab',
                                  'Illegal URL: about:newtab'])


if __name__ == '__main__':
    unittest.main()
