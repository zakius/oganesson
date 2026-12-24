"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_browser_style_deprecation.js.

The manifests are Firefox's, without the keys that it sets to null. Firefox's
manifest warnings are the install warnings that chrome://extensions shows.

Left out: the value of browser_style in Firefox's parsed manifest, and the
tasks and repeats for Firefox's prefs that bring browser_style back in
Manifest V3. This browser does what Firefox's default prefs do.
"""

from extension_test_utils import FirefoxTest


class BrowserStyleDeprecationTest(FirefoxTest):

    def check_warnings(self, manifest_version, manifest, expected, message):
        extension = self.load_extension(
            manifest={'manifest_version': manifest_version, **manifest},
            files={'options.html': '', 'sidebar.html': ''})
        extension.startup()
        warnings = self.browser.install_warnings(extension.id)
        extension.unload()
        self.is_(warnings, expected, f'{message} for MV{manifest_version}')

    def check_browser_style(self, manifest_version, browser_style, expected_warnings=()):
        style = {} if browser_style is None else {'browser_style': browser_style}
        self.check_warnings(
            manifest_version,
            {'options_ui': {'page': 'options.html', **style},
             'browser_action' if manifest_version == 2 else 'action': {**style},
             'page_action': {**style},
             'sidebar_action': {'default_panel': 'sidebar.html', **style}},
            list(expected_warnings), f'Got expected warnings with browser_style:{browser_style}')

    def check_browser_style_with_open_in_tab_true(self, manifest_version, browser_style):
        style = {} if browser_style is None else {'browser_style': browser_style}
        self.check_warnings(
            manifest_version,
            {'options_ui': {'page': 'options.html', 'open_in_tab': True, **style}},
            [], 'Expected no warnings with options_ui.open_in_tab true')

    def test_01_browser_style_never_deprecated_in_mv2(self):
        for browser_style in (True, False, None):
            self.check_browser_style(2, browser_style)
        for browser_style in (None, True):
            self.check_browser_style_with_open_in_tab_true(2, browser_style)

    def test_02_open_in_tab_implies_browser_style_false_mv3(self):
        for browser_style in (None, True):
            self.check_browser_style_with_open_in_tab_true(3, browser_style)

    def test_03_unsupported_and_browser_style_true(self):
        self.check_browser_style(3, True, [
            f'Reading manifest: Warning processing {key}.browser_style: '
            '"browser_style:true" is no longer supported in Manifest Version 3.'
            for key in ('options_ui', 'action', 'page_action', 'sidebar_action')])

    def test_04_unsupported_and_browser_style_false(self):
        self.check_browser_style(3, False)

    def test_05_unsupported_and_browser_style_default(self):
        self.check_browser_style(3, None)
