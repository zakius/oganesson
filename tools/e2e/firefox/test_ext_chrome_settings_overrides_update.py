"""Port of Firefox's
browser/components/extensions/test/xpcshell/test_ext_chrome_settings_overrides_update.js.

Use real signed XPI updates (head_updates.py). Read the homepage
through browserSettings and use another built-in if DuckDuckGo is already
the default. Left out Gecko's internal ExtensionSettingsStore migration
(two tests that write corrupt pre-bug-1757760 data and check its repair)
and the SearchService observer topics. Use a fresh profile for each
update because the browser throttles repeat requests for the same ID."""

import json

from firefox.head_page_overrides import KEEP_HOME, buttons, page_overrides
from firefox.head_search import alternative_engines, default_engine, search_prompt
from firefox.head_updates import UpdateTest
from harness import wait_for

ID = 'test_overrides_update@tests.mozilla.org'
HOME = 'webext-homepage-1.html'
NEXT_HOME = 'webext-homepage-2.html'


def provider(name):
    return {'name': name, 'search_url': 'https://example.com/?q={searchTerms}', 'is_default': True}


class SettingsOverridesUpdateTest(UpdateTest):
    def setUp(self):
        super().setUp()
        self.original = default_engine(self)
        self.home = page_overrides(self)[0]
        names = alternative_engines(self)
        self.other = 'DuckDuckGo' if 'DuckDuckGo' in names else names[0]
        self.overrides = {'homepage': HOME, 'search_provider': provider(self.other)}

    def package(self, version, overrides):
        manifest = {
            'version': version,
            'browser_specific_settings': {'gecko': {
                'id': self.identifier, 'update_url': 'https://example.com/test_update.json',
            }},
        }
        if overrides:
            manifest['chrome_settings_overrides'] = overrides
        return self.load_extension(manifest=manifest, background='',
                                   files={HOME: '<!DOCTYPE html>', NEXT_HOME: '<!DOCTYPE html>'})

    def start(self, overrides, identifier=ID):
        self.identifier = identifier
        extension = self.package('1.0', overrides)
        self.install(extension)
        self.is_(self.version(extension), '1.0', 'The installed addon has the expected version')
        return extension

    def upgrade(self, extension, overrides):
        files = self.package('2.0', overrides).files
        self.serve_xpi('/update.xpi', files)
        self.updates.routes['/test_update.json'] = (
            200, {'Content-Type': 'application/json'}, json.dumps({
                'addons': {self.identifier: {'updates': [{
                    'version': '2.0', 'update_link': 'https://example.com/update.xpi',
                }]}},
            }).encode())
        self.updates.requests.clear()
        self.check_for_updates(extension)
        wait_for(lambda: '/update.xpi' in self.updates.requests, timeout=10,
                 what='the update download')
        wait_for(lambda: self.version(extension) == '2.0', interval=1, timeout=30,
                 what='The updated addon to have the expected version')
        self.check(not buttons(self, KEEP_HOME), 'Should not prompt on update')

    def check_home(self, suffix):
        self.check(page_overrides(self)[0].endswith(suffix), f'Homepage ends in {suffix}')


class RemoveOverridesTest(SettingsOverridesUpdateTest):
    def test_overrides_update_removal(self):
        extension = self.start(self.overrides)
        self.check(not buttons(self, KEEP_HOME), 'Default override should not prompt')
        self.check_home(HOME)
        self.is_(default_engine(self), self.other, 'Default engine is the extension engine')
        self.upgrade(extension, {})
        self.is_(page_overrides(self)[0], self.home, 'Reverted to the default homepage')
        self.is_(default_engine(self), self.original, 'Reverted to the original search engine')
        extension.unload(check=False)


class AddOverridesTest(SettingsOverridesUpdateTest):
    def test_overrides_update_adding(self):
        extension = self.start({})
        self.is_(page_overrides(self)[0], self.home, 'Default homepage')
        self.is_(default_engine(self), self.original, 'Default engine')
        self.upgrade(extension, self.overrides)
        self.check_home(HOME)
        self.is_(default_engine(self), self.original, 'Updating cannot change the default')
        extension.unload(check=False)


class ChangeHomeTest(SettingsOverridesUpdateTest):
    def test_overrides_update_homepage_change(self):
        extension = self.start({'homepage': HOME})
        self.check_home(HOME)
        self.upgrade(extension, {'homepage': NEXT_HOME})
        self.check_home(NEXT_HOME)
        extension.unload(check=False)


class SearchPromptsTest(SettingsOverridesUpdateTest):
    def test_default_search_prompts(self):
        overrides = {'search_provider': provider('Example')}
        extension = self.start(overrides, 'test_default_update@tests.mozilla.org')
        search_prompt(self, False)
        self.is_(default_engine(self), self.original, 'Default engine after startup')
        self.upgrade(extension, overrides)
        self.is_(default_engine(self), self.original, 'Default engine after update')
        extension.set_enabled(False)
        extension.set_enabled(True)
        search_prompt(self, False)
        self.is_(default_engine(self), self.original, 'Default engine after re-enabling')
        extension.unload(check=False)
