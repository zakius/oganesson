"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_contentscript_async_loading.js.

The add-on's code is Firefox's, as it is."""

from extension_test_utils import FirefoxTest
from firefox.head_contentscript import DUMMY

ADDER = '(function add(a = 1) { this.count += a; })();\n'


class ContentScriptAsyncLoadingTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/dummy': DUMMY}

    def make_extension(self):
        matches = ['http://example.com/dummy']
        return self.load_extension(
            manifest={'content_scripts': [
                {'run_at': 'document_start', 'matches': matches, 'js': ['first.js', 'second.js']},
                {'run_at': 'document_end', 'matches': matches, 'js': ['third.js']},
            ]},
            files={
                'first.js': '''
        this.count = 0;
        ADDER;  // 2Mb
        browser.test.assertEq(this.count, 50000, "A 50k line script");

        this.order = (this.order || 0) + 1;
        browser.test.sendMessage("first", this.order);
      '''.replace('ADDER', ADDER * 50000),
                'second.js': '''
        this.order = (this.order || 0) + 1;
        browser.test.sendMessage("second", this.order);
''',
                'third.js': '''
        this.order = (this.order || 0) + 1;
        browser.test.sendMessage("third", this.order);
''',
            })

    def check_order(self, extension):
        for place, name in enumerate(('first', 'second', 'third'), 1):
            self.assertEqual(extension.await_message(name), place, f'{name}.js ran in its order')

    def test_async_loading(self):
        # Pages observed while the extension is running.
        observed = self.make_extension()
        observed.startup()
        page = self.open_tab('http://example.com/dummy')
        self.check_order(observed)
        observed.unload()

        # Pages already existing on extension startup.
        existing = self.make_extension()
        existing.startup()
        self.check_order(existing)
        existing.unload()
        self.browser.close_target(page)
