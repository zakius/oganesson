"""A Chrome extension's user script that matches a page only by its includeGlobs
may speak for its extension (dubna#435, dubna's
src/extensions/common/user_script_origin.h).

The browser ends a page's process that sends a message for an extension without
a script there. Chromium looks at a script's `matches` alone for that, and the
script runs by its globs too, so its first message would end the page.
"""

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from firefox.head_contentscript import developer_private
from harness import BrowserTest, Server, extension_id, wait_for

MANIFEST = {'manifest_version': 3, 'name': 'User script globs', 'version': '1.0',
            'permissions': ['userScripts'], 'host_permissions': ['<all_urls>']}
# The script asks its extension, and shows the page that it got the answer.
USER_SCRIPT = '''chrome.runtime.sendMessage(location.pathname).then(answer => {
    document.documentElement.dataset.answer = answer;
});'''
PAGE = (200, {'Content-Type': 'text/html'}, b'<p>page</p>')
# Its URL matches the glob only once its script changed the path.
MOVING_PAGE = (200, {'Content-Type': 'text/html'},
               b'<script>history.pushState(null, "", "/moved")</script><p>page</p>')


class UserScriptGlobsTest(BrowserTest):

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-user-script-globs-'))
        (cls.folder / 'manifest.json').write_text(json.dumps(MANIFEST))
        (cls.folder / 'page.html').write_text('<!doctype html>')
        cls.server = Server({'/page': PAGE, '/moving': MOVING_PAGE})
        cls.browser_args = (f'--load-extension={cls.folder}',)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.server.stop()
        shutil.rmtree(cls.folder)

    def check_script_speaks(self, url, glob, path):
        """A user script that only `glob` lets run on `url` gets an answer from
        its extension, and the page lives on."""
        extension = extension_id(self.folder)
        developer_private(self, 'updateExtensionConfiguration',
                          {'extensionId': extension, 'userScriptsAccess': True})
        extension_page = self.browser.new_tab(f'chrome-extension://{extension}/page.html')
        wait_for(lambda: extension_page.eval('!!chrome.userScripts'), what='chrome.userScripts')
        script = {'id': 'glob', 'matches': ['https://other.example/*'], 'includeGlobs': [glob],
                  'js': [{'code': USER_SCRIPT}]}
        extension_page.eval(f'''(async () => {{
            self.senders = [];
            chrome.runtime.onUserScriptMessage.addListener((message, sender, sendResponse) => {{
                self.senders.push(sender);
                sendResponse(`answer to ${{message}}`);
            }});
            await chrome.userScripts.unregister();
            await chrome.userScripts.configureWorld({{messaging: true}});
            await chrome.userScripts.register([{json.dumps(script)}]);
        }})()''')

        page = self.browser.new_tab(url)
        # In a page whose process ended, this fails or finds nothing.
        answer = wait_for(lambda: page.eval('document.documentElement?.dataset.answer'),
                          what="the user script's answer")
        self.assertEqual(answer, f'answer to {path}')
        # Only a Firefox add-on's sender names the script's world.
        self.assertEqual(extension_page.eval(
            'self.senders.map(sender => "userScriptWorldId" in sender)'), [False])
        self.browser.close_target(page)
        self.browser.close_target(extension_page)

    # Each test has a host of its own, so a page process of its own: the browser
    # remembers for as long as a process lives which extensions ran there.

    def test_glob_alone(self):
        url = self.server.url('/page')
        self.check_script_speaks(url, url, '/page')

    def test_glob_after_push_state(self):
        self.check_script_speaks(self.server.url('/moving', host='localhost'), '*/moved', '/moved')


if __name__ == '__main__':
    unittest.main()
