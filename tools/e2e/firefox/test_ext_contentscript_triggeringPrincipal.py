"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_contentscript_triggeringPrincipal.js.

Use webRequest for Firefox's http-on-modify-request observer.
Left out the comparison of Gecko's channel.loadInfo.triggeringPrincipal
with its expanded sandbox principal and the prefs for Gecko's CSP report
limits. A report's sample is the style's first 40 characters. Keep the actual loads, blocked URLs, inline samples and extension
CSP listener. Both the inline CSS and element tests need wrappedJSObject
(dubna#100)."""

import json
from urllib.parse import parse_qsl, urlencode, urlsplit

from extension_test_utils import JS, FirefoxTest

BASE = 'http://example.com'
CSP = ("default-src 'none' 'report-sample'; script-src 'nonce-deadbeef' "
       "'unsafe-eval' 'report-sample'; report-uri /csp-report.sjs;")

# A CSP report's script-sample has the first 40 characters.
SAMPLE_LENGTH = 40

ELEMENTS = [
    {'element': ['audio', {}], 'src': 'audio.webm'},
    {'element': ['audio', {}, ['source', {}]], 'src': 'audio-source.webm'},
    {'element': ['iframe', {}], 'src': 'iframe.html'},
    {'element': ['img', {}], 'src': 'img.png'},
    {'element': ['img', {}], 'src': 'imgset.png', 'srcAttr': 'srcset'},
    {'element': ['input', {'type': 'image'}], 'src': 'input.png'},
    {'element': ['link', {'rel': 'stylesheet'}], 'src': 'link.css', 'srcAttr': 'href'},
    {'element': ['picture', {}, ['source', {}], ['img', {}]], 'src': 'picture.png', 'srcAttr': 'srcset'},
    {'element': ['script', {}], 'src': 'script.js', 'liveSrc': False},
    {'element': ['video', {}], 'src': 'video.webm'},
    {'element': ['video', {}, ['source', {}]], 'src': 'video-source.webm'},
]
for element in ELEMENTS:
    element.setdefault('srcAttr', 'src')
    element.setdefault('liveSrc', True)

# Values say whether the source needs an element with a live src.
PAGE_SOURCES = {
    'contentScript-content-attr-after-inject': True,
    'contentScript-content-change-after-inject': True,
    'contentScript-inject-after-content-attr': False,
    'contentScript-relative-url': False,
    'pageHTML': False,
    'pageScript': False,
    'pageScript-attr-after-inject': False,
    'pageScript-prop': False,
    'pageScript-prop-after-inject': False,
    'pageScript-relative-url': False,
}
EXTENSION_SOURCES = {
    'contentScript': False,
    'contentScript-attr-after-inject': True,
    'contentScript-content-inject-after-attr': False,
    'contentScript-prop': False,
    'contentScript-prop-after-inject': False,
}

HELPERS = r'''function getElementData(test, opts) {
  let baseURL = typeof BASE_URL !== "undefined" ? BASE_URL : location.href;

  let { srcAttr, src } = test;

  // Absolutify the URL, so it passes sanity checks that ignore
  // triggering principals for relative URLs.
  src = new URL(
    src +
      `?origin=${encodeURIComponent(opts.origin)}&source=${encodeURIComponent(
        opts.source
      )}`,
    baseURL
  ).href;

  let haveSrc = false;
  function rec(element) {
    let [tagName, attrs, ...children] = element;

    if (children.length) {
      children = children.map(rec);
    } else if (!haveSrc) {
      attrs = Object.assign({ [srcAttr]: src }, attrs);
      haveSrc = true;
    }

    return { tagName, attrs, children };
  }
  return rec(test.element);
}

function createElement(test, opts) {
  let srcElem;
  let src;

  function rec({ tagName, attrs, children }) {
    let elem = document.createElement(tagName);

    for (let [key, val] of Object.entries(attrs)) {
      if (key === test.srcAttr) {
        srcElem = elem;
        src = val;
      } else {
        elem.setAttribute(key, val);
      }
    }
    for (let child of children) {
      elem.appendChild(rec(child));
    }
    return elem;
  }
  let elem = rec(getElementData(test, opts));

  return { elem, srcElem, src };
}

function testInlineCSS() {
  let urls = [];
  let sources = [];

  /**
   * Constructs the URL of an image to be loaded by the given origin, and
   * returns a CSS url() expression for it.
   *
   * The `name` parameter is an arbitrary name which should describe how the URL
   * is loaded. The `opts` object may contain arbitrary properties which
   * describe the load. Currently, only `inline` is recognized, and indicates
   * that the URL is being used in an inline stylesheet which may be blocked by
   * CSP.
   *
   * The URL and its parameters are recorded, and sent to the parent process for
   * verification.
   *
   * @param {string} origin
   * @param {string} name
   * @param {object} [opts]
   * @returns {string}
   */
  let i = 0;
  let url = (origin, name, opts = {}) => {
    let source = `${origin}-${name}`;

    let { href } = new URL(
      `css-${i++}.png?origin=${encodeURIComponent(
        origin
      )}&source=${encodeURIComponent(source)}`,
      location.href
    );

    urls.push(Object.assign({}, opts, { href, origin, source }));
    return `url("${href}")`;
  };

  /**
   * Registers the given inline CSS source as being loaded by the given origin,
   * and returns that CSS text.
   *
   * @param {string} origin
   * @param {string} css
   * @returns {string}
   */
  let source = (origin, css) => {
    sources.push({ origin, css });
    return css;
  };

  /**
   * Saves the given function to be run after a short delay, just before sending
   * the list of loaded sources to the parent process.
   */
  let laters = [];
  let later = fn => {
    laters.push(fn);
  };

  // Note: When accessing an element through `wrappedJSObject`, the operations
  // occur in the content page context, using the content subject principal.
  // When accessing it through X-ray wrappers, they happen in the content script
  // context, using its subject principal.

  {
    let li = document.createElement("li");
    li.setAttribute(
      "style",
      source(
        "contentScript",
        `background: ${url("contentScript", "li.style-first")}`
      )
    );
    li.style.wrappedJSObject.listStyleImage = url(
      "page",
      "li.style.listStyleImage-second"
    );
    document.body.appendChild(li);
  }

  {
    let li = document.createElement("li");
    li.wrappedJSObject.setAttribute(
      "style",
      source(
        "page",
        `background: ${url("page", "li.style-first", { inline: true })}`
      )
    );
    li.style.listStyleImage = url(
      "contentScript",
      "li.style.listStyleImage-second"
    );
    document.body.appendChild(li);
  }

  {
    let li = document.createElement("li");
    document.body.appendChild(li);
    li.setAttribute(
      "style",
      source(
        "contentScript",
        `background: ${url("contentScript", "li.style-first")}`
      )
    );
    later(() =>
      li.wrappedJSObject.setAttribute(
        "style",
        source(
          "page",
          `background: ${url("page", "li.style-second", { inline: true })}`
        )
      )
    );
  }

  {
    let li = document.createElement("li");
    document.body.appendChild(li);
    li.wrappedJSObject.setAttribute(
      "style",
      source(
        "page",
        `background: ${url("page", "li.style-first", { inline: true })}`
      )
    );
    later(() =>
      li.setAttribute(
        "style",
        source(
          "contentScript",
          `background: ${url("contentScript", "li.style-second")}`
        )
      )
    );
  }

  {
    let li = document.createElement("li");
    document.body.appendChild(li);
    li.style.cssText = source(
      "contentScript",
      `background: ${url("contentScript", "li.style.cssText-first")}`
    );

    // TODO: This inline style should be blocked, since our style-src does not
    // include 'unsafe-eval', but that is currently unimplemented.
    later(() => {
      li.style.wrappedJSObject.cssText = `background: ${url(
        "page",
        "li.style.cssText-second"
      )}`;
    });
  }

  // Creates a new element, inserts it into the page, and returns its CSS selector.
  let divNum = 0;
  function getSelector() {
    let div = document.createElement("div");
    div.id = `generated-div-${divNum++}`;
    document.body.appendChild(div);
    return `#${div.id}`;
  }

  for (let prop of ["textContent", "innerHTML"]) {
    // Test creating <style> element from the extension side and then replacing
    // its contents from the content side.
    {
      let sel = getSelector();
      let style = document.createElement("style");
      style[prop] = source(
        "extension",
        `${sel} { background: ${url("extension", `style-${prop}-first`)}; }`
      );
      document.head.appendChild(style);

      later(() => {
        style.wrappedJSObject[prop] = source(
          "page",
          `${sel} { background: ${url("page", `style-${prop}-second`, {
            inline: true,
          })}; }`
        );
      });
    }

    // Test creating <style> element from the extension side and then appending
    // a text node to it. Regardless of whether the append happens from the
    // content or extension side, this should cause the principal to be
    // forgotten.
    let testModifyAfterInject = (name, modifyFunc) => {
      let sel = getSelector();
      let style = document.createElement("style");
      style[prop] = source(
        "extension",
        `${sel} { background: ${url(
          "extension",
          `style-${name}-${prop}-first`
        )}; }`
      );
      document.head.appendChild(style);

      later(() => {
        modifyFunc(
          style,
          `${sel} { background: ${url("page", `style-${name}-${prop}-second`, {
            inline: true,
          })}; }`
        );
        source("page", style.textContent);
      });
    };

    testModifyAfterInject("appendChild", (style, css) => {
      style.appendChild(document.createTextNode(css));
    });

    // Test creating <style> element from the extension side and then appending
    // to it using insertAdjacentHTML, with the same rules as above.
    testModifyAfterInject("insertAdjacentHTML", (style, css) => {
      style.insertAdjacentHTML("beforeend", css);
    });

    // And again using insertAdjacentText.
    testModifyAfterInject("insertAdjacentText", (style, css) => {
      style.insertAdjacentText("beforeend", css);
    });

    // Test creating a style element and then accessing its CSSStyleSheet object.
    {
      let sel = getSelector();
      let style = document.createElement("style");
      style[prop] = source(
        "extension",
        `${sel} { background: ${url("extension", `style-${prop}-sheet`)}; }`
      );
      document.head.appendChild(style);

      browser.test.assertThrows(
        () => style.sheet.wrappedJSObject.cssRules,
        /Not allowed to access cross-origin stylesheet/,
        "Page content should not be able to access extension-generated CSS rules"
      );

      style.sheet.insertRule(
        source(
          "extension",
          `${sel} { border-image: ${url(
            "extension",
            `style-${prop}-sheet-insertRule`
          )}; }`
        )
      );
    }
  }

  setTimeout(() => {
    for (let fn of laters) {
      fn();
    }
    browser.test.sendMessage("css-sources", { urls, sources });
  });
}'''
INJECT = r'''function injectElements(tests, baseOpts) {
  window.addEventListener(
    "load",
    () => {
      if (typeof browser === "object") {
        try {
          testInlineCSS();
        } catch (e) {
          browser.test.fail(`Error: ${e} :: ${e.stack}`);
        }
      }

      // Basic smoke test to check that SVG images do not try to create a document
      // with an expanded principal, which would cause a crash.
      let img = document.createElement("img");
      img.src = "data:image/svg+xml,%3Csvg%2F%3E";
      document.body.appendChild(img);

      let rand = Math.random();

      // Basic smoke test to check that we don't try to create stylesheets with an
      // expanded principal, which would cause a crash when loading font sets.
      let cssText = `
      @font-face {
          font-family: "DoesNotExist${rand}";
          src: url("fonts/DoesNotExist.${rand}.woff") format("woff");
          font-weight: normal;
          font-style: normal;
      }`;

      let link = document.createElement("link");
      link.rel = "stylesheet";
      link.href = "data:text/css;base64," + btoa(cssText);
      document.head.appendChild(link);

      let style = document.createElement("style");
      style.textContent = cssText;
      document.head.appendChild(style);

      let overrideOpts = opts => Object.assign({}, baseOpts, opts);
      let opts = baseOpts;

      // Build the full element with setAttr, then inject.
      for (let test of tests) {
        let { elem, srcElem, src } = createElement(test, opts);
        srcElem.setAttribute(test.srcAttr, src);
        document.body.appendChild(elem);
      }

      // Build the full element with a property setter.
      opts = overrideOpts({ source: `${baseOpts.source}-prop` });
      for (let test of tests) {
        let { elem, srcElem, src } = createElement(test, opts);
        srcElem[test.srcAttr] = src;
        document.body.appendChild(elem);
      }

      // Build the element without the source attribute, inject, then set
      // it.
      opts = overrideOpts({ source: `${baseOpts.source}-attr-after-inject` });
      for (let test of tests) {
        let { elem, srcElem, src } = createElement(test, opts);
        document.body.appendChild(elem);
        srcElem.setAttribute(test.srcAttr, src);
      }

      // Build the element without the source attribute, inject, then set
      // the corresponding property.
      opts = overrideOpts({ source: `${baseOpts.source}-prop-after-inject` });
      for (let test of tests) {
        let { elem, srcElem, src } = createElement(test, opts);
        document.body.appendChild(elem);
        srcElem[test.srcAttr] = src;
      }

      // Build the element with a relative, rather than absolute, URL, and
      // make sure it always has the page origin.
      opts = overrideOpts({
        source: `${baseOpts.source}-relative-url`,
        origin: "page",
      });
      for (let test of tests) {
        let { elem, srcElem, src } = createElement(test, opts);
        // Note: This assumes that the content page and the src URL are
        // always at the server root. If that changes, the test will
        // timeout waiting for matching requests.
        src = src.replace(/.*\//, "");
        srcElem.setAttribute(test.srcAttr, src);
        document.body.appendChild(elem);
      }

      // If we're in an extension content script, do some additional checks.
      if (typeof browser !== "undefined") {
        // Build the element without the source attribute, inject, then
        // have content set it.
        opts = overrideOpts({
          source: `${baseOpts.source}-content-attr-after-inject`,
          origin: "page",
        });

        for (let test of tests) {
          let { elem, srcElem, src } = createElement(test, opts);

          document.body.appendChild(elem);
          window.wrappedJSObject.elem = srcElem;
          window.wrappedJSObject.eval(
            `elem.setAttribute(${JSON.stringify(
              test.srcAttr
            )}, ${JSON.stringify(src)})`
          );
        }

        // Build the full element, then let content inject.
        opts = overrideOpts({
          source: `${baseOpts.source}-content-inject-after-attr`,
        });
        for (let test of tests) {
          let { elem, srcElem, src } = createElement(test, opts);
          srcElem.setAttribute(test.srcAttr, src);
          window.wrappedJSObject.elem = elem;
          window.wrappedJSObject.eval(`document.body.appendChild(elem)`);
        }

        // Build the element without the source attribute, let content set
        // it, then inject.
        opts = overrideOpts({
          source: `${baseOpts.source}-inject-after-content-attr`,
          origin: "page",
        });

        for (let test of tests) {
          let { elem, srcElem, src } = createElement(test, opts);
          window.wrappedJSObject.elem = srcElem;
          window.wrappedJSObject.eval(
            `elem.setAttribute(${JSON.stringify(
              test.srcAttr
            )}, ${JSON.stringify(src)})`
          );
          document.body.appendChild(elem);
        }

        // Build the element with a dummy source attribute, inject, then
        // let content change it.
        opts = overrideOpts({
          source: `${baseOpts.source}-content-change-after-inject`,
          origin: "page",
        });

        for (let test of tests) {
          let { elem, srcElem, src } = createElement(test, opts);
          srcElem.setAttribute(test.srcAttr, "meh.txt");
          document.body.appendChild(elem);
          window.wrappedJSObject.elem = srcElem;
          window.wrappedJSObject.eval(
            `elem.setAttribute(${JSON.stringify(
              test.srcAttr
            )}, ${JSON.stringify(src)})`
          );
        }
      }
    },
    { once: true }
  );
}'''
VIOLATION = JS('''function catchViolation() {
  // eslint-disable-next-line mozilla/balanced-listeners
  document.addEventListener("securitypolicyviolation", e => {
    browser.test.assertTrue(
      e.documentURI !== "moz-extension",
      `securitypolicyviolation: ${e.violatedDirective} ${e.documentURI}`
    );
  });
}''')
BACKGROUND = JS('''function background() {
    // Use webRequest to detect CSP violations; see CSP_REPORT_PATH
    browser.webRequest.onBeforeRequest.addListener(
      details => {
        try {
          let rawBody = "";
          const decoder = new TextDecoder();
          for (let [i, chunk] of details.requestBody.raw.entries()) {
            const stream = i < details.requestBody.raw.length - 1;
            rawBody += decoder.decode(chunk.bytes, { stream });
          }
          const body = JSON.parse(rawBody);
          const request = { body };
          browser.test.sendMessage("CSP_REPORT_PATH", request);
        } catch (e) {
          browser.test.fail(
            `Failed to parse CSP report: ${e} :: ${JSON.stringify(details)}`
          );
        }
      },
      { urls: ["*://example.com/csp-report.sjs"], types: ["csp_report"] },
      ["blocking", "requestBody"]
    );
  }''')


def injection_script(source, origin):
    options = {'source': source, 'origin': origin}
    return HELPERS + '\n' + str(JS(INJECT, json.dumps(ELEMENTS), json.dumps(options)))


def page_element(test):
    """Firefox's toHTML. Only the first leaf gets the source attribute."""
    url = f"{BASE}/{test['src']}?origin=page&amp;source=pageHTML"

    def render(element, first):
        tag, attrs, *children = element
        if first and not children:
            attrs = {test['srcAttr']: url, **attrs}
        attributes = ''.join(f' {k}="{v}"' for k, v in attrs.items())
        opening = f'<{tag}{attributes}>'
        if tag in ('img', 'input', 'link', 'source'):
            return opening
        body = ''.join(render(child, i == 0) for i, child in enumerate(children))
        return f'{opening}{body}</{tag}>'

    return render(test['element'], True)


PAGE = ("""<!DOCTYPE html>
  <html lang="en">
  <head>
    <meta charset="UTF-8">
    <title></title>
    <script nonce="deadbeef">
      """ + injection_script('pageScript', 'page') + """
    </script>
  </head>
  <body>
    """ + '\n  '.join(map(page_element, ELEMENTS)) + """
  </body>
  </html>""").encode()


def base_url(url):
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query) if k != 'origin']
    return parts._replace(query=urlencode(query)).geturl()


