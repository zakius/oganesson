"""customElements in a Firefox add-on's content scripts (dubna#534): a content
script defines elements in the page's registry, and its class stays out of the
page's reach.

What the content script gets is what Firefox 162 gives, but that Firefox's
`instanceof` the class is false. The page gets less in Firefox, where it can't
touch an element that the content script defined at all."""

import unittest

from extension_test_utils import JS, FirefoxTest

HTML = {'Content-Type': 'text/html'}
PAGE = b"""<!DOCTYPE html><html><body>
<cs-el id="parsed" a="1"></cs-el><button id="button" is="cs-button"></button>
<script>
  // What a hostile page prepares: it sees each call that reaches its own world.
  window.leaks = [];
  const note = (name, value) => leaks.push(name + " " + typeof value);
  for (const key of ["secret", "method", "connectedCallback", "observedAttributes"]) {
    for (const target of [Object.prototype, HTMLElement.prototype, Function.prototype]) {
      Object.defineProperty(target, key, {
        configurable: true,
        get() { return undefined; },
        set(value) { note(key, value); },
      });
    }
  }
  const {define, get, whenDefined} = CustomElementRegistry.prototype;
  for (const [name, f] of Object.entries({define, get, whenDefined})) {
    CustomElementRegistry.prototype[name] = function (...args) {
      if (window.armed) note("page's " + name, args[1]);
      return f.apply(this, args);
    };
  }
  class PageElement extends HTMLElement { pageSecret = 1; }
  customElements.define("page-el", PageElement);
  window.pageWaits = customElements.whenDefined("cs-el");
  window.armed = true;
</script></body></html>"""

ELEMENT = '''
    const log = [];
    class CsElement extends HTMLElement {
      static observedAttributes = ["a"];
      secret = "s";
      constructor() { super(); log.push("made " + this.localName); }
      connectedCallback() { log.push("connected " + this.secret); }
      disconnectedCallback() { log.push("disconnected"); }
      attributeChangedCallback(name, was, is) { log.push([name, was, is].join()); }
      method() { return this.secret; }
    }
    customElements.define("cs-el", CsElement);
'''


class CustomElementsTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/page.html': (200, HTML, PAGE)}

    def run_in_page(self, script, page_script='null'):
        """What `script`, the body of an async function in a content script,
        returns, and what `page_script` then gives in the page."""
        extension = self.load_extension(
            manifest={'content_scripts': [{'matches': ['http://example.com/*'], 'js': ['cs.js']}]},
            files={'cs.js': JS('async function () {' + '''
                try {
                  browser.test.sendMessage("result", await (async () => {%s})());
                } catch (e) {
                  browser.test.sendMessage("result", String(e));
                }
            ''' % script + '}')})
        extension.startup()
        page = self.open_tab('http://example.com/page.html')
        self.addCleanup(self.browser.close_target, page)
        result = extension.await_message('result')
        return result, page.eval(page_script)

    def test_defines(self):
        """Elements of the page, of innerHTML, of createElement() and of `new`."""
        result, _ = self.run_in_page(ELEMENT + '''
            const parsed = document.getElementById("parsed");
            const made = document.createElement("cs-el");
            document.body.append(made);
            made.setAttribute("a", "2");
            made.remove();
            const div = document.createElement("div");
            div.innerHTML = "<cs-el></cs-el>";
            document.body.append(div);
            class CsButton extends HTMLButtonElement { kind = "cs"; }
            customElements.define("cs-button", CsButton, {extends: "button"});
            return {
              log,
              parsed: [parsed.secret, parsed.method(), parsed instanceof CsElement],
              inner: div.firstChild.secret,
              own: new CsElement().localName,
              button: document.getElementById("button").kind,
              get: customElements.get("cs-el") === CsElement,
              name: customElements.getName(CsElement),
              waited: await customElements.whenDefined("cs-el") === CsElement,
              twice: (() => {
                try { customElements.define("cs-el", class extends HTMLElement {}); }
                catch (e) { return e.name; }
              })(),
            };
        ''')
        self.assertEqual(result, {
            'log': ['made cs-el', 'a,,1', 'connected s', 'made cs-el', 'connected s', 'a,,2',
                    'disconnected', 'made cs-el', 'connected s', 'made cs-el'],
            'parsed': ['s', 's', True], 'inner': 's', 'own': 'cs-el', 'button': 'cs',
            'get': True, 'name': 'cs-el', 'waited': True, 'twice': 'NotSupportedError'})

    def test_page_elements(self):
        """The page's class is no way into the page's world."""
        result, _ = self.run_in_page('''
            const page = customElements.get("page-el");
            const waited = await customElements.whenDefined("page-el");
            const late = customElements.whenDefined("late-el");
            document.dispatchEvent(new Event("none"));
            let error;
            try { new page(); } catch (e) { error = e instanceof TypeError; }
            return {
              kinds: [typeof page, typeof waited, page instanceof Function],
              text: String(page).includes("pageSecret"),
              made: document.createElement("page-el").pageSecret ?? "none",
              unknown: customElements.get("no-el") ?? "none",
              error,
            };
        ''')
        self.assertEqual(result, {'kinds': ['function', 'function', True], 'text': False,
                                  'made': 'none', 'unknown': 'none', 'error': True})

    def test_hostile_page(self):
        """The page has the element, and nothing of the script that made it."""
        result, page = self.run_in_page(ELEMENT + 'return log.length;', '''(async () => {
            const leaks = [...window.leaks];  // Before this script's own calls.
            const own = Object.getOwnPropertyNames;
            const made = document.createElement("cs-el");
            const parsed = document.getElementById("parsed");
            made.setAttribute("a", "page");
            document.body.append(made);
            const attempt = f => { try { return String(f()); } catch (e) { return e.name; } };
            const constructor = customElements.get("cs-el");
            const waited = await pageWaits;
            const again = await customElements.whenDefined("cs-el");
            return {
              leaks,
              own: [own(made).length, own(parsed).length],
              proto: [made, parsed].map(e => Object.getPrototypeOf(e) === HTMLElement.prototype),
              constructor: made.constructor === HTMLElement,
              members: [typeof made.secret, typeof made.method],
              defined: made.matches(":defined"),
              // A function of the page's own world, and not the script's class.
              functions: [constructor, waited, again].map(f => [
                f instanceof Function, f.constructor === Function,
                String(f).includes("secret"), own(f).includes("observedAttributes"),
                attempt(() => new f()), attempt(() => f.call(made)),
                attempt(() => f.constructor("return typeof browser")()),
              ].join()),
              extend: attempt(() => {
                class Sub extends constructor {}
                customElements.define("sub-el", Sub);
                return document.createElement("sub-el").secret;
              }),
              name: customElements.getName(constructor),
              twice: attempt(() => customElements.define("cs-el", class extends HTMLElement {})),
              upgrade: attempt(() => customElements.upgrade(document.body)),
            };
        })()''')
        self.assertEqual(result, 3)
        function = 'true,true,false,false,TypeError,TypeError,undefined'
        self.assertEqual(page, {
            'leaks': [], 'own': [0, 0], 'proto': [True, True], 'constructor': True,
            'members': ['undefined', 'undefined'], 'defined': True,
            'functions': [function] * 3, 'extend': 'undefined', 'name': None,
            'twice': 'NotSupportedError', 'upgrade': 'undefined'})

    def test_internals(self):
        """An element's internals, with its closed shadow root, are the
        script's alone. The page's own elements are as ever."""
        result, page = self.run_in_page('''
            let internals, reset = false;
            class FormElement extends HTMLElement {
              static formAssociated = true;
              constructor() {
                super();
                this.attachShadow({mode: "closed"}).textContent = "hidden";
              }
              connectedCallback() {
                internals ??= this.attachInternals();
                internals.setFormValue("value");
              }
              formResetCallback() { reset = true; }
            }
            customElements.define("form-el", FormElement);
            const form = document.createElement("form");
            form.id = "form";
            form.innerHTML = '<form-el name="field"></form-el>';
            document.body.append(form, document.createElement("form-el"));
            const value = new FormData(form).get("field");
            form.reset();
            return [value, internals.shadowRoot.textContent, internals.form === form, reset];
        ''', '''(() => {
            const attempt = f => { try { return String(f()); } catch (e) { return e.name; } };
            return [
              attempt(() => document.body.lastElementChild.attachInternals()),
              attempt(() => document.createElement("form-el").attachInternals()),
              attempt(() => document.createElement("page-el").attachInternals()),
              document.querySelector("#form form-el").shadowRoot,
            ];
        })()''')
        self.assertEqual(result, ['value', 'hidden', True, True])
        self.assertEqual(page, ['NotSupportedError', 'NotSupportedError',
                                '[object ElementInternals]', None])

    def test_constructor_that_throws(self):
        """The page that makes the element doesn't see the script's error."""
        result, page = self.run_in_page('''
            const script = document.createElement("script");
            script.textContent = `window.errors = [];
              addEventListener("error", e => errors.push([e.message, typeof e.error]));`;
            document.body.append(script);
            customElements.define("bad-el", class extends HTMLElement {
              constructor() { super(); throw new Error("secret"); }
            });
            const made = document.createElement("bad-el");
            return [made instanceof HTMLUnknownElement, made.localName];
        ''', '''(() => {
            const made = document.createElement("bad-el");
            document.body.insertAdjacentHTML("beforeend", "<bad-el></bad-el>");
            return [made instanceof HTMLUnknownElement, errors];
        })()''')
        self.assertEqual(result, [True, 'bad-el'])
        self.assertEqual(page, [True, []])

    def test_waits_for_each_other(self):
        """A promise of whenDefined() stays in the world that asked."""
        result, page = self.run_in_page('''
            const late = customElements.whenDefined("late-el");
            const own = customElements.whenDefined("own-el");
            const script = document.createElement("script");
            script.textContent = `
              window.own = customElements.whenDefined("own-el");
              customElements.define("late-el", class LateElement extends HTMLElement {});`;
            document.body.append(script);
            class OwnElement extends HTMLElement {}
            customElements.define("own-el", OwnElement);
            return [late instanceof Promise, typeof await late,
                    String(await late).includes("LateElement"), await own === OwnElement];
        ''', '''own.then(f => [own instanceof Promise, f instanceof Function,
                               String(f).includes("OwnElement")])''')
        self.assertEqual(result, [True, 'function', False, True])
        self.assertEqual(page, [True, True, False])

    def test_two_add_ons(self):
        """Two add-ons share the names, and not the classes."""
        first, _ = self.run_in_page(ELEMENT + 'return typeof CsElement;')
        self.assertEqual(first, 'function')
        second, _ = self.run_in_page('''
            await new Promise(resolve => setTimeout(resolve, 200));
            const theirs = customElements.get("cs-el");
            return [typeof theirs, String(theirs).includes("secret"),
                    document.getElementById("parsed").secret ?? "none"];
        ''')
        self.assertEqual(second, ['function', False, 'none'])


if __name__ == '__main__':
    unittest.main()
