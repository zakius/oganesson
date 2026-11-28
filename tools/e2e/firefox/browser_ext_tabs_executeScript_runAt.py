"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_executeScript_runAt.js.

mochi.test:8888 is a local server here, with Firefox's
file_slowed_document.sjs: a page whose end comes two seconds after its
start. With "with-iframe" in its query, the end has an iframe of the same
slowed page, which holds the page's load event two seconds more. The
server's routes don't see the query, so the page with the iframe is the
route file_slowed_document.sjs, and its iframe is the same page without one
at file_slowed_frame.sjs. The add-on's code is Firefox's, as it is.

Firefox waits for the add-on as long as all its tries take, ten at most,
of about four seconds each."""

import time

from extension_test_utils import JS, FirefoxTest
from firefox.head import DIR

HTML = {'Content-Type': 'text/html', 'Cache-Control': 'no-cache'}
DELAY = 2


def slowed_document(iframe):
    yield b'''<!DOCTYPE html>
    <html lang="en">
    <head>
      <meta charset="UTF-8">
      <title></title>
    </head>
    <body>
  '''
    time.sleep(DELAY)
    if iframe:
        yield f'<iframe src="file_slowed_frame.sjs?r={time.time()}"></iframe>'.encode()
    yield b'</body></html>'


class TabsExecuteScriptRunAtTest(FirefoxTest):
    hosts = ('mochi.test',)
    routes = {
        f'{DIR}file_slowed_document.sjs': lambda headers: (200, HTML, slowed_document(True)),
        f'{DIR}file_slowed_frame.sjs': lambda headers: (200, HTML, slowed_document(False)),
    }

    def test_01_testExecuteScript(self):
        tab = self.open_tab('about:blank')

        extension = self.load_extension(
            manifest={
                'permissions': ['http://mochi.test/', 'tabs'],
            },
            background=JS(r'''async function background() {
    let tab;

    const BASE =
      "http://mochi.test:8888/browser/browser/components/extensions/test/browser/";
    const URL = BASE + "file_slowed_document.sjs";

    const MAX_TRIES = 10;

    let onUpdatedPromise = (tabId, url, status) => {
      return new Promise(resolve => {
        browser.tabs.onUpdated.addListener(function listener(_, changed, tab) {
          if (tabId == tab.id && changed.status == status && tab.url == url) {
            browser.tabs.onUpdated.removeListener(listener);
            resolve();
          }
        });
      });
    };

    try {
      [tab] = await browser.tabs.query({ active: true, currentWindow: true });

      let success = false;
      for (let tries = 0; !success && tries < MAX_TRIES; tries++) {
        let url = `${URL}?with-iframe&r=${Math.random()}`;

        let loadingPromise = onUpdatedPromise(tab.id, url, "loading");
        let completePromise = onUpdatedPromise(tab.id, url, "complete");

        // TODO: Test allFrames and frameId.

        await browser.tabs.update({ url });
        await loadingPromise;

        let states = await Promise.all(
          [
            // Send the executeScript requests in the reverse order that we expect
            // them to execute in, to avoid them passing only because of timing
            // races.
            browser.tabs.executeScript({
              code: "document.readyState",
              // Testing default `runAt`.
            }),
            browser.tabs.executeScript({
              code: "document.readyState",
              runAt: "document_idle",
            }),
            browser.tabs.executeScript({
              code: "document.readyState",
              runAt: "document_end",
            }),
            browser.tabs.executeScript({
              code: "document.readyState",
              runAt: "document_start",
            }),
          ].reverse()
        );

        browser.test.log(`Got states: ${states}`);

        // Make sure that none of our scripts executed earlier than expected,
        // regardless of retries.
        browser.test.assertTrue(
          states[1] == "interactive" || states[1] == "complete",
          `document_end state is valid: ${states[1]}`
        );
        browser.test.assertTrue(
          states[2] == "interactive" || states[2] == "complete",
          `document_idle state is valid: ${states[2]}`
        );

        // If we have the earliest valid states for each script, we're done.
        // Otherwise, try again.
        success =
          states[0] == "loading" &&
          states[1] == "interactive" &&
          states[2] == "interactive" &&
          states[3] == "interactive";

        await completePromise;
      }

      browser.test.assertTrue(
        success,
        "Got the earliest expected states at least once"
      );

      browser.test.notifyPass("executeScript-runAt");
    } catch (e) {
      browser.test.fail(`Error: ${e} :: ${e.stack}`);
      browser.test.notifyFail("executeScript-runAt");
    }
  }'''))

        extension.startup()

        extension.await_finish('executeScript-runAt', timeout=60)

        extension.unload()

        self.browser.close_target(tab)