def expectations(css, csp, version):
    mv3 = version == 3
    expected, forbidden, blocked, samples = set(), set(), set(), set()
    for test in ELEMENTS:
        for source, live_only in PAGE_SOURCES.items():
            if test['liveSrc'] or not live_only:
                urls = blocked if csp else expected
                urls.add(f"{BASE}/{test['src']}?source={source}")
        for source, live_only in EXTENSION_SOURCES.items():
            if test['liveSrc'] or not (mv3 or live_only):
                expected.add(f"{BASE}/{test['src']}?source={source}")

    for item in css['urls']:
        url = base_url(item['href'])
        if csp and item['origin'] == 'page':
            if item.get('inline'):
                forbidden.add(url)
            else:
                blocked.add(url)
        elif mv3 and item['origin'] == 'contentScript':
            if item.get('inline'):
                forbidden.add(url)
        else:
            expected.add(url)
    if csp:
        samples.update(item['css'].strip()[:SAMPLE_LENGTH] for item in css['sources'] if item['origin'] == 'page')
    return expected, forbidden, blocked, samples


class TriggeringPrincipalTest(FirefoxTest):
    hosts = ('example.com', 'csplog.example.net')
    routes = {'/csp-report.sjs': (204, {}, b'')}
    browser_args = (*FirefoxTest.browser_args, '--autoplay-policy=no-user-gesture-required')

    def check_loads(self, csp, version):
        headers = {'Content-Type': 'text/html'}
        if csp:
            headers['Content-Security-Policy'] = CSP
        self.routes['/page.html'] = (200, headers, PAGE)

        observer = self.load_extension(
            manifest={'permissions': ['webRequest', 'http://example.com/*']},
            background=JS("""function () {
      browser.webRequest.onBeforeRequest.addListener(
        details => browser.test.sendMessage("load", details.url),
        {urls: ["http://example.com/*"]}
      );
    }"""))
        loads = set()
        observer.on_message('load', lambda url: loads.add(base_url(url)))
        observer.startup()

        extension = self.load_extension(
            manifest={
                'manifest_version': version,
                'permissions': ['webRequest', 'webRequestBlocking'],
                'host_permissions': ['http://example.com/*'],
                'content_scripts': [{
                    'matches': ['http://*/page.html'],
                    'run_at': 'document_start',
                    'js': ['violation.js', 'content_script.js'],
                }],
            },
            files={
                'violation.js': VIOLATION,
                'content_script.js': injection_script('contentScript', 'contentScript'),
            },
            background=BACKGROUND)
        reports, samples = set(), set()

        def report(request):
            data = request['body']['csp-report']
            url = data['blocked-uri']
            if url and url != 'inline':
                reports.add(base_url(url))
            if data.get('script-sample'):
                samples.add(data['script-sample'])

        extension.on_message('CSP_REPORT_PATH', report)
        extension.startup()
        page = self.open_tab('about:blank')
        try:
            page.call('Network.clearBrowserCache')
            self.load_url(page, BASE + '/page.html')
            # testInlineCSS reports its own failure instead of sending css-sources.
            def css_ready():
                return extension.messages or any(
                    token == extension.token and message.startswith('Error: ')
                    for token, message in self.failures)

            self.wait_reports(css_ready, 'CSS sources')
            if not extension.messages:
                return  # tearDown reports the add-on's failure.
            css = extension.await_message('css-sources')
            expected, forbidden, blocked, inline = expectations(css, csp, version)

            def complete():
                self.assertFalse(loads & (forbidden | blocked), 'Forbidden URL loaded')
                self.assertFalse(reports & expected, 'CSP report for an allowed URL')
                return expected <= loads and blocked <= reports and inline <= samples

            self.wait_reports(complete, 'expected loads, CSP reports and inline samples')
        finally:
            self.browser.close_target(page)
        extension.unload()
        observer.unload()

    def test_01_contentscript_triggering_principals(self):
        self.check_loads(False, 2)

    def test_02_contentscript_csp(self):
        self.check_loads(True, 2)

    def test_03_extension_contentscript_csp(self):
        self.check_loads(True, 3)
