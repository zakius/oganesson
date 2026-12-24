"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_exclude_include_globs.html.

The add-on's code is Firefox's, as it is. The windows that Firefox's test
opens are tabs here."""

from extension_test_utils import JS
from firefox.head_mochitest import MochitestTest

BACKGROUND = JS(r'''function background() {
  browser.runtime.onMessage.addListener(([script]) => {
    browser.test.sendMessage("run", {script});
    browser.test.sendMessage("run-" + script);
  });
  browser.test.sendMessage("running");
}''')

CONTENT_SCRIPT_ALL = JS(r'''function contentScriptAll() {
  browser.runtime.sendMessage(["all"]);
}''')

CONTENT_SCRIPT_INCLUDES_TEST1 = JS(r'''function contentScriptIncludesTest1() {
  browser.runtime.sendMessage(["includes-test1"]);
}''')

CONTENT_SCRIPT_EXCLUDES_TEST1 = JS(r'''function contentScriptExcludesTest1() {
  browser.runtime.sendMessage(["excludes-test1"]);
}''')

MATCHES = ['https://example.org/', 'https://*.example.org/']


class ExcludeIncludeGlobsTest(MochitestTest):
    https_hosts = (*MochitestTest.https_hosts, 'test1.example.org')

    def test_01_contentscript(self):
        extension = self.load_extension(
            manifest={
                'content_scripts': [
                    {
                        'matches': MATCHES,
                        'exclude_globs': [],
                        'include_globs': ['*'],
                        'js': ['content_script_all.js'],
                    },
                    {
                        'matches': MATCHES,
                        'include_globs': ['*test1*'],
                        'js': ['content_script_includes_test1.js'],
                    },
                    {
                        'matches': MATCHES,
                        'exclude_globs': ['*test1*'],
                        'js': ['content_script_excludes_test1.js'],
                    },
                ],
            },
            background=BACKGROUND,
            files={
                'content_script_all.js': CONTENT_SCRIPT_ALL,
                'content_script_includes_test1.js': CONTENT_SCRIPT_INCLUDES_TEST1,
                'content_script_excludes_test1.js': CONTENT_SCRIPT_EXCLUDES_TEST1,
            })

        ran = []
        extension.on_message('run', ran.append)

        extension.startup()
        extension.await_message('running')

        win = self.open_tab('https://example.org/')
        extension.await_message('run-all')
        extension.await_message('run-excludes-test1')
        self.browser.close_target(win)
        self.is_(len(ran), 2, 'ran')

        win = self.open_tab('https://test1.example.org/')
        extension.await_message('run-all')
        extension.await_message('run-includes-test1')
        self.browser.close_target(win)
        self.is_(len(ran), 4, 'ran')

        extension.unload()
