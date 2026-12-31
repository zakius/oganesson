"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_user_events.js.

Use real clicks and key presses, including the link in the embedded
options page where Firefox loads EventUtils. The sidebar widget and
CustomizableUI reset are specific to Firefox's toolbar."""

from extension_test_utils import JS, FirefoxTest
from firefox import head, head_options_ui
from firefox.head_contentscript import html
from firefox.head_permissions import visible_buttons
from harness import wait_for


class UserEventsTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/': html('<!DOCTYPE html><body style="height:100vh">Page')}

    def check_request(self, extension, permission):
        prompted = False

        def answered():
            nonlocal prompted
            self.read_reports()
            if extension.messages:
                return True
            buttons = visible_buttons(self, 'Allow')
            if buttons:
                prompted = True
                self.browser.click_view(buttons[0])
            return False

        wait_for(answered, interval=0.5, what=f'request for {permission}')
        self.is_(prompted, permission != 'cookies', f'Prompt for {permission}')
        self.is_(extension.await_message('request'),
                 {'success': True, 'result': True, 'perm': permission}, permission)

    def test_sources(self):
        tab = self.open_tab('http://example.com/')
        extension = self.load_extension(
            manifest={
                'browser_action': {'default_title': 'test', 'default_area': 'navbar'},
                'page_action': {'default_title': 'test'},
                'permissions': ['contextMenus'],
                'optional_permissions': ['bookmarks', 'tabs', 'webNavigation', 'history', 'cookies', 'downloads'],
                'options_ui': {'page': 'options.html'},
                'content_security_policy': "script-src 'self' https://example.com; object-src 'none';",
                'commands': {'command': {'suggested_key': {'default': 'Alt+Shift+J'}}},
            },
            background=JS('''async function () {
      async function request(perm) {
        try {
          let result = await browser.permissions.request({
            permissions: [perm],
          });
          browser.test.sendMessage("request", { success: true, result, perm });
        } catch (err) {
          browser.test.sendMessage("request", {
            success: false,
            errmsg: err.message,
            perm,
          });
        }
      }

      let tabs = await browser.tabs.query({
        active: true,
        currentWindow: true,
      });
      await browser.pageAction.show(tabs[0].id);

      browser.pageAction.onClicked.addListener(() => request("bookmarks"));
      browser.browserAction.onClicked.addListener(() => request("tabs"));
      browser.commands.onCommand.addListener(() => request("downloads"));

      browser.test.onMessage.addListener(msg => {
        if (msg === "contextMenus.update") {
          browser.contextMenus.onClicked.addListener(() =>
            request("webNavigation")
          );
          browser.contextMenus.update(
            "menu",
            {
              title: "test user events in onClicked",
              onclick: null,
            },
            () => browser.test.sendMessage("contextMenus.update-done")
          );
        }
        if (msg === "openOptionsPage") {
          browser.runtime.openOptionsPage();
        }
      });

      browser.contextMenus.create(
        {
          id: "menu",
          title: "test user events in onclick",
          contexts: ["page"],
          onclick() {
            request("cookies");
          },
        },
        () => {
          browser.test.sendMessage("actions-ready");
        }
      );
    }'''),
            files={
                'options.html': '<!DOCTYPE html><meta charset="UTF-8"><script src="options.js"></script>'
                                '<body><a id="link" href="#">Link</a>',
                'options.js': JS('''function () {
        addEventListener("load", async () => {
          let link = document.getElementById("link");
          link.onclick = async event => {
            link.onclick = null;
            event.preventDefault();

            browser.test.log("Calling permission.request from options page.");

            let perm = "history";
            try {
              let result = await browser.permissions.request({
                permissions: [perm],
              });
              browser.test.sendMessage("request", {
                success: true,
                result,
                perm,
              });
            } catch (err) {
              browser.test.sendMessage("request", {
                success: false,
                errmsg: err.message,
                perm,
              });
            }
          };
          browser.test.sendMessage("options-ready");
        });
      }'''),
            })
        extension.startup()
        extension.await_message('actions-ready')
        head.click_page_action(self, extension)
        self.check_request(extension, 'bookmarks')
        self.browser.click_view(self.browser.toolbar_button(extension.id, 'test'))
        self.check_request(extension, 'tabs')
        for label, permission in [('onclick', 'cookies'), ('onClicked', 'webNavigation')]:
            if label == 'onClicked':
                extension.send_message('contextMenus.update')
                extension.await_message('contextMenus.update-done')
            menu = head.open_context_menu(self, tab, 'body')
            items = menu.by_label(f'test user events in {label}')
            self.assertEqual(len(items), 1)
            self.browser.click_view(items[0])
            self.check_request(extension, permission)
        self.browser.key('alt+shift+j')
        self.check_request(extension, 'downloads')
        extension.send_message('openOptionsPage')
        extension.await_message('options-ready')
        options = head_options_ui.options_page(self, extension)
        # The webview can load before the dialog has finished opening.
        # Its click handler clears itself before it requests the permission.
        def clicked():
            if options.eval("document.querySelector('#link').onclick === null", gesture=False):
                return True
            options.click('#link')
            return False

        wait_for(clicked, interval=0.25, what='click on the options link')
        self.check_request(extension, 'history')
        options.close()
        self.browser.close_target(tab)
        extension.unload()
