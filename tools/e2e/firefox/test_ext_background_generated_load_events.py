"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_background_generated_load_events.js.

The add-on's code is Firefox's, as it is.
"""

from extension_test_utils import JS, FirefoxTest


class BackgroundGeneratedLoadEventsTest(FirefoxTest):

    def test_01_DOMContentLoaded_in_generated_background_page(self):
        extension = self.load_extension(background=JS('''function background() {
      function reportListener(event) {
        browser.test.sendMessage("eventname", event.type);
      }
      document.addEventListener("DOMContentLoaded", reportListener);
      window.addEventListener("load", reportListener);
    }'''))

        extension.startup()
        self.assertEqual('DOMContentLoaded', extension.await_message('eventname'))
        self.assertEqual('load', extension.await_message('eventname'))

        extension.unload()
