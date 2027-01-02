"""The global of a Firefox add-on's content scripts and user scripts, and what of
`window` is the page's (dubna#534, `firefox_script_global.h`).

`PROBES` are what Firefox 162 gives for the same page and script. The hostile
page is test_firefox_page_objects.py's: it keeps all that it can get hold of, and
each test looks for an object of the script's world in that. The two .crx
versions and websites are in test_script_globals_elsewhere.py.
"""

import json
import unittest

from extension_test_utils import JS, FirefoxTest
from firefox.head_userScripts import grant_user_scripts
from harness import wait_for
from test_firefox_page_objects import CONTENT, HTML, MATCHES, PageObjectsCase

PAGE = (200, HTML, b"""<!DOCTYPE html><title>page</title><script>var pageVariable = 'page';</script>
<div id="test">x</div><form name="namedForm"></form>
<iframe name="namedFrame" src="/frame"></iframe><iframe id="idFrame"></iframe>""")
FRAME = (200, HTML, b'<!DOCTYPE html><title>frame</title>f<script>var inFrame = 1;</script>')

# An expression of the content script, and what it is in Firefox.
PROBES = {
    # Two objects, and what is on which.
    'window === globalThis': False,
    'window === self && window === frames && window === top && window === parent': True,
    'window === window.window && window === globalThis.window': True,
    'window === document.defaultView': True,
    'this === globalThis && (function() { return this; })() === globalThis': True,
    '(0, eval)("this") === globalThis && Function("return this")() === globalThis': True,
    'typeof window.declaredVar + typeof window.declaredLet + typeof window.declaredFunction': 'undefined' * 3,
    'typeof globalThis.declaredVar': 'number',
    'typeof onWindow + Object.hasOwn(globalThis, "onWindow")': 'stringfalse',
    'typeof window.sloppy + typeof window.onGlobalThis': 'undefined' * 2,
    'Object.hasOwn(window, "URL")': True,
    '["URL", "document", "setTimeout", "addEventListener"].filter(name => Object.hasOwn(globalThis, name)).length': 0,
    'globalThis.URL === window.URL && globalThis.document === document': True,
    'String(globalThis) + String(window)': '[object Window]' * 2,
    '[window.browser, window.chrome, window.cloneInto, window.content, window.globalThis].filter(Boolean).length': 0,
    'typeof browser + typeof chrome + typeof cloneInto': 'objectobjectfunction',
    'console === window.console && Object.hasOwn(window, "console")': True,
    'Object.hasOwn(globalThis, "console") + (typeof window.console.log)': 'falsefunction',
    'typeof window.NaN + window.Infinity': 'numberInfinity',
    'typeof window.parseInt + typeof window.encodeURI + typeof window.globalThis': 'undefined' * 3,
    # window.eval and window.Function.
    'window.eval === eval': False,
    'eval === globalThis.eval && window.eval === window.eval': True,
    'eval("typeof declaredLet")': 'number',
    'window.eval("typeof declaredVar")': 'undefined',
    'window.eval("1 + 2") + window.eval(5)': 8,
    'window.eval("pageVariable") + new window.Function("return pageVariable")()': 'pagepage',
    'window.Function("a", "b", "return a + b")(1, 2)': 3,
    'window.eval("var evaluated = 5; evaluated")': 5,
    'typeof window.evaluated + typeof window.wrappedJSObject.evaluated': 'undefinednumber',
    'window.eval("let scoped = 5; scoped") + window.eval("let scoped = 6; scoped")': 11,
    'window.eval("document.body") === document.body': True,
    'window.eval("window") === window && window.eval("this") === window': True,
    'window.eval("(function(a) { return a + 1; })")(4)': 5,
    'typeof window.eval("(function(a) { return typeof a; })")({})': 'string',
    'window.eval("({a: {b: 1}})").a.b + window.eval("[1, 2, 3]").length': 4,
    'JSON.stringify(window.eval("({a: [1]})"))': '{"a":[1]}',
    'window.eval.name + window.eval.length': 'eval1',
    'thrown(() => window.eval("throw new TypeError(\'x\')"))': 'TypeError: x false',
    'thrown(() => window.eval("throw 7"))': '7 false',
    'thrown(() => window.eval("nope nope")).split(":")[0]': 'SyntaxError',
    'thrown(() => window.eval("(function(a) { return a.b; })")({b: 1}))':
        'Error: Permission denied to access property "b" false',
    # window.Object and what is an instance of which.
    'window.Object === Object': False,
    'window.Object.name': 'Object',
    'own instanceof window.Object': False,
    '[document, new Blob([]), new URL("http://a/"), window].filter(each => each instanceof Object).length': 0,
    '[document, new Blob([]), new URL("http://a/"), window].filter(each => each instanceof window.Object).length': 4,
    'window.eval("({})") instanceof Object': False,
    'window.eval("({})") instanceof window.Object': True,
    'new window.Object() instanceof Object': False,
    'new window.Object() instanceof window.Object': True,
    'window.Object.keys({a: 1}).join() + window.Object.keys(window.eval("({b: 1})")).join()': 'ab',
    'new (class extends Object {})() instanceof Object': True,
    '[] instanceof Object && Object.prototype.hasOwnProperty.call(own, "a")': True,
    '(() => {}) instanceof Function': True,
    '(() => {}) instanceof window.Function': False,
    'fetch("/") instanceof Promise': True,
    'Object.getPrototypeOf(EventTarget.prototype) === Object.prototype': True,
    # A target that the page has nothing for here.
    '(() => { const target = new AbortController(); exportFunction(() => 1, target, {defineAs: "f"}); '
    'createObjectIn(target, {defineAs: "o"}); return target instanceof AbortController; })()': True,
    # Clones.
    'structuredClone({a: 1}) instanceof Object': True,
    'structuredClone(new Blob([])) instanceof Object': False,
    'window.structuredClone({a: 1}) instanceof Object': False,
    'window.structuredClone({a: 1}) instanceof window.Object': True,
    'cloneInto({a: 1}, globalThis) instanceof Object && cloneInto({a: 1}, {}) instanceof Object': True,
    'cloneInto({a: 1}, window) instanceof window.Object && cloneInto({a: 1}, document) instanceof window.Object': True,
    'cloneInto(new Blob([]), globalThis) instanceof Object': True,
    # The page's named elements and frames.
    'typeof test + typeof window.test + typeof namedFrame + typeof window.namedFrame + typeof idFrame': 'undefined' * 5,
    '"test" in window': False,
    'typeof window.wrappedJSObject.test': 'object',
    # Firefox has the first too.
    'typeof document.namedForm + typeof document.forms.namedForm': 'undefinedobject',
    'typeof window[0] + typeof globalThis[0] + window.length': 'objectobject2',
    # Frames.
    'frame.contentWindow === window[0] && frame.contentWindow.parent === window': True,
    'frame.contentWindow.window === frame.contentWindow': True,
    'frame.contentWindow.top === window && frame.contentWindow.parent.frames[0] === frame.contentWindow': True,
    'frame.contentDocument.defaultView === frame.contentWindow': True,
    'frame.contentWindow.eval === window.eval': False,
    'frame.contentWindow.eval("document.title") + frame.contentWindow.eval("typeof inFrame")': 'framenumber',
    'frame.contentWindow.Function("return typeof inFrame")() + Function.name + eval.name': 'numberFunctioneval',
    'typeof frame.contentWindow.eval("p => p.append")(frame.contentWindow.Element.prototype)': 'function',
    # Firefox has that of the frame's page here. This is the script's own in the frame.
    'frame.contentDocument instanceof frame.contentWindow.Object': False,
    'frame.contentDocument.body instanceof HTMLElement': False,
    'frame.contentWindow.addEventListener === addEventListener': False,
    # Functions that take a window, or are called on one.
    '[undefined, window, globalThis].map(each => getComputedStyle.call(each, document.body).display).join()':
        'block,block,block',
    'thrown(() => getComputedStyle.call({}, document.body)).split(":")[0]': 'TypeError',
    'new MouseEvent("x", {view: window}).view === window': True,
    # Writes, last.
    '(window.name = "nm", name)': 'nm',
    '(name = "nn", window.name)': 'nn',
    '(window.onhashchange = () => {}, typeof onhashchange)': 'function',
    '(onhashchange = null, window.onhashchange)': None,
    '(window.setTimeout = 5, typeof setTimeout + typeof window.setTimeout)': 'numbernumber',
    '(window.Object = 5, typeof Object + typeof window.Object + typeof globalThis.Object)': 'functionnumberfunction',
    'delete window.onWindow && typeof onWindow': 'undefined',
    # Strict code declares nothing by writing to what the window has.
    '(() => { "use strict"; URL = window.URL || 1; return URL === window.URL && Object.hasOwn(globalThis, "URL"); })()':
        True,
    '(() => { "use strict"; for (const each of [3, 4, 5]) fetch = each; return fetch + typeof window.fetch; })()':
        '5function',
    '(() => { "use strict"; console = {log: 1}; return console.log + typeof window.console.log; })()': '1function',
    'thrown(() => { "use strict"; neverDeclared = 5; }).split(":")[0] + typeof neverDeclared':
        'ReferenceErrorundefined',
    'thrown(() => { "use strict"; test = 5; }).split(":")[0]': 'ReferenceError',
}
PROBE = '''
var declaredVar = 1; let declaredLet = 2; function declaredFunction() {}
window.onWindow = 'w'; sloppy = 's'; globalThis.onGlobalThis = 'g';
const own = {a: 1};
const frame = document.querySelector('iframe');
const thrown = f => {
  try {
    return `nothing: ${f()}`;
  } catch (error) {
    return `${error} ${error instanceof TypeError || error instanceof Error}`;
  }
};
(async () => {
  const results = {};
  while (!frame.contentDocument?.title) {
    await new Promise(resolve => setTimeout(resolve, 10));
  }
  %s
  const later = (name, start) => new Promise(resolve => start(function(...args) {
    results[name] = [this === window, this === globalThis, ...args.map(arg => arg === window ||
        arg?.target === window && arg.currentTarget === window || arg?.source === window)];
    resolve();
  }));
  await later('listener', listener => { addEventListener('x', listener); dispatchEvent(new Event('x')); });
  await later('message', listener => { window.onmessage = listener; postMessage(1, '*'); });
  await later('frame', requestAnimationFrame);
  await later('page listener', listener => {
    addEventListener('y', listener);
    window.eval('dispatchEvent(new Event("y"))');
  });
  document.documentElement.setAttribute('results', JSON.stringify(results));
})();
'''
LATER = {'listener': [True, False, True], 'message': [True, False, True], 'page listener': [True, False, True]}


