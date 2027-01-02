"""Firefox's ExtensionTestUtils, for Firefox's own WebExtensions tests ported
to this harness (dubna's webextensions/README.md, "Test score"; the ports are
in firefox/, and firefox_tests.py runs them).

A Firefox test loads add-ons with `ExtensionTestUtils.loadExtension({manifest,
background, files})` and checks them with `browser.test.*` calls inside the
add-on. A port keeps the add-on's code and its `browser.test` calls as Firefox
has them, and turns the test's own steps into Python:

    extension = self.load_extension(manifest={...}, background=JS('''() => {
        browser.test.assertEq("object", typeof browser.scripting);
        browser.test.sendMessage("background-done");
    }'''))
    extension.startup()
    extension.await_message('background-done')
    extension.unload()

As in Firefox, the add-on gets the default name, version and manifest version,
a Gecko ID when it has none, and its background as a script of a random name;
`JS(source)` is a function's source, which runs as `(source)()`. The add-on is
loaded and removed while the browser runs (DevTools' Extensions domain, over
the debugging pipe); `incognito_override='spanning'` loads it with access to
private windows already granted, as Firefox does. As in Firefox, such an
add-on is temporary: a browser restart (`restart_browser()`, Firefox's
promiseRestartManager()) removes it. One that a test loads with
`use_addon_manager='permanent'` restarts the browser to load it with
--load-extension, as the corpus loads add-ons, and so it stays across
restarts. `on_message()` is Firefox's `extension.onMessage()`.
A test class's `hosts` and `routes` stand for Firefox's test servers, and
`open_tab()` and `load_url()` for its content pages.

The add-on's pages, background and content scripts get Firefox's `browser.test`
(`assertEq`, `assertTrue`, `assertFalse`, `assertDeepEq`, `assertThrows`,
`assertRejects`, `sendMessage`, `onMessage`, `notifyPass`, `notifyFail`,
`succeed`, `fail`, `log`), from TEST_API, which follows Firefox's ext-test.js;
so do the scripts it registers (`contentScripts.register`,
`scripting.registerContentScripts`), its user scripts' `api_script` and those
it injects with `tabs.executeScript`.
It reports to the test through console messages, which the browser's log
keeps (a private window's, which it doesn't, through DevTools: watch()), and
`extension.send_message()` reaches its background, pages and content scripts
through DevTools. A failed assertion fails the test, as
it does in Firefox (at the test's end, so that a test reports all of them); so
does a message nobody awaited when the add-on unloads.
"""

import json
import re
import time
import uuid

from harness import DEVELOPER_MODE, BrowserTest, Page, Server, extension_id, wait_for

