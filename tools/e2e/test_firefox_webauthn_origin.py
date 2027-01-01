"""The origin that a site's passkey check sees of a Firefox add-on: the hash of
its Gecko ID, as in Firefox (firefox/test_ext_webauthn.py), but not for an
unsigned .xpi, which may have another add-on's ID."""

import hashlib
import json
import unittest

from firefox.test_ext_webauthn import authenticator
from harness import (BrowserTest, Server, amo_signed, signature_root_arg,
                     wait_for, zipped)
from test_firefox_add_ons import gecko_extension_id


def add_on(gecko_id):
    return {
        'manifest.json': json.dumps({
            'manifest_version': 2, 'name': gecko_id, 'version': '1',
            'permissions': ['https://www.example.com/*'],
            'browser_specific_settings': {'gecko': {'id': gecko_id}}}),
        'page.html': '<!DOCTYPE html><meta charset="utf-8"><title>page</title>',
    }


class WebAuthnOriginTest(BrowserTest):
    SIGNED = 'webauthn-signed@oganesson.test'
    UNSIGNED = 'webauthn-unsigned@oganesson.test'

    @classmethod
    def setUpClass(cls):
        xpi = {'Content-Type': 'application/x-xpinstall'}
        cls.server = Server({
            '/': (200, {'Content-Type': 'text/html'}, b'<p>add-ons</p>'),
            '/signed.xpi': (200, xpi, zipped(amo_signed(add_on(cls.SIGNED), cls.SIGNED))),
            '/unsigned.xpi': (200, xpi, zipped(add_on(cls.UNSIGNED))),
        })
        cls.browser_args = (signature_root_arg(),)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.server.stop()

    def origin(self, path, gecko_id):
        """The origin in a new credential of the add-on at `path`."""
        self.browser.download(self.server.url('/'), path)
        self.browser.accept_install_prompt()
        url = f'chrome-extension://{gecko_extension_id(gecko_id)}/page.html'
        wait_for(lambda: (self.browser.profile / 'Default/Extensions'
                          / gecko_extension_id(gecko_id)).is_dir(), what='the add-on')
        page = self.browser.new_tab(url)
        try:
            wait_for(lambda: page.eval('document.title') == 'page', what="the add-on's page")
            authenticator(page)
            return page.eval('''navigator.credentials.create({publicKey: {
                rp: {id: 'www.example.com', name: 'Test'},
                user: {id: new Uint8Array(32), name: 'User', displayName: 'User'},
                pubKeyCredParams: [{type: 'public-key', alg: -7}],
                challenge: new Uint8Array(32),
            }}).then(made => JSON.parse(new TextDecoder().decode(
                made.response.clientDataJSON)).origin)''')
        finally:
            self.browser.close_target(page)

    def test_signed(self):
        digest = hashlib.sha256(self.SIGNED.encode()).hexdigest()
        self.assertEqual(
            self.origin('/signed.xpi', self.SIGNED),
            'moz-extension://' + ''.join('abcdefghijklmnop'[int(digit, 16)] for digit in digest))

    def test_unsigned(self):
        self.assertEqual(self.origin('/unsigned.xpi', self.UNSIGNED),
                         f'chrome-extension://{gecko_extension_id(self.UNSIGNED)}')


if __name__ == '__main__':
    unittest.main()
