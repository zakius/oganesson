"""What the ports of Firefox's omnibox tests share: typing in the address bar,
and reading its suggestions (UrlbarTestUtils).

chrome://omnibox, connected to the window's address bar, reports the
suggestions and their texts (test_omnibox_suggestions.py). Its tab is the
active one while a test types."""

import json

from extension_test_utils import FirefoxTest
from harness import wait_for
from test_omnibox_suggestions import RESULTS

KEYWORD = 'VeryUniqueKeywordThatDoesNeverMatchAnyTestUrl'


class OmniboxTest(FirefoxTest):
    # chrome://omnibox is an internal debugging page, off by default, and
    # loads icons that its CSP blocks, which a dev build takes as fatal.
    local_state = {'internal_only_uis_enabled': True}
    browser_args = (*FirefoxTest.browser_args, '--disable-crash-on-webui-js-error')

    def open_debug_page(self):
        self.debug = self.browser.new_tab('chrome://omnibox')
        find = "document.querySelector('omnibox-input')?.shadowRoot?.querySelector('#connect-window-omnibox')"
        wait_for(lambda: self.debug.eval(f'!!{find}'), what='chrome://omnibox')
        self.debug.eval(f'{find}.click()')

    def matches(self, text):
        """The address bar's suggestions for the input `text`, top to bottom,
        or None until every source is done."""
        return self.debug.eval(f'{RESULTS}({json.dumps(text)})')

    def suggestion_views(self):
        """The suggestions' rows, top to bottom."""
        return sorted((view for view in self.browser.views('OmniboxResultView') if view.visible),
                      key=lambda view: view.bounds['y'])

    def click_suggestion(self, index, *modifiers):
        """promiseClickOnItem(): a real click on a row, with `modifiers` held."""
        row = self.browser.wait_settled(
            lambda: (self.suggestion_views()[index:] or [None])[0], what=f'suggestion {index}')
        for modifier in modifiers:
            self.browser.xdotool('keydown', modifier)
        try:
            self.browser.click_view(row)
        finally:
            for modifier in modifiers:
                self.browser.xdotool('keyup', modifier)


def type_text(test, text):
    """EventUtils.sendString()."""
    test.browser.xdotool('type', '--delay', '40', text)


def enter_keyword(test, keyword=KEYWORD):
    """gURLBar.focus(), then `keyword` and a space, which starts the add-on's
    input session."""
    test.browser.key('ctrl+l')
    type_text(test, keyword + ' ')
