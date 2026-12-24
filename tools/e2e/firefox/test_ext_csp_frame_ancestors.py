"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_csp_frame_ancestors.js.

Firefox counts the CSP violations that its observer service reports. The port
goes by the frame's script, which runs or doesn't: a message from a blocked
frame would be left over when the add-on unloads, which fails the test."""

import time
from urllib.parse import quote

from extension_test_utils import JS, FirefoxTest

FRAME_JS = JS('''() => {
        browser.test.sendMessage("frame_load_completed");
      }''')

PARENT_JS = JS('''() => {
        let iframe = document.createElement("iframe");
        iframe.src = new URLSearchParams(location.search).get("iframe_src");
        document.body.append(iframe);
      }''')


class CspFrameAncestorsTest(FirefoxTest):
    hosts = ('example.com', 'example.net')
    routes = {
        # The server's routes don't see the query, so the page reads it.
        '/parent.html': (
            200, {'Content-Type': 'text/html; charset=utf-8'},
            f'<!DOCTYPE html><body><script>{PARENT_JS}</script>'.encode()),
    }

    def check_extension_load_in_frame(self, ancestor_origins, content_security_policy, expect_load):
        extension = self.load_extension(
            manifest={
                'content_security_policy': content_security_policy,
                'web_accessible_resources': ['parent.html', 'frame.html'],
            },
            files={
                'frame.html': '<!DOCTYPE html><script src="frame.js"></script>',
                'frame.js': FRAME_JS,
                'parent.html': '<!DOCTYPE html><body><script src="parent.js"></script>',
                'parent.js': PARENT_JS,
            })
        extension.startup()

        extension_origin = f'chrome-extension://{extension.id}'
        extension_frame_url = top_url = f'{extension_origin}/frame.html'
        for origin in ancestor_origins:
            origin = extension_origin if origin == 'EXTENSION_ORIGIN' else origin
            top_url = f'{origin}/parent.html?iframe_src={quote(top_url, safe="")}'

        content_page = self.open_tab(top_url)
        if expect_load:
            extension.await_message('frame_load_completed')
        else:
            time.sleep(1)

        self.assertTrue(
            content_page.eval(f'fetch("{extension_frame_url}").then(response => response.ok)'),
            'web-accessible extension resource can still be read with fetch')
        self.browser.close_target(content_page)
        extension.unload()

    def test_01_frame_ancestors_missing_allows_self(self):
        self.check_extension_load_in_frame(
            ancestor_origins=['EXTENSION_ORIGIN'],
            content_security_policy="default-src 'self'",  # missing frame-ancestors.
            expect_load=True)  # an extension can embed itself by default.

    def test_02_frame_ancestors_self_allows_self(self):
        self.check_extension_load_in_frame(
            ancestor_origins=['EXTENSION_ORIGIN'],
            content_security_policy="default-src 'self'; frame-ancestors 'self'",
            expect_load=True)

    def test_03_frame_ancestors_none_blocks_self(self):
        self.check_extension_load_in_frame(
            ancestor_origins=['EXTENSION_ORIGIN'],
            content_security_policy="default-src 'self'; frame-ancestors",
            expect_load=False)  # frame-ancestors 'none' blocks extension frame.

    def test_04_frame_ancestors_missing_allowed_in_web_page(self):
        self.check_extension_load_in_frame(
            ancestor_origins=['http://example.com'],
            content_security_policy="default-src 'self'",  # missing frame-ancestors
            expect_load=True)  # Web page can embed web-accessible extension frames.

    def test_05_frame_ancestors_self_blocked_in_web_page(self):
        self.check_extension_load_in_frame(
            ancestor_origins=['http://example.com'],
            content_security_policy="default-src 'self'; frame-ancestors 'self'",
            expect_load=False)

    def test_06_frame_ancestors_scheme_allowed_in_web_page(self):
        self.check_extension_load_in_frame(
            ancestor_origins=['http://example.com'],
            content_security_policy="default-src 'self'; frame-ancestors http:",
            expect_load=True)

    def test_07_frame_ancestors_origin_allowed_in_web_page(self):
        self.check_extension_load_in_frame(
            ancestor_origins=['http://example.com'],
            content_security_policy="default-src 'self'; frame-ancestors http://example.com",
            expect_load=True)

    def test_08_frame_ancestors_mismatch_blocked_in_web_page(self):
        self.check_extension_load_in_frame(
            ancestor_origins=['http://example.com'],
            content_security_policy="default-src 'self'; frame-ancestors http://not.example.com",
            expect_load=False)

    def test_09_frame_ancestors_top_mismatch_blocked(self):
        self.check_extension_load_in_frame(
            ancestor_origins=['http://example.com', 'http://example.net'],
            content_security_policy="default-src 'self'; frame-ancestors http://example.com",
            expect_load=False)

    def test_10_frame_ancestors_parent_mismatch_blocked(self):
        self.check_extension_load_in_frame(
            ancestor_origins=['http://example.net', 'http://example.com'],
            content_security_policy="default-src 'self'; frame-ancestors http://example.com",
            expect_load=False)

    def test_11_frame_ancestors_middle_rejected(self):
        self.check_extension_load_in_frame(
            ancestor_origins=['http://example.com', 'EXTENSION_ORIGIN'],
            content_security_policy=(
                "default-src 'self'; frame-src http: 'self'; frame-ancestors 'self'"),
            expect_load=False)
