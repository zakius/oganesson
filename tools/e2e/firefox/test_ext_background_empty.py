"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_background_empty.js.

The add-ons are Firefox's. Firefox's manifest warnings (`extension.warnings`)
are the add-on's install warnings that chrome://extensions shows, read before
its unload. This browser runs extension service workers, so it expects the
warning that Firefox gives with WebExtensionPolicy.backgroundServiceWorkerEnabled.
Left out: ExtensionTestUtils.failOnSchemaWarnings(), a Gecko test hook.
"""

from extension_test_utils import FirefoxTest

REQUIRE_AT_LEAST_ONE_OF_WARNING = (
    'Reading manifest: Warning processing background: background requires at least one of '
    '"service_worker", "scripts" or "page".')


class BackgroundEmptyTest(FirefoxTest):

    def extension_with_background(self, background, expected_manifest_warnings):
        extension = self.load_extension(manifest={'background': background})

        extension.startup()
        warnings = self.browser.install_warnings(extension.id)
        extension.unload()

        self.is_(warnings, expected_manifest_warnings, 'Expected manifest warnings')

    def test_01_empty_background_scripts(self):
        # extensions with an empty background.scripts property should load fine
        # see https://bugzilla.mozilla.org/show_bug.cgi?id=1954637
        self.extension_with_background(
            {'scripts': []},
            ['Reading manifest: Warning processing background: background.scripts is empty.'])

    def test_02_empty_background_object(self):
        # extensions with an empty background property should load fine
        # see https://github.com/w3c/webextensions/issues/784
        self.extension_with_background({}, [REQUIRE_AT_LEAST_ONE_OF_WARNING])

        self.extension_with_background(
            {'unknown': True},
            ['Reading manifest: Warning processing background.unknown: '
             'An unexpected property was found in the WebExtension manifest.',
             REQUIRE_AT_LEAST_ONE_OF_WARNING])

        self.extension_with_background(None, [])
