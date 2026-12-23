"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_scripting_executeScript_slow_frame.html.

The add-ons' code is Firefox's, as it is. mochitest's pages are a local server
here (head_mochitest.py). The page opens in a new tab, where Firefox's test
opens it with window.open(), and the test waits until its document has its
frame, as Firefox's waits until the parent process knows of it: the page
doesn't load while the other add-on delays the frame.
"""

import json

from extension_test_utils import JS
from firefox.head_mochitest import DIR, MochitestTest
from harness import wait_for


class ScriptingExecuteScriptSlowFrameTest(MochitestTest):

    def throttle_all_iframe_loads(self):
        throttler = self.load_extension(
            manifest={
                'permissions': ['webRequest', 'webRequestBlocking'],
                'host_permissions': ['*://*/*'],
            },
            background=JS('''function background() {
      let neverResolvingPromise = new Promise(() => {});
      browser.webRequest.onBeforeRequest.addListener(
        details => {
          browser.test.log(`(Indefinitely) delaying load of ${details.url}`);
          return neverResolvingPromise;
        },
        { urls: ["*://*/*"], types: ["sub_frame"] },
        ["blocking"]
      );
    }'''))
        throttler.startup()
        return throttler

    def open_tab_and_await_load(self, url):
        # open_tab() waits until all subresources have been loaded, but we are
        # intentionally delaying iframe loads in this test.
        tab = self.browser.new_tab(url)
        wait_for(lambda: tab.eval('location.href') == url and tab.eval('frames.length') == 1,
                 what=f'the frame in {url}')

        return tab

    def do_test_execute_script_with_slow_frame(self, inject_immediately=False, target_slow_frame=False):
        throttler = self.throttle_all_iframe_loads()

        url = f'http://mochi.test:8888{DIR}/file_with_same_origin_frame.html'
        tab = self.open_tab_and_await_load(url)

        extension = self.load_extension(
            manifest={
                'description': json.dumps({
                    'injectImmediately': inject_immediately,
                    'targetSlowFrame': target_slow_frame,
                    'url': url,
                }),
                'permissions': ['scripting', 'tabs'],
                'host_permissions': ['*://*/*'],
            },
            background=JS(r'''async function background() {
      let { injectImmediately, targetSlowFrame, url } = JSON.parse(
        browser.runtime.getManifest().description
      );
      // Replace port to work around bug 1468162.
      let tabs = await browser.tabs.query({ url: url.replace(/:\d+\//, "/") });
      browser.test.assertEq(1, tabs.length, "Found tab of current test");

      const target = { tabId: tabs[0].id, allFrames: !targetSlowFrame };

      if (targetSlowFrame) {
        let [ { result: frameId }] = await browser.scripting.executeScript({
          target: { tabId: tabs[0].id },
          func: () => browser.runtime.getFrameId(frames[0]),
          injectImmediately: true,
        });
        target.frameIds = [frameId];
      }

      browser.test.log(`executeScript target is ${JSON.stringify(target)}`);
      let results = await browser.scripting.executeScript({
        target,
        injectImmediately,
        func: () => document.URL,
      });
      // The top document is file_with_same_origin_frame.html and the only
      // child frame is the pending load of file_sample.html.

      if (!targetSlowFrame) {
        // with allFrames:true, the first result is from the top document.
        browser.test.assertEq(results[0]?.result, url, "Got right tab");
      }
      let { error, result } = results[targetSlowFrame ? 0 : 1] || {};
      browser.test.assertEq(error?.message, undefined, "No error");
      browser.test.assertEq(result, "about:blank", "Got result");

      browser.test.notifyPass();
    }'''))

        extension.startup()
        extension.await_finish()
        extension.unload()

        self.browser.close_target(tab)

        throttler.unload()

    # Tests scripting.executeScript with allFrames:true and injectImmediately:true
    # while one of the frames is still loading (and at initial about:blank).
    def test_01_executeScript_allFrames_injectImmediately_true(self):
        self.do_test_execute_script_with_slow_frame(inject_immediately=True)

    # Tests scripting.executeScript with allFrames:true while one of the frames is
    # still loading (and at initial about:blank).
    def test_02_executeScript_allFrames_injectImmediately_false(self):
        self.do_test_execute_script_with_slow_frame(inject_immediately=False)

    # Tests scripting.executeScript with frameId of a frame that is still loading
    # (and at initial about:blank).
    def test_03_executeScript_frameId_slow_frame(self):
        # Note: this tests with injectImmediately:false. We do not separately test
        # with injectImmediately:true because if there were to be any failure with
        # its implementation, then it should have been caught by
        # test_executeScript_allFrames_injectImmediately_true.
        self.do_test_execute_script_with_slow_frame(target_slow_frame=True)
