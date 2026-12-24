"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_contentscript_activeTab.html.

The add-ons' code is Firefox's, as it is. grantActiveTab() is a real click on
the add-on's toolbar button, so each add-on has one. Firefox's pref
extensions.originControls.grantByDefault is off in its test; here the user
chooses "On click" for the add-on's site access. The background starts once
that is done.

With activeTab an add-on gets the tab's own site in this browser, in every
Manifest version. In Manifest V2 Firefox also gives it the frames of other
sites that the page itself loaded. So the Manifest V2 tests expect here what
the Manifest V3 ones do (`const manifest_version = 3`).
"""

from firefox.head_contentscript import html, set_site_access
from firefox.head_mochitest import DIR, MochitestTest

AWAIT_LOAD = '''function awaitLoad(filter) {
    return new Promise(resolve => {
      const listener = details => {
        if (Object.keys(filter).every(key => details[key] === filter[key])) {
          browser.webNavigation.onCompleted.removeListener(listener);
          resolve();
        }
      };
      browser.webNavigation.onCompleted.addListener(listener);
    });
  }'''
GATHER_FRAME_SOURCES = {
    'scripting': '''async function gatherFrameSources(tabid) {
      let results = await browser.scripting.executeScript({
        target: { tabId: tabid, allFrames: true },
        func: () => window.location.hostname || window.location.href,
      });
      // Adjust `result` so that it looks like the one returned by
      // `tabs.executeScript()`.
      let result = results.map(res => res.result);

      return String(result.sort());
    }''',
    'tabs': '''async function gatherFrameSources(tabid) {
      let result = await browser.tabs.executeScript(tabid, {
        allFrames: true,
        matchAboutBlank: true,
        code: "window.location.hostname || window.location.href;",
      });

      return String(result.sort());
    }''',
}

NO_ACTIVE_TAB = '''async () => {
      const URL = "http://mochi.test:8888/tests/toolkit/components/extensions/test/mochitest/file_contentscript_activeTab.html";

      let [tab] = await Promise.all([
        browser.tabs.create({url: URL}),
        awaitLoad({frameId: 0}),
      ]);

      await browser.test.assertRejects(
        gatherFrameSources(tab.id),
        /^Missing host permission/,
        "executeScript should fail without activeTab permission"
      );

      await browser.tabs.remove(tab.id);

      browser.test.notifyPass("no-active-tab");
    }'''
DYNAMIC_FRAMES = r'''async () => {
      const BASE_HOST = "www.example.com";

      let [tab] = await Promise.all([
        browser.tabs.create({url: `https://${BASE_HOST}/`}),
        awaitLoad({frameId: 0}),
      ]);

      function inject() {
        let nframes = 4;
        function frameLoaded() {
          nframes--;
          if (nframes == 0) {
            browser.runtime.sendMessage("frames-loaded");
          }
        }

        // about:blank
        let frame = document.createElement("iframe");
        frame.addEventListener("load", frameLoaded, {once: true});
        document.body.appendChild(frame);

        let div = document.createElement("div");
        div.innerHTML = "<iframe src='https://test1.example.com/'></iframe>";
        let framelist = div.getElementsByTagName("iframe");
        browser.test.assertEq(1, framelist.length, "Found 1 frame inside div");
        framelist[0].addEventListener("load", frameLoaded, {once: true});
        document.body.appendChild(div);

        // about:srcdoc containing cross-origin frame.
        let div2 = document.createElement("div");
        div2.innerHTML = "<iframe srcdoc=\"<iframe src='https://test2.example.com/'&gt;</iframe&gt;\"></iframe>";
        framelist = div2.getElementsByTagName("iframe");
        browser.test.assertEq(1, framelist.length, "Found 1 frame inside div");
        framelist[0].addEventListener("load", frameLoaded, {once: true});
        document.body.appendChild(div2);

        // Note: URL's host is BASE_HOST (same as top).
        const URL = "https://www.example.com/tests/toolkit/components/extensions/test/mochitest/file_contentscript_iframe.html";

        let xhr = new XMLHttpRequest();
        xhr.open("GET", URL);
        xhr.responseType = "document";
        xhr.overrideMimeType("text/html");

        xhr.addEventListener("load", () => {
          if (xhr.readyState != 4) {
            return;
          }
          if (xhr.status != 200) {
            browser.runtime.sendMessage("error");
          }

          let frame = xhr.response.getElementById("frame");
          browser.test.assertEq(
            "https://test2.example.com/",
            frame?.src,
            "Found frame in response document with cross-origin URL"
          );
          frame.addEventListener("load", frameLoaded, {once: true});
          document.body.appendChild(frame);
        }, {once: true});
        xhr.addEventListener("error", () => {
          browser.runtime.sendMessage("error");
        }, {once: true});
        xhr.send();
      }

      browser.test.onMessage.addListener(async msg => {
        if (msg !== "go") {
          browser.test.fail(`unexpected message received: ${msg}`);
          return;
        }

        let loadedPromise = new Promise((resolve, reject) => {
          let listener = msg => {
            let unlisten = () => browser.runtime.onMessage.removeListener(listener);
            if (msg == "frames-loaded") {
              unlisten();
              resolve();
            } else if (msg == "error") {
              unlisten();
              reject();
            }
          };
          browser.runtime.onMessage.addListener(listener);
        });

        if (useScriptingAPI) {
          await browser.scripting.executeScript({
            target: { tabId: tab.id },
            func: inject,
          });
        } else {
          await browser.tabs.executeScript(tab.id, {
            code: `(${inject})();`,
          });
        }

        await loadedPromise;

        let result = await gatherFrameSources(tab.id);

        browser.test.assertEq(
          String(["about:blank", "about:srcdoc", BASE_HOST]),
          result,
          `Script injected only into (same origin) about:blank-ish dynamically created frames`
        );

        await browser.tabs.remove(tab.id);

        browser.test.notifyPass("dynamic-frames");
      });

      browser.test.sendMessage("ready", tab.id);
    }'''
SRCDOC = '''async () => {
      const URL = "http://mochi.test:8888/tests/toolkit/components/extensions/test/mochitest/file_contentscript_activeTab2.html";
      const OUTER_SOURCE = "about:srcdoc";
      const PAGE_SOURCE = "mochi.test";
      const FRAME_SOURCE = "test1.example.com";

      let [tab] = await Promise.all([
        browser.tabs.create({url: URL}),
        awaitLoad({frameId: 0}),
      ]);

      browser.test.onMessage.addListener(async msg => {
        if (msg !== "go") {
          browser.test.fail(`unexpected message received: ${msg}`);
          return;
        }

        let result = await gatherFrameSources(tab.id);

        if (manifest_version < 3) {
          browser.test.assertEq(
            String([OUTER_SOURCE, PAGE_SOURCE, FRAME_SOURCE]),
            result,
            "Script is injected into frame created from <iframe srcdoc>"
          );
        } else {
          browser.test.assertEq(
            String([OUTER_SOURCE, PAGE_SOURCE]),
            result,
            "Script is not injected into cross-origin frame created from <iframe srcdoc>"
          );
        }

        await browser.tabs.remove(tab.id);

        browser.test.notifyPass("srcdoc");
      });

      browser.test.sendMessage("ready", tab.id);
    }'''
NAVIGATE_BY_SRC = '''async () => {
      const URL = "http://mochi.test:8888/tests/toolkit/components/extensions/test/mochitest/file_contentscript_activeTab.html";
      const PAGE_SOURCE = "mochi.test";
      const EMPTY_SOURCE = "about:blank";
      const FRAME_SOURCE = "test1.example.com";

      let [tab] = await Promise.all([
        browser.tabs.create({url: URL}),
        awaitLoad({frameId: 0}),
      ]);

      browser.test.onMessage.addListener(async msg => {
        if (msg !== "go") {
          browser.test.fail(`unexpected message received: ${msg}`);
          return;
        }

        let result = await gatherFrameSources(tab.id);
        if (manifest_version < 3) {
          browser.test.assertEq(
            String([EMPTY_SOURCE, PAGE_SOURCE, FRAME_SOURCE]),
            result,
            "In original page, script is injected into base page and original frames"
          );
        } else {
          browser.test.assertEq(
            String([EMPTY_SOURCE, PAGE_SOURCE]),
            result,
            "In original page, script is injected into same-origin frames"
          );
        }

        let loadedPromise = awaitLoad({tabId: tab.id});

        let func = () => {
          document.getElementById('emptyframe').src = 'http://test2.example.com/';
        };

        if (useScriptingAPI) {
          await browser.scripting.executeScript({
            target: { tabId: tab.id },
            func,
          });
        } else {
          await browser.tabs.executeScript(tab.id, { code: `(${func})();` });
        }

        await loadedPromise;


        result = await gatherFrameSources(tab.id);
        if (manifest_version < 3) {
          browser.test.assertEq(
            String([PAGE_SOURCE, FRAME_SOURCE]),
            result,
            "Script is not injected into initially empty frame after cross-origin navigation"
          );
        } else {
          browser.test.assertEq(
            String([PAGE_SOURCE]),
            result,
            "Script is not injected into initially empty frame after cross-origin navigation"
          );
        }

        loadedPromise = awaitLoad({tabId: tab.id});

        func = () => {
          document.getElementById('regularframe').src = 'http://mochi.test:8888/';
        };

        if (useScriptingAPI) {
          await browser.scripting.executeScript({
            target: { tabId: tab.id },
            func,
          });
        } else {
          await browser.tabs.executeScript(tab.id, { code: `(${func})();` });
        }

        await loadedPromise;

        result = await gatherFrameSources(tab.id);

        browser.test.assertEq(
          String([PAGE_SOURCE, PAGE_SOURCE]),
          result,
          "Script injected into frame after navigating to same-origin"
        );

        await browser.tabs.remove(tab.id);
        browser.test.notifyPass("test-scripts");
      });

      browser.test.sendMessage("ready", tab.id);
    }'''
NAVIGATE_BY_WINDOW_LOCATION = '''async () => {
      const URL = "http://mochi.test:8888/tests/toolkit/components/extensions/test/mochitest/file_contentscript_activeTab.html";
      const PAGE_SOURCE = "mochi.test";
      const EMPTY_SOURCE = "about:blank";
      const FRAME_SOURCE = "test1.example.com";

      let [tab] = await Promise.all([
        browser.tabs.create({url: URL}),
        awaitLoad({frameId: 0}),
      ]);

      browser.test.onMessage.addListener(async msg => {
        if (msg !== "go") {
          browser.test.fail(`unexpected message received: ${msg}`);
          return;
        }

        let result = await gatherFrameSources(tab.id);

        if (manifest_version < 3) {
          browser.test.assertEq(
            String([EMPTY_SOURCE, PAGE_SOURCE, FRAME_SOURCE]),
            result,
            "Script initially injected into all frames"
          );
        } else {
          browser.test.assertEq(
            String([EMPTY_SOURCE, PAGE_SOURCE]),
            result,
            "Script initially injected into all same-origin frames"
          );
        }

        let nframes = 0;
        let frames = await browser.webNavigation.getAllFrames({tabId: tab.id});
        for (let frame of frames) {
          if (frame.parentFrameId == -1) {
            continue;
          }

          if (manifest_version >= 3 && frame.url.includes(FRAME_SOURCE)) {
            // In MV3, can't access cross-origin iframes from the start.

            let invalidPromise = browser.scripting.executeScript({
              target: { tabId: tab.id, frameIds: [frame.frameId] },
              func: () => window.location.hostname,
            });
            await browser.test.assertRejects(
              invalidPromise,
              /^Missing host permission for the tab or frames/,
              "executeScript should fail on cross-origin frame"
            );

            continue;
          }

          let loadPromise = awaitLoad({
            tabId: tab.id,
            frameId: frame.frameId,
          });

          let func = () => {
            window.location.href = 'https://test2.example.com/';
          };

          if (useScriptingAPI) {
            await browser.scripting.executeScript({
              target: { tabId: tab.id, frameIds: [frame.frameId] },
              func,
            });
          } else {
            await browser.tabs.executeScript(tab.id, {
              frameId: frame.frameId,
              matchAboutBlank: true,
              code: `(${func})();`,
            });
          }

          await loadPromise;

          let executePromise;
          func = () => window.location.hostname;

          if (useScriptingAPI) {
            executePromise = browser.scripting.executeScript({
              target: { tabId: tab.id, frameIds: [frame.frameId] },
              func,
            });
          } else {
            executePromise = browser.tabs.executeScript(tab.id, {
              frameId: frame.frameId,
              matchAboutBlank: true,
              code: `(${func})();`,
            });
          }

          await browser.test.assertRejects(
            executePromise,
            /^Missing host permission for the tab or frames/,
            "executeScript should have failed on navigated frame"
          );

          nframes++;
        }

        if (manifest_version < 3) {
          browser.test.assertEq(2, nframes, "Found 2 frames");
        } else {
          browser.test.assertEq(1, nframes, "Found 1 frame");
        }

        await browser.tabs.remove(tab.id);
        browser.test.notifyPass("scripted-navigation");
      });

      browser.test.sendMessage("ready", tab.id);
    }'''


class ContentScriptActiveTabTest(MochitestTest):
    https_hosts = (*MochitestTest.https_hosts, 'test2.example.com', 'www.example.com')
    hosts = ('mochi.test', *(f'{host}:80' for host in https_hosts))
    routes = {
        f'{DIR}/file_contentscript_activeTab.html': html('''<!DOCTYPE HTML>

<html>
<head>
  <meta charset="utf-8">
</head>
<body>
  <iframe id="emptyframe"></iframe>
  <iframe id="regularframe" src="http://test1.example.com/"></iframe>
</body>
</html>
'''),
        f'{DIR}/file_contentscript_activeTab2.html': html('''<!DOCTYPE HTML>

<html>
<head>
  <meta charset="utf-8">
</head>
<body>
  <iframe srcdoc="<iframe src='http://test1.example.com/'&gt;</iframe&gt;"></iframe>
</body>
</html>
'''),
        f'{DIR}/file_contentscript_iframe.html': html('''<!DOCTYPE HTML>

<html>
<head>
  <meta charset="utf-8">
</head>
<body>
  <iframe id="frame" src="https://test2.example.com/"></iframe>
</body>
</html>
'''),
    }

    def start_extension(self, background, api, manifest_version, host_permissions):
        manifest = {
            'manifest_version': manifest_version,
            'permissions': ['webNavigation'],
            'browser_action' if manifest_version == 2 else 'action': {},
        }
        # NAVIGATE_BY_WINDOW_LOCATION calls browser.scripting with either API.
        if api == 'scripting' or background == NAVIGATE_BY_WINDOW_LOCATION:
            manifest['permissions'].append('scripting')
        # When host_permissions is passed, test "automatic activeTab" for ungranted
        # host_permissions in mv3, else test with the normal activeTab permission.
        if host_permissions:
            manifest['host_permissions'] = host_permissions
        else:
            manifest['permissions'].append('activeTab')
        extension = self.load_extension(manifest=manifest, background='\n'.join([
            f'const useScriptingAPI = {"true" if api == "scripting" else "false"};',
            'const manifest_version = 3;',
            AWAIT_LOAD,
            GATHER_FRAME_SOURCES[api],
            'browser.test.onMessage.addListener(function start(msg) {',
            '  browser.test.onMessage.removeListener(start);',
            f'  ({background})();',
            '});',
        ]))
        extension.startup()
        if host_permissions:
            set_site_access(self, extension, 'ON_CLICK')
        extension.send_message('start')
        return extension

    def run_background(self, background, url, done, api, manifest_version=2, host_permissions=None):
        """The add-on opens `url`, gets activeTab there, and runs its checks."""
        extension = self.start_extension(background, api, manifest_version, host_permissions)
        extension.await_message('ready')
        self.click_browser_action(extension, self.browser.page(url))
        extension.send_message('go')
        extension.await_finish(done)
        extension.unload()

    def verify_no_active_tab(self, api, manifest_version=2, host_permissions=None):
        """executeScript() fails without the activeTab permission (or any
        specific origin permissions)."""
        extension = self.start_extension(NO_ACTIVE_TAB, api, manifest_version, host_permissions)
        extension.await_finish('no-active-tab')
        extension.unload()

    def verify_dynamic_frames(self, *args):
        """Dynamically created iframes do not get the activeTab permission,
        unless same-origin with the top page."""
        self.run_background(DYNAMIC_FRAMES, 'https://www.example.com/', 'dynamic-frames', *args)

    def verify_srcdoc(self, *args):
        """An iframe created from an <iframe srcdoc> gets the activeTab
        permission."""
        self.run_background(SRCDOC, 'file_contentscript_activeTab2.html', 'srcdoc', *args)

    def verify_navigate_by_src(self, *args):
        """Navigating frames by setting the src attribute from the parent page
        does not grant the activeTab permission to the frame, unless the frame
        is same-origin to the top page."""
        self.run_background(NAVIGATE_BY_SRC, 'file_contentscript_activeTab.html', 'test-scripts', *args)

    def verify_navigate_by_window_location(self, *args):
        """Navigating frames by setting window.location from inside the frame
        revokes the activeTab permission."""
        self.run_background(NAVIGATE_BY_WINDOW_LOCATION, 'file_contentscript_activeTab.html',
                            'scripted-navigation', *args)

    def test_no_active_tab_tabs(self):
        self.verify_no_active_tab('tabs')

    def test_no_active_tab_scripting(self):
        self.verify_no_active_tab('scripting')

    def test_no_active_tab_scripting_mv3(self):
        self.verify_no_active_tab('scripting', 3)

    def test_no_active_tab_scripting_mv3_auto_active_tab(self):
        self.verify_no_active_tab('scripting', 3, ['http://mochi.test/'])

    def test_dynamic_frames_tabs(self):
        self.verify_dynamic_frames('tabs')

    def test_dynamic_frames_scripting(self):
        self.verify_dynamic_frames('scripting')

    def test_dynamic_frames_scripting_mv3(self):
        self.verify_dynamic_frames('scripting', 3)

    def test_dynamic_frames_scripting_mv3_auto_active_tab(self):
        self.verify_dynamic_frames('scripting', 3, ['https://www.example.com/'])

    def test_srcdoc_tabs(self):
        self.verify_srcdoc('tabs')

    def test_srcdoc_scripting(self):
        self.verify_srcdoc('scripting')

    def test_srcdoc_scripting_mv3(self):
        self.verify_srcdoc('scripting', 3)

    def test_srcdoc_scripting_mv3_auto_active_tab(self):
        self.verify_srcdoc('scripting', 3, ['http://mochi.test/'])

    def test_navigate_by_src_tabs(self):
        self.verify_navigate_by_src('tabs')

    def test_navigate_by_src_scripting(self):
        self.verify_navigate_by_src('scripting')

    def test_navigate_by_src_scripting_mv3(self):
        self.verify_navigate_by_src('scripting', 3)

    def test_navigate_by_src_scripting_mv3_auto_active_tab(self):
        self.verify_navigate_by_src('scripting', 3, ['http://mochi.test/'])

    def test_navigate_by_window_location_tabs(self):
        self.verify_navigate_by_window_location('tabs')

    def test_navigate_by_window_location_scripting(self):
        self.verify_navigate_by_window_location('scripting')

    def test_navigate_by_window_location_scripting_mv3(self):
        self.verify_navigate_by_window_location('scripting', 3)

    def test_navigate_by_window_location_scripting_mv3_auto_active_tab(self):
        self.verify_navigate_by_window_location('scripting', 3, ['http://mochi.test/'])
