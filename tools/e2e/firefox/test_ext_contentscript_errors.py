"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_contentscript_errors.js.

The scripts are Firefox's, as they are. The errors have V8's texts and come
from the browser's log, which has the script's address and no window ID. A
script whose file doesn't exist gives no error in the page's console here,
but one of the add-on's install warnings.
"""

import re

from extension_test_utils import FirefoxTest
from firefox.head_contentscript import data_routes

# What each script throws, in Chromium's words.
ERRORS = {
    'script1.js': ['Uncaught Error: Object exception'],
    'script2.js': ['Uncaught String exception'],
    'script3.js': ['Uncaught ReferenceError: undefinedSymbol is not defined'],
    'script4.js': ["Uncaught SyntaxError: Unexpected token ')'"],
    'script5.js': ['Uncaught null'],
    'script6.js': ['Uncaught Symbol(MySymbol)'],
    'script7.js': [
        'Uncaught (in promise) Error: async function exception',
        'Uncaught (in promise) rejected promise',
        'Uncaught ReferenceError: asyncUndefinedSymbol is not defined',
    ],
}


class ContentScriptErrorsTest(FirefoxTest):
    routes = data_routes('file_content_script_errors.html')

    def test_content_script_errors(self):
        extension = self.load_extension(
            # Use distinct content scripts as some will throw and would prevent
            # executing the next script
            manifest={'content_scripts': [{
                'matches': ['http://*/*/file_content_script_errors.html'],
                'js': [name],
                'run_at': 'document_start',
            } for name in ('script_does_not_exist.js', *ERRORS)]},
            files={
                'script1.js': '''
        throw new Error("Object exception");
''',
                'script2.js': '''
        throw "String exception";
''',
                'script3.js': '''
        undefinedSymbol();
''',
                'script4.js': '''
        )
''',
                'script5.js': '''
        throw null;
''',
                'script6.js': '''
        throw Symbol("MySymbol");
''',
                'script7.js': '''
        Promise.reject("rejected promise");

        (async () => {
          /* make the async, really async */
          await new Promise(r => setTimeout(r, 0));
          throw new Error("async function exception");
        })();

        setTimeout(() => {
          asyncUndefinedSymbol();
        });

        /* Use a delay in order to resume test execution after these async errors */
        setTimeout(() => {
          browser.test.sendMessage("content-script-loaded");
        }, 500);
''',
            })
        extension.startup()
        warnings = self.browser.install_warnings(extension.id)
        self.assertTrue(any('script_does_not_exist.js' in warning for warning in warnings), warnings)

        offset = self.browser.log_path.stat().st_size
        page = self.open_tab(self.server.url('/data/file_content_script_errors.html', host='localhost'))
        extension.await_message('content-script-loaded')
        with open(self.browser.log_path, errors='replace') as log:
            log.seek(offset)
            text = log.read()
        found = {}
        for message, name in re.findall(
                rf'CONSOLE.*?\] "(Uncaught .*)", source: chrome-extension://{extension.id}/(\S+)', text):
            found.setdefault(name, []).append(message)
        self.assertEqual({name: sorted(messages) for name, messages in found.items()}, ERRORS,
                         'Got the expected errors')
        self.browser.close_target(page)
        extension.unload()
