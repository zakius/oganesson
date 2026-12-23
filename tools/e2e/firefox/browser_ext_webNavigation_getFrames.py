"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_webNavigation_getFrames.js.

The add-ons' code is Firefox's, as it is. The test's own reading of the
discarded tab, tab.linkedPanel, is its DevTools target here: a discarded tab
has no page behind it, and answers no script."""

from extension_test_utils import JS, FirefoxTest
from harness import Page, wait_for

HTML = {'Content-Type': 'text/html'}
MOCHITEST = '/tests/toolkit/components/extensions/test/mochitest/'


def frame_id(details):
    """The key of sortByFrameId."""
    return details['frameId'] if details else -1


class WebNavigationGetFramesTest(FirefoxTest):
    hosts = ('mochi.test', 'example.org')
    routes = {
        '/': (200, HTML, b'<!DOCTYPE html><title>mochitest index /</title><p>index'),
        f'{MOCHITEST}file_contains_iframe.html': (200, HTML, b'''<!DOCTYPE HTML>
<html>
<head>
<meta charset="utf-8">
<title>file contains iframe</title>
</head>
<body>

<iframe src="//example.org/tests/toolkit/components/extensions/test/mochitest/file_contains_img.html">
</iframe>

</body>
</html>
'''),
        f'{MOCHITEST}file_contains_img.html': (200, HTML, b'''<!DOCTYPE HTML>
<html>
<head>
<meta charset="utf-8">
<title>file contains img</title>
</head>
<body>

<img src="file_image_good.png"/>

</body>
</html>
'''),
    }

    def test_01_testWebNavigationGetNonExistentTab(self):
        extension = self.load_extension(
            background=JS('''async function () {
      // There is no "tabId = 0" because the id assigned by tabTracker (defined in ext-browser.js)
      // starts from 1.
      await browser.test.assertRejects(
        browser.webNavigation.getAllFrames({ tabId: 0 }),
        "Invalid tab ID: 0",
        "getAllFrames rejected Promise should pass the expected error"
      );

      // There is no "tabId = 0" because the id assigned by tabTracker (defined in ext-browser.js)
      // starts from 1, processId is currently marked as optional and it is ignored.
      await browser.test.assertRejects(
        browser.webNavigation.getFrame({
          tabId: 0,
          frameId: 15,
          processId: 20,
        }),
        "Invalid tab ID: 0",
        "getFrame rejected Promise should pass the expected error"
      );

      browser.test.sendMessage("getNonExistentTab.done");
    }'''),
            manifest={
                'permissions': ['webNavigation'],
            })

        extension.startup()

        extension.await_message('getNonExistentTab.done')

        extension.unload()

    def test_02_testWebNavigationFrames(self):
        extension = self.load_extension(
            background=JS('''async function () {
      let tabId;
      let collectedDetails = [];

      browser.webNavigation.onCompleted.addListener(async details => {
        collectedDetails.push(details);

        if (details.frameId !== 0) {
          // wait for the top level iframe to be complete
          return;
        }

        let getAllFramesDetails = await browser.webNavigation.getAllFrames({
          tabId,
        });

        let getFramePromises = getAllFramesDetails.map(({ frameId }) => {
          // processId is currently marked as optional and it is ignored.
          return browser.webNavigation.getFrame({
            tabId,
            frameId,
            processId: 0,
          });
        });

        let getFrameResults = await Promise.all(getFramePromises);
        browser.test.sendMessage("webNavigationFrames.done", {
          collectedDetails,
          getAllFramesDetails,
          getFrameResults,
        });

        // Pick a random frameId.
        let nonExistentFrameId = Math.floor(Math.random() * 10000);

        // Increment the picked random nonExistentFrameId until it doesn't exists.
        while (
          getAllFramesDetails.filter(
            details => details.frameId == nonExistentFrameId
          ).length
        ) {
          nonExistentFrameId += 1;
        }

        // Check that getFrame Promise is rejected with the expected error message on nonexistent frameId.
        await browser.test.assertRejects(
          browser.webNavigation.getFrame({
            tabId,
            frameId: nonExistentFrameId,
            processId: 20,
          }),
          `No frame found with frameId: ${nonExistentFrameId}`,
          "getFrame promise should be rejected with the expected error message on unexistent frameId"
        );

        await browser.tabs.remove(tabId);
        browser.test.sendMessage("webNavigationFrames.done");
      });

      let tab = await browser.tabs.create({ url: "tab.html" });
      tabId = tab.id;
    }'''),
            manifest={
                'permissions': ['webNavigation', 'tabs'],
            },
            files={
                'tab.html': '''<!DOCTYPE html>
        <html>
          <head>
            <meta charset="utf-8">
          </head>
          <body>
            <iframe src="subframe.html"></iframe>
            <iframe src="subframe.html"></iframe>
          </body>
        </html>''',
                'subframe.html': '''<!DOCTYPE html>
        <html>
          <head>
            <meta charset="utf-8">
          </head>
        </html>''',
            })

        extension.startup()

        details = extension.await_message('webNavigationFrames.done')
        collected_details = details['collectedDetails']
        get_all_frames_details = details['getAllFramesDetails']
        get_frame_results = details['getFrameResults']

        self.is_(len(get_all_frames_details), 3, 'expected number of frames found')
        self.is_(len(get_all_frames_details), len(collected_details),
                 'number of frames found should equal the number onCompleted events collected')

        self.is_(get_all_frames_details[0]['frameId'], 0,
                 'the root frame has the expected frameId')
        self.is_(get_all_frames_details[0]['parentFrameId'], -1,
                 'the root frame has the expected parentFrameId')

        # ordered by frameId
        collected_details.sort(key=frame_id)
        get_all_frames_details.sort(key=frame_id)
        get_frame_results.sort(key=frame_id)

        # check frame details content

        self.is_(len(get_frame_results), len(get_all_frames_details),
                 'getFrame and getAllFrames should return the same number of results')

        self.is_(get_frame_results, get_all_frames_details,
                 'getFrame and getAllFrames should return the same results')

        # check frame details collected and retrieved with getAllFrames

        for collected, detail in zip(collected_details, get_all_frames_details):
            for name in ('frameId', 'parentFrameId', 'tabId', 'url'):
                self.is_(detail.get(name), collected[name], name)

        # frame details content checked

        extension.await_message('webNavigationFrames.done')

        extension.unload()

    def test_03_testWebNavigationGetFrameOnDiscardedTab(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['tabs', 'webNavigation'],
            },
            background=JS('''async function background() {
      let tabs = await browser.tabs.query({ currentWindow: true });
      browser.test.assertEq(2, tabs.length, "Expect 2 tabs open");

      const tabId = tabs[1].id;

      await browser.tabs.discard(tabId);
      let tab = await browser.tabs.get(tabId);
      browser.test.assertEq(true, tab.discarded, "Expect a discarded tab");

      const allFrames = await browser.webNavigation.getAllFrames({ tabId });
      browser.test.assertEq(
        null,
        allFrames,
        "Expect null from calling getAllFrames on discarded tab"
      );

      tab = await browser.tabs.get(tabId);
      browser.test.assertEq(
        true,
        tab.discarded,
        "Expect tab to stay discarded"
      );

      const topFrame = await browser.webNavigation.getFrame({
        tabId,
        frameId: 0,
      });
      browser.test.assertEq(
        null,
        topFrame,
        "Expect null from calling getFrame on discarded tab"
      );

      tab = await browser.tabs.get(tabId);
      browser.test.assertEq(
        true,
        tab.discarded,
        "Expect tab to stay discarded"
      );

      browser.test.sendMessage("get-frames-done");
    }'''))

        initial_tab = next(target for target in self.browser.targets() if target['type'] == 'page')
        url = 'http://mochi.test:8888/?toBeDiscarded=true'
        tab = self.open_tab(url)
        self.check(tab.eval('document.readyState') == 'complete', 'Tab not initially discarded')
        tab.close()
        # Switch back to the initial tab to allow the new tab
        # to be discarded.
        self.browser.browser_call('Target.activateTarget', targetId=initial_tab['id'])

        extension.startup()
        extension.await_message('get-frames-done')

        tab = Page(wait_for(lambda: next((target for target in self.browser.targets()
                                          if target['type'] == 'page' and target['url'] == url), None),
                            what='the discarded tab'))
        self.check(self.is_discarded(tab), 'Tab should be discarded')

        self.browser.close_target(tab)

        extension.unload()

    def is_discarded(self, tab):
        """The tab has no page that answers a script within 5 seconds."""
        tab.ws.sock.settimeout(5)
        try:
            tab.eval('1')
        except TimeoutError:
            return True
        return False

    def test_04_testWebNavigationCrossOriginFrames(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['webNavigation'],
            },
            background=JS('''async function background() {
      let url =
        "http://mochi.test:8888/tests/toolkit/components/extensions/test/mochitest/file_contains_iframe.html";
      let tab = await browser.tabs.create({ url });

      await new Promise(resolve => {
        browser.webNavigation.onCompleted.addListener(details => {
          if (details.tabId === tab.id && details.frameId === 0) {
            resolve();
          }
        });
      });

      let frames = await browser.webNavigation.getAllFrames({ tabId: tab.id });
      browser.test.assertEq(frames[0].url, url, "Top is from mochi.test");

      await browser.tabs.remove(tab.id);
      browser.test.sendMessage("webNavigation.CrossOriginFrames", frames);
    }'''))

        extension.startup()

        frames = extension.await_message('webNavigation.CrossOriginFrames')
        self.is_(len(frames), 2, 'getAllFrames() returns both frames.')

        self.is_(frames[0]['frameId'], 0, 'Top frame has correct frameId.')
        self.is_(frames[0]['parentFrameId'], -1, 'Top parentFrameId is correct.')

        self.check(frames[1]['frameId'] > 0, 'Cross-origin iframe has non-zero frameId.')
        self.is_(frames[1]['parentFrameId'], 0, 'Iframe parentFrameId is correct.')
        self.is_(frames[1]['url'], 'http://example.org/tests/toolkit/components/extensions/test/'
                 'mochitest/file_contains_img.html', 'Irame is from example.org')

        extension.unload()