# The add-on's browser.test, from Firefox's toolkit/components/extensions/
# child/ext-test.js. %TOKEN% tells this add-on's reports from others'.
TEST_API = r'''(() => {
  // Not on globalThis in the scripts of GNOME Shell integration, which only see
  // them as constants (dubna#532).
  const api = typeof browser === "undefined" ? undefined : browser;
  const chromeApi = typeof chrome === "undefined" ? undefined : chrome;
  if (api?.test?.__fxtest) {
    return;
  }
  const TOKEN = "%TOKEN%";
  // An Error keeps its name and message, as Firefox's structured clone of a
  // message keeps them.
  const report = (kind, ...args) =>
    console.log("__fxtest__" + JSON.stringify({token: TOKEN, kind, args}, (key, value) =>
      value instanceof Error ? {name: value.name, message: value.message} : value));

  const errorMatches = (error, expectedError) => {
    if (typeof expectedError === "function") {
      return expectedError(error);
    }
    if (typeof error !== "object" || error == null || typeof error.message !== "string") {
      return false;
    }
    if (typeof expectedError === "string") {
      return error.message === expectedError;
    }
    try {
      return expectedError.test(error.message);
    } catch (e) {
      return false;
    }
  };
  const isPlainObject = v => Object.prototype.toString.call(v) === "[object Object]";
  const useStringInsteadOfJSON = v =>
    v === undefined || (typeof v === "number" && (isNaN(v) || !isFinite(v)));
  const deepEquals = (a, b) => {
    const NON_JSON_PREFIX = "#NOT_JSON_SERIALIZABLE#";
    const replacer = (key, value) => {
      if (typeof value == "object" && value !== null && !Array.isArray(value)) {
        if (isPlainObject(value)) {
          return Object.fromEntries(Object.keys(value).sort().map(k => [k, value[k]]));
        }
        throw new Error(`Unsupported obj type: ${Object.prototype.toString.call(value)}`);
      }
      if (useStringInsteadOfJSON(value)) {
        return `${NON_JSON_PREFIX}${value}`;
      }
      return value;
    };
    return JSON.stringify(a, replacer) === JSON.stringify(b, replacer);
  };
  const toSource = value => {
    const cannotJSONserialize = v =>
      useStringInsteadOfJSON(v) ||
      (typeof v == "object" && v !== null && !Array.isArray(v) && !isPlainObject(v));
    try {
      if (cannotJSONserialize(value)) {
        return String(value);
      }
      return JSON.stringify(value, (k, v) => (cannotJSONserialize(v) ? String(v) : v));
    } catch (e) {
      return "<unknown>";
    }
  };
  const assertTrue = (value, msg) => {
    msg = msg ?? `Assertion ${value ? "PASS" : "FAIL"}`;
    report("test-result", Boolean(value), String(msg), new Error().stack);
  };
  const assertEq = (eq, msg, expected, actual) =>
    report("test-eq", eq, String(msg), expected, actual, new Error().stack);

  // withHandlingUserInput()'s functions, which DevTools calls with a user
  // gesture (Extension.run_with_user_input()): a page can't give itself one.
  const userInputs = new Map();
  globalThis.__fxtestUserInput = id => {
    userInputs.get(id)?.();
  };
  const listeners = new Map();
  globalThis.__fxtestDeliver = args => {
    for (const listener of listeners.values()) {
      listener(...args);
    }
  };

  const test = {
    __fxtest: true,
    sendMessage(...args) {
      report("test-message", ...args);
    },
    notifyPass(msg) {
      report("test-done", true, msg);
    },
    notifyFail(msg) {
      report("test-done", false, msg);
    },
    log(msg) {
      report("test-log", true, msg);
    },
    fail(msg) {
      assertTrue(false, msg);
    },
    succeed(msg) {
      assertTrue(true, msg);
    },
    assertTrue(value, msg) {
      assertTrue(value, msg);
    },
    assertFalse(value, msg) {
      assertTrue(!value, msg);
    },
    assertDeepEq(expected, actual, msg) {
      structuredClone(expected);
      structuredClone(actual);
      assertEq(deepEquals(actual, expected), msg, toSource(expected), toSource(actual));
    },
    assertEq(expected, actual, msg) {
      const equal = expected === actual;
      expected = String(expected);
      actual = String(actual);
      if (!equal && expected === actual) {
        actual += " (different)";
      }
      assertEq(equal, msg, expected, actual);
    },
    assertRejects(promise, expectedError, msg) {
      promise = Promise.resolve(promise);
      return promise.then(
        () => {
          let message = `Promise resolved, expected rejection '${toSource(expectedError)}'`;
          if (msg) {
            message += `: ${msg}`;
          }
          assertTrue(false, message);
        },
        error => {
          const expected = toSource(expectedError);
          let message = `got '${toSource(error)}'`;
          if (msg) {
            message += `: ${msg}`;
          }
          assertTrue(errorMatches(error, expectedError),
                     `Promise rejected, expecting rejection to match '${expected}', ${message}`);
        });
    },
    assertThrows(func, expectedError, msg) {
      if (!expectedError) {
        throw new Error("Missing required expectedError");
      }
      try {
        func();
        let message = `Function did not throw, expected error '${toSource(expectedError)}'`;
        if (msg) {
          message += `: ${msg}`;
        }
        assertTrue(false, message);
      } catch (error) {
        const expected = toSource(expectedError);
        let message = `got '${toSource(error)}'`;
        if (msg) {
          message += `: ${msg}`;
        }
        assertTrue(errorMatches(error, expectedError),
                   `Function threw, expecting error to match '${expected}', ${message}`);
      }
    },
    withHandlingUserInput(callback) {
      // The message that asks for it may have brought a gesture
      // (FirefoxTest.send_message_with_user_input()).
      if (navigator.userActivation?.isActive) {
        callback();
        return;
      }
      const id = String(Math.random());
      userInputs.set(id, callback);
      report("user-input", id);
    },
    onMessage: {
      addListener(callback) {
        listeners.set(callback, (...args) => {
          try {
            callback(...args);
          } catch (e) {
            assertTrue(false, `${e}\n${e.stack}`);
          }
        });
      },
      removeListener(callback) {
        listeners.delete(callback);
      },
      hasListener(callback) {
        return listeners.has(callback);
      },
    },
  };
  for (const namespace of [api, chromeApi]) {
    if (namespace) {
      Object.defineProperty(namespace, "test", {value: test, configurable: true});
    }
  }
  // Scripts that the add-on registers get browser.test too, as in Firefox:
  // this file first, unless they run in the page's own world, where Firefox
  // gives none. The add-on doesn't see the file in what it reads back.
  // getRegisteredContentScripts() gives the path without its slash.
  const isOurs = entry => String(entry?.file ?? entry).replace(/^\//, "") === "%FILE%";
  const withTestApi = (api, method, entry) => {
    const original = api && api[method];
    if (!original) {
      return;
    }
    api[method] = function (options, ...rest) {
      const add = o =>
        o && Array.isArray(o.js) && o.js.length && String(o.world).toUpperCase() !== "MAIN"
          ? {...o, js: [entry, ...o.js]}
          : o;
      return original.call(this, Array.isArray(options) ? options.map(add) : add(options), ...rest);
    };
  };
  withTestApi(api?.contentScripts, "register", {file: "/%FILE%"});
  withTestApi(api?.scripting, "registerContentScripts", "/%FILE%");
  withTestApi(api?.scripting, "updateContentScripts", "/%FILE%");
  const getRegistered = api?.scripting?.getRegisteredContentScripts;
  if (getRegistered) {
    browser.scripting.getRegisteredContentScripts = async function (...args) {
      const scripts = await getRegistered.apply(this, args);
      return scripts.map(s => (s.js ? {...s, js: s.js.filter(e => !isOurs(e))} : s));
    };
  }
  // So do the scripts it injects with tabs.executeScript(), as in Firefox:
  // this file runs first, in the same frames. A refusal refuses both.
  const executeScript = api?.tabs?.executeScript;
  if (executeScript) {
    browser.tabs.executeScript = function (...args) {
      const withTab = typeof args[0] !== "object" || args[0] === null;
      const details = (withTab ? args[1] : args[0]) || {};
      const ours = {file: "/%FILE%"};
      for (const key of ["allFrames", "frameId", "matchAboutBlank", "runAt"]) {
        if (details[key] !== undefined) {
          ours[key] = details[key];
        }
      }
      const inject = tab => {
        const run = () => executeScript.call(this, ...tab, ...args.slice(withTab ? 1 : 0));
        return executeScript.call(this, ...tab, ours).then(run, run);
      };
      if (withTab && args[0] != null) {
        return inject([args[0]]);
      }
      // The tab that is active now, not once this file has run.
      return browser.tabs.query({active: true, currentWindow: true}).then(
        ([tab]) => inject(tab ? [tab.id] : []));
    };
  }
  // And with scripting.executeScript(): first of the add-on's files, or in a
  // call of its own before a function that uses browser.test.
  const executeInjection = api?.scripting?.executeScript;
  if (executeInjection) {
    browser.scripting.executeScript = function (injection, ...rest) {
      const {files, func, target, world, injectImmediately} = injection || {};
      if (world === "MAIN") {
        return executeInjection.call(this, injection, ...rest);
      }
      if (Array.isArray(files) && files.length) {
        const withApi = {...injection, files: ["/%FILE%", ...files]};
        return executeInjection.call(this, withApi, ...rest);
      }
      const run = () => executeInjection.call(this, injection, ...rest);
      if (!/\bbrowser\.test\b/.test(String(func))) {
        return run();
      }
      const ours = {target, files: ["/%FILE%"]};
      if (injectImmediately !== undefined) {
        ours.injectImmediately = injectImmediately;
      }
      return executeInjection.call(this, ours).then(run, run);
    };
  }
  // The background has loaded: a page's load event, or the end of a
  // worker's scripts (generate_files()).
  globalThis.__fxtestReady = () => report("ready");
  globalThis.__fxtestFlush = () => report("flush");
  if (globalThis.document) {
    addEventListener("load", globalThis.__fxtestReady, {once: true});
  }
})();
'''
TEST_API_FILE = 'fxtest-api.js'
TEST_API = TEST_API.replace('%FILE%', TEST_API_FILE)
# A test class's browser_args for a quicker terminate_background(): an idle
# event page gets runtime.onSuspend after 10 seconds, where Firefox's 30 are
# the default (dubna's firefox_event_page.h), and stops 5 seconds later. A
# shorter time would stop the page before a slow run's message reaches it.
EVENT_PAGE_ARGS = ('--firefox-event-page-idle-time=10000',)
# A test class's browser_args for add-ons that place their windows: the
# harness starts the browser with --window-size and --window-position, which
# Chromium gives every new window, over the bounds that windows.create() asks
# for. The last switch counts, and an empty one sets nothing.
FREE_WINDOWS_ARGS = ('--window-size=', '--window-position=')
# Firefox's ExtensionTestUtils.normalizeManifest() takes the manifest over
# this one (ExtensionXPCShellUtils.sys.mjs).
BASE_MANIFEST = {
    'browser_specific_settings': {'gecko': {'id': 'test@web.ext'}},
    'manifest_version': 2,
    'name': 'name',
    'version': '0',
}
# A report in the browser's log: `"__fxtest__{...}", source: <url> (<line>)`.
REPORT = re.compile(r'"__fxtest__(\{.*\})", source: ')