class ScriptGlobalTest(FirefoxTest):
    maxDiff = None
    hosts = ('example.com',)
    routes = {'/page': PAGE, '/frame': FRAME}

    def results(self, extension):
        page = self.open_tab('http://example.com/page')
        try:
            found = json.loads(wait_for(
                lambda: page.eval('document.documentElement.getAttribute("results")'), what='the script'))
            self.assertEqual({name: found.pop(name) for name in LATER}, LATER)
            # Firefox calls it on the script's global.
            self.assertEqual(found.pop('frame')[:2], [False, True])
            return found
        finally:
            self.browser.close_target(page)
            extension.unload()

    def probe(self, probes):
        """A script that looks at each of `probes`. They run without eval(),
        which Manifest V3 doesn't let a script use."""
        return PROBE % '\n'.join(
            f'try {{ results[{json.dumps(name)}] = {name}; }} '
            f'catch (error) {{ results[{json.dumps(name)}] = `threw ${{error}}`; }}' for name in probes)

    def test_content_script(self):
        extension = self.load_extension(
            manifest={'permissions': MATCHES,
                      'content_scripts': [{'matches': ['http://example.com/page'], 'js': ['content.js']}]},
            files={'content.js': self.probe(PROBES)})
        extension.startup()
        self.assertEqual(self.results(extension), PROBES)

    def test_manifest_v3_content_script(self):
        """Without an eval of its own."""
        extension = self.load_extension(
            manifest={'manifest_version': 3, 'host_permissions': MATCHES,
                      'content_scripts': [{'matches': ['http://example.com/page'], 'js': ['content.js']}]},
            files={'content.js': self.probe(PROBES)})
        extension.startup()
        found = self.results(extension)
        different = {name for name in PROBES if found[name] != PROBES[name]}
        self.assertEqual({name: found[name] for name in different if not str(found[name]).startswith('threw EvalError')}, {})
        # Those that call the script's own eval or Function.
        self.assertLessEqual(different, {
            '(0, eval)("this") === globalThis && Function("return this")() === globalThis',
            'eval("typeof declaredLet")'})

    def test_later_scripts_shadow_the_window(self):
        """What an add-on's later script declares replaces the window's in the
        functions of its earlier scripts, however often they ran."""
        extension = self.load_extension(
            manifest={'content_scripts': [{'matches': ['http://example.com/page'],
                                           'js': ['first.js', 'second.js', 'third.js']}]},
            files={'first.js': """
function read() { return [self, frames, parent, top === window].map(each =>
  each === window ? "window" : each === globalThis ? "global" : each); }
const found = [];
for (let i = 0; i < 20000; i++) found[0] = read();""",
                   'second.js': 'var self = this; let frames = 5; found.push(read());',
                   'third.js': """Object.defineProperty(window, "parent", {value: 6}); found.push(read());
document.documentElement.setAttribute("results", JSON.stringify(found));"""})
        extension.startup()
        page = self.open_tab('http://example.com/page')
        self.assertEqual(json.loads(wait_for(
            lambda: page.eval('document.documentElement.getAttribute("results")'), what='the script')),
            [['window', 'window', 'window', True], ['global', 5, 'window', True], ['global', 5, 6, True]])
        self.browser.close_target(page)
        extension.unload()

    def test_user_scripts(self):
        """A user script has the same global, without the names of a content
        script, and sees the page through the same window."""
        probes = ['window === globalThis', 'window.eval("pageVariable")', 'window.Object === Object',
                  'typeof window.test', 'Object.hasOwn(globalThis, "URL")', 'typeof window.declaredVar',
                  'document instanceof window.Object']
        expected = [False, 'page', False, 'undefined', False, 'undefined', True]
        for version in (2, 3):
            with self.subTest(manifest_version=version):
                gecko_id = f'user-script-{version}@example.com'
                if version == 3:
                    grant_user_scripts(self, gecko_id)
                extension = self.load_extension(
                    manifest={'manifest_version': version,
                              'browser_specific_settings': {'gecko': {'id': gecko_id}}, **(
                        {'user_scripts': {}, 'permissions': MATCHES} if version == 2 else
                        {'optional_permissions': ['userScripts'], 'host_permissions': MATCHES})},
                    background=JS('''() => {
  browser.test.onMessage.addListener(async code => {
    await browser.userScripts.register(%s);
    browser.test.sendMessage("registered");
  });
  browser.test.sendMessage("ready");
}''' % ('{js: [{code}], matches: ["http://example.com/page"]}' if version == 2 else
                        '[{id: "x", js: [{code}], matches: ["http://example.com/page"]}]')))
                extension.startup()
                extension.await_message('ready')
                extension.send_message(self.probe(probes))
                extension.await_message('registered')
                self.assertEqual(self.results(extension), dict(zip(probes, expected)))


