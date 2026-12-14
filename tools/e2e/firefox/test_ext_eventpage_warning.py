"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_eventpage_warning.js.

The add-ons' code is Firefox's, as it is. Firefox's task turns its pref
extensions.eventPages.enabled off, so that a "persistent": false background
runs as a persistent one with a warning. This browser has no such pref: its
event pages always run, as Firefox's do with the pref at its default. Left
out: the pref, and the two "Event pages are not currently supported."
warnings that only the pref brings. promiseConsoleOutput() collects Gecko's
console messages; here they are each add-on's install warnings (Firefox's
manifest warnings, as chrome://extensions shows them), read before its
unload, since chrome://extensions forgets a removed add-on.
AddonTestUtils.checkMessages() is a check that the expected messages come, in
order, among the others. Left out too: ExtensionTestUtils.failOnSchemaWarnings(),
a Gecko test hook."""

import re

from extension_test_utils import JS, FirefoxTest


class EventPageWarningTest(FirefoxTest):

    def create_event_page_extension(self, event_page):
        return self.load_extension(
            manifest={
                'background': event_page,
            },
            files={
                'event_page_script.js': JS('''function eventPageScript() {
                  browser.test.log("running event page as background script");
                  browser.test.sendMessage("running", 1);
                }'''),
                'event-page.html': '''<!DOCTYPE html>
        <html><head>
          <meta charset="utf-8">
          <script src="event_page_script.js"></script>
        </head></html>''',
            })

    def test_01_eventpages(self):
        test_cases = [
            {
                'message': 'testing event page running as a background page',
                'eventPage': {
                    'page': 'event-page.html',
                    'persistent': False,
                },
            },
            {
                'message': 'testing event page scripts running as a background page',
                'eventPage': {
                    'scripts': ['event_page_script.js'],
                    'persistent': False,
                },
            },
            {
                'message': 'testing additional unrecognized properties on background page',
                'eventPage': {
                    'scripts': ['event_page_script.js'],
                    'nonExistentProp': True,
                },
            },
            {
                'message': 'testing persistent background page',
                'eventPage': {
                    'page': 'event-page.html',
                    'persistent': True,
                },
            },
            {
                'message': ('testing scripts with persistent background running as a '
                            'background page'),
                'eventPage': {
                    'scripts': ['event_page_script.js'],
                    'persistent': True,
                },
            },
        ]

        messages = []
        for test in test_cases:
            extension = self.create_event_page_extension(test['eventPage'])
            extension.startup()
            x = extension.await_message('running')
            self.is_(x, 1, f'got correct value from extension ({test["message"]})')
            messages += self.browser.install_warnings(extension.id)
            extension.unload()

        expected = [
            r'Reading manifest: Warning processing background.nonExistentProp: '
            r'An unexpected property was found',
        ]
        for message in messages:
            if expected and re.search(expected[0], message):
                expected.pop(0)
        self.is_(expected, [], f'the expected messages are logged - Messages: {messages}')