class JS:
    """A function's source, which runs as `(source)(args)`, as Firefox's tests
    pass a function for the background or a file. Each of `args` is
    JavaScript source too (json.dumps() for a value)."""

    def __init__(self, source, *args):
        self.source = source
        self.args = args

    def __str__(self):
        return f'({self.source.strip()})({", ".join(self.args)});'


def with_test_api(html):
    """An HTML file's text with the test API's script first in it, after its
    doctype: a doctype after the script would leave the page in quirks mode."""
    tag = f'<script src="/{TEST_API_FILE}"></script>'
    match = (re.search(r'<head(\s[^>]*)?>|<html[^>]*>', html, re.I)
             or re.search(r'<!doctype[^>]*>', html, re.I))
    if match:
        return html[:match.end()] + tag + html[match.end():]
    return tag + html


def generate_files(manifest, background, files):
    """The add-on's files, as Firefox's ExtensionTestCommon.generateFiles()
    makes them, with the test API added to its background, pages and content
    scripts."""
    # A file is text, JS(), bytes (an image), or JSON as a dict or list.
    files = {name: text if isinstance(text, bytes)
             else json.dumps(text) if isinstance(text, (dict, list)) else str(text)
             for name, text in (files or {}).items()}
    manifest = json.loads(json.dumps(manifest or {}))
    manifest.setdefault('name', 'Generated extension')
    manifest.setdefault('manifest_version', 2)
    manifest.setdefault('version', '1.0')
    if manifest['manifest_version'] == 2 and 'host_permissions' in manifest:
        manifest['permissions'] = (manifest.get('permissions') or []) + manifest.pop('host_permissions')
    # A Gecko ID, unless the add-on has one in Firefox's older key.
    applications = manifest.get('applications', {}).get('gecko', {})
    if 'id' not in applications:
        gecko = manifest.setdefault('browser_specific_settings', {}).setdefault('gecko', {})
        gecko.setdefault('id', '{' + str(uuid.uuid4()) + '}')
    if background is not None:
        name = f'{uuid.uuid4()}.js'
        manifest.setdefault('background', {})['scripts'] = [name]
        files[name] = str(background)
    if 'manifest.json' in files:
        manifest = json.loads(files['manifest.json'])
    # The test API, before the add-on's own scripts.
    worker = (manifest.get('background') or {}).get('service_worker')
    if worker:
        module = manifest['background'].get('type') == 'module'
        manifest['background']['service_worker'] = 'fxtest-worker.js'
        files['fxtest-worker.js'] = (
            f'import "/{TEST_API_FILE}"; import "/{worker}"; __fxtestReady();' if module else
            f'importScripts("/{TEST_API_FILE}", "/{worker}"); __fxtestReady();')
    if (manifest.get('background') or {}).get('scripts'):
        manifest['background']['scripts'].insert(0, TEST_API_FILE)
    for script in manifest.get('content_scripts', []):
        # As in Firefox, browser.test isn't in the page's own world.
        if script.get('js') and script.get('world') != 'MAIN':
            script['js'].insert(0, TEST_API_FILE)
    files['manifest.json'] = json.dumps(manifest)
    for name in list(files):
        if name.endswith(('.html', '.htm')):
            files[name] = with_test_api(files[name])
    return files


