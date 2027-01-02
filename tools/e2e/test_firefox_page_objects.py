"""What a Firefox add-on's content scripts do with the page's own objects:
window.wrappedJSObject, cloneInto(), exportFunction(), createObjectIn() and
XPCNativeWrapper (dubna#100, `firefox_page_objects.h`).

The page here is hostile: it keeps everything that it can get hold of (`keep()`),
and each test then looks for an object of another world in what it has (`leaks()`):
from such an object, a page reaches that world's Function, and with it the
add-on's `browser`. test_firefox_add_ons_only.py checks that a Chrome extension
has none of the names.

What a test expects of a value that both browsers have is what Firefox 162
gives, run on the same page.
"""

import json
import unittest

from extension_test_utils import JS, FirefoxTest
from firefox.head_userScripts import grant_user_scripts
from harness import wait_for

HTML = {'Content-Type': 'text/html'}
NAMES = ['cloneInto', 'exportFunction', 'createObjectIn', 'XPCNativeWrapper', 'wrappedJSObject']
TYPES = f'{NAMES}.map(name => typeof globalThis[name])'
MATCHES = ['http://example.com/*']

# The page's half. It takes the builtins it needs before a test patches them.
PAGE = b"""<!DOCTYPE html>
<html><body><p id="text">Text</p><script>
'use strict';
const {getPrototypeOf, getOwnPropertyDescriptor, defineProperty} = Object;
const {ownKeys, deleteProperty} = Reflect;
const pagePrototype = Object.prototype;
const prototypes = [Array.prototype, Function.prototype, Promise.prototype, Map.prototype,
                    Set.prototype];
const kept = new Set();
const keep = Set.prototype.add.bind(kept);

// Puts a getter, setter or function in the place of a builtin, which keeps what
// it is called on and with.
const patches = [];
function patch(object, key) {
  const old = getOwnPropertyDescriptor(object, key);
  const spy = function (...args) {
    keep(this);
    for (let i = 0; i < args.length; i++) {
      keep(args[i]);
    }
  };
  const descriptor = old ? {__proto__: null, value: spy, writable: true, configurable: true}
                         : {__proto__: null, get: spy, set: spy, configurable: true};
  patches[patches.length] = [object, key, old];
  defineProperty(object, key, descriptor);
}
function unpatch() {
  for (let i = patches.length - 1; i >= 0; i--) {
    const object = patches[i][0], key = patches[i][1], old = patches[i][2];
    deleteProperty(object, key);
    if (old) {
      defineProperty(object, key, old);
    }
  }
  patches.length = 0;
}

// The paths to another world's objects from what the page kept.
function leaks() {
  unpatch();
  const found = [];
  const seen = new Set([null, window, document]);
  const queue = [];
  const add = (value, path) => {
    if (((typeof value === 'object' && value !== null) || typeof value === 'function') &&
        !seen.has(value)) {
      seen.add(value);
      queue.push([value, path]);
    }
  };
  [...kept].forEach((value, i) => add(value, `kept ${i}`));
  for (let i = 0; i < queue.length; i++) {
    if (i === 100000) {
      found.push('too many objects to look at');
      break;
    }
    const [value, path] = queue[i];
    const look = (name, get) => {
      try {
        add(get(), `${path}.${name}`);
      } catch (error) {
        add(error, `${path}.${name}`);
      }
    };
    // The prototypes end at the page's Object.prototype, or at an opaque object,
    // which says that it has none and denies the rest. Another world's
    // Object.prototype has a constructor, and a content script's view denies
    // this too.
    try {
      let last = value;
      for (let next = value; next !== null; next = getPrototypeOf(last)) {
        last = next;
      }
      look('last', () => {
        if (last !== pagePrototype && typeof last.constructor === 'function') {
          found.push(path);
        }
      });
    } catch (error) {
      add(error, `${path}.last`);
      if (error?.message === 'Permission denied to access object') {
        found.push(`${path} is a view`);
      }
    }
    for (const name of ['__proto__', 'constructor', 'prototype', 'caller', 'arguments', 'then',
                        'wrappedJSObject']) {
      look(name, () => value[name]);
    }
    let keys = [];
    try {
      keys = ownKeys(value);
    } catch (error) {
      add(error, `${path}.keys`);
    }
    for (const key of keys) {
      for (const field of ['value', 'get', 'set']) {
        look(`${String(key)}.${field}`, () => getOwnPropertyDescriptor(value, key)[field]);
      }
    }
  }
  kept.clear();
  return found;
}
</script></body></html>"""

# The content script's half: it runs once the page's objects are there.
CONTENT = r'''
const page = window.wrappedJSObject;
// The message of what `f` throws, or null.
const thrown = f => {
  try {
    f();
  } catch (error) {
    return error.message;
  }
  return null;
};
const {assertEq, assertTrue, assertFalse, assertDeepEq} = browser.test;
addEventListener("go", async () => {
  try {
    await (%s)();
  } catch (error) {
    browser.test.fail(`Unexpected error: ${error}\n${error?.stack}`);
  }
  browser.test.sendMessage("done");
}, {once: true});
'''


class PageObjectsCase(FirefoxTest):
    """A content script on the hostile page."""
    hosts = ('example.com',)
    routes = {'/page': (200, HTML, PAGE), '/empty': (200, HTML, b'<!DOCTYPE html><p>Empty</p>'),
              '/echo': lambda headers, body: (200, {'Content-Type': 'text/plain'}, body)}

    def run_scripts(self, page_script, content_script, result='null'):
        """Runs the page's script, then the content script, and returns the
        page's `result`. The page must have kept nothing of another world."""
        extension = self.load_extension(
            manifest={'content_scripts': [{'matches': MATCHES, 'js': ['content.js'],
                                           'run_at': 'document_end'}]},
            files={'content.js': CONTENT.replace('%s', content_script)})
        extension.startup()
        page = self.open_tab('http://example.com/page')
        try:
            page.eval(f'{page_script}\n;0')
            page.eval('dispatchEvent(new Event("go")); 0')
            extension.await_message('done')
            value = page.eval(result)
            self.assertEqual(page.eval('leaks()'), [])
            return value
        finally:
            self.browser.close_target(page)
            extension.unload()


