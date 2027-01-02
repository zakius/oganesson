"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_runtime_getContexts.js.

The add-on's code is Firefox's, as it is. The windows' and tabs' IDs come from
the add-on's own background. The options page shows in a dialog of
chrome://extensions, where Firefox has about:addons. Chromium lists the
contexts in no set order, so the port sorts every result. Left out: the
DevTools panel, which needs a click in DevTools; the add-on's devtools page is
there, and isn't listed."""

from extension_test_utils import JS, FirefoxTest
from firefox import head, head_browserAction, head_devtools

GENERIC_CHECKER = JS(r'''async function genericChecker() {
  const params = new URLSearchParams(window.location.search);
  const kind = params.get("kind");

  browser.test.onMessage.addListener(async (msg, ...args) => {
    if (msg == `${kind}-get-contexts-invalid-params`) {
      browser.test.assertThrows(
        () => browser.runtime.getContexts({ unknownParamName: true }),
        /Type error for parameter filter \(Unexpected property "unknownParamName"\)/,
        "Got the expected error on unexpected filter property"
      );
      browser.test.sendMessage(`${msg}:done`);
    } else if (msg == `${kind}-get-contexts`) {
      const filter = args[0];
      try {
        const result = await browser.runtime.getContexts(filter);
        browser.test.sendMessage(`${msg}:result`, result);
      } catch (err) {
        // In case of unexpected errors, log a failure and let the test
        // to continue to avoid it to only fail after timing out.
        browser.test.fail(`browser.runtime.getContexts call rejected: ${err}`);
        browser.test.sendMessage(`${msg}:result`, []);
      }
    } else if (msg == `${kind}-history-push-state`) {
      const pushStateURL = args[0];
      window.history.pushState({}, "", pushStateURL);
      browser.test.sendMessage(`${msg}:done`);
    } else if (msg == `${kind}-create-iframe`) {
      const iframeUrl = args[0];
      const iframe = document.createElement("iframe");
      iframe.src = iframeUrl;
      document.body.appendChild(iframe);
    } else if (msg == `${kind}-open-options-page`) {
      browser.runtime.openOptionsPage();
    }
  });

  if (kind === "devtools-page") {
    await browser.devtools.panels.create(
      "Test DevTool Panel",
      "fake-icon.png",
      "page.html?kind=devtools-panel"
    );
  }

  browser.test.log(`${kind} extension page loaded`);
  // Collect a part of the context that runtime.getContexts() is expected to
  // return, that can only be meaningfull computed here in the page itself.
  const thisPartialContext = {
    documentId: browser.runtime.getDocumentId(window),
  };
  if (kind === "sidebar" || kind === "sidebar-subframe") {
    // The test opens multiple windows; to have deterministic test results, we
    // order by windowId. To enable correlation, include windowId.
    thisPartialContext.windowId = (await browser.windows.getCurrent()).id;
    // The sidebar-subframe test needs the frameId for assertions.
    thisPartialContext.frameId = browser.runtime.getFrameId(window);
  }
  browser.test.sendMessage(`${kind}-loaded`, thisPartialContext);
}''')

PAGE_HTML = '''
      <!DOCTYPE html>
      <html>
      <head><meta charset="utf-8"></head>
      <body>
      <script src="page.js"></script>
      </body></html>
      '''


def order(context):
    return context['windowId'], context['tabId'], context['contextType'], context['frameId']


class RuntimeGetContextsBrowserTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/': (200, {'Content-Type': 'text/html'}, b'<!DOCTYPE html><title>example</title>')}

    def in_background(self, expression):
        page = self.browser.extension_background(self.extension.id)
        try:
            return page.eval(expression)
        finally:
            page.close()

    def get_contexts(self, filter_):
        self.extension.send_message('background-get-contexts', filter_)
        return sorted(self.extension.await_message('background-get-contexts:result'), key=order)

    def url(self, path):
        return f'moz-extension://{self.extension.id}/{path}'

    def expected_context(self, context_type, document_id, path, incognito=False, frame_id=0,
                         tab_id=-1, window_id=-1):
        """getExpectedExtensionContext()"""
        return {
            'contextType': context_type,
            'documentId': document_id,
            'documentOrigin': self.url('').rstrip('/'),
            'documentUrl': self.url(path),
            'incognito': incognito,
            'frameId': frame_id,
            'tabId': tab_id,
            'windowId': window_id,
        }

    def check_contexts(self, filter_, expected, message):
        """The result of runtime.getContexts(filter_), once it is checked."""
        actual = self.get_contexts(filter_)
        self.is_([{key: value for key, value in context.items() if key != 'contextId'}
                  for context in actual], sorted(expected, key=order), message)
        for context in actual:
            self.check(isinstance(context['contextId'], str) and context['contextId'],
                       'contextId should be a non-zero length string')
        return actual

    def test_01_runtime_getContexts(self):
        second = head.open_new_browser_window(self)
        private = head.window_of(self, head.open_private_window(self))

        extension = self.extension = self.load_extension(
            use_addon_manager='temporary',  # To automatically show sidebar on load.
            incognito_override='spanning',
            manifest={
                'manifest_version': 3,
                'browser_specific_settings': {'gecko': {'id': 'runtime-getContexts@mochitest'}},

                'action': {
                    'default_popup': 'page.html?kind=action',
                    'default_area': 'navbar',
                },

                'sidebar_action': {
                    'default_panel': 'page.html?kind=sidebar',
                },

                'options_ui': {
                    'page': 'page.html?kind=options',
                },

                'devtools_page': 'page.html?kind=devtools-page',

                'background': {
                    'page': 'page.html?kind=background',
                },
            },
            files={
                'page.html': PAGE_HTML,
                'page.js': GENERIC_CHECKER,
            })

        extension.startup()
        bg_partial = extension.await_message('background-loaded')

        # Expect 3 sidebars (2 non-private and 1 private windows).
        self.watch_private_page(extension, 'page.html?kind=sidebar')
        sidebars = sorted((extension.await_message('sidebar-loaded') for _ in range(3)),
                          key=lambda partial: partial['windowId'])
        windows = sorted(self.in_background('browser.windows.getAll().then(all => '
                                            'all.map(({id, incognito}) => [incognito, id]))'))
        self.is_([incognito for incognito, _ in windows], [False, False, True], 'the windows')
        first_id, second_id, private_id = (window_id for _, window_id in windows)

        expected_sidebars = [
            self.expected_context('SIDE_PANEL', partial['documentId'], 'page.html?kind=sidebar',
                                  incognito=window_id == private_id, window_id=window_id)
            for partial, window_id in zip(sidebars, (first_id, second_id, private_id))]
        expected = [
            self.expected_context('BACKGROUND', bg_partial['documentId'],
                                  'page.html?kind=background'),
            *expected_sidebars,
        ]

        # Test getContexts error on unsupported getContexts filter property
        extension.send_message('background-get-contexts-invalid-params')
        extension.await_message('background-get-contexts-invalid-params:done')

        self.check_contexts({}, expected, 'Got the expected results with an empty filter')

        # An add-on's page in a tab
        tab_id = self.in_background(
            f'browser.tabs.create({{windowId: {second_id}, url: "page.html?kind=tab"}})'
            '.then(({id}) => id)')
        tab_partial = extension.await_message('tab-loaded')
        expected_tab = self.expected_context('TAB', tab_partial['documentId'],
                                             'page.html?kind=tab', tab_id=tab_id,
                                             window_id=second_id)
        [initial] = self.check_contexts({'contextTypes': ['TAB']}, [expected_tab],
                                        'Got the expected results with contextTypes TAB filter')
        self.check_contexts({'tabIds': [tab_id]}, [expected_tab],
                            'Got the expected results with tabIds filter')
        self.check_contexts({'windowIds': [second_id]}, [expected_tab, expected_sidebars[1]],
                            'Got the expected results with windowIds filter')

        # Test getContexts after navigating the tab
        tab = self.browser.page(f'chrome-extension://{extension.id}/page.html?kind=tab')
        tab.call('Page.navigate', url=f'chrome-extension://{extension.id}/page.html?kind=tab&navigated=true')
        navigated_partial = extension.await_message('tab-loaded')
        [navigated] = self.check_contexts(
            {'contextTypes': ['TAB'], 'windowIds': [second_id]},
            [self.expected_context('TAB', navigated_partial['documentId'],
                                   'page.html?kind=tab&navigated=true', tab_id=tab_id,
                                   window_id=second_id)],
            'Expect 1 tab extension context')
        self.check(tab_partial['documentId'] != navigated_partial['documentId'],
                   'documentId differs after tab navigation')
        self.check(navigated['contextId'] != initial['contextId'],
                   'Expect contextId to change on navigated tab')
        self.browser.close_target(tab)

        # The popup in the private window
        head_browserAction.open_browser_action_in(self, extension, private_id)
        self.watch_private_page(extension, 'page.html?kind=action')
        popup_partial = extension.await_message('action-loaded')
        expected_popup = self.expected_context(
            'POPUP', popup_partial['documentId'], 'page.html?kind=action', incognito=True,
            window_id=private_id)
        self.check_contexts({'contextTypes': ['POPUP']}, [expected_popup],
                            'Got the expected results with contextTypes POPUP filter')
        self.check_contexts({'incognito': True}, [expected_popup, expected_sidebars[2]],
                            'Got the expected results with incognito true filter')
        head_browserAction.close_browser_action(self, extension)

        # Test getContexts with existing background iframes
        extension.send_message('background-create-iframe',
                               self.url('page.html?kind=background-subframe'))
        bg_frame_partial = extension.await_message('background-subframe-loaded')
        backgrounds = self.get_contexts({'contextTypes': ['BACKGROUND']})
        self.is_([context['documentId'] for context in backgrounds],
                 [bg_partial['documentId'], bg_frame_partial['documentId']],
                 'Expect 2 background extension contexts to be found')
        bg_top_frame, bg_sub_frame = backgrounds
        self.check(bg_top_frame['contextId'] != bg_sub_frame['contextId'],
                   'Expect background top and sub frame to have different contextIds')
        self.is_(bg_top_frame['frameId'], 0, 'Expect background top frame to have frameId 0')
        self.check(bg_sub_frame['frameId'] > 0,
                   'Expect background sub frame to have a non zero frameId')
        self.is_(bg_sub_frame['windowId'], bg_top_frame['windowId'], 'the same windowId')
        self.is_(bg_sub_frame['tabId'], bg_top_frame['tabId'], 'the same tabId')

        # Test getContexts with existing sidebars iframes
        extension.send_message('sidebar-create-iframe',
                               self.url('page.html?kind=sidebar-subframe'))
        frames = sorted((extension.await_message('sidebar-subframe-loaded') for _ in range(3)),
                        key=lambda partial: partial['windowId'])
        for partial, sidebar in zip(frames, expected_sidebars):
            self.check(partial['frameId'] > 0, 'Sidebar subframe has non-zero frameId')
            frame = self.expected_context(
                'SIDE_PANEL', partial['documentId'], 'page.html?kind=sidebar-subframe',
                incognito=sidebar['incognito'], window_id=sidebar['windowId'],
                frame_id=partial['frameId'])
            self.check_contexts(
                {'contextTypes': ['SIDE_PANEL'], 'windowIds': [sidebar['windowId']]},
                [sidebar, frame], 'Found sidebar extension context and its subframe')
            if sidebar['incognito']:
                self.check_contexts({'contextTypes': ['SIDE_PANEL'], 'incognito': True},
                                    [sidebar, frame], 'Found them with the incognito filter')

        # Test getContexts after background history push state
        path = '/page.html?kind=background&pushedState=1'
        extension.send_message('background-history-push-state', path)
        extension.await_message('background-history-push-state:done')
        [pushed] = self.get_contexts({'contextTypes': ['BACKGROUND'], 'frameIds': [0]})
        self.is_(pushed['contextId'], bg_top_frame['contextId'],
                 'Expect top level background contextId to NOT be changed')
        self.is_(pushed['documentUrl'], self.url(path[1:]),
                 'Expect top level background documentUrl to change due to history.pushState')

        head.close_window(self, private)
        head.close_window(self, second)

        # Test getContexts after opening an options page, in a tab of its own
        tab = self.open_tab('http://example.com/')
        extension.send_message('background-open-options-page')
        options_partial = extension.await_message('options-loaded')
        options_tab_id = self.in_background('browser.tabs.query({active: true}).then(([{id}]) => id)')
        self.check_contexts(
            {'windowIds': [first_id], 'tabIds': [options_tab_id]},
            [self.expected_context('TAB', options_partial['documentId'],
                                   'page.html?kind=options', tab_id=options_tab_id,
                                   window_id=first_id)],
            'Got the expected results from runtime.getContexts for an options_page')
        self.browser.close_target(self.browser.page('chrome://extensions/'))

        # Test getContexts with an extension devtools page
        toolbox = head_devtools.open_toolbox_for_tab(self, tab)
        extension.await_message('devtools-page-loaded')
        self.is_([context['contextType'] for context in self.get_contexts({})],
                 ['BACKGROUND', 'BACKGROUND', 'SIDE_PANEL', 'SIDE_PANEL'],
                 'DevTools page is not listed in getContexts results')
        toolbox.close()
        self.browser.close_target(tab)

        extension.unload()
