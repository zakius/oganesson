"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_runtime_getContexts.js.

The add-on's code is Firefox's, as it is. Firefox's test runs without a
browser window and expects a tabId and windowId of -1 for the tab; here the
tab has a real one of each. The background page's address is what the page
itself says (location.href). page.spawn() is an evaluation in the add-on's tab.

Chromium's ContextType has OFFSCREEN_DOCUMENT and DEVELOPER_TOOLS besides
Firefox's four, so the port checks that the four are there."""

import re

from extension_test_utils import JS, FirefoxTest

BACKGROUND = JS(r'''function background() {
  browser.test.onMessage.addListener(async (msg, ...args) => {
    if (msg === "runtime.getContexts") {
      try {
        const filter = args[0];
        if (!filter) {
          // Expected to be rejected.
          await browser.runtime.getContexts();
        } else {
          // Expected to be resolved.
          const result = await browser.runtime.getContexts(filter);
          browser.test.sendMessage(`${msg}:result`, result);
        }
      } catch (err) {
        browser.test.log(`runtime.getContexts error: ${err}\n`);
        browser.test.sendMessage(`${msg}:error`, String(err));
      }
    }
  });
  browser.test.sendMessage(
    "bgpage:loaded",
    browser.runtime.getDocumentId(window)
  );
}''')

UUID_RE = r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}'


class RuntimeGetContextsTest(FirefoxTest):

    def assert_valid_document_id(self, document_id):
        self.check(re.fullmatch(UUID_RE, document_id or ''),
                   f'documentId should be a UUID, got: {document_id}')

    def assert_valid_context_id(self, context_id):
        self.is_(type(context_id), str, 'contextId should be set to a string')
        self.check(context_id, 'contextId should be set to a non-zero length string')

    def assert_get_contexts_result(self, actual, expected, msg, assert_context_id=False):
        if not assert_context_id:
            actual = [{key: value for key, value in context.items() if key != 'contextId'}
                      for context in actual]
        # Chromium lists the contexts in no set order.
        self.is_(sorted(actual, key=lambda context: context['contextType']),
                 sorted(expected, key=lambda context: context['contextType']), msg)

    def get_contexts(self, extension, filter_):
        extension.send_message('runtime.getContexts', filter_)
        return extension.await_message('runtime.getContexts:result')

    def test_01_runtime_getContexts(self):
        extension = self.load_extension(
            manifest={
                'manifest_version': 3,
            },
            background=BACKGROUND,
            files={
                'tab.html': '<!DOCTYPE html><html></html>',
            })

        extension.startup()
        bg_document_id = extension.await_message('bgpage:loaded')
        self.assert_valid_document_id(bg_document_id)

        background = self.browser.extension_background(extension.id)
        bg_document_url = background.eval('location.href')
        background.close()

        document_origin = f'moz-extension://{extension.id}'
        tab_document_url = f'{document_origin}/tab.html?fistOpenedTab=true'

        expected_background = {
            'contextType': 'BACKGROUND',
            'documentId': bg_document_id,
            'documentOrigin': document_origin,
            'documentUrl': bg_document_url,
            'incognito': False,
            'frameId': 0,
            'tabId': -1,
            'windowId': -1,
        }

        # Test runtime.getContexts rejects when called without any filter parameter
        extension.send_message('runtime.getContexts')
        self.is_(extension.await_message('runtime.getContexts:error'),
                 'Error: Incorrect argument types for runtime.getContexts.',
                 'Got the expected error message')

        # Test runtime.getContext resolved when called with an empty filter parameter
        res = self.get_contexts(extension, {})
        self.assert_get_contexts_result(
            res, [expected_background],
            'Got the expected properties for the background context')

        actual_background = res[0]
        self.assert_valid_context_id(actual_background['contextId'])

        page = self.open_tab(f'chrome-extension://{extension.id}/tab.html?fistOpenedTab=true')
        tab = page.eval('''browser.tabs.getCurrent().then(
            tab => ({documentId: browser.runtime.getDocumentId(window),
                     tabId: tab.id, windowId: tab.windowId}))''')

        expected_tab = {
            'contextType': 'TAB',
            'documentOrigin': document_origin,
            'documentUrl': tab_document_url,
            'incognito': False,
            'frameId': 0,
            **tab,
        }
        self.assert_valid_document_id(expected_tab['documentId'])
        self.check(bg_document_id != expected_tab['documentId'],
                   'Background and tab contexts have different documentIds')

        res = page.eval('browser.runtime.getContexts({})')

        bg_item = next(it for it in res if it['contextType'] == 'BACKGROUND')
        tab_item = next(it for it in res if it['contextType'] == 'TAB')

        self.assert_valid_context_id(tab_item['contextId'])

        self.assert_get_contexts_result(
            res, [expected_background, expected_tab],
            'Got expected properties for backgrond and tab contexts')
        self.assert_get_contexts_result(
            [bg_item], [actual_background],
            'Expect the expected properties for the background context (included same contextId)',
            assert_context_id=True)

        # Test runtime.getContexts with a documentIds filter
        res = self.get_contexts(extension, {'documentIds': [bg_document_id]})
        self.assert_get_contexts_result(
            res, [expected_background],
            'documentIds filter for background returns only the background context')

        res = self.get_contexts(extension, {'documentIds': [expected_tab['documentId']]})
        self.assert_get_contexts_result(
            res, [expected_tab], 'documentIds filter for tab returns only the tab context')

        res = self.get_contexts(
            extension, {'documentIds': [bg_document_id, expected_tab['documentId']]})
        self.assert_get_contexts_result(
            res, [expected_background, expected_tab],
            'documentIds filter with both ids returns both contexts')

        res = self.get_contexts(
            extension, {'documentIds': ['00000000-0000-0000-0000-000000000000']})
        self.is_(len(res), 0, 'Unknown documentId filter returns empty array')

        # Test runtime.getContexts with a contextType filter
        res = page.eval('browser.runtime.getContexts({contextTypes: ["BACKGROUND"]})')
        self.assert_get_contexts_result(
            res, [actual_background],
            'Expect only the backgrund context to be included in the results',
            assert_context_id=True)

        # Test runtime.ContextType enum
        context_type_enum = page.eval('({...browser.runtime.ContextType})')
        for item in ('BACKGROUND', 'POPUP', 'SIDE_PANEL', 'TAB'):
            self.is_(context_type_enum.get(item), item,
                     'Got the expected values in the ContextType enum')

        self.browser.close_target(page)
        extension.unload()
