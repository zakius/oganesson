"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_activeScript.js.

Use chrome://extensions to withhold site access and grant it for a
specific site. Name the six add-ons after their Gecko IDs so the test
can click their distinct rows in the Extensions menu. Navigate the nested
same-origin frame from its parent document. Firefox's test enables the
disabled rows of the menu to click them; here, as for the user, they stay
disabled, and the page tells how many scripts ran. The Manifest V2 add-on
has its one site as a permission, since the user can't grant it one."""

from extension_test_utils import JS
from firefox import head
from firefox.head_contentscript import DUMMY, developer_private, html, set_site_access
from firefox.head_mochitest import MochitestTest
from harness import wait_for

BASE = '/browser/browser/components/extensions/test/browser'
ORDER = ['document_start', 'document_end', 'document_idle']
BACKGROUND = JS('''function () {
      let expectCount = 0;

      const executeCountScript = tab =>
        browser.scripting.executeScript({
          target: { tabId: tab.id },
          func: expectCount => {
            let retryCount = 0;

            function tryScriptCount() {
              let id = browser.runtime.id.split("@")[0];
              let count = document.body.dataset[id] | 0;
              if (count < expectCount && retryCount < 100) {
                // This needs to run after all scripts, to confirm the correct
                // number of scripts was injected. The two paths are inherently
                // independant, and since there's a variable number of content
                // scripts, there's no easy/better way to do it than a delay
                // and retry for up to 100 frames.

                // eslint-disable-next-line mozilla/no-arbitrary-setTimeout
                setTimeout(tryScriptCount, 30);
                retryCount++;
                return;
              }
              browser.test.sendMessage("scriptCount", count);
            }

            tryScriptCount();
          },
          args: [expectCount],
        });

      browser.test.onMessage.addListener(async (msg, arg) => {
        if (msg === "dynamic-script") {
          await browser.scripting.registerContentScripts([arg]);
          browser.test.sendMessage("dynamic-script-done");
        } else if (msg === "injected-flush?") {
          browser.test.sendMessage("injected", "flush");
        } else if (msg === "expect-count") {
          expectCount = arg;
          browser.test.sendMessage("expect-done");
        } else if (msg === "execute-count-script") {
          const [tab] = await browser.tabs.query({
            active: true,
            currentWindow: true,
          });
          browser.test.withHandlingUserInput(() => executeCountScript(tab));
        }
      });

      let action = browser.action || browser.browserAction;
      // For some test cases, we don't define a browser action in the manifest.
      if (action) {
        action.onClicked.addListener(executeCountScript);
      }
    }''')
STATIC = JS('''function () {
        // Need to use DOM attributes (or the dataset), because two different
        // content script sandboxes (from top frame and the same-origin iframe)
        // get different wrappers, they don't see each other's top expandos.

        // Need to avoid using the @ character (from the extension id)
        // because it's not allowed as part of the DOM attribute name.

        let id = browser.runtime.id.split("@")[0];
        top.document.body.dataset[id] = (top.document.body.dataset[id] | 0) + 1;

        browser.test.log(
          `Static content script from ${id} running on ${location.href}.`
        );

        browser.test.sendMessage("injected", "static@" + location.host);
      }''')
DYNAMIC = JS('''function () {
        let id = browser.runtime.id.split("@")[0];
        top.document.body.dataset[id] = (top.document.body.dataset[id] | 0) + 1;

        browser.test.log(
          `Dynamic content script from ${id} running on ${location.href}.`
        );

        let frame = window === top ? "top" : "frame";
        browser.test.sendMessage(
          "injected",
          `dynamic-${frame}@${location.host}`
        );
      }''')