class Extension:
    """Firefox's ExtensionWrapper: an add-on that a test loads, starts, talks
    to and unloads."""

    def __init__(self, test, manifest=None, background=None, files=None,
                 incognito_override=None, use_addon_manager=None):
        self.test = test
        self.incognito_override = incognito_override
        self.permanent = use_addon_manager == 'permanent'
        self.folder = None
        self.token = uuid.uuid4().hex
        self.files = generate_files(manifest, background, files)
        self.manifest = json.loads(self.files['manifest.json'])
        self.files[TEST_API_FILE] = TEST_API.replace('%TOKEN%', self.token)
        # Manifest V2's user_scripts key takes one file, so its script has the
        # test API in it.
        api_script = (self.manifest.get('user_scripts') or {}).get('api_script')
        if api_script:
            self.files[api_script] = self.files[TEST_API_FILE] + self.files[api_script]
        self.id = None
        self.messages = []
        self.handlers = {}
        self.done = []
        self.ready = False
        self.flushed = False
        self.state = 'uninitialized'

    def startup(self):
        """Loads the add-on, and waits for its background to load."""
        folder = self.folder = self.test.browser.root / 'firefox-tests' / self.token
        spanning = self.incognito_override == 'spanning'
        for name, content in self.files.items():
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            if isinstance(content, bytes):
                (folder / name).write_bytes(content)
            else:
                (folder / name).write_text(content)
        if self.permanent:
            self.id = extension_id(folder)
            self.test.permanent.append(folder)
            self.test.restart_browser()
        else:
            # Granted before the add-on starts, as Firefox does; DevTools can't
            # open chrome://extensions (allow_in_incognito()) when the browser
            # forces private windows (incognito.mode_availability at 2).
            grant = {'enableInIncognito': True} if spanning else {}
            self.id = self.test.browser.pipe_call('Extensions.loadUnpacked', path=str(folder),
                                                  **grant)['id']
        # An add-on loaded again with the same ID upgrades the running one:
        # the older wrapper's background is gone, and the add-on is this one's.
        for other in self.test.extensions:
            if other.id == self.id:
                other.replaced = True
        # Only a loaded add-on is one that the test's end removes.
        self.state = 'running'
        self.test.extensions.append(self)
        if self.has_background():
            self.test.wait_reports(lambda: self.ready, 'the background to load')
        if spanning and self.permanent:
            self.allow_in_incognito(folder)

    def allow_in_incognito(self, folder):
        """incognitoOverride: "spanning" for an add-on loaded with
        --load-extension: the user lets it run in private windows. That
        reloads it, and its background runs again. Its reports start again
        under a new token: those of its first load don't count."""
        first = self.token
        self.test.read_reports()
        self.test.failures[:] = [f for f in self.test.failures if f[0] != first]
        self.token = uuid.uuid4().hex
        (folder / TEST_API_FILE).write_text(TEST_API.replace('%TOKEN%', self.token))
        self.messages, self.done, self.ready = [], [], False
        page = self.test.browser.new_tab('chrome://extensions')
        try:
            wait_for(lambda: page.eval('!!chrome.developerPrivate'), what='chrome://extensions')
            page.eval('chrome.developerPrivate.updateExtensionConfiguration('
                      f'{{extensionId: {json.dumps(self.id)}, incognitoAccess: true}})')
        finally:
            self.test.browser.close_target(page)
        if self.has_background():
            self.test.wait_reports(lambda: self.ready, 'the background to load again')

    def has_background(self):
        """Whether the manifest's background names something to load: an empty
        one (`{}`, `{"scripts": []}`, null) is allowed."""
        background = self.manifest.get('background') or {}
        return any(background.get(key) for key in ('scripts', 'page', 'service_worker'))

    def handle(self, kind, args):
        if kind == 'ready':
            self.ready = True
        elif kind == 'flush':
            self.flushed = True
        elif kind == 'test-eq':
            passed, msg, expected, actual = args[:4]
            self.test.check(passed, f'{msg} - Expected: {expected}, Actual: {actual}', self.token)
        elif kind == 'test-result':
            self.test.check(args[0], args[1], self.token)
        elif kind == 'test-done':
            self.test.check(args[0], args[1], self.token)
            self.done.append(args[1] if len(args) > 1 else None)
        elif kind == 'user-input':
            self.run_with_user_input(*args)
        elif kind == 'test-message' and args and args[0] in self.handlers:
            self.handlers[args[0]](*args[1:])
        elif kind == 'test-message':
            self.messages.append(args)

    def run_with_user_input(self, function):
        """browser.test.withHandlingUserInput(): runs the page's `function`.
        Firefox runs it at once; here it runs a moment later, when the test
        reads the page's report, so its caller goes on before it."""
        prefix = f'chrome-extension://{self.id}/'
        for target in self.test.browser.targets():
            if target['url'].startswith(prefix):
                page = Page(target)
                try:
                    page.eval(f'globalThis.__fxtestUserInput?.({json.dumps(function)})')
                finally:
                    page.close()

    def on_message(self, name, callback):
        """Firefox's onMessage(): `callback` gets each `name` message's
        values, which then aren't queued for await_message()."""
        self.handlers[name] = callback

    def await_message(self, name, timeout=30):
        """The first value sent with the add-on's `name` message, as
        Firefox's awaitMessage() resolves with."""
        found = self.test.wait_reports(
            lambda: next((m for m in self.messages if m and m[0] == name), None),
            f'the message {name!r}', timeout)
        self.messages.remove(found)
        return found[1] if len(found) > 1 else None

    def await_finish(self, name=None, timeout=30):
        """Waits for notifyPass() or notifyFail(), and checks its message."""
        self.test.wait_reports(lambda: self.done, 'notifyPass or notifyFail', timeout)
        actual = self.done.pop(0)
        if name:
            self.test.assertEqual(actual, name, 'test result correct')
        return actual

    def send_message(self, *args):
        """test.onMessage in the add-on's background, pages and content
        scripts."""
        expression = f'globalThis.__fxtestDeliver && __fxtestDeliver({json.dumps(args)})'
        for target in self.test.browser.targets():
            try:
                self.deliver(target, expression)
            except ConnectionError:
                # The page closed since the list was made, or the message closed it:
                # a popup, or an add-on that uninstalls itself.
                pass

    def deliver(self, target, expression):
        """Evaluates `expression` in the add-on's page `target`, or in the
        add-on's content scripts of another page."""
        prefix = f'chrome-extension://{self.id}/'
        ours = target['url'].startswith(prefix)
        # A "webview" is an options page in the chrome://extensions dialog, and
        # an "iframe" a devtools page, or a panel of one.
        if ours and target['type'] in ('background_page', 'service_worker', 'page', 'other',
                                       'webview', 'iframe'):
            page = Page(target)
            try:
                page.eval(expression, gesture=False)
            finally:
                page.close()
        elif (not ours and target['type'] in ('page', 'iframe')
              and self.can_have_content_scripts()):
            page = Page(target)
            try:
                for context in self.content_script_contexts(page):
                    try:
                        page.call('Runtime.evaluate', expression=expression, contextId=context)
                    except RuntimeError as error:
                        # The page navigated meanwhile.
                        if 'Cannot find context' not in str(error):
                            raise
            finally:
                page.close()

    def can_have_content_scripts(self):
        """Whether the manifest names a site or activeTab. Without this check,
        each message would wait for every tab that hasn't loaded, such as a
        restored one (content_script_contexts())."""
        manifest = json.dumps(self.manifest)
        return any(access in manifest for access in ('://', '<all_urls>', 'activeTab'))

    def content_script_contexts(self, page):
        """The add-on's content scripts' worlds in `page`'s frames: Runtime.enable
        names each context that exists before it returns. A tab without a
        renderer, such as a discarded one, never answers, and has no content
        scripts: a loaded page answers at once, so 5 seconds is plenty."""
        timeout = page.ws.sock.gettimeout()
        page.ws.sock.settimeout(5)
        try:
            page.call('Runtime.enable')
        except TimeoutError:
            return []
        page.ws.sock.settimeout(timeout)
        origin = f'chrome-extension://{self.id}'
        return [event['params']['context']['id'] for event in page.events
                if event.get('method') == 'Runtime.executionContextCreated'
                and event['params']['context'].get('origin') == origin
                and event['params']['context'].get('auxData', {}).get('type') == 'isolated']

    def terminate_background(self):
        """terminateBackground(): the event page goes idle and stops, after
        35 seconds, or 15 with the test class's EVENT_PAGE_ARGS."""
        prefix = f'chrome-extension://{self.id}/'
        wait_for(lambda: not any(t['url'].startswith(prefix) and t['type'] == 'background_page'
                                 for t in self.test.browser.targets()),
                 timeout=60, what='the event page to stop')

    def crash_background(self):
        """crashExtensionBackground(): the renderer of the background page
        crashes, as DevTools sends the page to chrome://crash."""
        page = self.test.browser.extension_background(self.id)
        try:
            page.call('Page.navigate', url='chrome://crash')
        finally:
            page.close()
        wait_for(lambda: not any(t['id'] == page.id for t in self.test.browser.targets()),
                 what='the crashed background to go')
        # The renderer logs its crash, which the test expects.
        self.test.browser.new_fatal_lines()

    def wakeup_background(self):
        """wakeupBackground(): the stopped event page starts again, as an
        add-on page's runtime.getBackgroundPage() starts it; here the page is
        the test API's file, which every add-on has."""
        page = self.test.browser.new_tab(f'chrome-extension://{self.id}/{TEST_API_FILE}')
        try:
            wait_for(lambda: page.eval('!!globalThis.chrome?.runtime?.getBackgroundPage'),
                     what="the add-on's page")
            page.eval('new Promise(resolve => chrome.runtime.getBackgroundPage(resolve)).then(() => 0)')
        finally:
            self.test.browser.close_target(page)

    def set_enabled(self, enabled):
        """addon.disable() and addon.enable(): the user's switch in
        chrome://extensions. An enabled add-on's background runs again: a
        persistent one at once, an event page as wakeup_background() starts it."""
        page = self.test.open_tab('chrome://extensions')
        try:
            page.eval(f'chrome.management.setEnabled({json.dumps(self.id)}, {json.dumps(enabled)})')
        finally:
            self.test.browser.close_target(page)
        persistent = self.manifest['manifest_version'] == 2 and (
            self.manifest.get('background') or {}).get('persistent', True)
        if enabled and self.has_background() and not persistent:
            self.wakeup_background()

    def flush(self):
        """Waits until the background's reports so far are in the log: the
        page reports once more, and its reports come in order."""
        prefix = f'chrome-extension://{self.id}/'
        # Without a background, a service worker is one that the add-on's own page
        # registered, which has no test API.
        target = self.has_background() and next(
            (t for t in self.test.browser.targets() if t['url'].startswith(prefix)
             and t['type'] in ('background_page', 'service_worker')), None)
        self.flushed = False
        if target:
            page = Page(target)
            try:
                # A background that has just started may have no test API yet.
                wait_for(lambda: page.eval('!!globalThis.__fxtestFlush && (__fxtestFlush(), true)',
                                           gesture=False),
                         what="the background's test API")
            finally:
                page.close()
            self.test.wait_reports(lambda: self.flushed, "the background's reports", 10)
        else:
            self.test.read_reports()

    def unload(self, check=True):
        """Removes the add-on. With `check`, messages that no one awaited fail
        the test, as in Firefox."""
        if self.state != 'running':
            raise AssertionError('Extension not running')
        replaced = getattr(self, 'replaced', False)
        if check and not replaced:
            self.flush()
        self.state = 'unloaded'
        self.test.extensions.remove(self)
        self.test.unloaded.append(self)
        if replaced:
            # The add-on is the newer wrapper's, which removes it; a restart
            # loads only its folder.
            if self.permanent:
                self.test.permanent.remove(self.folder)
        elif self.permanent:
            # DevTools removes only the add-ons that it loaded: the user
            # removes this one, and confirms.
            if self.folder:  # None for one installed from a .xpi (head_updates.py).
                self.test.permanent.remove(self.folder)
            page = self.test.open_tab('chrome://extensions')
            browser = self.test.browser
            target = json.dumps(self.id)
            installed = f'chrome.management.getAll().then(all => all.some(e => e.id == {target}))'

            def removed():
                # The dialog ignores a click in its first moments.
                if not page.eval(installed):
                    return True
                browser.click_view(browser.wait_view('MdTextButton', Text='Remove'))
                return False

            try:
                page.call('Runtime.evaluate', expression=f'chrome.management.uninstall({target})',
                          userGesture=True)
                wait_for(removed, interval=0.5, what='the add-on to go')
            finally:
                browser.close_target(page)
        else:
            self.test.browser.pipe_call('Extensions.uninstall', id=self.id)
        if check:
            self.test.assertEqual(json.dumps([m[0] for m in self.messages]), '[]',
                                  'message queue is empty')