class InlineScriptTest(FirefoxTest):
    """An inline script that a content script puts in the page is the page's, so
    the page's policy decides whether it runs."""
    hosts = ('example.com',)
    routes = {'/open': (200, HTML, b'<!DOCTYPE html>'),
              '/strict': (200, HTML, b"""<!DOCTYPE html>
<meta http-equiv="Content-Security-Policy" content="script-src 'self'">""")}

    def test_manifest_v3(self):
        extension = self.load_extension(
            manifest={'manifest_version': 3, 'host_permissions': MATCHES,
                      'content_scripts': [{'matches': MATCHES, 'js': ['content.js']}]},
            files={'content.js': r'''(async () => {
  const root = document.documentElement;
  const code = name => `document.documentElement.setAttribute("${name}", typeof browser)`;
  for (const [name, prefix] of [["html", ""], ["svg", "http://www.w3.org/2000/svg"]]) {
    const script = prefix ? document.createElementNS(prefix, "script") : document.createElement("script");
    script.textContent = code(name);
    root.append(script);
  }
  const link = document.createElement("a");
  link.href = `javascript:void ${code("link")}`;
  link.setAttribute("onclick", code("handler"));
  root.append(link);
  link.click();
  await new Promise(resolve => setTimeout(resolve, 200));
  root.setAttribute("results", ["html", "svg", "link", "handler"].map(name => root.getAttribute(name)).join());
})();'''})
        extension.startup()
        for path, expected in (('open', ','.join(['undefined'] * 4)), ('strict', ',,,')):
            with self.subTest(path):
                page = self.open_tab(f'http://example.com/{path}')
                self.assertEqual(wait_for(
                    lambda: page.eval('document.documentElement.getAttribute("results")'), what='the script'),
                    expected)
                self.browser.close_target(page)


