"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_background_iframe.js.

The add-ons' code is Firefox's, as it is. slow.css comes from a local server
that sends its body only when the test allows it. Firefox's BackgroundWatcher
counts the <browser> elements and the ExtensionContexts of the background:
here the add-on has one background page among the browser's DevTools targets,
at background.html. Left out: whether Firefox counts that page's view as
loaded yet, and `extension.views`, its ProxyContextParent instances.
"""

import threading

from extension_test_utils import JS, FirefoxTest

allow_stylesheet_to_load = threading.Event()


def slow_css(headers):
    def body():
        allow_stylesheet_to_load.wait(60)
        yield b'body { color: rgb(1, 2, 3); }'
    return 200, {'Cache-Control': 'no-cache', 'Content-Type': 'text/css'}, body()


class BackgroundIframeTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/slow.css': slow_css}

    def assert_background(self, extension):
        base = f'chrome-extension://{extension.id}/'
        self.assertEqual([t['url'] for t in self.browser.targets()
                          if t['url'].startswith(base) and t['type'] == 'background_page'],
                         [f'{base}background.html'], 'Got background page')

    def test_01_first_extension_api_call_in_iframe(self):
        # In this test we test what happens when an extension API call happens in
        # an iframe before the top-level document observes DOMContentLoaded.
        #
        # 1. Because DOMContentLoaded is blocked on the execution on <script defer>,
        #    and <script defer> is blocked on stylesheet load completion, we embed
        #    both elements in the top-level document to postpone DOMContentLoaded.
        # 2. We load an iframe with a moz-extension document and call an extension
        #    API in the context of that frame at iframe.onload.
        # 3. We add several sanity checks to verify that the order of execution is
        #    as expected.
        extension = self.load_extension(
            manifest={'background': {'page': 'background.html'}},
            files={
                'background.html': '''<!DOCTYPE html>
         <meta charset="utf-8">
         <!-- background.js first, to never miss the iframe.onload event -->
         <script src="background.js"></script>
         <!-- iframe should start loading before slow.css blocks the DOM -->
         <iframe src="background-subframe.html" id="iframe"></iframe>
         <!--
         Load a slow stylesheet AND add <script defer> to intentionally postpone
         the DOMContentLoaded notification until well after background-top.js
         has run and extension API calls have been processed, if any.
         -->
         <link rel="stylesheet" href="http://example.com/slow.css">
         <script src="background-deferred.js" defer></script>
      ''',
                'background-subframe.html': '''<!DOCTYPE html>
         <meta charset="utf-8">
         <!-- No <script> here because their presence blocks iframe.onload -->
         <body>body_of_iframe</body>''',
                'background.js': JS(r'''
  function backgroundScript() {
    // Note: no extension API calls until window.onload to avoid side effects.
    // Saving any relevant state in global variables to assert later.
    const readyStateAtTopLevelScriptExecution = document.readyState;
    globalThis.readyStateAtFrameLoad = "(to be set in iframe.onload)";
    globalThis.readyStateInScriptDefer = "(to be set in deferred script)";
    globalThis.styleSheetStateAtFrameLoad = "(to be set in iframe.onload)";
    globalThis.styleSheetStateInScriptDefer = "(to be set in deferred script)";
    globalThis.bodyAtFrameLoad = "(to be set in iframe.onload)";
    globalThis.scriptRunInFrame = "(to be set in iframe.onload)";
    globalThis.scriptDeferRunAfterFrameLoad = "(to be set in deferred script)";

    // We use a slow-loading stylesheet to block `<script defer>` execution,
    // which in turn postpones DOMContentLoaded. This method checks whether
    // the stylesheet has been loaded.
    globalThis.getStyleSheetState = () => {
      if (getComputedStyle(document.body).color === "rgb(1, 2, 3)") {
        return "slow.css loaded";
      }
      return "slow.css not loaded";
    };

    const handle_iframe_onload = event => {
      const iframe = event.target;
      // Note: using dump instead of browser.test.log because we want to avoid
      // extension API calls until we've completed the extension API call in
      // the iframe below.
      dump(`iframe.onload triggered\n`);
      globalThis.styleSheetStateAtFrameLoad = globalThis.getStyleSheetState();
      globalThis.readyStateAtFrameLoad = document.readyState;
      globalThis.bodyAtFrameLoad = iframe.contentDocument.body.textContent;
      // Now, call the extension API in the context of the iframe. We cannot
      // use <script> inside the iframe, because its execution is also
      // postponed by the slow style trick that we use to postpone
      // DOMContentLoaded.
      // The exact API call does not matter, as any extension API call will
      // ensure that ProxyContextParent is initialized if it was not before:
      // https://searchfox.org/mozilla-central/rev/892475f3ba2b959aeaef19d1d8602494e3f2ae32/toolkit/components/extensions/ExtensionPageChild.sys.mjs#221,223,227-228
      iframe.contentWindow.browser.runtime.getPlatformInfo().then(info => {
        dump(`Extension API call made a roundtrip through the parent\n`);
        globalThis.scriptRunInFrame = true;
        // By now, we have run an extension API call in the iframe, so we
        // don't need to be careful with avoiding extension API calls in the
        // top-level context. Thus we can now use browser.test APIs here.
        browser.test.assertTrue("os" in info, "extension API called in iframe");

        browser.test.assertTrue(
          iframe.contentWindow.browser.extension.getBackgroundPage() === window,
          "extension.getBackgroundPage() returns the top context"
        );

        // Allow stylesheet load to complete, which unblocks DOMContentLoaded
        // and window.onload.
        browser.test.sendMessage("allowStylesheetToLoad");
      });
    };

    // background.js runs before <iframe> is inserted. This capturing listener
    // should detect iframe.onload once it fires, through event bubbling.
    document.addEventListener(
      "load",
      function listener(event) {
        if (event.target.id === "iframe") {
          document.removeEventListener("load", listener, true);
          handle_iframe_onload(event);
        }
      },
      true
    );

    window.onload = () => {
      // First, several sanity checks to verify that the timing of script
      // execution in the iframe vs DOMContentLoaded is as expected.
      browser.test.assertEq(
        "loading",
        readyStateAtTopLevelScriptExecution,
        "Top-level script should run immediately while DOM is still loading"
      );
      function assertBeforeDOMContentLoaded(actualReadyState, message) {
        browser.test.assertTrue(
          actualReadyState === "interactive" || actualReadyState === "loading",
          `${message}, actual readyState=${actualReadyState}`
        );
      }
      assertBeforeDOMContentLoaded(
        globalThis.readyStateAtFrameLoad,
        "frame.onload + script should run before DOMContentLoaded fires"
      );
      assertBeforeDOMContentLoaded(
        globalThis.readyStateInScriptDefer,
        "<script defer> should run right before DOMContentLoaded fires"
      );
      browser.test.assertEq(
        "complete",
        document.readyState,
        "Sanity check: DOMContentLoaded has triggerd before window.onload"
      );

      // Sanity check: Verify that the stylesheet was still loading while
      // frame.onload was executing. This should be true because the style
      // sheet loads very slowly.
      browser.test.assertEq(
        "slow.css not loaded",
        globalThis.styleSheetStateAtFrameLoad,
        "Sanity check: stylesheet load pending during frame.onload"
      );
      browser.test.assertEq(
        "slow.css loaded",
        globalThis.styleSheetStateInScriptDefer,
        "Sanity check: stylesheet loaded before deferred script"
      );

      // Sanity check: The deferred script should execute after iframe.onload,
      // because `<script defer>` execution is blocked on stylesheet load
      // completion, and we have a slow-loading stylesheet.
      browser.test.assertEq(
        globalThis.scriptDeferRunAfterFrameLoad,
        true,
        "Sanity check: iframe.onload should run before <script defer>"
      );

      // Sanity check: Verify that the moz-extension:-document was loaded in
      // the frame at iframe.onload.
      browser.test.assertEq(
        "body_of_iframe",
        globalThis.bodyAtFrameLoad,
        "Sanity check: iframe.onload runs when document in frame was ready"
      );

      browser.test.sendMessage("top_and_frame_done");
    };
    dump(`background.js ran. Waiting for iframe.onload to continue.\n`);
  }
'''),
                'background-deferred.js': JS(r'''
  function backgroundScriptDeferred() {
    globalThis.scriptDeferRunAfterFrameLoad = globalThis.scriptRunInFrame;
    globalThis.styleSheetStateInScriptDefer = globalThis.getStyleSheetState();
    globalThis.readyStateInScriptDefer = document.readyState;
    dump(`background-deferred.js ran. Expecting window.onload to run next.\n`);
  }
'''),
            })
        self.addCleanup(allow_stylesheet_to_load.set)

        # The background's load event waits for the stylesheet.
        extension.ready = True
        extension.startup()
        extension.await_message('allowStylesheetToLoad')
        self.assert_background(extension)
        # frame loaded; allowing slow.css to load to unblock DOMContentLoaded
        allow_stylesheet_to_load.set()

        extension.await_message('top_and_frame_done')
        self.assert_background(extension)

        extension.unload()

    def test_02_only_script_execution_in_iframe(self):
        extension = self.load_extension(
            manifest={'background': {'page': 'background.html'}},
            files={
                'background.html': '''<!DOCTYPE html>
         <meta charset="utf-8">
         <iframe src="background-subframe.html"></iframe>
      ''',
                'background-subframe.html': '''<!DOCTYPE html>
         <meta charset="utf-8">
         <script src="background-subframe.js"></script>
      ''',
                'background-subframe.js': JS('''
  function backgroundSubframeScript() {
    // The exact API call does not matter, as any extension API call will
    // ensure that ProxyContextParent is initialized if it was not before:
    // https://searchfox.org/mozilla-central/rev/892475f3ba2b959aeaef19d1d8602494e3f2ae32/toolkit/components/extensions/ExtensionPageChild.sys.mjs#221,223,227-228
    browser.runtime.getPlatformInfo().then(info => {
      browser.test.assertTrue("os" in info, "extension API called in iframe");
      browser.test.assertTrue(
        browser.extension.getBackgroundPage() === top,
        "extension.getBackgroundPage() returns the top context"
      );
      browser.test.sendMessage("iframe_done");
    });
  }
'''),
            })
        extension.startup()
        extension.await_message('iframe_done')
        self.assert_background(extension)

        extension.unload()
