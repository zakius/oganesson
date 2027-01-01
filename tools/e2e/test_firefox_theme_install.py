"""management.install() of a Firefox add-on, beyond what Firefox's own test
(firefox/browser_ext_management.py) checks: this browser asks the user before it
installs a theme, and refuses whatever isn't a theme alone without asking
(dubna#521)."""

import hashlib
import json
import unittest

from extension_test_utils import JS, FirefoxTest
from harness import amo_signed, signature_root_arg, wait_for, zipped

XPI = {'Content-Type': 'application/x-xpinstall'}
REFUSED = 'Incompatible addon'


def theme_files(**manifest):
    return {'manifest.json': json.dumps({
        'manifest_version': 2,
        'name': 'Orange',
        'version': '1.0',
        'browser_specific_settings': {'gecko': {'id': 'orange@test'}},
        'theme': {'colors': {'frame': 'orange'}},
        **manifest,
    }), 'background.js': ''}


def theme(**manifest):
    return zipped(theme_files(**manifest))


class ThemeInstallTest(FirefoxTest):
    hosts = ('localhost',)
    browser_args = (*FirefoxTest.browser_args, signature_root_arg())

    def setUp(self):
        super().setUp()
        self.extension = self.load_extension(
            manifest={'permissions': ['management']},
            background=JS('() => browser.test.sendMessage("ready")'),
            files={'page.html': '<!DOCTYPE html><meta charset="utf-8">'})
        self.extension.startup()
        self.extension.await_message('ready')
        self.page = self.open_tab(f'chrome-extension://{self.extension.id}/page.html')

    def tearDown(self):
        self.browser.close_target(self.page)
        self.extension.unload()
        super().tearDown()

    def serve(self, xpi):
        self.server.routes['/theme.xpi'] = (200, XPI, xpi)
        return self.server.url('/theme.xpi', 'localhost')

    def install(self, gesture=True, **options):
        """Starts install(options); answer() gives its result."""
        self.page.eval(
            'window.answer = null; browser.management.install(' + json.dumps(options) + ')'
            '.then(result => answer = result, error => answer = error.message); 0', gesture=gesture)

    def answer(self):
        return wait_for(lambda: self.page.eval('window.answer', gesture=False), what='the answer')

    def prompts(self):
        return [v for v in self.browser.views('MdTextButton')
                if v.visible and v['Text'] == 'Add theme']

    def themes(self):
        return self.page.eval("browser.management.getAll().then(all => all"
                              ".filter(a => a.name == 'Orange').map(a => [a.id, a.enabled]))")

    def test_refused_without_a_prompt(self):
        """An add-on that isn't a theme alone, a file without the hash and no
        file at all. An answer that came without a click had no prompt."""
        good = theme()
        cases = {
            'permissions': {'xpi': theme(permissions=['tabs'])},
            'a background script': {'xpi': theme(background={'scripts': ['background.js']})},
            'a style sheet for the browser': {
                'xpi': theme(theme_experiment={'stylesheet': 'background.js'})},
            'no theme': {'xpi': theme(theme=None)},
            'not a zip': {'xpi': b'no zip'},
            'another hash': {'xpi': good, 'hash': 'sha256:' + '0' * 64},
            'a weak hash': {'xpi': good, 'hash': 'sha1:' + hashlib.sha1(good).hexdigest()},
        }
        for name, case in cases.items():
            with self.subTest(name):
                options = {'url': self.serve(case['xpi'])}
                if 'hash' in case:
                    options['hash'] = case['hash']
                self.install(**options)
                self.assertEqual(self.answer(), REFUSED)
                self.assertEqual(self.prompts(), [])
        for url in (self.server.url('/none.xpi', 'localhost'), 'file:///etc/hostname', 'theme.xpi'):
            with self.subTest(url):
                self.install(url=url)
                self.assertEqual(self.answer(), REFUSED)
        self.assertEqual(self.themes(), [])

    def test_needs_a_click(self):
        self.install(gesture=False, url=self.serve(theme()))
        self.assertEqual(self.answer(),
                         'management.install may only be called from a user input handler')
        self.assertEqual(self.themes(), [])

    def test_user_decides(self):
        """Cancel installs nothing. Accepted, the theme is on, also when it was
        installed already and off."""
        xpi = theme()
        options = {'url': self.serve(xpi), 'hash': 'sha512:' + hashlib.sha512(xpi).hexdigest()}
        self.install(**options)
        self.browser.wait_view('MdTextButton', match=lambda v: v['Text'] == 'Add theme')
        self.browser.xdotool('key', 'Escape')
        self.assertEqual(self.answer(), REFUSED)
        self.assertEqual(self.themes(), [])

        self.install(**options)
        self.browser.accept_install_prompt('Add theme')
        self.assertEqual(self.answer(), {'id': 'orange@test'})
        [[theme_id, enabled]] = self.themes()
        self.assertTrue(enabled)
        self.page.eval(f'browser.management.setEnabled({json.dumps(theme_id)}, false)')
        self.assertEqual(self.themes(), [[theme_id, False]])
        self.install(**options)
        self.browser.accept_install_prompt('Add theme')
        self.assertEqual(self.answer(), {'id': 'orange@test'})
        self.assertEqual(self.themes(), [[theme_id, True]])

    def test_id_of_another_add_on(self):
        """A theme doesn't take the place of another kind of add-on, nor an
        unsigned theme that of a signed one."""
        gecko_id = 'taken@test'
        settings = {'gecko': {'id': gecko_id}}
        self.server.routes['/'] = (200, {'Content-Type': 'text/html'}, b'<p>add-ons</p>')
        self.serve(zipped({'manifest.json': json.dumps({
            'manifest_version': 2, 'name': 'Taken', 'version': '1.0',
            'browser_specific_settings': settings})}))
        self.browser.download(self.server.url('/', 'localhost'), '/theme.xpi')
        self.browser.accept_install_prompt()
        kinds = ("browser.management.getAll().then(all => all.filter(a => a.name == 'Taken')"
                 '.map(a => a.type))')
        wait_for(lambda: self.page.eval(kinds) == ['extension'], what='the add-on')
        self.install(url=self.serve(theme(browser_specific_settings=settings)))
        self.assertEqual(self.answer(), REFUSED)
        self.assertEqual(self.prompts(), [])
        self.assertEqual(self.page.eval(kinds), ['extension'])

        files = theme_files(name='Signed',
                            browser_specific_settings={'gecko': {'id': 'signed@test'}})
        self.install(url=self.serve(zipped(amo_signed(files, 'signed@test'))))
        self.browser.accept_install_prompt('Add theme')
        self.assertEqual(self.answer(), {'id': 'signed@test'})
        self.install(url=self.serve(zipped(files)))
        self.assertEqual(self.answer(), REFUSED)
        self.assertEqual(self.prompts(), [])

    def test_redirect(self):
        """The file that a redirect leads to is the one that counts."""
        good = theme()
        self.server.routes['/moved.xpi'] = (302, {'Location': self.serve(good)}, b'')
        moved = self.server.url('/moved.xpi', 'localhost')
        self.install(url=moved, hash='sha256:' + hashlib.sha256(good).hexdigest())
        self.browser.wait_view('MdTextButton', match=lambda v: v['Text'] == 'Add theme')
        self.browser.xdotool('key', 'Escape')
        self.assertEqual(self.answer(), REFUSED)
        self.serve(theme(permissions=['tabs']))
        self.install(url=moved)
        self.assertEqual(self.answer(), REFUSED)
        self.assertEqual(self.prompts(), [])


if __name__ == '__main__':
    unittest.main()