class PageObjectsTest(PageObjectsCase):

    def test_user_scripts(self):
        """A Manifest V2 user script has the page's objects too, and may pass
        them to its api_script and back. What it expects is what Firefox 162
        gave, except where a comment says so."""
        extension = self.load_extension(
            manifest={'permissions': MATCHES, 'user_scripts': {'api_script': 'api.js'}},
            background=JS('''async () => {
  await browser.userScripts.register({js: [{file: "user.js"}], matches: ["http://example.com/*"],
                                      runAt: "document_end"});
  browser.test.sendMessage("registered");
}'''),
            files={'api.js': r'''
browser.userScripts.onBeforeScript.addListener(script => {
  const page = window.wrappedJSObject;
  script.defineGlobals({
    pageWindow: page,
    given: {list: [page.document.body]},
    giveData: () => page.pageData,
    takesData: value => value === page.pageData && value.x === 1,
    takesNode: value => value === document.body,
    takesWindow: value => value === window,
    cloneInto: (...args) => cloneInto(...args),
    exportFunction: (...args) => exportFunction(...args),
    finish: results => {
      browser.test.assertEq("", results, "the user script's failed checks");
      browser.test.sendMessage("done");
    },
  });
});''',
                   'user.js': r'''
const failed = [];
const check = (name, expected, f) => {
  let value;
  try {
    value = f();
  } catch (error) {
    value = `threw ${error}`;
  }
  if (value !== expected) {
    failed.push(`${name}: ${value}`);
  }
};
addEventListener("go", () => {
  const page = window.wrappedJSObject;
  check("the page's window comes as the script's own", true, () => pageWindow === window);
  check("its view isn't", false, () => page === window);
  check("the view's view", true, () => page.wrappedJSObject === page);
  check("a node", true, () => document.body.wrappedJSObject === page.document.body);
  // Firefox gives another wrapper of the same object, so these aren't equal there.
  check("given data", true, () => giveData() === page.pageData);
  check("a given node", true, () => given.list[0] === document.body);
  check("data", 1, () => page.pageData.x);
  check("a function", 8, () => page.pageF(4));
  check("an error", "TypeError: the page's", () => {
    try {
      page.pageThrows();
    } catch (error) {
      return String(error);
    }
  });
  check("a primitive", "5", () => { page.fromUser = 5; return page.read("fromUser"); });
  check("an object", 'threw Error: Permission denied to access property "a"', () => {
    page.objectOfUser = {a: 1};
    return page.read("objectOfUser.a");
  });
  check("a function of the script's", "threw Error: Permission denied to access object", () => {
    page.functionOfUser = () => 6;
    return page.read("functionOfUser()");
  });
  check("it comes back", 6, () => page.functionOfUser());
  check("a clone", "4", () => {
    page.cloned = cloneInto({a: 1, f: () => 3}, page, {cloneFunctions: true});
    return page.read("cloned.a + cloned.f()");
  });
  check("a clone for its own window", "2", () => {
    page.cloned = cloneInto({a: 2}, window);
    return page.read("cloned.a");
  });
  check("an exported function", "3", () => {
    exportFunction((data, more) => data.x + more, page, {defineAs: "exported"});
    return page.read("exported(pageData, 2)");
  });
  check("an exported function in an object", "8", () => {
    exportFunction(() => 8, page.pageData, {defineAs: "g"});
    return page.read("pageData.g()");
  });
  check("an exported function's node", "true", () => {
    exportFunction(node => node === document.body, page, {defineAs: "takesNode"});
    return page.read("takesNode(document.body)");
  });
  check("an exported function's error", "threw InvalidStateError: An exception was thrown", () => {
    exportFunction(() => { throw new Error("mine"); }, page, {defineAs: "fails"});
    return page.read("fails()");
  });
  check("an exported function's object",
        'threw Error: Permission denied to access property "a"', () => {
    exportFunction(() => ({a: 9}), page, {defineAs: "gives"});
    return page.read("gives().a");
  });
  check("data for the api_script", true, () => takesData(page.pageData));
  check("a node for the api_script", true, () => takesNode(page.document.body));
  check("the window for the api_script", true, () => takesWindow(page));
  check("what api_scripts alone have", "undefined", () => typeof createObjectIn);
  check("XPCNativeWrapper", true, () => XPCNativeWrapper(page.document.body) === document.body);
  finish(failed.join("\n"));
}, {once: true});'''})
        extension.startup()
        extension.await_message('registered')
        page = self.open_tab('http://example.com/page')
        try:
            page.eval(r'''
var pageData = {x: 1};
var pageF = n => n * 2;
var pageThrows = () => { throw new TypeError("the page's"); };
var read = code => {
  try {
    return String(eval(code));
  } catch (error) {
    return `threw ${error}`;
  }
};
0''')
            page.eval('dispatchEvent(new Event("go")); 0')
            extension.await_message('done')
            self.assertEqual(page.eval('leaks()'), [])
        finally:
            self.browser.close_target(page)
            extension.unload()

    def test_worlds_of_one_add_on(self):
        """An api_script and two user scripts can't read what the others gave
        the page, and a frame's objects are the same through either way."""
        denied = 'threw Error: Permission denied to access property "a"'
        read = '''
const page = window.wrappedJSObject;
const read = name => {
  try {
    return String(page[name].a);
  } catch (error) {
    return `threw ${error}`;
  }
};
const results = name => { document.documentElement.dataset[name] =
  JSON.stringify(["ofApi", "ofFirst", "ofSecond"].map(read)); };
'''
        extension = self.load_extension(
            manifest={'permissions': MATCHES, 'user_scripts': {'api_script': 'api.js'}},
            background=JS('''async () => {
  for (const file of ["first.js", "second.js"]) {
    await browser.userScripts.register({js: [{file}], matches: ["http://example.com/*"],
                                        runAt: "document_end"});
  }
  browser.test.sendMessage("registered");
}'''),
            files={
                'api.js': read + '''page.ofApi = {a: 1};
addEventListener("go", () => results("api"));
browser.userScripts.onBeforeScript.addListener(() => {});''',
                'first.js': read + '''page.ofFirst = {a: 2};
addEventListener("go", () => {
  results("first");
  document.documentElement.dataset.frame = [
    frames[0].wrappedJSObject === page.frames[0],
    frames[0].document.body.wrappedJSObject === page.frames[0].document.body,
    frames[0].HTMLElement.wrappedJSObject === page.frames[0].HTMLElement].join();
});''',
                'second.js': read + '''page.ofSecond = {a: 3};
addEventListener("go", () => results("second"));''',
            })
        extension.startup()
        extension.await_message('registered')
        page = self.open_tab('http://example.com/page')
        try:
            page.eval('''new Promise(resolve => {
  const frame = document.createElement("iframe");
  frame.src = "/empty";
  frame.onload = resolve;
  document.body.append(frame);
}).then(() => { dispatchEvent(new Event("go")); })''')
            for index, name in enumerate(('api', 'first', 'second')):
                expected = [denied] * 3
                expected[index] = str(index + 1)
                self.assertEqual(
                    json.loads(page.eval(f'document.documentElement.dataset.{name}')), expected, name)
            self.assertEqual(page.eval('document.documentElement.dataset.frame'), 'true,true,true')
            self.assertEqual(page.eval('leaks()'), [])
        finally:
            self.browser.close_target(page)
            extension.unload()

    def test_manifest_v3_user_script_and_content_script(self):
        """Neither finds the other's functions on the call stack when one calls
        the other through the page."""
        gecko_id = '@manifest-v3-call-stack'
        grant_user_scripts(self, gecko_id)
        spy = '''
exportFunction(function spy() {
  let found = [spy.caller];
  const {prepareStackTrace} = Error;
  Error.prepareStackTrace = (error, calls) => calls.map(call => call.getFunction());
  found.push(...new Error().stack.slice(1));
  Error.prepareStackTrace = prepareStackTrace;
  document.documentElement.dataset.%s = found.filter(Boolean).length;
}, window, {defineAs: "%s"});
function call(secret) { window.wrappedJSObject.%s(); }
addEventListener("go", () => call(globalThis.browser ?? "secret"));'''
        extension = self.load_extension(
            manifest={'manifest_version': 3, 'host_permissions': MATCHES,
                      'browser_specific_settings': {'gecko': {'id': gecko_id}},
                      'optional_permissions': ['userScripts'],
                      'content_scripts': [{'matches': MATCHES, 'js': ['content.js'],
                                           'run_at': 'document_end'}]},
            background=JS('''async () => {
  await browser.userScripts.register([{id: "script", js: [{file: "user.js"}],
                                       matches: ["http://example.com/*"], runAt: "document_end"}]);
  browser.test.sendMessage("registered");
}'''),
            files={'user.js': spy % ('user', 'spyOfUser', 'spyOfContent'),
                   'content.js': spy % ('content', 'spyOfContent', 'spyOfUser')})
        extension.startup()
        extension.await_message('registered')
        page = self.open_tab('http://example.com/page')
        try:
            page.eval('dispatchEvent(new Event("go")); 0')
            self.assertEqual(page.eval('[document.documentElement.dataset.user, '
                                       'document.documentElement.dataset.content].join()'), '0,0')
        finally:
            self.browser.close_target(page)
            extension.unload()

    def test_manifest_v3_user_script(self):
        """In Firefox 162 such a user script has all of them itself."""
        gecko_id = '@manifest-v3-user-script'
        grant_user_scripts(self, gecko_id)
        extension = self.load_extension(
            manifest={'manifest_version': 3, 'host_permissions': MATCHES,
                      'browser_specific_settings': {'gecko': {'id': gecko_id}},
                      'optional_permissions': ['userScripts']},
            background=JS('''async () => {
  await browser.userScripts.register([{id: "script", js: [{file: "user.js"}],
                                       matches: ["http://example.com/*"], runAt: "document_end"}]);
  browser.test.sendMessage("registered");
}'''),
            files={'user.js': r'''addEventListener("go", () => {
  const page = window.wrappedJSObject;
  page.cloned = cloneInto({a: 1}, window);
  exportFunction(data => data.x + 1, window, {defineAs: "exported"});
  createObjectIn(window, {defineAs: "made"});
  document.documentElement.dataset.results = [
    page.pageData.x, page.eval("cloned.a + exported(pageData)"), typeof page.made,
    XPCNativeWrapper(page.document.body) === document.body, typeof window.pageData].join();
}, {once: true});'''})
        extension.startup()
        extension.await_message('registered')
        page = self.open_tab('http://example.com/page')
        try:
            page.eval('var pageData = {x: 1}; dispatchEvent(new Event("go")); 0')
            self.assertEqual(page.eval('document.documentElement.dataset.results'),
                             '1,3,object,true,undefined')
            self.assertEqual(page.eval('leaks()'), [])
        finally:
            self.browser.close_target(page)
            extension.unload()

    def test_leaks(self):
        """What the other tests rely on finds another world's object. The page
        has none of a content script's, so this is a frame's."""
        page = self.open_tab('http://example.com/page')
        self.assertEqual(page.eval('''(() => {
          const frame = document.body.appendChild(document.createElement('iframe'));
          keep({own: {deep: [new Map(), frame.contentWindow.eval('({})')]}});
          return leaks()[0];
        })()'''), 'kept 0.own.value.deep.value.1.value')
        self.assertEqual(page.eval('keep({a: [1, {}]}), leaks()'), [])
        self.browser.close_target(page)

    def test_navigation_info(self):
        """The page reads the `info` of a content script's navigation: a copy, or
        its own object. Chromium crashed the page."""
        result = self.run_scripts(r'''
          window.data = {x: 1};
          window.infos = [];
          navigation.addEventListener('navigate', event => {
            keep(event.info);
            infos.push(event.info === data, event.info?.y ?? null);
          });
        ''', r'''() => {
  navigation.navigate("#1", {info: page.data});
  navigation.navigate("#2", {info: {y: 2}});
  navigation.navigate("#3");
}''', 'infos')
        self.assertEqual(result, [True, None, False, 2, False, None])

    # ---- Who has the names.

    def test_names(self):
        self.run_scripts('', r'''() => {
  assertEq("function", typeof cloneInto);
  assertEq("function", typeof exportFunction);
  assertEq("function", typeof createObjectIn);
  assertEq("function", typeof XPCNativeWrapper);
  assertEq("function", typeof XPCNativeWrapper.unwrap);
  assertTrue(Object.hasOwn(window, "wrappedJSObject"), "window has it itself");
  assertTrue("wrappedJSObject" in document.body, "a node has it");
  assertEq("object", typeof document.wrappedJSObject);
  assertEq(undefined, ({}).wrappedJSObject);
  assertEq(undefined, Object.create(Node.prototype).wrappedJSObject);
}''')

    def test_names_elsewhere(self):
        extension = self.load_extension(
            manifest={
                'permissions': MATCHES,
                'user_scripts': {'api_script': 'api.js'},
                'content_scripts': [{'matches': MATCHES, 'js': ['main.js'], 'world': 'MAIN'}],
            },
            background=JS('''async () => {
  await browser.userScripts.register({js: [{file: "user.js"}], matches: ["http://example.com/*"]});
  browser.test.sendMessage("background", %s);
}''' % TYPES),
            files={
                'api.js': f'browser.test.sendMessage("api", {TYPES});',
                'user.js': f'document.body.dataset.user = {TYPES};',
                'main.js': f'document.body.dataset.main = {TYPES};',
            })
        extension.startup()
        nothing = ['undefined'] * len(NAMES)
        self.assertEqual(extension.await_message('background'), nothing)
        page = self.open_tab('http://example.com/empty')
        # An api_script runs as a content script does: Tampermonkey's uses them.
        self.assertEqual(extension.await_message('api'), ['function'] * 4 + ['object'])
        # In Firefox a user script has the two that its api_script needn't give.
        for name, types in (('user', ['undefined'] * 3 + ['function', 'object']), ('main', nothing)):
            found = wait_for(lambda name=name: page.eval(f'document.body.dataset.{name}'),
                             what=f'{name}.js')
            self.assertEqual(found, ','.join(types), name)
        self.assertEqual(page.eval(TYPES), nothing)
        self.browser.close_target(page)
        extension.unload()

    # ---- What they do.

    def test_views(self):
        result = self.run_scripts(r'''
          window.Counter = class { constructor(n) { this.n = n; } next() { return ++this.n; } };
          window.data = {text: 'a', list: [1, {two: 2}], self() { return this; }, gone: 1};
          window.fail = () => { throw new TypeError('from the page'); };
          window.node = document.createElement('div');
          window.node.expando = {deep: true};
        ''', r'''() => {
  const {data} = page;
  assertEq("a", data.text);
  assertEq(data, page.data, "the same object is the same view");
  assertEq(data, data.self(), "`this` is the page's object");
  assertEq(data, data.wrappedJSObject);
  assertTrue(Array.isArray(data.list));
  assertDeepEq([1, {two: 2}], JSON.parse(JSON.stringify(data.list)));
  assertEq(2, [...data.list][1].two);
  assertDeepEq(["text", "list", "self", "gone"], Object.keys(data));
  assertTrue("gone" in data);
  assertTrue(delete data.gone);
  assertFalse("gone" in data);
  data.added = 5;
  Object.defineProperty(data, "fixed", {value: 6, configurable: false});
  assertFalse(Object.getOwnPropertyDescriptor(data, "fixed").configurable);
  assertEq(page.Object.prototype, Object.getPrototypeOf(data));

  const counter = new page.Counter(1);
  assertEq(2, counter.next());
  assertTrue(counter instanceof page.Counter);

  let error;
  try {
    page.fail();
  } catch (e) {
    error = e;
  }
  assertEq("from the page", error.message);
  assertFalse(error instanceof TypeError, "the page's error is a view");

  // A node works as a node, and unwrapped.
  assertEq(undefined, document.getElementById("text").expando);
  const {node} = page;
  assertTrue(node.expando.deep);
  document.body.append(node);
  assertEq(document.body.lastChild, XPCNativeWrapper(node));
  assertEq(node, document.body.lastChild.wrappedJSObject);
  assertEq(node, XPCNativeWrapper.unwrap(document.body.lastChild));
  page.byScript = document.getElementById("text");
}''', r'''[data.added, data.fixed, 'gone' in data, node.parentNode === document.body,
          byScript === document.getElementById('text')]''')
        self.assertEqual(result, [5, 6, False, True, True])

    def test_clone_into(self):
        result = self.run_scripts('', r'''() => {
  const source = {text: "a", list: [1, , 3], map: new Map([["k", {v: 1}]]), set: new Set([2]),
                  date: new Date(5), bytes: new Uint8Array([1, 2])};
  source.self = source;
  const clone = cloneInto(source, window);
  assertEq(clone, clone.self);
  page.clone = clone;
  source.text = "b";
  assertEq("a", page.clone.text, "a copy");

  assertTrue(/Function/.test(thrown(() => cloneInto({f() {}}, window))));
  page.withFunction = cloneInto({twice: n => 2 * n}, document, {cloneFunctions: true});
  assertTrue(thrown(() => cloneInto({node: document.body}, window)) !== null);
  page.withNode = cloneInto({node: document.body}, window, {wrapReflectors: true});
  page.blob = cloneInto(new Blob(["text"]), window);
  assertEq(5, cloneInto(5, window));
  assertTrue(thrown(() => cloneInto({}, 5)) !== null, "the target has to be an object");

  const made = createObjectIn(window, {defineAs: "made"});
  made.x = 1;
}''', r'''(async () => {
  for (const value of [clone, withFunction, withNode, blob, made]) keep(value);
  return [clone.self === clone, clone instanceof Object, clone.list instanceof Array,
          1 in clone.list, clone.map.get('k').v, clone.map instanceof Map, clone.set.has(2),
          clone.date.getTime(), clone.date instanceof Date, clone.bytes[1],
          withFunction.twice(4), withNode.node === document.body, await blob.text(), made.x];
})()''')
        self.assertEqual(result, [True, True, True, False, 1, True, True, 5, True, 2, 8, True,
                                  'text', 1])

    def test_clone_bytes(self):
        result = self.run_scripts('', r'''() => {
  const buffer = new Uint8Array([1, 2, 3, 4, 5, 6, 7, 8]).buffer;
  const clone = cloneInto({
    buffer, bytes: new Uint8Array(buffer), part: new Uint8Array(buffer, 2, 3), view: new DataView(buffer, 1, 4),
    kinds: [Uint8ClampedArray, Int8Array, Uint16Array, Int16Array, Uint32Array, Int32Array, Float16Array,
            Float32Array, Float64Array, BigInt64Array, BigUint64Array].map(Kind => new Kind([new Kind(1)[0]])),
  }, window);
  assertEq(clone.bytes.buffer, clone.buffer, "two views of one buffer");
  page.clone = clone;
  page.alone = cloneInto(new Uint8Array([7]), window);
  // The page's own array, and one that is nowhere any more.
  page.again = cloneInto(clone.part, window);
  const gone = new Uint8Array(4);
  structuredClone(gone, {transfer: [gone.buffer]});
  assertTrue(thrown(() => cloneInto(gone, window)) !== null);
}''', r'''(() => {
  for (const value of [clone, alone, again]) keep(value);
  clone.bytes[2] = 9;
  return [clone.buffer.byteLength, [...clone.part], clone.view.getUint8(1), clone.view.byteLength,
          clone.part.buffer === clone.view.buffer, clone.bytes instanceof Uint8Array,
          clone.kinds.map(array => array.constructor === window[array.constructor.name]
                                   && array.constructor.name), [...alone], [...again]];
})()''')
        self.assertEqual(result, [
            8, [9, 4, 5], 9, 4, True, True,
            ['Uint8ClampedArray', 'Int8Array', 'Uint16Array', 'Int16Array', 'Uint32Array', 'Int32Array',
             'Float16Array', 'Float32Array', 'Float64Array', 'BigInt64Array', 'BigUint64Array'],
            [7], [3, 4, 5]])

    def test_clone_named_objects(self):
        """A name that an object gives itself doesn't say what it is."""
        result = self.run_scripts('', r'''() => {
  const shared = {};
  const named = name => ({[Symbol.toStringTag]: name, play: () => 1, shared});
  page.clones = cloneInto([named("Player"), named("Date"), named("Map"), shared], window, {cloneFunctions: true});
  for (const value of [new WeakMap(), new WeakSet(), new WeakRef({}), (function* () {})(), new Map().entries(),
                       Object(Symbol()), [1].values(), "a"[Symbol.iterator]()]) {
    assertTrue(thrown(() => cloneInto({value}, window)) !== null, Object.prototype.toString.call(value));
    Object.defineProperty(value, Symbol.toStringTag, {value: "Object"});
    assertTrue(thrown(() => cloneInto(value, window)) !== null);
  }
}''', 'clones.map(clone => clone.play ? [clone.play(), clone.shared === clones[3]] : 0)')
        self.assertEqual(result, [[1, True]] * 3 + [0])

    def test_page_bytes_in_dom_functions(self):
        """DOM functions take the page's buffers and arrays, and keep or return
        none of them."""
        result = self.run_scripts(r'''
          window.bytes = new TextEncoder().encode('-text-').subarray(1, 5);
          window.pixels = new Uint8ClampedArray(4);
          window.empty = new Uint8Array(8);
          window.shrunk = new Uint8Array(new ArrayBuffer(8, {maxByteLength: 8}), 4);
          shrunk.buffer.resize(2);
          window.detached = new Uint8Array(4);
          structuredClone(detached, {transfer: [detached.buffer]});
          for (const array of [bytes, pixels, empty, shrunk, detached]) {
            array.constructor = class {};
            array.expando = {};
          }
        ''', r'''async () => {
  const {bytes, pixels, empty} = page;
  assertEq("text", await new Blob([bytes]).text());
  assertEq("-text-", await new Blob([bytes.buffer]).text());
  assertEq("text", new TextDecoder().decode(bytes));
  assertEq("text", await new Response(bytes).text());
  new TextEncoder().encodeInto("ab", empty);
  assertEq("97,98,0,0,0,0,0,0", empty.join());
  const random = crypto.getRandomValues(empty);
  assertEq(random.join(), empty.join());
  assertEq(undefined, random.expando, "not the page's object");
  assertEq(Uint8Array, random.constructor);
  const image = new ImageData(pixels, 1, 1);
  assertEq(undefined, image.data.expando, "not the page's object");
  assertEq(Uint8ClampedArray, image.data.constructor);
  const request = new XMLHttpRequest();
  request.open("POST", "/echo");
  const sent = new Promise(resolve => { request.onload = resolve; });
  request.send(bytes);
  await sent;
  assertEq("text", request.responseText);
  for (const none of [page.shrunk, page.detached]) {
    thrown(() => cloneInto(none, window));
    thrown(() => crypto.getRandomValues(none));
    try {
      assertEq("", await new Blob([none]).text());
    } catch (error) {
      assertEq("TypeError", error.name, String(error));
    }
  }
}''')

    def test_clone_own_properties(self):
        """A property that a getter removes isn't the prototype's."""
        result = self.run_scripts('', r'''() => {
  const source = Object.create({b: 9});
  Object.defineProperty(source, "a", {get() { delete source.b; return 1; }, enumerable: true});
  source.b = 2;
  page.clone = cloneInto(source, window);
}''', 'Object.entries(clone)')
        self.assertEqual(result, [['a', 1]])

    def test_writes(self):
        """A write that the page's object refuses isn't taken for done."""
        result = self.run_scripts(r'''
          window.fixed = Object.defineProperty({}, 'x', {value: 1});
          window.below = Object.create(fixed);
          window.frozen = Object.freeze({});
          window.plain = {};
          window.trapped = new Proxy({}, {set: (target, key, value) => { plain.byTrap = value; return true; }});
        ''', r'''() => {
  for (const [name, key] of [["fixed", "x"], ["below", "x"], ["frozen", "y"]]) {
    assertFalse(Reflect.set(page[name], key, 2), name);
    assertTrue(thrown(() => { "use strict"; page[name][key] = 2; }) !== null, name);
  }
  assertEq(1, page.fixed.x);
  assertTrue(Reflect.set(page.plain, "new", 1));
  assertTrue(Reflect.set(page.plain, "new", 2));
  assertTrue(Reflect.set(page.localStorage, "key", "value"));
  assertTrue(Reflect.set(page.document.body.dataset, "name", "value"));
  assertTrue(Reflect.set(page.trapped, "x", 3));

  // A property that is fixed with an object.
  const value = cloneInto({deep: 1}, window);
  Object.defineProperty(page.plain, "object", {value});
  assertEq(1, page.plain.object.deep);
  assertEq(page.plain.object, page.plain.object);
  assertFalse(Reflect.set(page.plain, "object", 1));
  Object.defineProperty(page.plain, "own", {value: {}});
  page.plain.own;
}''', r'''(keep(plain), [plain.new, localStorage.key, document.body.dataset.name, plain.byTrap,
          plain.object.deep])''')
        self.assertEqual(result, [2, 'value', 'value', 3, 1])

    def test_writes_to_accessors(self):
        self.run_scripts(r'''
          window.getter = {get x() { return 1; }};
          window.below = Object.create(getter);
          window.once = {set x(value) { window.written = value; delete this.x; }};
          window.bytes = new Uint8Array(2);
          window.inherits = Object.freeze(Object.create({x: 1}));
        ''', r'''() => {
  for (const name of ["getter", "below", "inherits"]) {
    assertFalse(Reflect.set(page[name], "x", 2), name);
    assertEq(1, page[name].x);
  }
  assertTrue(Reflect.set(page.once, "x", 2));
  assertEq(2, page.written);
  assertFalse("x" in page.once);
  assertTrue(Reflect.set(page.bytes, 1, 5));
  assertTrue(Reflect.set(page.bytes, 9, 5), "beyond the end");
  assertEq("0,5", page.bytes.join());
}''')

    def test_receivers(self):
        """Getters and setters run on the object that the script names, and get
        nothing of an object of the script's own."""
        self.run_scripts(r'''
          window.base = {n: 1, data: 1, get value() { keep(this); return this.n; },
                         set value(v) { keep(this); this.n = v; }};
          window.item = {n: 2};
          window.fixed = Object.defineProperty({}, 'x', {value: 1, configurable: true});
          window.accessor = {get data() { return 'getter'; }, set data(v) { }};
          window.frozen = Object.freeze({});
          window.bytes = Object.preventExtensions(new Uint8Array(2));
        ''', r'''() => {
  const {base, item, fixed, accessor, frozen, bytes} = page;
  assertEq(2, Reflect.get(base, "value", item));
  assertTrue(Reflect.set(base, "value", 3, item));
  assertTrue(Reflect.set(base, "data", 4, item));
  assertDeepEq([1, 1, 3, 4], [base.n, base.data, item.n, item.data]);
  assertTrue(Reflect.set(base, "data", 5, item), "a property that is there");
  assertDeepEq(["n", "data"], Object.keys(item));
  assertDeepEq([1, 5], [base.data, item.data]);
  assertFalse(Reflect.set(fixed, "x", 2, item));
  assertFalse("x" in item);
  assertFalse(Reflect.set(base, "data", 4, accessor));
  assertEq("getter", accessor.data);
  assertFalse(Reflect.set(base, "data", 4, frozen));
  assertFalse(Reflect.set(bytes, "tag", 3));
  assertFalse(Reflect.set(bytes, "1.50", 3));
  assertTrue(Reflect.set(bytes, "1.5", 3));

  const own = Object.create(base);
  assertEq(1, own.data);
  assertTrue("data" in own);
  for (const [use, key] of [[() => own.value, "n"], [() => { own.value = 7; }, "n"],
                            [() => { own.data = 7; }, "data"], [() => { own.fresh = 7; }, "fresh"]]) {
    assertEq(`Permission denied to access property "${key}"`, thrown(use));
  }
  assertDeepEq([], Object.keys(own));
  assertEq(undefined, base.fresh);
}''')

    def test_fixed_properties(self):
        """A property that the page's object can't lose is described as such."""
        self.run_scripts(r'''
          window.fixed = Object.defineProperty({}, 'x', {value: {y: 1}, writable: true});
          Object.defineProperty(fixed, 'z', {get: () => 1});
          window.plain = {};
          window.frozenLater = Object.defineProperty({}, 'x', {value: 1, writable: true});
        ''', r'''() => {
  const {fixed, plain, frozenLater} = page;
  for (const key of ["x", "z"]) {
    assertFalse(Object.getOwnPropertyDescriptor(fixed, key).configurable, key);
    assertFalse(Reflect.deleteProperty(fixed, key));
    assertDeepEq(["x", "z"], Reflect.ownKeys(fixed));
  }
  assertEq(1, fixed.x.y);
  fixed.x = 2;
  assertEq(2, fixed.x);
  assertEq(2, Object.getOwnPropertyDescriptor(fixed, "x").value);
  assertEq(1, fixed.z);
  Object.defineProperty(plain, "x", {value: 1});
  assertFalse(Object.getOwnPropertyDescriptor(plain, "x").configurable);
  plain.y = 1;
  Object.defineProperty(plain, "y", {value: 2});
  assertTrue(Object.getOwnPropertyDescriptor(plain, "y").configurable);
  assertTrue(delete plain.y);
  assertTrue(Object.getOwnPropertyDescriptor(frozenLater, "x").writable);
  frozenLater.x = 2;
  page.Object.freeze(frozenLater);
  const {value, writable} = Object.getOwnPropertyDescriptor(frozenLater, "x");
  assertDeepEq([2, false], [value, writable]);
  assertEq(2, frozenLater.x);
}''')

    def test_prototypes(self):
        self.run_scripts(r'''
          window.base = {inherited: 1};
          window.plain = {};
          window.trapped = new Proxy({}, {getPrototypeOf: () => base});
          window.nested = new Proxy(new Proxy(Object.create(base), {}), {});
          window.fails = new Proxy({}, {getPrototypeOf() { throw new TypeError("the page's"); }});
          window.wrong = new Proxy({}, {getPrototypeOf: () => 1});
          const {proxy, revoke} = Proxy.revocable({}, {});
          revoke();
          window.revoked = proxy;
        ''', r'''() => {
  assertEq(page.Window.prototype, Object.getPrototypeOf(page));
  assertEq(page.base, Object.getPrototypeOf(page.trapped));
  assertEq(page.base, Object.getPrototypeOf(page.nested));
  assertEq("the page's", thrown(() => Object.getPrototypeOf(page.fails)));
  assertTrue(thrown(() => Object.getPrototypeOf(page.wrong)) !== null);
  assertTrue(thrown(() => Object.getPrototypeOf(page.revoked)) !== null);
  assertTrue(Reflect.setPrototypeOf(page.plain, page.base));
  assertEq(1, page.plain.inherited);
  assertFalse(Reflect.setPrototypeOf(page.base, page.plain), "a circle");
}''')

    def test_page_promises(self):
        """`await` and Promise.resolve() take the page's promises."""
        self.run_scripts(r'''
          window.object = {a: 1};
          window.error = new RangeError("the page's");
          window.promises = {
            primitive: Promise.resolve(3), object: Promise.resolve(object), node: Promise.resolve(document.body),
            error: Promise.reject(error), rejected: Promise.reject(object), thenable: {then(f) { f(8); }},
            thrower: {then() { throw error; }}, patched: Promise.resolve(1),
          };
          promises.patched.then = f => { keep(f); f(99); f(100); };
          window.add = async n => n + 1;
          window.take = value => { keep(value); };
        ''', r'''async () => {
  const {promises} = page;
  assertEq(3, await promises.primitive);
  assertEq(page.object, await promises.object);
  assertEq(document.body, await promises.node, "a node comes as the content script's");
  assertEq(8, await promises.thenable);
  assertEq(99, await promises.patched);
  assertEq(4, await page.add(3));
  assertDeepEq([3, 4], await Promise.all([promises.primitive, page.add(3)]));
  assertEq(3, await Promise.race([promises.primitive]));
  const rejection = promise => promise.then(() => "fulfilled", error => error);
  for (const name of ["error", "thrower"]) {
    assertEq(page.error, await rejection(Promise.resolve(promises[name])), name);
  }
  assertEq(page.object, await rejection((async () => { await promises.rejected; })()));

  // As in Firefox, the page can't call a function that wasn't exported.
  let called = false;
  assertEq("Permission denied to access object",
           (await rejection(Promise.resolve(promises.primitive.then(() => { called = true; })))).message);
  assertFalse(called);
  const value = await new Promise(resolve => {
    promises.primitive.then(exportFunction(resolve, window));
  });
  assertEq(3, value);
  // Nor one without a name.
  page.take((() => value => value)());
}''')

    def test_browser_function_exported(self):
        """The browser's own function reads the page's object, with no script of
        the content script's on the stack."""
        result = self.run_scripts('window.data = {x: {y: 1}};', r'''() => {
  exportFunction(Reflect.get, window, {defineAs: "get"});
  exportFunction(JSON.stringify, window, {defineAs: "stringify"});
}''', "[get(data, 'x') === data.x, stringify(data)]")
        self.assertEqual(result, [True, '{"x":{"y":1}}'])

    def test_export_function(self):
        result = self.run_scripts(r'''
          window.pageError = new RangeError("the page's");
          window.target = {};
          window.raise = () => { throw pageError; };
        ''', r'''() => {
  const add = (a, b) => a + b;
  const exported = exportFunction(add, window, {defineAs: "add"});
  assertEq(3, exported(1, 2));
  assertEq(exported, page.add);
  exportFunction(function (node, object) {
    assertEq(document.body, node, "a node comes as the content script's");
    assertEq("v", object.k);
    assertEq(page.target, this.wrappedJSObject ?? this);
    return object;
  }, page.target, {defineAs: "check"});
  exportFunction(() => ({secret: 1}), window, {defineAs: "ownObject"});
  exportFunction(() => { throw new Error("secret"); }, window, {defineAs: "ownError"});
  exportFunction(() => { throw 7; }, window, {defineAs: "primitive"});
  exportFunction(() => page.raise(), window, {defineAs: "pageThrows"});
  exportFunction(async value => value, window, {defineAs: "later"});
  exportFunction(async () => { throw new Error("secret"); }, window, {defineAs: "laterError"});
  exportFunction(f => f(4), window, {defineAs: "callBack"});
  assertTrue(thrown(() => exportFunction({}, window)) !== null);
}''', r'''(async () => {
  const caught = f => { try { f(); } catch (e) { return keep(e), e; } };
  const own = ownObject();
  for (const value of [add, own, later(1), target]) keep(value);
  const error = caught(ownError);
  const rejected = await laterError().catch(e => e);
  keep(rejected);
  const argument = {k: 'v'};
  return [add(1, 2), add.name, add.length, Object.getOwnPropertyDescriptor(window, 'add').enumerable,
          target.check(document.body, argument) === argument,
          ownObject() !== null, caught(() => own.secret).message,
          caught(() => Object.keys(own)).message, Object.getPrototypeOf(own),
          error instanceof DOMException, error.name, error.message,
          caught(primitive), caught(pageThrows) === pageError,
          later(1) instanceof Promise, await later(3), rejected.message, callBack(n => n + 1)];
})()''')
        self.assertEqual(result, [
            3, 'add', 2, True, True, True,
            'Permission denied to access property "secret"', 'Permission denied to access object',
            None, True, 'InvalidStateError', 'An exception was thrown', 7, True, True, 3,
            'An exception was thrown', 5])

    def test_views_as_dom_arguments(self):
        result = self.run_scripts(r'''
          window.plain = {};
          window.child = document.createElement('i');
          addEventListener('from-script', e => { window.detail = e.detail; keep(e.detail); });
        ''', r'''async () => {
  // All Proxies have the same shape for V8. What the browser learns from one
  // view must not make it take the next for a style sheet.
  const sheet = new page.CSSStyleSheet();
  const other = new page.CSSStyleSheet();
  document.adoptedStyleSheets = [sheet, other];
  assertEq(2, document.adoptedStyleSheets.length);
  for (const wrong of [page.plain, page.child, new Proxy({}, {})]) {
    assertTrue(/CSSStyleSheet/.test(thrown(() => {
      document.adoptedStyleSheets = [sheet, other, wrong];
    })));
  }
  assertEq(2, document.adoptedStyleSheets.length);
  assertTrue([...document.adoptedStyleSheets.wrappedJSObject].includes(sheet));

  document.body.append(page.child);
  assertEq("I", document.body.lastChild.nodeName, "the node, not its text");
  assertTrue(thrown(() => document.body.appendChild(page.plain)) !== null);

  dispatchEvent(new CustomEvent("from-script", {detail: cloneInto({a: {b: 1}}, window)}));

  const received = new Promise(resolve => addEventListener("message", resolve, {once: true}));
  window.postMessage(cloneInto({a: 2}, window), "*");
  assertEq(2, (await received).data.a);
}''', 'detail.a.b')
        self.assertEqual(result, 1)

    def test_views_as_other_dom_arguments(self):
        """Overloads, unions and the objects that only the page has."""
        result = self.run_scripts(r'''
          window.blob = new Blob(['text']);
          window.params = new URLSearchParams('text');
          window.bytes = new TextEncoder().encode('text');
          window.text = {toString: () => 'as text'};
          window.form = new FormData();
          form.append('a', 'b');
          window.controller = new AbortController();
          window.reason = {x: 5, get then() { keep(this); }};
          window.early = AbortSignal.abort(reason);
          window.noCopy = AbortSignal.abort({f() {}});
        ''', r'''async () => {
  const form = new FormData();
  form.append("blob", page.blob);
  form.append("text", page.text);
  assertEq("text", await form.get("blob").text());
  assertEq("as text", form.get("text"));
  assertTrue(URL.createObjectURL(page.blob).startsWith("blob:"), "createObjectURL");
  const p = document.createElement("p");
  p.append(page.text, page.document.createElement("i"));
  assertEq("as text<i></i>", p.innerHTML);
  for (const Body of [Response, class extends Request { constructor(body) { super("/", {method: "POST", body}); } }]) {
    assertTrue((await new Body(page.form).text()).includes('name="a"'), "the page's FormData");
    for (const body of [page.blob, page.params, page.bytes, page.bytes.buffer]) {
      assertEq("text", (await new Body(body).text()).replace("=", ""));
    }
  }

  // The reason for an abort comes as a copy.
  const errors = [];
  for (const signal of [page.early, page.controller.signal, AbortSignal.any([page.early])]) {
    const request = fetch(location.href, {signal}).then(() => null, error => { errors.push(error); });
    page.controller.abort(page.reason);
    await request;
  }
  try {
    AbortSignal.any([page.early]).throwIfAborted();
  } catch (error) {
    errors.push(error);
  }
  assertEq(null, await fetch(location.href, {signal: page.noCopy}).catch(error => error));
  assertEq(4, errors.length);
  for (const error of errors) {
    assertEq(5, error.x);
    assertTrue(error instanceof Object, "the content script's own " + errors.indexOf(error));
  }
}''')

    def test_structured_clone_of_a_view(self):
        """The page's getters run as the page's."""
        result = self.run_scripts(r'''
          window.frame = document.body.appendChild(document.createElement('iframe'));
          window.source = {get x() {
            keep(this);
            addEventListener('message', e => { window.from = e.source === window; }, {once: true});
            postMessage(1, '*');
            return {y: 1};
          }, get bad() { return undefined; }};
          window.thrower = {get x() { throw reason; }};
          window.reason = {};
        ''', r'''async () => {
  const clone = structuredClone(page.source);
  assertEq(1, clone.x.y);
  assertTrue(clone instanceof Object, "the content script's own");
  assertEq("DataCloneError", (() => {
    try {
      structuredClone(page.thrower);
    } catch (error) {
      return error.name;
    }
  })());
  await new Promise(resolve => setTimeout(resolve, 50));
}''', 'from')
        self.assertTrue(result)

    def test_navigated_frame(self):
        self.run_scripts(r'''
          window.child = document.body.appendChild(document.createElement('iframe')).contentWindow;
          child.data = {x: 1};
          window.own = {x: 2};
        ''', r'''async () => {
  const frame = document.querySelector("iframe");
  const {own} = page;
  const view = () => frame.contentWindow.wrappedJSObject;
  assertEq(page.child, view(), "the view is this script's, not the frame's");
  assertEq(view().HTMLElement, frame.contentWindow.HTMLElement.wrappedJSObject);
  assertEq(view().HTMLElement.prototype, frame.contentWindow.HTMLElement.prototype.wrappedJSObject);
  for (const url of ["/empty", "/page"]) {
    view().data = cloneInto({x: 1, list: [1], f() {}}, view(), {cloneFunctions: true});
    const old = view();
    const {data, document: oldDocument} = old;
    const {list, f} = data;
    const body = oldDocument.body;
    assertEq(1, data.x);
    old.mark = 1;
    const loaded = new Promise(resolve => { frame.onload = resolve; });
    frame.src = url;
    assertEq(1, data.x, "alive until the frame has its next document");
    await loaded;
    for (const use of [() => data.x, () => { data.x = 1; }, () => "x" in data, () => Object.keys(data),
                       () => list[0], () => list.length, () => f(), () => body.textContent,
                       () => oldDocument.title, () => old.mark]) {
      let message = "none";
      try {
        use();
      } catch (error) {
        assertTrue(error instanceof TypeError, `${use}`);
        message = error.message;
      }
      assertEq("can't access dead object", message, `${use}`);
    }
    assertEq(undefined, view().mark, "the new document's window");
    assertEq(undefined, view().data);
    assertEq(view(), page.child, "the page's reference leads to the new document");
    assertEq(view(), view());
    assertEq(frame.contentDocument.body, XPCNativeWrapper(view().document.body));
    assertEq(2, own.x, "the page's own objects live on");
  }
}''')

    def test_removed_frame(self):
        self.run_scripts(r'''
          window.child = document.body.appendChild(document.createElement('iframe')).contentWindow;
          child.eval('window.data = {x: 1}');
          window.kept = child.data;
        ''', r'''async () => {
  const frame = document.querySelector("iframe");
  const {data} = page.child;
  assertEq(data, page.kept);
  frame.remove();
  await new Promise(resolve => setTimeout(resolve, 100));
  let message = "none";
  try {
    data.x;
  } catch (error) {
    message = error.message;
  }
  assertEq("can't access dead object", message);
  // The page still holds the object, and a view made now works.
  assertEq(1, page.kept.x);
  assertEq(page.kept, page.kept);
}''')

    def test_realm_of_new_objects(self):
        """What a content script makes for a frame is of the frame."""
        result = self.run_scripts(r'''
          window.child = document.body.appendChild(document.createElement('iframe')).contentWindow;
        ''', r'''() => {
  const child = document.querySelector("iframe").contentWindow;
  exportFunction(() => 1, child, {defineAs: "f"});
  createObjectIn(child, {defineAs: "made"});
  page.child.clone = cloneInto({list: [1], f() {}}, child, {cloneFunctions: true});
  page.child.byNode = cloneInto({}, child.document.documentElement);
  // The frame's interfaces are other objects than this frame's.
  exportFunction(() => "data:,", child.HTMLCanvasElement.prototype, {defineAs: "toDataURL"});
  assertEq(page.child.Element, XPCNativeWrapper.unwrap(child.Element));
  assertEq(page.child.Element, child.Element.wrappedJSObject);
  page.child.byInterface = cloneInto({}, child.Element.prototype);
}''', r'''[child.document.createElement('canvas').toDataURL() === 'data:,',
          child.byInterface instanceof child.Object, child.f instanceof child.Function, child.made instanceof child.Object,
          child.clone instanceof child.Object, child.clone.list instanceof child.Array,
          child.clone.f instanceof child.Function, child.byNode instanceof child.Object, child.f()]''')
        self.assertEqual(result, [True] * 8 + [1])

    def test_document_open(self):
        self.run_scripts('window.data = {x: 1};', r'''() => {
  const {data} = page;
  for (const use of [() => document.open(), () => document.write("<p>"), () => document.writeln("<p>")]) {
    assertTrue(thrown(use).endsWith("The operation is insecure."));
  }
  page.document.open();
  page.document.write("<p>New</p>");
  page.document.close();
  assertEq(1, data.x);
  assertEq(data, page.data);
  assertEq("New", page.document.body.textContent);
  assertEq(document.body, XPCNativeWrapper(page.document.body));
}''')

    def test_two_frames_scripts(self):
        """Each frame's content script keeps its own view of one object."""
        extension = self.load_extension(
            manifest={'content_scripts': [{'matches': MATCHES, 'js': ['content.js'],
                                           'all_frames': True, 'run_at': 'document_end'}]},
            files={'content.js': r'''
addEventListener("look", () => {
  const {shared} = window.wrappedJSObject.top;
  window.before ??= shared;
  const own = window.own ??= {};
  shared.take(own);
  top.document.body.dataset[top === window ? "top" : "frame"] =
    [shared === window.before, shared === window.wrappedJSObject.top.shared, shared.taken() === own];
});'''})
        extension.startup()
        page = self.open_tab('http://example.com/page')
        self.assertEqual(page.eval(r'''(async () => {
          let taken;
          window.shared = {take(value) { taken = value; }, taken: () => taken};
          const frame = document.createElement('iframe');
          frame.src = '/empty';
          document.body.append(frame);
          await new Promise(resolve => { frame.onload = resolve; });
          for (const target of [window, frame.contentWindow, window, frame.contentWindow]) {
            target.dispatchEvent(new Event('look'));
          }
          return [document.body.dataset.top, document.body.dataset.frame];
        })()'''), ['true,true,true'] * 2)
        self.browser.close_target(page)
        extension.unload()

    # ---- What the page can't do.

    def test_script_objects_are_opaque(self):
        """A return value, an argument, `this`, a property and a handler."""
        result = self.run_scripts(r'''
          window.take = function (...args) { keep(this); args.forEach(keep); return args[0]; };
          window.Take = class { constructor(...args) { args.forEach(keep); } };
          window.handler = new Proxy({}, {
            get(...args) { args.forEach(keep); },
            set(...args) { args.forEach(keep); return true; },
            has(...args) { args.forEach(keep); return false; },
          });
          window.errors = [];
          window.tryAll = value => {
            for (const use of [v => v.x, v => { v.x = 1; }, v => 'x' in v, v => delete v.x,
                               v => Object.keys(v), v => v(), v => new v(), v => `${v}`,
                               v => Object.defineProperty(v, 'x', {value: 1}),
                               v => Object.setPrototypeOf(v, null), v => v instanceof v]) {
              try { keep(use(value)); errors.push('nothing'); } catch (e) { keep(e); errors.push(e.message); }
            }
          };
        ''', r'''() => {
  const own = {secret: 1, f() {}};
  class Own {}
  for (const value of [own, () => {}, Own, [own], new Map(), Symbol.iterator, /r/, browser, browser.runtime,
                       Promise.resolve(own), new Proxy(own, {}), new Error("secret")]) {
    assertTrue(value === page.take(value), "the content script gets its own back");
    page.take.call(value, value);
    new page.Take(value);
    page.property = value;
    page.handler.x = value;
    Object.defineProperty(page, "defined", {value, configurable: true});
    page.take(page.property, page.defined);
  }
  page.take.call(window, document, document.body, location, navigator);
  page.tryAll(own);
  page.tryAll(Own);
  exportFunction(() => browser, window, {defineAs: "giveBrowser"});
  exportFunction(function () { return [this, arguments]; }, window, {defineAs: "giveArguments"});
  exportFunction(Own, window, {defineAs: "Exported"});
  for (const call of ["giveBrowser", "giveArguments"]) {
    page.take(page[call]());
  }
}''', r'''(() => {
  for (const f of [giveBrowser, giveArguments, () => new Exported(), Exported]) {
    try { keep(f()); } catch (e) { keep(e); }
  }
  return errors;
})()''')
        self.assertEqual(len(result), 22)
        for message in result:
            self.assertRegex(message, 'Permission denied to access|is not a (function|constructor)')

    def test_events(self):
        """An event leads the page to none of the content script's objects: its
        XMLHttpRequest has the add-on's host permissions, whoever sends it."""
        result = self.run_scripts(r'''
          window.seen = [];
          window.look = event => {
            try {
              const {target, currentTarget, ports} = event;
              seen.push([target, currentTarget, ports?.[0], ...event.composedPath()].map(
                  object => object?.constructor.name).join());
            } catch (error) {
              seen.push(error.message);
            }
          };
          window.onData = () => seen.push(typeof event);
          Object.defineProperty(window, 'data', {get() { onData(); return 1; }});
          window.onclick = e => { onData(); };
          window.fromPage = f => { addEventListener('mine', () => f(), {once: true}); dispatchEvent(new Event('mine')); };
        ''', r'''async () => {
  const request = new XMLHttpRequest();
  await new Promise(resolve => {
    request.onload = event => {
      page.onData();
      page.data;
      page.look(event);
      assertEq(request, window.event.target, "the script's own window.event");
      resolve();
    };
    request.onloadend = page.look;
    request.open("GET", "/empty");
    request.send();
  });
  const {port1, port2} = new MessageChannel();
  page.look(new MessageEvent("x", {ports: [port1]}));
  page.look(new MessageEvent("x", {source: port1}));
  page.look(new MouseEvent("x", {relatedTarget: request}));
  await new Promise(resolve => {
    port1.onmessage = event => { page.onData(); page.look(event); resolve(); };
    port2.postMessage(1);
  });
  page.look(new Event("x"));
  document.body.addEventListener("x", event => { page.onData(); page.look(event); });
  document.body.dispatchEvent(new Event("x"));
  // The page's own event, before and after a content script's.
  document.body.click();
  exportFunction(() => {
    assertEq("mine", window.event.type);
    document.body.dispatchEvent(new Event("x"));
    page.onData();
  }, window, {defineAs: "inPage"});
  page.fromPage(page.inPage);
}''', 'seen')
        denied = 'Permission denied to access property "target"'
        body = 'HTMLBodyElement,HTMLBodyElement,,HTMLBodyElement,HTMLHtmlElement,HTMLDocument,Window'
        self.assertEqual(result, ['undefined'] * 2 + [denied] * 5 + ['undefined', denied, ',,',
                                                                     'object', body, 'object',
                                                                     'object', body, 'object'])

    def test_page_functions_as_listeners(self):
        """The page's own functions, and those exported to it, as listeners that
        a content script adds through the page's objects. The page crashed."""
        result = self.run_scripts(r'''
          window.log = [];
          window.listener = event => { keep(event); log.push(event.type); };
          window.object = {handleEvent: listener};
          window.later = () => { log.push('timer'); };
        ''', r'''() => {
  const {addEventListener} = page.EventTarget.prototype;
  for (const listener of [page.listener, page.object,
                          exportFunction(event => page.log.push(`content ${event.type}`), window)]) {
    page.addEventListener("one", listener);
    addEventListener.call(page.document, "two", listener);
  }
  page.onclick = page.listener;
  page.removeEventListener("one", page.object);
  page.setTimeout(page.later, 0);
}''', r'''(async () => {
  dispatchEvent(new Event('one'));
  document.dispatchEvent(new Event('two'));
  dispatchEvent(new Event('click'));
  await new Promise(resolve => setTimeout(resolve, 20));
  return log;
})()''')
        self.assertEqual(sorted(result),
                         ['click', 'content one', 'content two', 'one', 'timer', 'two', 'two'])

    def test_page_objects_come_back(self):
        """An event or an error of the page's own goes through a content script
        unchanged, as for an add-on that wraps the page's functions."""
        result = self.run_scripts('', r'''() => {
  const add = page.EventTarget.prototype.addEventListener;
  exportFunction(function (type, listener, options) {
    return add.call(this, type, exportFunction(function (event) {
      keepView(event);
      return listener.call(this, event);
    }, window), options);
  }, page.EventTarget.prototype, {defineAs: "addEventListener"});
  const keepView = event => assertEq(event, XPCNativeWrapper(event.wrappedJSObject));
  const {fetch} = page;
  exportFunction((url, options) => fetch.call(page, url, options), window, {defineAs: "fetch"});
  const {querySelector} = page.Document.prototype;
  exportFunction(function (selector) { return querySelector.call(this, selector); },
                 page.Document.prototype, {defineAs: "querySelector"});
}''', r'''(async () => {
  const request = new XMLHttpRequest();
  request.open('GET', '/empty');
  const seen = await new Promise(resolve => {
    let first;
    request.addEventListener('readystatechange', event => { first ??= event; });
    request.addEventListener('load', event => resolve(
        [event instanceof ProgressEvent, event.target === request, first.target === request]));
    request.send();
  });
  const {port1, port2} = new MessageChannel();
  const moved = new MessageChannel().port1;
  seen.push(await new Promise(resolve => {
    port1.addEventListener('message', event => resolve(event.ports[0] instanceof MessagePort));
    port1.start();
    port2.postMessage(1, [moved]);
  }));
  const controller = new AbortController();
  const aborted = fetch('/empty', {signal: controller.signal}).catch(error => error);
  controller.abort();
  const error = await aborted;
  seen.push(error === controller.signal.reason, error.name);
  try { document.querySelector('!'); } catch (e) { seen.push(e instanceof DOMException, e.name); }
  return seen;
})()''')
        self.assertEqual(result, [True] * 5 + ['AbortError', True, 'SyntaxError'])

    def test_hostile_buffer(self):
        """cloneInto() reads the buffer of the page's array as the page's."""
        self.run_scripts(r'''
          window.evil = {get then() { keep(this); }, toString() { keep(this); return 'evil'; }};
          const bytes = new Uint8Array(8);
          for (const object of [bytes, bytes.buffer]) {
            object[Symbol.toStringTag] = 'Object';
            Object.defineProperty(object, 'x', {enumerable: true, get() { keep(this); throw evil; }});
          }
          window.data = {bytes, buffer: bytes.buffer, view: new DataView(bytes.buffer)};
        ''', r'''async () => {
  for (const view of [page.data, page.data.bytes, page.data.buffer, page.data.view]) {
    let error = null;
    try {
      const clone = cloneInto(view, window, {cloneFunctions: true, wrapReflectors: true});
      assertEq(undefined, (clone.bytes ?? clone).x);
    } catch (e) {
      error = e;
    }
    assertEq(null, error);
  }
  const clone = cloneInto(page.data, window);
  assertEq(clone.buffer, clone.bytes.buffer, "one buffer");
  assertEq(clone.buffer, clone.view.buffer, "one buffer");
}''')

    def test_buffer_that_grows(self):
        """A getter of the page makes the buffer longer while cloneInto() reads
        it: once, this ended the process."""
        self.run_scripts(r'''
          window.growing = Kind => {
            const buffer = new ArrayBuffer(8, {maxByteLength: 4096});
            return {a: new Kind(buffer), get b() { buffer.resize(4096); return 0; }, c: new Kind(buffer)};
          };
          window.noKeys = new Proxy({}, {ownKeys() { throw new Error('no keys'); }});
        ''', r'''() => {
  for (const Kind of [DataView, Uint8Array]) {
    thrown(() => cloneInto(page.growing(page[Kind.name]), window));
    const buffer = new ArrayBuffer(8, {maxByteLength: 4096});
    thrown(() => cloneInto({a: new Kind(buffer), get b() { buffer.resize(4096); return 0; }, c: new Kind(buffer)}, window));
  }
  for (const none of [page.noKeys, new Proxy({}, {}), Promise.resolve(1)]) {
    assertEq("Encountered unsupported value type writing stack-scoped structured clone",
             thrown(() => cloneInto({none}, window)));
  }
}''')

    def test_hostile_getters_and_traps(self):
        self.run_scripts(r'''
          const spy = name => function (...args) { keep(this); args.forEach(keep); return Reflect[name](...args); };
          const traps = {};
          for (const name of Object.getOwnPropertyNames(Reflect)) traps[name] = spy(name);
          window.trapped = new Proxy({x: 1, f() { keep(this); }}, traps);
          window.trappedFunction = new Proxy(function () {}, traps);
          window.accessors = {
            get x() { keep(this); return this; },
            set x(value) { keep(this); keep(value); },
            get length() { keep(this); throw {get message() { keep(this); return this; }}; },
            toString() { keep(this); return this; },
            valueOf() { keep(this); return this; },
            [Symbol.toPrimitive](hint) { keep(this); keep(hint); return 'text'; },
            get [Symbol.toStringTag]() { keep(this); throw this; },
            [Symbol.iterator]() {
              keep(this);
              return {next: (...args) => { args.forEach(keep); return {done: true}; }};
            },
          };
          window.badPrototype = new Proxy({}, {getPrototypeOf() { throw accessors; }});
        ''', r'''() => {
  for (const view of [page.trapped, page.accessors, page.trappedFunction, page.badPrototype]) {
    for (const use of [v => v.x, v => { v.x = {own: 1}; }, v => "x" in v, v => Object.keys(v),
                       v => Object.getOwnPropertyDescriptors(v), v => `${v}`, v => [...v],
                       v => Object.getPrototypeOf(v), v => Object.defineProperty(v, "y", {value: {}}),
                       v => delete v.x, v => v({own: 1}), v => new v({own: 1}), v => v.f({own: 1}),
                       v => Object.prototype.toString.call(v), v => cloneInto(v, window),
                       v => cloneInto({v}, window), v => exportFunction(() => {}, v, {defineAs: "z"}),
                       v => structuredClone(v), v => window.postMessage(v, "*"),
                       v => Object.setPrototypeOf(v, {}), v => Object.freeze(v),
                       v => v instanceof page.Object, v => ({}) instanceof v,
                       v => document.body.append(v), v => new CustomEvent("x", v)]) {
      try {
        use(view);
      } catch (error) {
        assertTrue(Object(error) !== error || error.wrappedJSObject === error ||
                   error instanceof Object || error instanceof DOMException, "a view or the content script's own");
        try {
          String(error?.message);
        } catch {}
      }
    }
  }
}''')

    def test_patched_builtins(self):
        """The browser's own code runs none of the page's."""
        result = self.run_scripts(r'''
          window.data = {list: [1, 2], nested: {x: 1}};
          window.useExported = () => exported({a: 1}, [2]);
          window.patchAll = () => {
            for (const name of ['Proxy', 'Promise', 'DOMException', 'Error', 'Map', 'Set', 'Array',
                                'Function', 'Date', 'structuredClone']) patch(window, name);
            const builtins = [
              [prototypes[0], ['push', 'concat', 'map', 'forEach', 'indexOf', 'slice', 'join', Symbol.iterator]],
              [prototypes[1], ['call', 'apply', 'bind', 'toString']],
              [prototypes[2], ['then', 'catch', 'finally']],
              [prototypes[3], ['get', 'set', 'has', 'entries', 'forEach', Symbol.iterator]],
              [prototypes[4], ['add', 'has', 'values', Symbol.iterator]],
              [Reflect, ownKeys(Reflect).filter(name => name !== Symbol.toStringTag)],
              [Object, ['defineProperty', 'getOwnPropertyDescriptor', 'getPrototypeOf', 'keys', 'create', 'assign']],
              [pagePrototype, ['toString', 'valueOf', 'hasOwnProperty']],
              // Where a script looks up a property that its own object lacks.
              [pagePrototype, ['0', '1', 'then', 'message', 'get', 'set', 'value', 'writable',
                               'enumerable', 'configurable']],
            ];
            // By index: the arrays' iterator is one of them.
            for (let i = 0; i < builtins.length; i++) {
              const object = builtins[i][0], names = builtins[i][1];
              for (let j = 0; j < names.length; j++) patch(object, names[j]);
            }
            // Each spy works: what is called on `control` is the page's builtin.
            control.forEach(1);
            control.promise.then(2);
            control.map.get(3);
          };
          window.control = [];
          control.promise = Promise.resolve();
          control.map = new Map();
        ''', r'''async () => {
  page.patchAll();
  assertEq(1, page.data.nested.x);
  assertEq(2, page.data.list.length);
  page.data.nested.y = 2;
  assertDeepEq(["x", "y"], Object.keys(page.data.nested));
  page.clone = cloneInto({a: {b: [1]}, m: new Map([[1, {c: 1}]]), s: new Set([1]), d: new Date(3),
                          f: n => n + 1}, window, {cloneFunctions: true});
  exportFunction((object, list) => object.a + list[0], window, {defineAs: "exported"});
  assertEq(3, page.useExported());
  exportFunction(() => { throw new Error("secret"); }, window, {defineAs: "ownError"});
  exportFunction(async () => ({secret: 1}), window, {defineAs: "later"});
  for (const name of ["ownError", "later"]) {
    try {
      page[name]();
    } catch (error) {
      assertEq("An exception was thrown", error.message);
    }
  }
  assertEq(4, page.clone.f(3));
  createObjectIn(window, {defineAs: "made"});
  XPCNativeWrapper(page.data);
  document.body.wrappedJSObject.expando = {own: 1};
}''', r'''(unpatch(), keep(made), keep(clone), keep(document.body.expando),
          [clone.a.b[0], clone.m.get(1).c, clone.s.has(1), clone.d.getTime(), clone.f(1),
           data.nested.y, [control, control.promise, control.map, 1, 2, 3].every(x => kept.has(x))])''')
        self.assertEqual(result, [1, 1, True, 3, 2, 2, True])

    def test_callers_and_stack(self):
        """Function.caller, arguments.callee.caller and V8's call sites."""
        self.run_scripts(r'''
          window.look = new Function('keep', `return function look() {
            try {
              for (let f = look, i = 0; f && i < 20; i++) { keep(f); keep(f.arguments); f = f.caller; }
              keep(arguments.callee.caller);
            } catch (e) { keep(e); }
            return new Error('x').stack;
          }`)(keep);
          Error.prepareStackTrace = (error, sites) => {
            keep(error);
            for (const site of sites) {
              keep(site);
              keep(site.getThis());
              keep(site.getFunction());
            }
            return 'stack';
          };
          window.accessor = {get x() { return look(); }, toString() { return look(); }};
          window.outer = new Function('return through()');
        ''', r'''() => {
  function sloppy() {
    page.look();
    page.accessor.x;
    String(page.accessor);
    cloneInto(page.accessor, window, {cloneFunctions: true});
  }
  sloppy();
  exportFunction(sloppy, window, {defineAs: "through"});
  page.outer();
}''', 'through(), outer(), look(), null')

    def test_stack_overflow(self):
        """An error of a full stack inside the browser's code is the page's."""
        self.run_scripts(r'''
          let tries = 0;
          window.deep = use => {
            try { deep(use); } catch (e) { keep(e); }
            if (tries++ < 200) {
              try { keep(use()); } catch (e) { keep(e); }
            }
          };
          window.recurse = () => recurse();
          window.reset = () => { tries = 0; };
        ''', r'''() => {
  exportFunction(object => ({own: object}), window, {defineAs: "exported"});
  exportFunction(async () => ({}), window, {defineAs: "later"});
  exportFunction(() => { throw new Error("secret"); }, window, {defineAs: "ownError"});
  exportFunction(function again() { return page.exported2(); }, window, {defineAs: "exported2"});
  page.opaque = {};
  let error;
  try {
    page.recurse();
  } catch (e) {
    error = e;
  }
  assertEq("RangeError", error.name);
  assertFalse(error instanceof RangeError, "the page's own error, as a view");
}''', r'''(() => {
  for (const use of [() => exported({}), () => exported(document.body), () => new exported(),
                     later, ownError, exported2, () => opaque.x, () => opaque.x = {}]) {
    reset();
    deep(use);
  }
})()''')

    def test_reentrancy(self):
        """The page calls back into the content script from inside its calls."""
        result = self.run_scripts(r'''
          let depth = 0;
          window.again = {
            get x() {
              if (++depth > 20) return 'end';
              keep(clone({get y() { return again.x; }, list: [again2, depth]}));
              return depth;
            },
          };
          const again2 = new Proxy({}, {get() { return again.x; }, ownKeys() { again.x; return []; }});
          window.swap = {
            get first() {
              delete window.exported;
              window.target = new Proxy({}, {defineProperty(...args) { args.forEach(keep); return true; }});
              swap.second = clone;
              return 1;
            },
            second: {x: 1},
          };
        ''', r'''() => {
  exportFunction(value => cloneInto({copy: value.y, list: [1]}, window), window, {defineAs: "clone"});
  assertTrue(page.again.x > 0);
  exportFunction(() => {}, window, {defineAs: "exported"});
  // The first getter changes what the clone reads next.
  assertTrue(/Function/.test(thrown(() => cloneInto(page.swap, window))));
  assertTrue(thrown(() => exportFunction(() => {}, page.target, {defineAs: "x"})) !== null,
             "a Proxy is no target");
  // The page changes an object while an exported function has it.
  exportFunction(object => {
    page.change(object);
    return object.now;
  }, window, {defineAs: "changing"});
  page.change = cloneInto({f: object => { object.now = {own: 1}; }}, window, {cloneFunctions: true}).f;
}''', r'''(() => { const object = {}; keep(changing(object)); keep(object);
                   return typeof object.now; })()''')
        self.assertEqual(result, 'object')

    def test_thenables(self):
        self.run_scripts(r'''
          window.thenable = {then(...args) { keep(this); args.forEach(keep); }};
          window.badThen = {get then() { keep(this); throw this; }};
          window.sub = new (class Sub extends Promise {
            then(...args) { keep(this); args.forEach(keep); return super.then(...args); }
            static get [Symbol.species]() { return function (f) { keep(f); f(keep, keep); }; }
          })(resolve => resolve({x: 1}));
        ''', r'''async () => {
  const own = {own: 1};
  for (const name of ["thenable", "badThen", "sub"]) {
    Promise.resolve(page[name]).catch(() => {});
    Promise.resolve(own).then(() => page[name]).catch(() => {});
    try {
      page[name].then(() => own, () => own);
    } catch {}
    exportFunction(async () => page[name], window, {defineAs: "later"});
    page.later();
  }
  page.ownPromise = Promise.resolve(own);
  page.ownRejection = Promise.reject(own);
  await new Promise(resolve => setTimeout(resolve, 100));
}''', r'''(async () => {
  for (const promise of [ownPromise, ownRejection]) {
    keep(promise);
    await promise.then(keep, keep);
  }
})()''')

    def test_page_gets_its_own_interfaces(self):
        """What Firefox gives the page for the script's view of them."""
        self.run_scripts(r'''
          document.body.append(document.createElement('iframe'));
          window.isMine = (value, name) => value === eval(name);
          window.read = value => value.name;
        ''', r'''async () => {
  for (const name of ["Element", "Node", "Document", "EventTarget", "Blob", "Window"]) {
    assertEq(true, page.isMine(window[name], name), name);
    assertEq(true, page.isMine(window[name].prototype, `${name}.prototype`), name);
  }
  const frame = document.querySelector("iframe").contentWindow;
  assertEq(true, page.isMine(frame.Element, "document.querySelector('iframe').contentWindow.Element"));
  globalThis.Element2 = class Element2 {};
  for (const own of [globalThis.Element2, function Element() {}, class Element {}]) {
    assertEq("threw", (() => { try { return page.read(own); } catch { return "threw"; } })());
  }
}''')

    def test_waits_for_page_promises(self):
        """One after another, each settled by the page's own code."""
        self.run_scripts(r'''
          window.later = value => new Promise(resolve => setTimeout(() => resolve(value), 1));
          window.fetched = () => fetch("/empty").then(() => later(1));
        ''', r'''async () => {
  for (let i = 0; i < 3; i++) {
    assertEq(i, await page.later(i));
    assertEq(i, (await page.later(cloneInto({i}, window))).i);
    assertEq(1, await page.fetched());
    assertEq(i, await new Promise(resolve => page.later(i).then(resolve)));
    assertEq(i, await page.Promise.resolve(i));
  }
}''')

    def test_frame_goes_away(self):
        """The page removes a frame while the frame's content script is in the
        page's code."""
        extension = self.load_extension(
            manifest={'content_scripts': [{'matches': ['http://example.com/empty'], 'js': ['content.js'],
                                           'all_frames': True, 'run_at': 'document_end'}]},
            files={'content.js': r'''addEventListener("go", () => {
  const page = window.wrappedJSObject;
  exportFunction(value => value, page.parent, {defineAs: "fromFrame"});
  const {data} = page;
  const out = parent.document.body.dataset;
  (async () => { out.late = await page.later; })();
  page.parent.fromFramePromise = new Promise(resolve => { window.settle = resolve; });
  const tries = [() => data.x, () => data.x, () => data.list[0], () => data.f(), () => Object.keys(data),
                 () => page.parent.document.title, () => cloneInto({}, window),
                 () => exportFunction(() => {}, window), () => window.wrappedJSObject,
                 () => document.body.wrappedJSObject];
  const results = [];
  for (const use of tries) {
    try {
      results.push(use());
    } catch (error) {
      results.push(error.message);
    }
  }
  settle(1);
  out.results = JSON.stringify(results);
});'''})
        extension.startup()
        page = self.open_tab('http://example.com/page')
        self.assertEqual(page.eval(r'''(async () => {
          const frame = document.createElement('iframe');
          frame.src = '/empty';
          document.body.append(frame);
          await new Promise(resolve => { frame.onload = resolve; });
          let settle;
          frame.contentWindow.data = {get x() { frame.remove(); return 1; }, list: [1], f() {}};
          frame.contentWindow.later = new Promise(resolve => { settle = resolve; });
          frame.contentWindow.dispatchEvent(new Event('go'));
          settle(5);
          let fromScript = 'pending';
          fromFramePromise.then(() => { fromScript = 'settled'; });
          await new Promise(resolve => setTimeout(resolve, 100));
          const {results, late} = document.body.dataset;
          try { fromFrame({}); } catch (e) { return [JSON.parse(results), late ?? null, fromScript, e.message]; }
        })()'''), [[1] + ["can't access dead object"] * 9, None, 'pending', "can't access dead object"])
        self.browser.close_target(page)
        extension.unload()

    def test_two_add_ons(self):
        """What one add-on gives the page is the page's for the other."""
        first = self.load_extension(
            manifest={'content_scripts': [{'matches': MATCHES, 'js': ['content.js'],
                                           'run_at': 'document_end'}]},
            files={'content.js': '''
window.wrappedJSObject.fromFirst = {secret: 1};
exportFunction(() => ({secret: 2}), window, {defineAs: "first"});
browser.test.sendMessage("done");'''})
        second = self.load_extension(
            manifest={'content_scripts': [{'matches': MATCHES, 'js': ['content.js'],
                                           'run_at': 'document_end'}]},
            files={'content.js': '''
addEventListener("go", () => {
  const page = window.wrappedJSObject;
  for (const object of [page.fromFirst, page.first()]) {
    browser.test.assertThrows(() => object.secret, /Permission denied to access property/);
  }
  browser.test.sendMessage("done");
});'''})
        first.startup()
        second.startup()
        page = self.open_tab('http://example.com/page')
        first.await_message('done')
        page.eval('dispatchEvent(new Event("go")); 0')
        second.await_message('done')
        self.browser.close_target(page)
        first.unload()
        second.unload()

    def test_user_script(self):
        """An api_script's cloneInto() and exportFunction() for its user script."""
        extension = self.load_extension(
            manifest={'permissions': MATCHES, 'user_scripts': {'api_script': 'api.js'}},
            background=JS('''async () => {
  await browser.userScripts.register({js: [{file: "user.js"}], matches: ["http://example.com/*"]});
  browser.test.sendMessage("ready");
}'''),
            files={
                'api.js': '''browser.userScripts.onBeforeScript.addListener(({global}) => {
  // The user script gets the page's objects as the page's, whoever hands them over.
  const made = document.createElement("script");
  made.textContent = "window.pageData = {x: 1, f: () => 1}";
  document.documentElement.append(made);
  for (const [name, value] of [["data", window.wrappedJSObject.pageData], ["pageF", window.wrappedJSObject.pageData.f]]) {
    try { global[name] = value; } catch {}
  }
  global.cloned = cloneInto({list: [1]}, global);
  exportFunction(n => n + 1, global, {defineAs: "next"});
  exportFunction(target => { exportFunction(() => 5, target, {defineAs: "five"}); }, global, {defineAs: "install"});
});''',
                'user.js': '''const target = {};
install(target);
let refused = false;
try { install(Object.freeze({})); } catch (error) { refused = error instanceof Error; }
const reached = [];
for (const use of [() => data.x, () => data.f(), () => pageF(),
                   () => pageF.constructor("return [typeof pageData, typeof next, typeof browser]")(),
                   () => typeof pageData]) {
  try { reached.push(String(use())); } catch {}
}
document.body.dataset.user = JSON.stringify([reached.join(), target.five(), refused,
  cloned.list[0], next(1), cloned.constructor === Object, cloned.list.constructor === Array,
  next.constructor === Function, typeof browser]);''',
            })
        extension.startup()
        extension.await_message('ready')
        page = self.open_tab('http://example.com/empty')
        found = wait_for(lambda: page.eval('document.body.dataset.user'), what='the user script')
        self.assertEqual(found, 
                         '["1,1,1,object,undefined,undefined,undefined",5,true,1,2,true,true,true,"undefined"]')
        self.browser.close_target(page)
        extension.unload()

    def test_user_script_objects(self):
        """What the api_script gets of its user script's objects. What it
        expects is what Firefox 162 gave, except where a comment says so."""
        extension = self.load_extension(
            manifest={'permissions': MATCHES + ['storage'], 'user_scripts': {'api_script': 'api.js'}},
            background=JS("""async () => {
  browser.runtime.onMessage.addListener(async message => message);
  await browser.userScripts.register({js: [{file: "user.js"}], matches: ["http://example.com/*"]});
  browser.test.sendMessage("ready");
}"""),
            files={'api.js': r"""
const eq = (expected, actual, name) =>
  browser.test.assertEq(JSON.stringify(expected), JSON.stringify(actual), name);
browser.userScripts.onBeforeScript.addListener(script => {
  script.defineGlobals({
    async take(value) {
      const bare = value.wrappedJSObject;
      eq(["plain", "list", "nested", "date", "map", "node"], Object.keys(value), "the names");
      eq([undefined, undefined, undefined], [value.f, value.getter, value.proxy], "hidden");
      eq(false, "f" in value || "getter" in value || "proxy" in value, "not in it");
      browser.test.assertTrue(value.toString === Object.prototype.toString, "no toString of its own");
      eq([1, null, 3], value.list, "a function in an array");
      eq([false, 3], [1 in value.list, value.list.length], "is a hole");
      browser.test.assertTrue(value.list.map === Array.prototype.map, "no map of its own");
      eq([undefined, 2], [value.nested.f, value.nested.x], "further in");
      eq([true, true, true], [value.date instanceof Date, value.map.get("a") === 1,
                              value.node === document.documentElement], "the others");
      eq([true, false, false],
         ["wrappedJSObject" in value, Object.keys(value).includes("wrappedJSObject"),
          Object.getOwnPropertyDescriptor(value, "wrappedJSObject").enumerable], "wrappedJSObject");
      eq(0, bare.called(), "no trap ran");
      eq([2, 5, "mine", 7], [bare.f(1), bare.getter, String(bare), bare.proxy.x], "behind wrappedJSObject");
      eq([1, 9], [bare.list[1](), bare.nested.f()], "and further in");
      browser.test.assertTrue(bare === value.wrappedJSObject && bare.nested === bare.nested, "the same each time");
      browser.test.assertTrue(bare.list === value.list.wrappedJSObject, "either way");
      bare.plain = 2;
      eq(2, bare.plain, "written");
      // The browser's functions take the plain values.
      await browser.storage.local.set({value: value.nested});
      eq({value: {x: 2}}, await browser.storage.local.get("value"), "stored");
      eq({x: 2, list: [1, null, 3]},
         await browser.runtime.sendMessage({...value.nested, list: value.list}), "sent");
      eq({x: 2}, structuredClone(value.nested), "cloned");
      // What the user script's function returns or gives a callback is filtered again.
      eq([undefined, 1], [(f => f?.f)(script.global.make()), script.global.make().x], "a result");
      return script.export([value, bare]);
    },
    takeProxy(array, object, called) {
      eq(0, called(), "no trap on the way in");
      eq([true, undefined, undefined, 0], [Array.isArray(array), array.length, array[0], Object.keys(array).length], "an array");
      eq([undefined, 0], [object.x, Object.keys(object).length], "an object");
      eq(0, called(), "without a trap");
      eq(["in", 8], [array.wrappedJSObject[0], object.wrappedJSObject.x], "behind it");
      return object;
    },
    done: problem => {
      browser.test.assertEq("", problem, "the user script");
      browser.test.sendMessage("done");
    },
  });
});""",
                   'user.js': r"""(async () => {
  let called = 0;
  // Counts every trap that runs, and has none, so that each does what it does without a handler.
  const loud = new Proxy({}, {get() { called++; }});
  const value = {
    plain: 1, list: [1, () => 1, 3], nested: {x: 2, f: () => 9}, date: new Date(0), map: new Map([["a", 1]]),
    node: document.documentElement, f: n => n + 1, get getter() { return 5; }, proxy: new Proxy({x: 7}, loud),
    toString: () => "mine", called: () => called,
  };
  value.list.map = () => "mine";
  window.make = () => ({x: 1, f() {}});
  const problems = [];
  const [same, bare] = await take(value).catch(error => [String(error)]);
  if (same !== value || bare !== value) problems.push("another object came back");
  if (value.plain !== 2) problems.push("no write came through");
  const proxy = new Proxy({x: 8}, loud);
  const before = called;
  if (takeProxy(new Proxy(["in"], loud), proxy, () => called - before) !== proxy) problems.push("another Proxy came back");
  done(problems.join());
})().catch(error => done(String(error)));"""})
        extension.startup()
        extension.await_message('ready')
        page = self.open_tab('http://example.com/empty')
        extension.await_message('done')
        self.browser.close_target(page)
        extension.unload()

    # ---- What add-ons of addons.mozilla.org do.

    def test_like_real_add_ons(self):
        result = self.run_scripts(r'''
          window.sentinel = {ready: 1};
          window.player = {getQuality: () => 'hd720', setQuality(q) { this.quality = q; }};
          window.originalSend = function (data) { return 'sent ' + data; };
          window.Canvas = class { read() { return 'real'; } };
          document.addEventListener('settings', e => { window.settings = e.detail; });
        ''', r'''() => {
  // User-script managers: unsafeWindow, and what a script gives the page.
  const unsafeWindow = typeof window.wrappedJSObject === "undefined" ? window : window.wrappedJSObject;
  unsafeWindow.hooked = exportFunction((...args) => args.length, unsafeWindow);

  // Content blockers: a sentinel that their injected script leaves.
  assertEq(1, unsafeWindow.sentinel.ready);
  delete unsafeWindow.sentinel;

  // Video add-ons: the page's player, and their settings for it.
  const player = unsafeWindow.player;
  assertEq("hd720", player.getQuality());
  player.setQuality("hd1080");
  unsafeWindow.preferences = cloneInto({volume: {level: 5}}, window);
  assertEq(player, XPCNativeWrapper(player));

  // Style add-ons: a style sheet of the page's, and a detail for its script.
  const sheet = new unsafeWindow.CSSStyleSheet();
  sheet.replaceSync("#text { color: rgb(1, 2, 3); }");
  document.adoptedStyleSheets.wrappedJSObject.push(sheet);
  assertEq("rgb(1, 2, 3)", getComputedStyle(document.getElementById("text")).color);
  document.dispatchEvent(new CustomEvent("settings", {
    detail: cloneInto({dark: true}, document.defaultView),
  }));

  // Privacy add-ons: a page's function and getter behind their own.
  const send = unsafeWindow.originalSend;
  exportFunction(function (data) {
    return send.call(this, data + "!");
  }, window, {defineAs: "send"});
  const read = unsafeWindow.Canvas.prototype.read;
  unsafeWindow.Canvas.prototype.read = new unsafeWindow.Proxy(read, cloneInto({
    apply: (target, thisArg, args) => "fake " + args.length,
  }, window, {cloneFunctions: true}));
  Object.defineProperty(unsafeWindow.Navigator.prototype, "platform", {
    get: exportFunction(() => "Test platform", window),
    configurable: true,
    enumerable: true,
  });
}''', r'''(() => {
  for (const value of [hooked, preferences, settings, send, Canvas.prototype.read]) keep(value);
  return [hooked(1, 2), typeof sentinel, player.quality, preferences.volume.level, settings.dark,
          send('a'), new Canvas().read(1), navigator.platform];
})()''')
        self.assertEqual(result, [2, 'undefined', 'hd1080', 5, True, 'sent a!', 'fake 1',
                                  'Test platform'])