class ActiveScriptTest(MochitestTest):
    routes = {
        f'{BASE}/file_with_xorigin_frame.html': html(
            f'<!DOCTYPE html><iframe src="https://example.net{BASE}/file_with_example_com_frame.html"></iframe>'),
        f'{BASE}/file_with_example_com_frame.html': html(
            f'<!DOCTYPE html><iframe src="https://example.com{BASE}/context_frame.html"></iframe>'),
        f'{BASE}/context_frame.html': DUMMY,
        f'{BASE}/file_dummy.html': DUMMY,
    }

    def make_extension(self, number, granted=None):
        version = 2 if number == 0 else 3
        name = f'ext{number}@test'
        manifest = {
            'manifest_version': version,
            'name': name,
            'browser_specific_settings': {'gecko': {'id': name}},
            'permissions': ['activeTab', 'scripting', *([granted] if number == 0 else [])],
            'content_scripts': [] if number == 5 else [{'matches': ['*://*/*'], 'js': ['static.js']}],
        }
        if not self.panel:
            manifest['action' if version == 3 else 'browser_action'] = {'default_area': 'navbar'}
        files = {'static.js': STATIC, 'dynamic.js': DYNAMIC}
        for stage in ORDER:
            files[f'{stage}.js'] = f'''window.order ??= [];
                window.order.push("{stage}");
                browser.test.sendMessage("injected", "order@" + window.order.join());'''
        extension = self.load_extension(manifest=manifest, background=BACKGROUND, files=files)
        extension.startup()
        if number in (1, 2, 3, 4):
            set_site_access(self, extension, 'ON_SPECIFIC_SITES')
        if granted and number:
            developer_private(self, 'addHostPermission', extension.id, granted)
        return extension

    def click(self, number, count, *hosts):
        extension = self.extensions[number]
        extension.send_message('expect-count', count)
        extension.await_message('expect-done', timeout=10)
        if self.panel:
            head.open_extensions_panel(self)
            button = self.browser.wait_view('ExtensionsMenuButton', Text=extension.manifest['name'])
        else:
            button = self.browser.toolbar_button(extension.id)
        clicked = button['Enabled'] == 'true'
        if clicked:
            self.browser.click_view(button)
            if self.panel:
                wait_for(lambda: not any(view.visible for view in self.browser.views('ExtensionMenuItemView')),
                         what='the click to close the Extensions menu')
        else:
            head.close_extensions_panel(self)
        received = [extension.await_message('injected', timeout=10) for _ in hosts]
        extension.send_message('injected-flush?')
        self.assertEqual(extension.await_message('injected'), 'flush')
        self.assertEqual(sorted(received), list(hosts))
        if not clicked:
            # Without a click there is no activeTab to count them with.
            self.assertEqual(self.page.eval(f"document.body.dataset['{extension.id}'] | 0"), count)
            return
        if self.panel:
            extension.send_message('execute-count-script')
        self.assertEqual(extension.await_message('scriptCount', timeout=10), count)

    def verify(self, panel):
        self.panel = panel
        self.page = self.tab
        self.load_url(self.page, 'about:blank')
        example = '*://example.com/*'
        for i, grant in enumerate((example, None, example, '*://mochi.test/*', None, None)):
            self.make_extension(i, grant)
        for i in range(6):
            self.click(i, 0)

        for i in (0, 3, 5):
            extension = self.extensions[i]
            extension.send_message('dynamic-script', {
                'id': 'script', 'js': ['dynamic.js'], 'matches': ['<all_urls>'],
                'allFrames': True, 'persistAcrossSessions': False,
            })
            extension.await_message('dynamic-script-done')
        self.page = self.open_tab(f'https://example.com{BASE}/file_with_xorigin_frame.html')
        static = 'static@example.com'
        frame = 'dynamic-frame@example.com'
        top = 'dynamic-top@example.com'
        auto = self.extensions[0]
        self.assertEqual(sorted(auto.await_message('injected') for _ in range(3)), [frame, top, static])
        self.click(0, 3)
        self.assertEqual(self.extensions[2].await_message('injected'), static)
        self.click(2, 1)
        self.click(1, 1, static)
        self.click(3, 3, frame, top, static)
        self.click(4, 1, static)
        self.click(5, 2, frame, top)
        middle = self.browser.page('/file_with_example_com_frame.html')
        middle.eval("document.querySelector('iframe').src = 'https://example.com" + BASE + "/file_dummy.html'")
        middle.close()
        self.assertEqual(auto.await_message('injected'), frame)
        for i, count in enumerate([4, 1, 1, 4, 1, 3]):
            self.click(i, count, *([frame] if i in (3, 5) else []))
        self.browser.close_target(self.page)

        for stage in reversed(ORDER):
            self.extensions[4].send_message('dynamic-script', {
                'id': stage, 'runAt': stage, 'js': [f'{stage}.js'],
                'matches': ['http://mochi.test/*'], 'persistAcrossSessions': False,
            })
            self.extensions[4].await_message('dynamic-script-done')
        self.page = self.open_tab('http://mochi.test:8888/')
        static = 'static@mochi.test:8888'
        top = 'dynamic-top@mochi.test:8888'
        self.assertEqual(auto.await_message('injected'), static)
        self.click(0, 1)
        self.assertEqual(sorted(self.extensions[3].await_message('injected') for _ in range(2)), [top, static])
        self.click(3, 2)
        self.click(1, 1, static)
        self.click(2, 1, static)
        self.click(4, 1, 'order@document_start', 'order@document_start,document_end',
                   'order@document_start,document_end,document_idle', static)
        self.click(5, 1, top)
        for i, count in enumerate([1, 1, 1, 2, 1, 1]):
            self.click(i, count)
        for extension in list(self.extensions):
            extension.unload()
        self.browser.close_target(self.page)

    def test_action_active_script(self):
        self.verify(False)

    def test_unified_extensions_panel(self):
        self.verify(True)
