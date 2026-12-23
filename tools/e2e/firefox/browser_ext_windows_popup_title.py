"""Port of Firefox's
toolkit/components/extensions/test/browser/browser_ext_windows_popup_title.js.

The add-ons' code is Firefox's, as it is, so the check that the popup's title
has no URL looks for moz-extension: there. The test itself looks for
chrome-extension: too."""

from extension_test_utils import JS, FirefoxTest


class WindowsPopupTitleTest(FirefoxTest):

    def test_popup_title(self):
        # Check that extension popup windows contain the name of the extension
        # as well as the title of the loaded document, but not the URL.
        name = 'custom_title_number_9_please'
        doc_title = 'popup-test-title'

        extension_with_implicit_host_permission = self.load_extension(
            manifest={'name': name},
            background=JS('''async function background() {
      let popup;

      // Called after the popup loads
      browser.runtime.onMessage.addListener(async ({ docTitle }) => {
        const name = browser.runtime.getManifest().name;
        const { id } = await popup;
        const { title } = await browser.windows.get(id);

        browser.test.assertTrue(
          title.includes(name),
          "popup title must include extension name"
        );
        browser.test.assertTrue(
          title.includes(docTitle),
          "popup title must include extension document title"
        );
        browser.test.assertFalse(
          title.includes("moz-extension:"),
          "popup title must not include extension URL"
        );

        // share window data with other extensions
        browser.test.sendMessage("windowData", {
          id: id,
          fullTitle: title,
        });

        browser.test.onMessage.addListener(async message => {
          if (message === "cleanup") {
            await browser.windows.remove(id);
            browser.test.sendMessage("finishedCleanup");
          }
        });

        browser.test.sendMessage("done");
      });

      popup = browser.windows.create({
        url: "/index.html",
        type: "popup",
      });
    }'''),
            files={
                'index.html': f'''<!doctype html>
        <meta charset="utf-8">
        <title>{doc_title}</title>,
        <script src="index.js"></script>
      ''',
                'index.js': '''addEventListener(
          "load",
          () => browser.runtime.sendMessage({docTitle: document.title})
         );''',
            })

        extension_without_permissions = self.load_extension(background=JS('''async function background() {
      const { id } = await new Promise(resolve => {
        browser.test.onMessage.addListener(message => {
          resolve(message);
        });
      });

      const { title } = await browser.windows.get(id);

      browser.test.assertEq(
        title,
        undefined,
        "popup window must not include title"
      );

      browser.test.sendMessage("done");
    }'''))

        extension_with_tabs_permission = self.load_extension(
            manifest={'permissions': ['tabs']},
            background=JS('''async function background() {
      const { id, fullTitle } = await new Promise(resolve => {
        browser.test.onMessage.addListener(message => {
          resolve(message);
        });
      });

      const { title } = await browser.windows.get(id);

      browser.test.assertEq(
        title,
        fullTitle,
        "popup title equals expected title"
      );

      browser.test.sendMessage("done");
    }'''))

        extension_without_permissions.startup()
        extension_with_tabs_permission.startup()
        extension_with_implicit_host_permission.startup()

        window_data = extension_with_implicit_host_permission.await_message('windowData')
        self.check('chrome-extension:' not in window_data['fullTitle'],
                   'popup title must not include extension URL')

        extension_without_permissions.send_message(window_data)
        extension_with_tabs_permission.send_message(window_data)

        extension_without_permissions.await_message('done')
        extension_with_tabs_permission.await_message('done')
        extension_with_implicit_host_permission.await_message('done')

        extension_with_implicit_host_permission.send_message('cleanup')
        extension_with_implicit_host_permission.await_message('finishedCleanup')

        extension_without_permissions.unload()
        extension_with_tabs_permission.unload()
        extension_with_implicit_host_permission.unload()