class OtherProcessTest(FirefoxTest):
    """A frame of another site, whose window is a stand-in here."""

    hosts = ('example.com', 'other.test')
    routes = {'/page': (200, HTML, b'<!DOCTYPE html><iframe src="http://other.test/other"></iframe>'),
              '/other': (200, HTML, b'<!DOCTYPE html>Other')}

    def test_other_process(self):
        extension = self.load_extension(
            manifest={'content_scripts': [{'matches': MATCHES, 'js': ['content.js']}]},
            files={'content.js': CONTENT.replace('%s', r'''() => {
  const other = page.frames[0];
  for (const use of [() => other.document, () => { other.x = 1; }, () => other.location.href, () => other.eval,
                     () => Object.defineProperty(other, "x", {value: 1}), () => delete other.x,
                     () => cloneInto({}, other), () => exportFunction(() => {}, other)]) {
    assertTrue(thrown(use) !== null, String(use));
  }
  assertEq(null, Object.getPrototypeOf(other));
  assertFalse(Reflect.setPrototypeOf(other, {}));
  assertEq(1, page.frames.length);
  page.other = other;
  page.other = document.querySelector("iframe").contentWindow;
}''')})
        extension.startup()
        page = self.open_tab('http://example.com/page')
        wait_for(lambda: [target for target in self.browser.targets() if target['type'] == 'iframe'],
                 what="the frame's own process")
        page.eval('dispatchEvent(new Event("go")); 0')
        extension.await_message('done')
        self.assertTrue(page.eval('other === frames[0]'))
        self.browser.close_target(page)
        extension.unload()