def no_https_upgrades(browser_args):
    """`browser_args` without Chromium's HTTPS upgrades. The browser reads only
    the last --disable-features, so this adds to the one there is."""
    disabled = [arg for arg in browser_args if arg.startswith('--disable-features=')]
    features = [arg.partition('=')[2] for arg in disabled] + ['HttpsUpgrades']
    return (*(arg for arg in browser_args if arg not in disabled),
            f'--disable-features={",".join(features)}')


class FirefoxTest(BrowserTest):
    """A Firefox test file: one browser, and the add-ons its tasks load. Its
    tests are Firefox's add_task() functions, in order (test_01_..., test_02_...)."""

    debugging_pipe = True
    browser_args = ('--enable-unsafe-extension-debugging',)
    # Firefox's test servers (createHttpServer({hosts}), mochitest's
    # mochi.test:8888): a local HTTP server (`server`) that serves `routes`
    # (harness.Server), which these host names, with or without a port,
    # reach.
    hosts = ()
    routes = {}
    # More --host-resolver-rules, after those of `hosts`.
    host_rules = ()

    @classmethod
    def setUpClass(cls):
        # Developer mode, without which the browser disables an unpacked
        # add-on that reloads (allow_in_incognito()).
        cls.prefs = {**DEVELOPER_MODE, **(cls.prefs or {})}
        cls.server = Server(cls.routes) if cls.routes or cls.hosts else None
        rules = [f'MAP {host} 127.0.0.1:{cls.server.port}' for host in cls.hosts]
        rules += cls.host_rules
        if rules:
            cls.browser_args = (*cls.browser_args, f'--host-resolver-rules={",".join(rules)}')
        if cls.hosts:
            # The servers speak plain HTTP, as Firefox's do: no HTTPS-Only
            # Mode, which this browser has on, nor Chromium's HTTPS-First
            # Mode in private windows, nor its silent try of https:// first
            # (HttpsUpgrades), whose requests an add-on sees.
            cls.browser_args = no_https_upgrades(cls.browser_args)
            cls.prefs = {'https_only_mode_enabled': False,
                         'https_first_mode_incognito_enabled': False, **cls.prefs}
        super().setUpClass()
        cls.log_offset = 0
        # An add-on that loads before the browser's first tab has loaded sees
        # that tab's events among its test's.
        first = Page(wait_for(lambda: next((target for target in cls.browser.targets()
                                            if target['type'] == 'page'), None),
                              what="the browser's first tab"))
        first.wait_loaded("the browser's first tab", gesture=False)
        first.close()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        if cls.server:
            cls.server.stop()

    def load_url(self, page, url):
        """ContentPage.loadURL(): `page` goes to `url`, and loads."""
        page.call('Page.navigate', url=url)
        # DevTools navigates to the real URL. Firefox add-on pages see their
        # own address in location, including after a same-process navigation.
        location = url.replace('chrome-extension://', 'moz-extension://', 1) if url.startswith('chrome-extension://') else url
        wait_for(lambda: page.eval('location.href') == location
                 and page.eval('document.readyState') == 'complete', what=f'{url} to load')

    def open_tab(self, url):
        """BrowserTestUtils.openNewForegroundTab(): a new tab at `url`, once
        it has loaded. Without a user gesture, which the page's scripts could
        otherwise have while they start."""
        page = self.browser.new_tab(url)
        if url != 'about:blank':
            page.wait_loaded(url, gesture=False)
        return page

    def setUp(self):
        self.extensions = []
        # The folders of the add-ons loaded with use_addon_manager='permanent'.
        self.permanent = []
        # Their reports may still come, from another process: tearDown()
        # reads them.
        self.unloaded = []
        # Pages whose console the log doesn't keep (watch()).
        self.watched = []
        self.failures = []

    def tearDown(self):
        try:
            # Those a failed test left.
            for extension in list(self.extensions):
                extension.unload(check=False)
            self.read_reports()
            if self.failures:
                self.fail('browser.test: ' + ' | '.join(message for _, message in self.failures))
        finally:
            super().tearDown()

    def load_extension(self, manifest=None, background=None, files=None,
                       incognito_override=None, use_addon_manager=None,
                       allow_insecure_requests=False):
        # Firefox's allowInsecureRequests: a policy without the
        # upgrade-insecure-requests that Manifest V3's default one has.
        if allow_insecure_requests:
            manifest = {**manifest, 'content_security_policy': {'extension_pages': "script-src 'self'"}}
        return Extension(self, manifest, background, files, incognito_override,
                         use_addon_manager)

    def normalize_manifest(self, manifest):
        """ExtensionTestUtils.normalizeManifest(): an add-on with `manifest`
        over Firefox's base manifest loads, and goes again. As in Firefox, the
        result's `error` is the manifest's error, here the browser's refusal
        to load it (None when it loads), and `errors` its warnings, here the
        add-on's install warnings, which chrome://extensions shows, without
        the "Reading manifest: " that Firefox's ExtensionData puts before a
        manifest warning: Firefox's schema gives the warning without it. A
        refusal is one of the `errors` too: the add-on that didn't load can't
        show that it has no warnings."""
        extension = self.load_extension(manifest={**BASE_MANIFEST, **manifest})
        try:
            extension.startup()
        except RuntimeError as refused:
            return {'error': str(refused), 'errors': [str(refused)]}
        warnings = [warning.removeprefix('Reading manifest: ')
                    for warning in self.browser.install_warnings(extension.id)]
        extension.unload()
        return {'error': None, 'errors': warnings}

    def restart_browser(self, *urls):
        """AddonTestUtils.promiseRestartManager(): the browser restarts, with
        the add-ons loaded with use_addon_manager='permanent'. The others go,
        as Firefox's temporary add-ons do. The browser opens `urls` as it
        starts, from its command line: the earliest requests a test can make."""
        self.browser.quit()
        self.browser.args = [arg for arg in self.browser.args
                             if not arg.startswith('--load-extension=')]
        if self.permanent:
            self.browser.args.append(
                '--load-extension=' + ','.join(str(folder) for folder in self.permanent))
        args = self.browser.args
        self.browser.args = [*args, *urls]
        self.browser.start()
        self.browser.args = args  # A later restart doesn't open them again.
        self.forget_temporary_extensions()

    def forget_temporary_extensions(self):
        for extension in [e for e in self.extensions if not e.permanent]:
            extension.state = 'unloaded'
            self.extensions.remove(extension)
            self.unloaded.append(extension)

    def restart_from_profile(self, *urls):
        """restart_browser(), which starts the permanent add-ons from the
        profile, as unpacked ones (location 4), the way installed add-ons
        start: --load-extension would install them again, and an install drops
        the content scripts an add-on has registered and what it changed in
        its static declarativeNetRequest rulesets. The browser's start also
        drops the preferences of an add-on that DevTools loaded, and with them
        the webRequest listeners that it waits for. The browser starts a
        persistent background only; wakeup_background() starts an event page."""
        self.browser.quit()
        path = self.browser.profile / 'Default/Preferences'
        prefs = json.loads(path.read_text())
        for folder in self.permanent:
            settings = prefs['extensions']['settings'][extension_id(folder)]
            settings['location'] = 4
            # Extension::INSTALLED_VIA_CDP: the browser's start removes an add-on
            # that DevTools loaded.
            settings['creation_flags'] = settings.get('creation_flags', 0) & ~(1 << 15)
        path.write_text(json.dumps(prefs))
        self.browser.args = [arg for arg in self.browser.args
                             if not arg.startswith('--load-extension=')]
        args = self.browser.args
        self.browser.args = [*args, *urls]
        self.browser.start()
        self.browser.args = args  # A later restart doesn't open them again.
        self.forget_temporary_extensions()

    def check(self, passed, message, token=None):
        """An assertion of the add-on's (reported under `token`): a failed one
        fails the test when it ends, as in Firefox, which runs on and reports
        every assertion."""
        if not passed:
            self.failures.append((token, message))

    def is_(self, actual, expected, message):
        """Firefox's is(), for the test's own checks: a failure fails the test
        when it ends, and the test runs on."""
        self.check(actual == expected, f'{message} - Expected: {expected}, Actual: {actual}')

    def read_reports(self):
        """Hands the add-ons' new reports in the browser's log to them."""
        by_token = {e.token: e for e in self.extensions + self.unloaded}
        with open(self.browser.log_path, 'rb') as log:
            log.seek(type(self).log_offset)
            text = log.read()
        # Up to the last whole line: the browser may be writing one.
        end = text.rfind(b'\n') + 1
        type(self).log_offset += end
        reports = [m.group(1) for line in text[:end].decode(errors='replace').splitlines()
                   for m in [REPORT.search(line)] if m]
        for page in list(self.watched):
            reports += self.console_reports(page)
        for found in reports:
            try:
                report = json.loads(found)
            except ValueError:
                continue
            extension = by_token.get(report.get('token'))
            if extension:
                extension.handle(report['kind'], report['args'])

    def watch(self, page):
        """Reads the add-ons' reports from `page`'s console through DevTools:
        the browser doesn't log a private window's console. Only the page
        target's own frames: an out-of-process frame is a target of its own."""
        page.call('Runtime.enable')
        self.watched.append(page)

    def watch_private_page(self, extension, url_part):
        """watch() for the add-on's page with `url_part` in its URL that is in a
        private window, such as a popup or sidebar. The others' consoles are in
        the browser's log, so a watched one would report twice."""
        def private_page():
            for target in self.browser.targets():
                if target['url'].startswith(f'chrome-extension://{extension.id}/') and url_part in target['url']:
                    page = Page(target)
                    if page.eval('!!globalThis.chrome?.extension?.inIncognitoContext', gesture=False):
                        return page
                    page.close()
            return None
        page = wait_for(private_page, what=f'a private page with {url_part!r}')
        self.watch(page)
        return page

    def send_message_with_user_input(self, extension, done, *args):
        """withHandlingUserInput(): `args` reach test.onMessage in the add-on's
        background with a user gesture, and the user allows the prompt that the
        add-on's permissions.request() shows, until the add-on sends the
        message `done`."""
        page = self.browser.extension_background(extension.id)
        try:
            page.eval(f'globalThis.__fxtestDeliver && __fxtestDeliver({json.dumps(args)})')
        finally:
            page.close()
        self.allow_until_message(extension, done)
        return extension.await_message(done)

    def allow_until_message(self, extension, done):
        """Allows the prompt that the browser shows, until the add-on has sent
        the message `done`."""
        # The prompt ignores clicks for a moment after it shows, and clicks that
        # follow each other within half a second (Chromium's
        # InputEventActivationProtector).
        next_click = 0

        def answered():
            nonlocal next_click
            if any(message and message[0] == done for message in extension.messages):
                return True
            if time.monotonic() > next_click:
                for button in self.browser.views('MdTextButton', Text='Allow'):
                    if button.visible:
                        self.browser.click_view(button)
                        next_click = time.monotonic() + 0.7
                        break
            return False
        self.wait_reports(answered, f'the message {done!r}')

    def console_reports(self, page):
        """The reports in `page`'s console since the last call."""
        try:
            page.call('Runtime.evaluate', expression='0')  # Collects the events before it.
        except (OSError, ConnectionError, RuntimeError):
            # Closed: its reports so far are in `events`.
            self.watched.remove(page)
        found = []
        for event in page.events:
            args = event.get('params', {}).get('args', [])
            value = args[0].get('value') if event.get('method') == 'Runtime.consoleAPICalled' and args else None
            if isinstance(value, str) and value.startswith('__fxtest__'):
                found.append(value[len('__fxtest__'):])
        page.events.clear()
        return found

    def wait_reports(self, check, what, timeout=30):
        def found():
            self.read_reports()
            return check()
        try:
            return wait_for(found, timeout=timeout, interval=0.1, what=what)
        except AssertionError as error:
            raise AssertionError(f'{error}; the add-ons logged: {self.console_errors()}') from None

    def console_errors(self):
        """The add-ons' last console messages other than reports, in the
        browser's log: why an add-on didn't send what a test waits for."""
        # Chromium's own extension bindings, which reject an add-on's call.
        sources = tuple(f'{scheme}://{e.id}/' for e in self.extensions
                        for scheme in ('chrome-extension', 'moz-extension')) + ('extensions::',)
        with open(self.browser.log_path, errors='replace') as log:
            # An unchecked lastError's caller is on a line of its own.
            lines = [line.split('] ', 1)[-1]
                     for line in log.read().replace('\n    at ', ' at ').splitlines()
                     if ':CONSOLE' in line and '__fxtest__' not in line
                     and line.rstrip().split('source: ')[-1].startswith(sources)]
        return lines[-5:]