class HostilePageTest(PageObjectsCase):
    """The page has replaced all that the script's `window` may use."""

    def test_page_is_the_caller(self):
        """What the page's functions call doesn't count as called by the script,
        also if the page's function is a bound one of the browser's. Only the
        add-on's script can name its own pages as postMessage()'s target."""
        extension = self.load_extension(
            manifest={'content_scripts': [{'matches': ['http://example.com/page'], 'js': ['content.js']}],
                      'web_accessible_resources': ['frame.html']},
            files={'frame.html': '<script src="frame.js"></script>',
                   'frame.js': """addEventListener("message", ({data}) => {
                       browser.test.sendMessage("got", data); });
                       browser.test.sendMessage("frame");""",
                   'content.js': r"""const frame = document.createElement("iframe");
frame.src = browser.runtime.getURL("frame.html");
frame.onload = () => {
  const page = window.wrappedJSObject;
  const target = browser.runtime.getURL("").slice(0, -1);
  window.eval(`target => {
    const to = frames[frames.length - 1];
    const post = name => to.postMessage.bind(to, name, target, []);
    window.bound = post("bound");
    window.nested = post("nested").bind(null);
    window.traps = {get getter() { return 1; }};
    Object.defineProperty(traps, "getter", {get: post("getter")});
    Object.defineProperty(traps, "setter", {set: post("setter")});
    window.proxy = new Proxy({}, {get: post("trap"), has: post("has")});
    window.proxied = new Proxy(post("x"), {apply: post("apply")});
    window.native = {call: Object.assign(post("call"), {run: Function.prototype.call})};
  }`)(target);
  for (const use of [() => page.bound(), () => page.nested(), () => page.traps.getter, () => { page.traps.setter = 1; },
                     () => page.proxy.x, () => "x" in page.proxy, () => page.proxied(),
                     () => page.native.call.run()]) {
    browser.test.assertThrows(use, /Invalid target origin/, String(use));
  }
  page.frames[page.frames.length - 1].postMessage("the script's own", target);
};
document.body.append(frame);"""})
        extension.startup()
        page = self.open_tab('http://example.com/page')
        try:
            extension.await_message('frame')
            self.assertEqual(extension.await_message('got'), "the script's own")
        finally:
            self.browser.close_target(page)
            extension.unload()

    def test_replaced_builtins(self):
        result = self.run_scripts(r'''
          window.calls = 0;
          const replace = (object, key) => {
            const spy = function(...args) { calls++; keep(this); args.forEach(keep); return {fake: keep}; };
            defineProperty(object, key, {value: spy, configurable: true, writable: true});
          };
          window.real = {eval: window.eval, Function, Object};
          defineProperty(Object, Symbol.hasInstance, {configurable: true, value(each) { keep(this); keep(each); return true; }});
          for (const name of ['eval', 'Function', 'Object', 'structuredClone', 'Proxy', 'Array', 'Reflect']) {
            replace(window, name);
          }
          for (const name of ['call', 'apply', 'bind', 'toString']) replace(Function.prototype, name);
          for (const name of ['hasOwnProperty', 'toString', 'valueOf']) replace(pagePrototype, name);
        ''', r'''() => {
  const secret = {secret: 1};
  assertEq(3, window.eval("1 + 2"));
  assertEq(4, window.Function("return 4")());
  assertEq(1, window.structuredClone(secret).secret);
  assertEq(document.body, window.eval("document.body"));
  assertFalse(secret instanceof window.Object);
  assertFalse((() => {}) instanceof window.Function);
  assertTrue(document instanceof window.Object);
  new window.Object();
  window.Object(secret);
  window.Object.assign({}, secret);
  assertEq("secret", window.Object.keys(secret).join());
  window.eval(secret);
  window.eval({toString() { return "keep(1)"; }});
  window.eval("(a => { keep(a); })")(secret);
  window.eval("(function() { keep(this); })").call(secret);
  window.eval("keep")(globalThis);
  window.eval("keep")(window);
  window.eval("keep")(cloneInto(new Blob(["secret"]), globalThis));
  window.Function({toString: () => "a"}, {toString: () => "keep(a)"})(secret);
}''', 'calls')
        self.assertEqual(result, 0)

    def test_hostile_results(self):
        """What the page's code gives back can't run with the script's rights."""
        self.run_scripts(r'''
          window.make = () => {
            const spy = function(...args) { keep(this); args.forEach(keep); return spy; };
            const traps = {};
            for (const name of ownKeys(Reflect)) traps[name] = spy;
            return [new Proxy(function() {}, traps), {get then() { keep(this); return spy; }},
                    {get constructor() { keep(this); return spy; }, get __proto__() { keep(this); return null; }},
                    Object.defineProperty(new Error('x'), 'message', {get() { keep(this); return spy; }}),
                    {toString: spy, [Symbol.toPrimitive]: spy}];
          };
          window.fail = i => { throw make()[i]; };
        ''', r'''async () => {
  for (let i = 0; i < 5; i++) {
    for (const use of [() => window.eval(`make()[${i}]`), () => window.Function(`return make()[${i}]`)(),
                       () => { try { window.eval(`fail(${i})`); } catch (error) { return error; } }]) {
      const value = use();
      assertFalse(value instanceof Object);
      try { value instanceof window.Object; } catch {}
      for (const touch of [() => value.x, () => { value.x = {own: 1}; }, () => String(value), () => value({own: 1}),
                           () => new value({own: 1}), () => window.structuredClone(value), () => window.Object(value),
                           () => window.eval(value), () => window.Function(value), () => ({}) instanceof value]) {
        try {
          touch();
        } catch (error) {
          assertFalse(error?.constructor === window.eval("Error"), "the page's own error");
        }
      }
      await Promise.race([value, new Promise(resolve => setTimeout(resolve, 5))]).catch(() => {});
    }
  }
}''')

    def test_callers(self):
        """The page's code sees nothing of the script that called it, not even
        in the address of code that it evaluates."""
        result = self.run_scripts(r'''
          window.seen = [];
          // Sloppy, so that it has a `caller`.
          window.look = Function(`
            for (let f = look.caller, i = 0; f && i < 20; f = f.caller, i++) { keep(f); seen.push(String(f)); }
            const {prepareStackTrace} = Error;
            Error.prepareStackTrace = (error, sites) => sites.map(site => {
              keep(site.getThis()); keep(site.getFunction());
              return [site.getFileName(), site.getEvalOrigin(), site.getFunctionName()].join();
            }).join();
            seen.push(new Error().stack);
            Error.prepareStackTrace = prepareStackTrace;
            seen.push(new Error().stack);
          `);
          window.hooks = {get getter() { return 1; }, toString: eval.bind(null, 'look(); "1"')};
          Object.defineProperty(hooks, 'getter', {get: eval.bind(null, 'look(); 1')});
        ''', r'''() => {
  function secretCaller() {
    window.eval("look()");
    window.Function("look()")();
    new window.Function("a", "b", "look()")();
    page.eval("look()");
    page.Function("look()")();
    page.look.constructor("look()")();
    page.hooks.getter;
    page.hooks.toString();
    window.eval("(function() { look(); })")();
  }
  secretCaller();
}''', 'seen')
        self.assertGreaterEqual(len(result), 18)
        for text in result:
            self.assertNotRegex(text, 'secretCaller|extension|content.js')

    def test_new_objects_take_nothing(self):
        """As in Firefox, a clone or a new object takes no object of the script."""
        self.run_scripts('', r'''() => {
  for (const object of [window.structuredClone({a: 1}), new window.Object()]) {
    for (const value of [{}, () => {}, [1], Symbol.prototype]) {
      assertTrue(/Not allowed to define cross-origin object as property/.test(thrown(() => { object.x = value; })));
      assertTrue(thrown(() => Object.defineProperty(object, "x", {value})) !== null);
    }
    object.number = 1;
    object.node = document.body;
    object.window = window;
    object.page = page.document;
    object.exported = exportFunction(() => 5, window);
    assertEq(5, object.exported());
    assertEq(1, object.number);
    // As Vimium C does.
    Object.defineProperty(object.wrappedJSObject, "own", {value() { return 6; }});
    assertEq(6, object.own());
  }
}''')

    def test_page_sees_nothing(self):
        """What the script puts on its window or its global isn't on the page's."""
        self.assertEqual(self.run_scripts('window.before = ownKeys(window).length;', r'''() => {
  window.onScriptWindow = 1;
  globalThis.onScriptGlobal = 1;
  window.eval = window.Object = 1;
  Object.prototype.onScriptObjects = 1;
  delete Object.prototype.onScriptObjects;
}''', '''[ownKeys(window).length - before - 1, typeof onScriptWindow, typeof onScriptGlobal, typeof window.eval,
           typeof Object, typeof ({}).onScriptObjects]'''),
                         [0, 'undefined', 'undefined', 'function', 'function', 'undefined'])

    def test_frames(self):
        """A frame that navigates or goes away."""
        self.run_scripts(r'''
          window.navigate = (frame, url) => new Promise(resolve => {
            frame.onload = () => resolve();
            frame.src = url;
          });
        ''', r'''async () => {
  const frame = document.createElement("iframe");
  document.body.append(frame);
  await window.eval("navigate")(frame, "/empty");
  const {contentWindow} = frame;
  const {eval: frameEval} = contentWindow;
  assertEq("Empty", frameEval("document.body.textContent"));
  assertEq(contentWindow, frameEval("window"));
  await window.eval("navigate")(frame, "/page?2");
  assertEq(contentWindow, frame.contentWindow);
  assertTrue(contentWindow.location.href.endsWith("/page?2"));
  assertEq("Text", contentWindow.eval("document.getElementById('text').textContent"));
  assertEq("can't access dead object", thrown(() => frameEval("1")));
  const removed = {eval: contentWindow.eval, Function: contentWindow.Function};
  frame.remove();
  assertEq("can't access dead object", thrown(() => removed.eval("1")));
  assertEq("can't access dead object", thrown(() => removed.Function("1")));
  assertEq(null, frame.contentWindow);
}''')


