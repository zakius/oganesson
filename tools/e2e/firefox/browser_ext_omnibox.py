"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_omnibox.js.

The add-ons' code is Firefox's, as it is. Keys and clicks are real ones.
What differs from Firefox:
- onInputChanged also fires with "" when the keyword becomes active. The test
  passes over it, and over the texts between two that it waits for.
- A suggestion opens in a new background tab with a middle click, and in a
  new foreground tab with Alt+Enter. Firefox takes a click with Ctrl or
  Ctrl+Shift, which Chromium's suggestions ignore.
- An address bar that lost the focus keeps the keyword and the typed text. The
  test leaves the keyword before it types the next one.

Left out:
- The first suggestion without setDefaultSuggestion(). Firefox shows the
  add-on's name, and Chromium 'Run ... command: ...'.
- The "<keyword> <text>" beside a suggestion, a part of Firefox's address bar.
- Several calls of one suggest(). Chromium takes the first one's suggestions,
  and Firefox adds them up.
- A second add-on with the same keyword. Firefox refuses its keyword, and
  Chromium lets the newer add-on have it.
- assertPersistentListeners(), a Gecko internal.
"""

from extension_test_utils import EVENT_PAGE_ARGS, JS
from firefox.head_omnibox import KEYWORD, OmniboxTest, enter_keyword, type_text
from harness import wait_for


class OmniboxApiTest(OmniboxTest):

    browser_args = (*OmniboxTest.browser_args, *EVENT_PAGE_ARGS)

    def expect_event(self, extension, event, text=None, disposition=None):
        """expectEvent()."""
        def matching():
            while True:
                actual = extension.await_message(event)
                # The empty one, and those of keys typed before the last.
                if event != 'on-input-changed-fired' or text is None or actual['text'] == text:
                    return actual
        actual = matching()
        if text is not None:
            self.is_(actual['text'], text, f'Expected "{event}" to have fired with text: "{text}".')
        if disposition:
            self.is_(actual['disposition'], disposition,
                     f'Expected "{event}" to have fired with disposition: "{disposition}".')

    def start_input_session(self, extension):
        """startInputSession()."""
        enter_keyword(self)
        self.expect_event(extension, 'on-input-started-fired')
        # Always use a different input at every invokation, so that
        # the suggestions' reader can distinguish different cases.
        char = str(self.input_session_serial % 10)
        self.input_session_serial += 1
        type_text(self, char)
        self.expect_event(extension, 'on-input-changed-fired', char)
        return char

    def suggestions(self, char, count):
        """waitForResult(): the texts of the suggestions, once there are `count`."""
        def found():
            # chrome://omnibox reports the keyword as the browser keeps it.
            matches = self.matches(f'{KEYWORD.lower()} {char}')
            return matches and len(matches) >= count and [match['contents'] for match in matches]
        return wait_for(found, what=f'{count} suggestions')

    def check_input_events(self, extension):
        """testInputEvents()."""
        key = self.browser.xdotool

        # Start an input session by typing in <keyword><space>.
        enter_keyword(self)
        self.expect_event(extension, 'on-input-started-fired')

        # Test canceling the input before any changed events fire.
        key('key', 'BackSpace')
        self.expect_event(extension, 'on-input-cancelled-fired')

        type_text(self, ' ')
        self.expect_event(extension, 'on-input-started-fired')

        # Test submitting the input before any changed events fire.
        key('key', 'Return')
        self.expect_event(extension, 'on-input-entered-fired')

        # Start an input session by typing in <keyword><space>.
        enter_keyword(self)
        self.expect_event(extension, 'on-input-started-fired')

        # We should expect input changed events now that the keyword is active.
        type_text(self, 'b')
        self.expect_event(extension, 'on-input-changed-fired', 'b')

        type_text(self, 'c')
        self.expect_event(extension, 'on-input-changed-fired', 'bc')

        key('key', 'BackSpace')
        self.expect_event(extension, 'on-input-changed-fired', 'b')

        # Even though the input is <keyword><space> We should not expect an
        # input started event to fire since the keyword is active.
        key('key', 'BackSpace')
        self.expect_event(extension, 'on-input-changed-fired', '')

        # Make the keyword inactive by hitting backspace.
        key('key', 'BackSpace')
        self.expect_event(extension, 'on-input-cancelled-fired')

        # Activate the keyword by typing a space.
        # Expect onInputStarted to fire.
        type_text(self, ' ')
        self.expect_event(extension, 'on-input-started-fired')

        # onInputChanged should fire even if a space is entered.
        type_text(self, ' ')
        self.expect_event(extension, 'on-input-changed-fired', ' ')

        # The active session should cancel if the input blurs: the user
        # clicks the page.
        self.browser.click_view(self.browser.wait_view('ContentsWebView'))
        self.expect_event(extension, 'on-input-cancelled-fired')

    def check_suggestion_deletion(self, extension):
        """testSuggestionDeletion()."""
        extension.send_message('set-suggestions', {
            'suggestions': [{'content': 'a', 'description': 'select a', 'deletable': True}],
        })
        extension.await_message('suggestions-set')

        # The keyword is still in the address bar after the click on the page.
        # The first Ctrl+L brings the focus back, and the second one, in
        # enter_keyword(), leaves the keyword.
        self.browser.key('ctrl+l')
        enter_keyword(self)
        type_text(self, 'select a')

        self.expect_event(extension, 'on-input-started-fired')
        self.expect_event(extension, 'on-input-changed-fired', 'select a')
        self.suggestions('select a', 2)

        # Select the suggestion
        self.browser.xdotool('key', 'Down')

        # Delete the suggestion
        self.browser.xdotool('key', 'shift+Delete')

        self.expect_event(extension, 'on-delete-suggestion-fired', 'select a')
        # The next session starts from an empty address bar.
        self.browser.xdotool('key', 'Escape', 'Escape')
        self.expect_event(extension, 'on-input-cancelled-fired')

    def check_heuristic_result(self, extension, expected_text):
        """testHeuristicResult()."""
        extension.send_message('set-default-suggestion', {
            'suggestion': {
                'description': expected_text,
            },
        })
        extension.await_message('default-suggestion-set')

        text = self.start_input_session(extension)
        self.is_(self.suggestions(text, 1)[0], expected_text,
                 f'Expected heuristic result to have title: "{expected_text}".')

        self.click_suggestion(0)
        self.expect_event(extension, 'on-input-entered-fired', text, 'currentTab')

    def check_disposition(self, extension, suggestion_index, expected_disposition, expected_text):
        """testDisposition()."""
        char = self.start_input_session(extension)
        self.suggestions(char, suggestion_index + 1)
        if expected_disposition == 'newForegroundTab':
            self.browser.xdotool('key', *['Down'] * suggestion_index, 'alt+Return')
        else:
            button = {'currentTab': 1, 'newBackgroundTab': 2}[expected_disposition]
            self.click_suggestion(suggestion_index, button)
        self.expect_event(extension, 'on-input-entered-fired', expected_text, expected_disposition)

    def check_suggestions(self, extension, test, suggestions):
        """testSuggestions()."""
        extension.send_message('set-synchronous', {'synchronous': False})
        extension.await_message('set-synchronous-set')

        text = self.start_input_session(extension)

        extension.send_message(test)
        extension.await_message('test-ready')

        # Skip the heuristic result.
        self.is_(self.suggestions(text, len(suggestions) + 1)[1:len(suggestions) + 1],
                 [suggestion['description'] for suggestion in suggestions],
                 'Expected the suggestions to have the titles')

        self.click_suggestion(0)
        self.expect_event(extension, 'on-input-entered-fired', text, 'currentTab')

    def test_01_omnibox(self):
        self.input_session_serial = 0
        # This keyword needs to be unique to prevent history entries from unrelated
        # tests from appearing in the suggestions list.
        extension = self.load_extension(
            manifest={
                'omnibox': {
                    'keyword': KEYWORD,
                },
            },
            background=JS('''function () {
      browser.omnibox.onInputStarted.addListener(() => {
        browser.test.sendMessage("on-input-started-fired");
      });

      let synchronous = true;
      let suggestions = null;
      let suggestCallback = null;

      browser.omnibox.onInputChanged.addListener((text, suggest) => {
        if (synchronous && suggestions) {
          suggest(suggestions);
        } else {
          suggestCallback = suggest;
        }
        browser.test.sendMessage("on-input-changed-fired", { text });
      });

      browser.omnibox.onInputCancelled.addListener(() => {
        browser.test.sendMessage("on-input-cancelled-fired");
      });

      browser.omnibox.onInputEntered.addListener((text, disposition) => {
        browser.test.sendMessage("on-input-entered-fired", {
          text,
          disposition,
        });
      });

      browser.omnibox.onDeleteSuggestion.addListener(text => {
        browser.test.sendMessage("on-delete-suggestion-fired", { text });
      });

      browser.test.onMessage.addListener((msg, data) => {
        switch (msg) {
          case "set-suggestions":
            suggestions = data.suggestions;
            browser.test.sendMessage("suggestions-set");
            break;
          case "set-default-suggestion":
            browser.omnibox.setDefaultSuggestion(data.suggestion);
            browser.test.sendMessage("default-suggestion-set");
            break;
          case "set-synchronous":
            synchronous = data.synchronous;
            browser.test.sendMessage("set-synchronous-set");
            break;
          case "test-multiple-suggest-calls":
            suggestions.forEach(suggestion => suggestCallback([suggestion]));
            browser.test.sendMessage("test-ready");
            break;
          case "test-suggestions-after-delay":
            Promise.resolve().then(() => {
              suggestCallback(suggestions);
              browser.test.sendMessage("test-ready");
            });
            break;
        }
      });
    }'''))

        extension.startup()
        self.open_debug_page()

        self.check_input_events(extension)

        self.check_suggestion_deletion(extension)

        self.check_heuristic_result(extension, 'hello world')
        self.check_heuristic_result(extension, 'foo bar')

        suggestions = [
            {'content': 'a', 'description': 'select a'},
            {'content': 'b', 'description': 'select b'},
            {'content': 'c', 'description': 'select c'},
        ]

        extension.send_message('set-suggestions', {'suggestions': suggestions})
        extension.await_message('suggestions-set')

        # Test each suggestion and search disposition.
        self.check_disposition(extension, 1, 'currentTab', suggestions[0]['content'])
        self.check_disposition(extension, 2, 'newForegroundTab', suggestions[1]['content'])
        self.check_disposition(extension, 3, 'newBackgroundTab', suggestions[2]['content'])

        extension.send_message('set-suggestions', {'suggestions': suggestions})
        extension.await_message('suggestions-set')

        # Test adding suggestions asynchronously.
        self.check_suggestions(extension, 'test-suggestions-after-delay', suggestions)

        # The onInputChanged with "" that the test passed over.
        extension.unload(check=False)
        self.browser.close_target(self.debug)

    def test_02_omnibox_event_page(self):
        extension = self.load_extension(
            use_addon_manager='permanent',
            manifest={
                'browser_specific_settings': {'gecko': {'id': 'eventpage@omnibox'}},
                'omnibox': {
                    'keyword': KEYWORD,
                },
                'background': {'persistent': False},
            },
            background=JS('''function background() {
      browser.omnibox.onInputStarted.addListener(() => {
        browser.test.sendMessage("onInputStarted");
      });
      browser.omnibox.onInputEntered.addListener(() => {});
      browser.omnibox.onInputChanged.addListener(() => {});
      browser.omnibox.onInputCancelled.addListener(() => {});
      browser.omnibox.onDeleteSuggestion.addListener(() => {});
      browser.test.sendMessage("ready");
    }'''))

        extension.startup()
        extension.await_message('ready')

        # test events waken background
        extension.terminate_background()

        # Activate the keyword by typing a space.
        # Expect onInputStarted to fire.
        enter_keyword(self)

        extension.await_message('ready')
        extension.await_message('onInputStarted')

        extension.unload()

    def test_03_omnibox_input_is_user_interaction(self):
        extension = self.load_extension(
            use_addon_manager='permanent',
            manifest={
                'browser_specific_settings': {'gecko': {'id': 'user-interaction@omnibox'}},
                'omnibox': {
                    'keyword': KEYWORD,
                },
            },
            background=JS('''async function background() {
      async function checkIsHandlingUserInput() {
        try {
          // permissions.request is declared with requireUserInput,
          // so it would reject if inputHandling is false.
          let granted = await browser.permissions.request({});
          // We haven't requested any permissions, so the API call grants the
          // requested permissions without actually prompting the user.
          browser.test.assertTrue(granted, "empty permissions granted");
          return true;
        } catch (e) {
          browser.test.assertEq(
            e?.message,
            "permissions.request may only be called from a user input handler",
            "Expected error when permissions.request rejects"
          );
          return false;
        }
      }
      browser.omnibox.onInputEntered.addListener(async () => {
        browser.test.assertTrue(
          await checkIsHandlingUserInput(),
          "omnibox.onInputEntered is handling user input"
        );
        browser.test.notifyPass("action-clicked");
      });
      browser.test.assertFalse(
        await checkIsHandlingUserInput(),
        "not handling user input by default"
      );
      browser.test.sendMessage("ready");
    }'''))

        extension.startup()
        extension.await_message('ready')

        enter_keyword(self)
        self.browser.xdotool('key', 'Return')

        extension.await_finish('action-clicked')

        extension.unload()
