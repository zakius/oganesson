"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_containerIsolation.js.

Containers 1 and 2 exist here, but there is no equivalent of
extensions.userContextIsolation.defaults.restricted for container 1
(dubna#510). Keep the denials as well as the checks on container 2.
Dismiss an unexpected print preview so that Firefox's
remaining assertions can run. The short page is detected as und, not en."""

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import html
from harness import wait_for


class TabsContainerIsolationTest(FirefoxTest):
    hosts = ('www.example.com',)
    routes = {'/': html('''<!DOCTYPE html>
  <html>
    <head>
      <meta charset="utf-8">
    </head>
    <body>
      This is example.com page content
    </body>
  </html>''')}

    def test_container_isolation_restricted(self):
        helper = self.load_extension(
            manifest={'permissions': ['tabs', 'cookies']},
            background=JS('''async function background() {
      browser.test.onMessage.addListener(async message => {
        let tab;
        if (message?.subject !== "createTab") {
          browser.test.fail(
            `Unexpected test message received: ${JSON.stringify(message)}`
          );
          return;
        }

        tab = await browser.tabs.create({
          url: message.data.url,
          cookieStoreId: message.data.cookieStoreId,
        });
        browser.test.sendMessage("tabCreated", tab.id);
        browser.test.assertEq(
          message.data.cookieStoreId,
          tab.cookieStoreId,
          "Created tab is associated with the expected cookieStoreId"
        );
      });
    }'''))
        extension = self.load_extension(
            manifest={'permissions': ['tabs', 'cookies', '<all_urls>', 'tabHide']},
            background=JS('''async function background() {
      const [restrictedTab, unrestrictedTab] = await new Promise(resolve => {
        browser.test.onMessage.addListener(message => resolve(message));
      });

      // Check that print preview method fails
      await browser.test.assertRejects(
        browser.tabs.printPreview(),
        /Cannot access activeTab/,
        "should refuse to print a preview of the tab for the container which doesn't have permission"
      );

      // Check that save As PDF method fails
      await browser.test.assertRejects(
        browser.tabs.saveAsPDF({}),
        /Cannot access activeTab/,
        "should refuse to save as PDF of the tab for the container which doesn't have permission"
      );

      // Check that create method fails
      await browser.test.assertRejects(
        browser.tabs.create({ cookieStoreId: "firefox-container-1" }),
        /Cannot access firefox-container-1/,
        "should refuse to create container tab for the container which doesn't have permission"
      );

      // Check that detect language method fails
      await browser.test.assertRejects(
        browser.tabs.detectLanguage(restrictedTab),
        /Invalid tab ID/,
        "should refuse to detect language of a tab for the container which doesn't have permission"
      );

      // Check that move tabs method fails
      await browser.test.assertRejects(
        browser.tabs.move(restrictedTab, { index: 1 }),
        /Invalid tab ID/,
        "should refuse to move tab for the container which doesn't have permission"
      );

      // Check that duplicate method fails.
      await browser.test.assertRejects(
        browser.tabs.duplicate(restrictedTab),
        /Invalid tab ID:/,
        "should refuse to duplicate tab for the container which doesn't have permission"
      );

      // Check that captureTab method fails.
      await browser.test.assertRejects(
        browser.tabs.captureTab(restrictedTab),
        /Invalid tab ID/,
        "should refuse to capture the tab for the container which doesn't have permission"
      );

      // Check that discard method fails.
      await browser.test.assertRejects(
        browser.tabs.discard([restrictedTab]),
        /Invalid tab ID/,
        "should refuse to discard the tab for the container which doesn't have permission "
      );

      // Check that get method fails.
      await browser.test.assertRejects(
        browser.tabs.get(restrictedTab),
        /Invalid tab ID/,
        "should refuse to get the tab for the container which doesn't have permissiond"
      );

      // Check that highlight method fails.
      await browser.test.assertRejects(
        browser.tabs.highlight({ populate: true, tabs: [restrictedTab] }),
        `No tab at index: ${restrictedTab}`,
        "should refuse to highlight the tab for the container which doesn't have permission"
      );

      // Test for moveInSuccession method of tab

      await browser.test.assertRejects(
        browser.tabs.moveInSuccession([restrictedTab]),
        /Invalid tab ID/,
        "should refuse to moveInSuccession for the container which doesn't have permission"
      );

      // Check that executeScript method fails.
      await browser.test.assertRejects(
        browser.tabs.executeScript(restrictedTab, { frameId: 0 }),
        /Invalid tab ID/,
        "should refuse to execute a script of the tab for the container which doesn't have permission"
      );

      // Check that getZoom method fails.

      await browser.test.assertRejects(
        browser.tabs.getZoom(restrictedTab),
        /Invalid tab ID/,
        "should refuse to zoom the tab for the container which doesn't have permission"
      );

      // Check that getZoomSetting method fails.
      await browser.test.assertRejects(
        browser.tabs.getZoomSettings(restrictedTab),
        /Invalid tab ID/,
        "should refuse the setting of zoom of the tab for the container which doesn't have permission"
      );

      //Test for hide method of tab
      await browser.test.assertRejects(
        browser.tabs.hide(restrictedTab),
        /Invalid tab ID/,
        "should refuse to hide a tab for the container which doesn't have permission"
      );

      // Check that insertCSS method fails.
      await browser.test.assertRejects(
        browser.tabs.insertCSS(restrictedTab, { frameId: 0 }),
        /Invalid tab ID/,
        "should refuse to insert a stylesheet to the tab for the container which doesn't have permission"
      );

      // Check that removeCSS method fails.
      await browser.test.assertRejects(
        browser.tabs.removeCSS(restrictedTab, { frameId: 0 }),
        /Invalid tab ID/,
        "should refuse to remove a stylesheet to the tab for the container which doesn't have permission"
      );

      //Test for show method of tab
      await browser.test.assertRejects(
        browser.tabs.show([restrictedTab]),
        /Invalid tab ID/,
        "should refuse to show the tab for the container which doesn't have permission"
      );

      // Check that toggleReaderMode method fails.

      await browser.test.assertRejects(
        browser.tabs.toggleReaderMode(restrictedTab),
        /Invalid tab ID/,
        "should refuse to toggle reader mode in the tab for the container which doesn't have permission"
      );

      // Check that setZoom method fails.
      await browser.test.assertRejects(
        browser.tabs.setZoom(restrictedTab, 0),
        /Invalid tab ID/,
        "should refuse to set zoom of the tab for the container which doesn't have permission"
      );

      // Check that setZoomSettings method fails.
      await browser.test.assertRejects(
        browser.tabs.setZoomSettings(restrictedTab, { defaultZoomFactor: 1 }),
        /Invalid tab ID/,
        "should refuse to set zoom setting of the tab for the container which doesn't have permission"
      );

      // Check that goBack method fails.

      await browser.test.assertRejects(
        browser.tabs.goBack(restrictedTab),
        /Invalid tab ID/,
        "should refuse to go back to the tab for the container which doesn't have permission"
      );

      // Check that goForward method fails.

      await browser.test.assertRejects(
        browser.tabs.goForward(restrictedTab),
        /Invalid tab ID/,
        "should refuse to go forward to the tab for the container which doesn't have permission"
      );

      // Check that update method fails.
      await browser.test.assertRejects(
        browser.tabs.update(restrictedTab, { highlighted: true }),
        /Invalid tab ID/,
        "should refuse to update the tab for the container which doesn't have permission"
      );

      // Check that reload method fails.
      await browser.test.assertRejects(
        browser.tabs.reload(restrictedTab),
        /Invalid tab ID/,
        "should refuse to reload tab for the container which doesn't have permission"
      );

      //Test for warmup method of tab
      await browser.test.assertRejects(
        browser.tabs.warmup(restrictedTab),
        /Invalid tab ID/,
        "should refuse to warmup a tab for the container which doesn't have permission"
      );

      let gettab = await browser.tabs.get(unrestrictedTab);
      browser.test.assertEq(
        gettab.cookieStoreId,
        "firefox-container-2",
        "get tab should open"
      );

      let lang = await browser.tabs.detectLanguage(unrestrictedTab);
      await browser.test.assertEq(
        "en",
        lang,
        "English document should be detected"
      );

      let duptab = await browser.tabs.duplicate(unrestrictedTab);

      browser.test.assertEq(
        duptab.cookieStoreId,
        "firefox-container-2",
        "duplicated tab should open"
      );
      await browser.tabs.remove(duptab.id);

      let moved = await browser.tabs.move(unrestrictedTab, {
        index: 0,
      });
      browser.test.assertEq(moved.length, 1, "move() returned no moved tab");

      //Test for query method of tab
      let tabs = await browser.tabs.query({
        cookieStoreId: "firefox-container-1",
      });
      await browser.test.assertEq(
        0,
        tabs.length,
        "should not return restricted container's tab"
      );

      tabs = await browser.tabs.query({});
      await browser.test.assertEq(
        tabs
          .map(tab => tab.cookieStoreId)
          .sort()
          .join(","),
        "firefox-container-2,firefox-default",
        "should return two tabs - firefox-default and firefox-container-2"
      );

      // Check that remove method fails.

      await browser.test.assertRejects(
        browser.tabs.remove([restrictedTab]),
        /Invalid tab ID/,
        "should refuse to remove tab for the container which doesn't have permission"
      );

      let removedPromise = new Promise(resolve => {
        browser.tabs.onRemoved.addListener(tabId => {
          browser.test.assertEq(unrestrictedTab, tabId, "expected remove tab");
          resolve();
        });
      });
      await browser.tabs.remove(unrestrictedTab);
      await removedPromise;

      browser.test.sendMessage("done");
    }'''))
        helper.startup()

        def create_tab(container):
            helper.send_message({
                'subject': 'createTab',
                'data': {
                    'url': 'http://www.example.com/',
                    'cookieStoreId': f'firefox-container-{container}',
                },
            })
            tab_id = helper.await_message('tabCreated')
            # Give each page a foreground load before another tab can
            # obscure it. A background page can wait for language detection.
            background = self.browser.extension_background(helper.id)
            try:
                background.eval(f'browser.tabs.detectLanguage({tab_id})', gesture=False)
            finally:
                background.close()
            return tab_id

        unrestricted = create_tab(2)
        restricted = create_tab(1)
        extension.startup()
        extension.send_message([restricted, unrestricted])

        def has_preview():
            return any(t['url'].startswith('chrome://print') for t in self.browser.targets())

        self.wait_reports(lambda: has_preview() or extension.messages, 'preview or done', 10)
        if has_preview():
            preview = self.browser.page('chrome://print')
            preview.wait_loaded('print preview')
            preview.eval('''setTimeout(() => {
              chrome.send("closePrintPreviewDialog");
              chrome.send("dialogClose");
            }, 0)''')
            wait_for(lambda: not has_preview(), what='print preview to close')
        extension.await_message('done', timeout=10)
        extension.unload()
        helper.unload()
