"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_scripting_contentScripts_css.js.

The add-ons' code is Firefox's, as it is. createHttpServer() is the class's
server, at localhost as in Firefox.

Left out: the case "two scripts with css". It expects the styles of a
document_end script after those of a document_start one, which Firefox's own
comment calls a bug (1759117): runAt should not affect CSS. Chromium injects
all CSS at document_start and gives the colour that the comment wants.
"""

from extension_test_utils import JS, FirefoxTest

HTML = {'Content-Type': 'text/html'}
FILE_SAMPLE = b"""<!DOCTYPE HTML>

<html>
<head>
<meta charset="utf-8">
</head>
<body>

<div id="test">Sample text</div>

</body>
</html>
"""
FILE_WITH_IFRAME = b"""<!DOCTYPE html>
<html lang="en">
  <head>
    <meta charset="UTF-8">
    <title>file with iframe</title>
  </head>
  <body>
    <div id="test"></div>
    <iframe src="./file_sample.html"></iframe>
  </body>
</html>
"""

RED = 'rgb(255, 0, 0)'
BLUE = 'rgb(0, 0, 255)'
YELLOW = 'rgb(255, 255, 0)'
CYAN = 'rgb(0, 255, 255)'
NONE = 'rgba(0, 0, 0, 0)'


def content_script(script_id, css, all_frames=True,
                   matches=('http://*/*/*.html',), run_at='document_start',
                   css_origin='author', **others):
    """A script as Firefox's test registers it. The add-on compares it as JSON
    with what the browser gives back, so the order of the keys counts."""
    return {
        'id': script_id,
        'allFrames': all_frames,
        'matches': list(matches),
        'matchOriginAsFallback': False,
        'runAt': run_at,
        'world': 'ISOLATED',
        'persistAcrossSessions': False,
        'cssOrigin': css_origin,
        'css': css,
        **others,
    }


# (title, params, expected, skipCheckScriptRegistration): the colours of
# file_with_iframe.html and of file_sample.html, its frame.
CSS_CASES = [
    ('a css file',
     [content_script('style-1', ['style-1.css'], all_frames=False)],
     [RED, NONE], False),
    ('css and allFrames: true',
     [content_script('style-1', ['style-1.css'])],
     [RED, RED], False),
    ('css and allFrames: true but matches restricted to top frame',
     [content_script('style-1', ['style-1.css'],
                     matches=['http://*/*/file_with_iframe.html'])],
     [RED, NONE], False),
    ('css and excludeMatches set',
     [content_script('style-1', ['style-1.css'],
                     excludeMatches=['http://*/*/file_with_iframe.html'])],
     [NONE, RED], False),
    ('two css files',
     [content_script('style-1-and-2', ['style-1.css', 'style-2.css'],
                     all_frames=False)],
     [BLUE, NONE], False),
    # The next three inject the check script last themselves.
    ('js and css with runAt: document_start',
     [content_script('js-and-style-start', ['style-3.css'],
                     js=['script-document-start.js',
                         'check-applied-styles-document-start.js'])],
     ['rgb(4, 4, 4)', 'rgb(4, 4, 4)'], True),
    ('js and css with runAt: document_end',
     [content_script('js-and-style-end', ['style-1.css'],
                     run_at='document_end',
                     js=['script-document-end-and-idle.js',
                         'check-applied-styles.js'])],
     ['rgb(5, 5, 5)', 'rgb(5, 5, 5)'], True),
    ('js and css with runAt: document_idle',
     [content_script('js-and-style-idle', ['style-1.css'],
                     run_at='document_idle',
                     js=['script-document-end-and-idle.js',
                         'check-applied-styles.js'])],
     ['rgb(5, 5, 5)', 'rgb(5, 5, 5)'], True),
    ('cssOrigin is set and author takes precedence over user',
     [content_script('style-1', ['style-1.css']),
      content_script('style-2', ['style-2.css'], css_origin='user')],
     [RED, RED], False),
    ('cssOrigin is set and !important user takes precedence over author and '
     'regular user',
     [content_script('style-1', ['style-1.css'], css_origin='user'),
      content_script('style-4', ['style-4.css']),
      content_script('style-2', ['style-2.css'])],
     [YELLOW, YELLOW], False),
    ('important user takes precedence over important author',
     [content_script('style-1', ['style-4.css']),
      content_script('style-2', ['style-5.css'], css_origin='user')],
     [CYAN, CYAN], False),
]

CSS_ORIGIN_CASES = [
    ('cssOrigin is set and author takes precedence over user',
     [content_script('style-1', ['style-1.css'], css_origin='AuthOR'),
      content_script('style-2', ['style-2.css'], css_origin='UseR')],
     [RED, RED]),
    ('important user takes precedence over important author',
     [content_script('style-1', ['style-4.css'], css_origin='AUTHOR'),
      content_script('style-2', ['style-5.css'], css_origin='USER')],
     [CYAN, CYAN]),
]


class ScriptingContentScriptsCssTest(FirefoxTest):
    routes = {
        '/data/file_sample.html': (200, HTML, FILE_SAMPLE),
        '/data/file_with_iframe.html': (200, HTML, FILE_WITH_IFRAME),
    }

    def make_extension(self, **other_props):
        return self.load_extension(
            manifest={
                'manifest_version': 3,
                'permissions': ['scripting'],
                'host_permissions': ['http://localhost/*'],
                'granted_host_permissions': True,
            },
            **other_props)

    def check_colors(self, extension, title, expected):
        page = self.open_tab(
            self.server.url('/data/file_with_iframe.html', host='localhost'))
        colors = [
            extension.await_message('background-color-file_with_iframe.html'),
            extension.await_message('background-color-file_sample.html'),
        ]
        self.assertEqual(expected, colors, f'{title} - got expected colors')
        self.browser.close_target(page)

    def test_01_registerContentScripts_css(self):
        extension = self.make_extension(
            background=JS('''async function background() {
      // This script is injected in all frames after the styles so that we can
      // verify the registered styles.
      const checkAppliedStyleScript = {
        id: "check-applied-styles",
        allFrames: true,
        matches: ["http://*/*/*.html"],
        matchOriginAsFallback: false,
        runAt: "document_idle",
        world: "ISOLATED",
        persistAcrossSessions: false,
        cssOrigin: "author",
        js: ["check-applied-styles.js"],
      };

      // Listen to the `load-test-case` message and unregister/register new
      // content scripts.
      browser.test.onMessage.addListener(async (msg, data) => {
        switch (msg) {
          case "load-test-case": {
            const { title, params, skipCheckScriptRegistration } = data;
            const expectedScripts = [];

            await browser.scripting.unregisterContentScripts();

            if (!skipCheckScriptRegistration) {
              await browser.scripting.registerContentScripts([
                checkAppliedStyleScript,
              ]);

              expectedScripts.push(checkAppliedStyleScript);
            }

            expectedScripts.push(...params);

            const res = await browser.scripting.registerContentScripts(params);
            browser.test.assertEq(
              res,
              undefined,
              `${title} - expected no result`
            );
            const scripts =
              await browser.scripting.getRegisteredContentScripts();
            browser.test.assertEq(
              expectedScripts.length,
              scripts.length,
              `${title} - expected ${expectedScripts.length} registered scripts`
            );

            browser.test.assertEq(
              JSON.stringify(expectedScripts),
              JSON.stringify(scripts),
              `${title} - got expected registered scripts`
            );

            browser.test.sendMessage(`${msg}-done`);
            break;
          }
          default:
            browser.test.fail(`received unexpected message: ${msg}`);
        }
      });

      browser.test.sendMessage("background-ready");
    }'''),
            files={
                'check-applied-styles.js': JS('''() => {
        browser.test.sendMessage(
          `background-color-${location.pathname.split("/").pop()}`,
          getComputedStyle(document.querySelector("#test")).backgroundColor
        );
      }'''),
                'style-1.css': '#test { background-color: rgb(255, 0, 0); }',
                'style-2.css': '#test { background-color: rgb(0, 0, 255); }',
                'style-3.css': 'html  { background-color: rgb(0, 255, 0); }',
                'style-4.css': '#test  { background-color: rgb(255, 255, 0) !important; }',
                'style-5.css': '#test  { background-color: rgb(0, 255, 255) !important; }',
                'script-document-start.js': JS('''async () => {
        const testElement = document.querySelector("html");

        browser.test.assertEq(
          "rgb(0, 255, 0)",
          getComputedStyle(testElement).backgroundColor,
          "got expected style in script-document-start.js"
        );

        testElement.style.backgroundColor = "rgb(4, 4, 4)";
      }'''),
                'check-applied-styles-document-start.js': JS('''() => {
        browser.test.sendMessage(
          `background-color-${location.pathname.split("/").pop()}`,
          getComputedStyle(document.querySelector("html")).backgroundColor
        );
      }'''),
                'script-document-end-and-idle.js': JS('''() => {
        const testElement = document.querySelector("#test");

        browser.test.assertEq(
          "rgb(255, 0, 0)",
          getComputedStyle(testElement).backgroundColor,
          "got expected style in script-document-end-and-idle.js"
        );

        testElement.style.backgroundColor = "rgb(5, 5, 5)";
      }'''),
            })

        extension.startup()
        extension.await_message('background-ready')

        for title, params, expected, skip_check_script in CSS_CASES:
            with self.subTest(title):
                extension.send_message('load-test-case', {
                    'title': title,
                    'params': params,
                    'skipCheckScriptRegistration': skip_check_script,
                })
                extension.await_message('load-test-case-done')
                self.check_colors(extension, title, expected)

        extension.unload()

    def test_02_css_origin(self):
        extension = self.make_extension(
            background=JS('''async function background() {
      // This script is injected in all frames after the styles so that we can
      // verify the registered styles.
      const checkAppliedStyleScript = {
        id: "check-applied-styles",
        allFrames: true,
        matches: ["http://*/*/*.html"],
        matchOriginAsFallback: false,
        runAt: "document_idle",
        world: "ISOLATED",
        persistAcrossSessions: false,
        cssOrigin: "author",
        js: ["check-applied-styles.js"],
      };

      // Listen to the `load-test-case` message and unregister/register new
      // content scripts.
      browser.test.onMessage.addListener(async (msg, data) => {
        switch (msg) {
          case "test-css-origin": {
            const { title, params } = data;
            const expectedScripts = [];

            await browser.scripting.unregisterContentScripts();
            await browser.scripting.registerContentScripts([
              checkAppliedStyleScript,
            ]);

            expectedScripts.push(checkAppliedStyleScript);
            expectedScripts.push(...params);

            const res = await browser.scripting.registerContentScripts(params);
            browser.test.assertEq(
              res,
              undefined,
              `${title} - expected no result`
            );
            const scripts =
              await browser.scripting.getRegisteredContentScripts();

            scripts.forEach(script => {
              const [expectedScript] = expectedScripts.filter(
                eScript =>
                  eScript.id === script.id &&
                  eScript.cssOrigin.toLowerCase() === script.cssOrigin
              );
              browser.test.assertTrue(
                expectedScript,
                "cssOrigin is registered but is lowercase."
              );
            });

            browser.test.sendMessage(`${msg}-done`);
            break;
          }
          default:
            browser.test.fail(`received unexpected message: ${msg}`);
        }
      });
      browser.test.sendMessage("background-ready");
    }'''),
            files={
                'check-applied-styles.js': JS('''() => {
        browser.test.sendMessage(
          `background-color-${location.pathname.split("/").pop()}`,
          getComputedStyle(document.querySelector("#test")).backgroundColor
        );
      }'''),
                'style-1.css': '#test { background-color: rgb(255, 0, 0); }',
                'style-2.css': '#test { background-color: rgb(0, 0, 255); }',
                'style-4.css': '#test  { background-color: rgb(255, 255, 0) !important; }',
                'style-5.css': '#test  { background-color: rgb(0, 255, 255) !important; }',
            })

        extension.startup()
        extension.await_message('background-ready')

        for title, params, expected in CSS_ORIGIN_CASES:
            with self.subTest(title):
                extension.send_message('test-css-origin', {
                    'title': title,
                    'params': params,
                })
                extension.await_message('test-css-origin-done')
                self.check_colors(extension, title, expected)

        extension.unload()