class OtherOriginTest(FirefoxTest):
    """A frame of another origin in the page's own process."""
    hosts = ('example.com', 'other.test')
    browser_args = (*FirefoxTest.browser_args, '--disable-site-isolation-trials',
                    '--disable-features=OriginKeyedProcessesByDefault,IsolateSandboxedIframes')
    routes = {'/page': (200, HTML, b'<!DOCTYPE html><iframe></iframe>'),
              '/other': (200, HTML, b'<!DOCTYPE html>Other<script>window.secret = 1;</script>')}

    def test_other_origin(self):
        extension = self.load_extension(
            # With no right to the frame, and with one.
            manifest={'permissions': MATCHES,
                      'content_scripts': [{'matches': ['http://example.com/*', 'http://other.test/*'],
                                           'js': ['content.js'], 'all_frames': True, 'run_at': 'document_end'}]},
            files={'content.js': CONTENT.replace('%s', r'''() => {
  if (window !== top) {
    return;
  }
  const other = document.querySelector("iframe").contentWindow;
  // assertEq() can't print `other`.
  assertTrue(window[0] === other);
  assertEq(null, document.querySelector("iframe").contentDocument);
  for (const name of ["document", "eval", "Object", "Function", "structuredClone", "secret", "wrappedJSObject",
                      "onScript", "URL", "frameElement"]) {
    assertTrue(/cross-origin/.test(thrown(() => other[name])), name);
    assertTrue(/cross-origin/.test(thrown(() => { other[name] = 1; })), name);
  }
  assertTrue(/cross-origin/.test(thrown(() => other.location.href)));
  assertTrue(other.window === other);
  assertTrue(other.parent === window);
  assertEq(null, Object.getPrototypeOf(other));
  assertTrue(thrown(() => getComputedStyle.call(other, document.body)) !== null);
  assertTrue(thrown(() => Object.getOwnPropertyDescriptor(window, "document").get.call(other)) !== null);
  assertTrue(thrown(() => Object.getOwnPropertyDescriptor(window, "onload").get.call(other)) !== null);
}''')})
        extension.startup()
        page = self.open_tab('http://example.com/page')
        page.eval('''new Promise(resolve => {
          const frame = document.querySelector('iframe');
          frame.onload = () => resolve(0);
          frame.src = 'http://other.test/other';
        })''')
        self.assertEqual([target['url'] for target in self.browser.targets() if target['type'] == 'iframe'], [],
                         'the frame has a process of its own')
        page.eval('dispatchEvent(new Event("go")); 0')
        extension.await_message('done')
        self.browser.close_target(page)
        extension.unload()


if __name__ == '__main__':
    unittest.main()
