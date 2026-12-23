"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_menus_replace_menu_permissions.js.

Firefox's pref that grants optional permissions without a prompt has no
counterpart: the user allows the prompts of bookmarks and tabs (allow()).
withHandlingUserInput() is the right click itself, whose event the page
handles when it asks (WITH_USER_INPUT)."""

from firefox import head
from extension_test_utils import JS

WITH_USER_INPUT = 'window.withHandlingUserInputForPermissionRequestTest = fn => fn();\n'


class MenusReplaceMenuPermissionsTest(head.ContextMenuTest):

    def allow(self):
        """A click on Allow in the prompt of permissions.request(), if one is
        open. The prompt ignores clicks for a moment after it shows, so the
        caller clicks until the page goes on."""
        for button in self.browser.views('MdTextButton', Text='Allow'):
            if button.visible:
                self.browser.click_view(button)
                return

    def continue_test(self, extension):
        """The value of the page's `continue_test` message, with the user
        allowing what it asks for until then."""
        def answered():
            self.allow()
            return any(message[0] == 'continue_test' for message in extension.messages)
        self.wait_reports(answered, "the page's step")
        return extension.await_message('continue_test')

    def test_overrideContext_permissions(self):
        extension = self.load_extension(
            use_addon_manager='temporary',  # To automatically show sidebar on load.
            manifest={
                'permissions': ['menus'],
                'optional_permissions': ['menus.overrideContext', 'tabs', 'bookmarks'],
                'sidebar_action': {
                    'default_panel': 'sidebar.html',
                },
            },
            files={
                'sidebar.html': '''
                  <!DOCTYPE html><meta charset="utf-8">
                  <a href="http://example.com/">Link</a>
                  <script src="input.js"></script>
                  <script src="sidebar.js"></script>
                ''',
                'input.js': WITH_USER_INPUT,
                'sidebar.js': JS('''function sidebarJs() {
                  // If the extension has the right permissions, calling
                  // menus.overrideContext with one of the following should not throw.
                  const CONTEXT_OPTIONS_TAB = { context: "tab", tabId: 1 };
                  const CONTEXT_OPTIONS_BOOKMARK = { context: "bookmark", bookmarkId: "x" };

                  const E_PERM_TAB = /The "tab" context requires the "tabs" permission/;
                  const E_PERM_BOOKMARK =
                    /The "bookmark" context requires the "bookmarks" permission/;

                  function assertAllowed(contextOptions) {
                    try {
                      let result = browser.menus.overrideContext(contextOptions);
                      browser.test.assertEq(
                        undefined,
                        result,
                        `Allowed menu for context=${contextOptions.context}`
                      );
                    } catch (e) {
                      browser.test.fail(
                        `Unexpected error for context=${contextOptions.context}: ${e}`
                      );
                    }
                  }

                  function assertNotAllowed(contextOptions, expectedError) {
                    browser.test.assertThrows(
                      () => {
                        browser.menus.overrideContext(contextOptions);
                      },
                      expectedError,
                      `Expected error for context=${contextOptions.context}`
                    );
                  }

                  async function requestPermissions(permissions) {
                    try {
                      let permPromise;
                      window.withHandlingUserInputForPermissionRequestTest(() => {
                        permPromise = browser.permissions.request(permissions);
                      });
                      browser.test.assertTrue(
                        await permPromise,
                        `Should have granted ${JSON.stringify(permissions)}`
                      );
                    } catch (e) {
                      browser.test.fail(
                        `Failed to use permissions.request(${JSON.stringify(
                          permissions
                        )}): ${e}`
                      );
                    }
                  }

                  // The menus.overrideContext method can only be called during a
                  // "contextmenu" event. So we use a generator to run tests, and yield
                  // before we call overrideContext after an asynchronous operation.
                  let testGenerator = (async function* () {
                    browser.test.assertEq(
                      undefined,
                      browser.menus.overrideContext,
                      "menus.overrideContext requires the 'menus.overrideContext' permission"
                    );
                    await requestPermissions({ permissions: ["menus.overrideContext"] });
                    yield;

                    // context without required property.
                    browser.test.assertThrows(
                      () => {
                        browser.menus.overrideContext({ context: "tab" });
                      },
                      /Property "tabId" is required for context "tab"/,
                      "Required property for context tab"
                    );
                    browser.test.assertThrows(
                      () => {
                        browser.menus.overrideContext({ context: "bookmark" });
                      },
                      /Property "bookmarkId" is required for context "bookmark"/,
                      "Required property for context bookmarks"
                    );

                    // context with too many properties.
                    browser.test.assertThrows(
                      () => {
                        browser.menus.overrideContext({
                          context: "bookmark",
                          bookmarkId: "x",
                          tabId: 1,
                        });
                      },
                      /Property "tabId" can only be used with context "tab"/,
                      "Invalid property for context bookmarks"
                    );
                    browser.test.assertThrows(
                      () => {
                        browser.menus.overrideContext({
                          context: "bookmark",
                          bookmarkId: "x",
                          showDefaults: true,
                        });
                      },
                      /Property "showDefaults" cannot be used with context "bookmark"/,
                      "showDefaults cannot be used with context bookmark"
                    );

                    // context with right properties, but missing permissions.
                    assertNotAllowed(CONTEXT_OPTIONS_BOOKMARK, E_PERM_BOOKMARK);
                    assertNotAllowed(CONTEXT_OPTIONS_TAB, E_PERM_TAB);

                    await requestPermissions({ permissions: ["bookmarks"] });
                    browser.test.log("Active permissions: bookmarks");
                    yield;

                    assertAllowed(CONTEXT_OPTIONS_BOOKMARK);
                    assertNotAllowed(CONTEXT_OPTIONS_TAB, E_PERM_TAB);

                    await requestPermissions({ permissions: ["tabs"] });
                    await browser.permissions.remove({ permissions: ["bookmarks"] });
                    browser.test.log("Active permissions: tabs");
                    yield;

                    assertNotAllowed(CONTEXT_OPTIONS_BOOKMARK, E_PERM_BOOKMARK);
                    assertAllowed(CONTEXT_OPTIONS_TAB);
                    await browser.permissions.remove({ permissions: ["tabs"] });
                    browser.test.log("Active permissions: none");
                    yield;

                    assertNotAllowed(CONTEXT_OPTIONS_TAB, E_PERM_TAB);

                    await browser.permissions.remove({
                      permissions: ["menus.overrideContext"],
                    });
                    browser.test.assertEq(
                      undefined,
                      browser.menus.overrideContext,
                      "menus.overrideContext is unavailable after revoking the permission"
                    );
                  })();

                  // eslint-disable-next-line mozilla/balanced-listeners
                  document.addEventListener("contextmenu", async event => {
                    event.preventDefault();
                    try {
                      let { done } = await testGenerator.next();
                      browser.test.sendMessage("continue_test", !done);
                    } catch (e) {
                      browser.test.fail(`Unexpected error: ${e} :: ${e.stack}`);
                      browser.test.sendMessage("continue_test", false);
                    }
                  });
                  browser.test.sendMessage("sidebar_ready");
                }'''),
            })
        extension.startup()
        extension.await_message('sidebar_ready')
        sidebar = self.browser.page(f'chrome-extension://{extension.id}/sidebar.html')

        more = True
        while more:
            head.right_click_in_sidebar(self, sidebar, 'a')
            more = self.continue_test(extension)

        extension.unload()