class OtherOriginTest(FirefoxTest):
    """A frame of another origin in the page's own process, where only the
    browser's checks are between the two. Android has such frames, and desktop
    once it is short of memory."""

    hosts = ('example.com', 'other.test')
    browser_args = (*FirefoxTest.browser_args, '--disable-site-isolation-trials',
                    '--disable-features=OriginKeyedProcessesByDefault,IsolateSandboxedIframes')
    routes = {
        '/page': (200, HTML, b'''<!DOCTYPE html><script>
window.keep = value => { window.last = value; };
window.take = (...args) => { window.args = args; };
window.other = () => frames[0];
window.caught = f => { try { return [f()]; } catch (e) { return [e instanceof Error, e.message]; } };
</script><iframe></iframe>'''),
        '/other': (200, HTML, b'''<!DOCTYPE html>Other<script>
addEventListener('message', e => {
  e.source.postMessage([location instanceof Location, Object.getPrototypeOf(location) === Location.prototype,
                        navigator instanceof Navigator], '*');
});
</script>'''),
    }

    def test_other_origin(self):
        extension = self.load_extension(
            manifest={'content_scripts': [{'matches': MATCHES, 'js': ['content.js'],
                                           'run_at': 'document_end'}]},
            files={'content.js': CONTENT.replace('%s', r'''() => {
  const own = document.querySelector("iframe").contentWindow;
  const other = page.other();
  for (const view of [other, other.location]) {
    assertEq(null, Object.getPrototypeOf(view));
    assertFalse(Reflect.setPrototypeOf(view, {}));
    assertFalse(Reflect.setPrototypeOf(view, page.Object.prototype));
    assertTrue(Reflect.setPrototypeOf(view, null));
    assertFalse(view instanceof Window);
    assertFalse(view instanceof page.Window);
    assertFalse(view instanceof page.Object);
  }
  for (const use of [() => other.document, () => { other.x = 1; }, () => other.location.href, () => other.eval,
                     () => Object.defineProperty(other, "x", {value: 1}), () => delete other.x]) {
    assertTrue(thrown(use) !== null, String(use));
  }
  for (const target of [own, other, own.location]) {
    assertEq("Permission denied to export function into scope", thrown(() => exportFunction(() => {}, target)));
    assertEq("Permission denied to clone object into scope", thrown(() => cloneInto({}, target)));
    assertEq("Permission denied to create object in the target scope", thrown(() => createObjectIn(target)));
  }

  // The first that the page's world sees of the frame's location.
  page.keep(own.location);
  let calls = 0;
  exportFunction(() => ++calls, window, {defineAs: "strict"});
  exportFunction(object => {
    assertTrue(thrown(() => object.document ?? object.href) !== null);
    return ++calls;
  }, window, {defineAs: "lax", allowCrossOriginArguments: true});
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
        denied = [True, 'Permission denied to pass object to exported function']
        self.assertEqual(page.eval('''[
          caught(() => strict(frames[0])), caught(() => strict(1, frames[0].location)),
          caught(() => strict.call(frames[0])), caught(() => strict({})), caught(() => lax(frames[0])),
          caught(() => lax(frames[0].location)), caught(() => last.href)[1].includes('cross-origin'),
        ]'''), [denied, denied, denied, [1], [2], [3], True])
        # The frame's location is still of the frame.
        self.assertEqual(page.eval('''new Promise(resolve => {
          addEventListener('message', e => resolve(e.data), {once: true});
          frames[0].postMessage(1, '*');
        })'''), [True, True, True])
        self.browser.close_target(page)
        extension.unload()


if __name__ == '__main__':
    unittest.main()
