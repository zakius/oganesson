"""Port of Firefox's
browser/components/extensions/test/xpcshell/test_ext_url_overrides_newtab_update.js.

AboutNewTab.newTabURL is the page of a new tab that the user opens here. The
add-on installs from a signed .xpi, and its server and its update are https and
signed (head_updates.py), as this browser wants of every update. It has the new
tab page that its manifest names, without which Chromium loads no add-on. Left
out: AddonTestUtils' start and stop of Gecko's add-on manager, and
extensions.checkUpdateSecurity, a Gecko pref."""

import json

from extension_test_utils import generate_files
from firefox import head_page_overrides
from firefox.head_updates import UpdateTest
from harness import wait_for

EXTENSION_ID = 'test_url_overrides_update@tests.mozilla.org'
NEWTAB_URI = 'webext-newtab-1.html'


class UrlOverridesNewtabUpdateTest(UpdateTest):

    def new_tab_url(self):
        page = head_page_overrides.promise_new_tab(self)
        url = head_page_overrides.location(page)
        self.browser.close_target(page)
        return url

    def test_01_url_overrides_newtab_update(self):
        self.updates.routes['/test_update.json'] = (
            200, {'Content-Type': 'application/json'}, json.dumps({
                'addons': {
                    EXTENSION_ID: {
                        'updates': [
                            {
                                'version': '2.0',
                                'update_link':
                                    'https://example.com/addons/test_url_overrides-2.0.xpi',
                            },
                        ],
                    },
                },
            }).encode())
        self.serve_xpi('/addons/test_url_overrides-2.0.xpi', generate_files({
            'version': '2.0',
            'browser_specific_settings': {'gecko': {'id': EXTENSION_ID}},
        }, None, None))

        extension = self.load_extension(
            manifest={
                'version': '1.0',
                'browser_specific_settings': {
                    'gecko': {
                        'id': EXTENSION_ID,
                        'update_url': 'https://example.com/test_update.json',
                    },
                },
                'chrome_url_overrides': {'newtab': NEWTAB_URI},
            },
            files={NEWTAB_URI: '<!DOCTYPE html>'},
            # install() waits for a background. Firefox's add-on has none.
            background='')

        default_new_tab_url = self.new_tab_url()
        self.install(extension)
        self.is_(self.version(extension), '1.0', 'The installed addon has the expected version.')
        page = head_page_overrides.promise_new_tab(self)
        self.check(head_page_overrides.location(page).endswith(NEWTAB_URI),
                   'Newtab url is overridden by the extension.')
        head_page_overrides.answer(self, head_page_overrides.KEEP_NEW_TAB)
        self.browser.close_target(page)

        self.check_for_updates(extension)
        wait_for(lambda: self.version(extension) == '2.0', timeout=30, interval=1,
                 what='the updated addon to have the expected version')
        self.is_(self.new_tab_url(), default_new_tab_url,
                 'Newtab url reverted to the default after update.')

        # 2.0 has no background, whose last reports unload() would wait for.
        extension.unload(check=False)
