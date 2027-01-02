"""navigator.mozAddonManager on addons.mozilla.org (AMO), dubna#541: the site's
button says "Remove" for an installed add-on and removes it once the user
confirms. A local HTTPS server stands in for AMO and for another site."""

import json
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from firefox import head
from harness import DEVELOPER_MODE, BrowserTest, Page, Server, signature_root_arg, wait_for, zipped
from test_firefox_add_ons import AMO_HOST, OTHER_HOST, gecko_extension_id, xpi_add_on

GECKO_ID = 'amo-button@oganesson.test'
SECOND_GECKO_ID = 'amo-second@oganesson.test'
AMO = f'https://{AMO_HOST}'
HTML = {'Content-Type': 'text/html'}

# AMO's button, with the calls and events of its addonManager.js.
BUTTON = f'''<!DOCTYPE html><button id="button"></button><script>
const id = '{GECKO_ID}', manager = navigator.mozAddonManager, events = [], results = [];
const show = async () => {{
  button.textContent = await manager.getAddonByID(id) ? 'Remove' : 'Add to Firefox';
}};
for (const type of ['onInstalled', 'onUninstalled', 'onOperationCancelled']) {{
  manager.addEventListener(type, event => {{
    events.push([event.type, event.id, event.needsRestart]);
    show();
  }});
}}
button.onclick = async () => {{
  const addOn = await manager.getAddonByID(id);
  if (addOn) {{
    results.push(await addOn.uninstall());
    return;
  }}
  const install = await manager.createInstall({{url: '/add-on.xpi'}});
  install.addEventListener('onInstallCancelled', event => events.push([event.type]));
  await install.install();
}};
show();
</script>'''

HAS_MANAGER = "'mozAddonManager' in navigator"

UNINSTALL = f"navigator.mozAddonManager.getAddonByID('{GECKO_ID}').then(a => a.uninstall())"

MOJO_JS = ('--enable-blink-features=MojoJS',)
# Whether the browser closes a pipe to the interface at once.
REFUSED = """new Promise(done => {
    const {handle0, handle1} = Mojo.createMessagePipe();
    handle0.watch({peerClosed: true}, () => done(true));
    Mojo.bindInterface('extensions.mojom.FirefoxAmoAddOns', handle1);
    setTimeout(() => done(false), 1000);
})"""

# Hosts that look like AMO's, or are related to it, and aren't it.
LOOK_ALIKE_HOSTS = (
    f'{AMO_HOST}.oganesson.test', f'www.{AMO_HOST}', f'{AMO_HOST}.', 'mozilla.org',
    'addons-mozilla.org', 'xaddons.mozilla.org', 'addons.allizom.org',
    'xn--ddons-3ve.mozilla.org',  # with a Cyrillic "а"
)
# What isn't AMO: another site, another port, AMO's page in a sandbox.
OTHER_URLS = (
    f'https://{OTHER_HOST}/empty', f'https://{AMO_HOST}:8443/empty', f'{AMO}/sandboxed',
    *(f'https://{host}/empty' for host in LOOK_ALIKE_HOSTS),
)


class AmoTest(BrowserTest):
    prefs = DEVELOPER_MODE
    extra_args = ()

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-amo-'))
        cls.addClassCleanup(shutil.rmtree, cls.folder)
        cert, key = cls.folder / 'cert.pem', cls.folder / 'key.pem'
        subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1',
                        '-subj', f'/CN={AMO_HOST}',
                        '-addext', f'subjectAltName=DNS:{AMO_HOST},DNS:{OTHER_HOST}',
                        '-keyout', str(key), '-out', str(cert)], check=True, capture_output=True)
        empty = (200, HTML, b'<!DOCTYPE html><p>page</p>')
        frame = '<!DOCTYPE html><iframe src="{}/empty"></iframe>'
        xpi = {'Content-Type': 'application/x-xpinstall'}
        routes = {
            '/': empty, '/empty': empty, '/button': (200, HTML, BUTTON.encode()),
            '/framed-amo': (200, HTML, frame.format(AMO).encode()),
            '/sandboxed': (200, {**HTML, 'Content-Security-Policy': 'sandbox allow-scripts'},
                           b'<!DOCTYPE html><p>page</p>'),
            '/add-on.xpi': (200, xpi, zipped(xpi_add_on(GECKO_ID, GECKO_ID))),
            '/second.xpi': (200, xpi, zipped(xpi_add_on(SECOND_GECKO_ID, SECOND_GECKO_ID))),
        }
        cls.server = Server(routes, tls=(str(cert), str(key)))
        cls.addClassCleanup(cls.server.stop)
        hosts = (AMO_HOST, OTHER_HOST, *LOOK_ALIKE_HOSTS)
        cls.browser_args = (
            '--host-resolver-rules=' + ','.join(
                f'MAP {host} 127.0.0.1:{cls.server.port}' for host in hosts),
            '--ignore-certificate-errors', signature_root_arg(), *cls.extra_args)
        super().setUpClass()

    def wait_loaded(self, page, url):
        def loaded():
            try:
                return page.eval('location.href + document.readyState', gesture=False) == url + 'complete'
            except RuntimeError:  # the context of a document that went away
                return False
        wait_for(loaded, what=url)

    def load(self, page, url):
        page.call('Page.navigate', url=url)
        self.wait_loaded(page, url)

    def open(self, url):
        page = self.browser.new_tab(url)
        self.addCleanup(self.browser.close_target, page)
        self.wait_loaded(page, url)
        return page

    def dialog_buttons(self, text='Remove'):
        return [v for v in self.browser.views('MdTextButton') if v.visible and v['Text'] == text]

    def answer_dialog(self, text, is_answered):
        """Clicks `text` until `is_answered()`, and not once more: a second
        dialog must stay for the test to see. The dialog ignores a click within
        a double-click interval of its showing (views'
        InputEventActivationProtector), which a busy machine shows late."""
        self.browser.wait_view('MdTextButton', Text=text)
        for _ in range(10):
            time.sleep(1)
            if is_answered():
                return
            for button in self.dialog_buttons(text)[:1]:
                self.browser.click_view(button)
        wait_for(is_answered, what=f'the answer to "{text}"')

    def install(self, path='/add-on.xpi', gecko_id=GECKO_ID):
        """In a tab of its own: a second download in one tab asks the user."""
        page = self.browser.new_tab(f'{AMO}/empty')
        self.wait_loaded(page, f'{AMO}/empty')
        page.eval(f"location.href = '{path}'")
        self.browser.accept_install_prompt()
        wait_for(lambda: self.is_installed(gecko_id), what='the add-on')
        self.browser.close_target(page)

    def remove(self, gecko_id=GECKO_ID):
        """As the user removes it on chrome://extensions."""
        page = self.browser.new_tab('chrome://extensions')
        try:
            wait_for(lambda: page.eval('!!chrome.management'), what='chrome://extensions')
            page.eval(f"void chrome.management.uninstall('{gecko_extension_id(gecko_id)}')")
            self.answer_dialog('Remove', lambda: not self.lists(page, gecko_id))
        finally:
            self.browser.close_target(page)

    def is_installed(self, gecko_id=GECKO_ID):
        page = self.browser.new_tab('chrome://extensions')
        try:
            wait_for(lambda: page.eval('!!chrome.developerPrivate'), what='chrome://extensions')
            return self.lists(page, gecko_id)
        finally:
            self.browser.close_target(page)

    def lists(self, page, gecko_id):
        """Whether `page`, chrome://extensions, has the add-on."""
        return page.eval(f"""chrome.developerPrivate.getExtensionsInfo({{includeDisabled: true}})
            .then(all => all.some(e => e.id === '{gecko_extension_id(gecko_id)}'))""", gesture=False)


class AmoButtonTest(AmoTest):
    def wait_button(self, page, text):
        wait_for(lambda: page.eval('button.textContent', gesture=False) == text, what=f'"{text}"')

    def events(self, page):
        return page.eval('events.splice(0)', gesture=False)

    def test_install_and_remove(self):
        page = self.open(f'{AMO}/button')
        self.wait_button(page, 'Add to Firefox')
        page.eval('button.click()')
        self.browser.accept_install_prompt()
        self.wait_button(page, 'Remove')
        self.assertEqual(self.events(page),
                         [['onInstallCancelled'], ['onInstalled', GECKO_ID, False]])

        page.eval('button.click()')
        self.answer_dialog('Cancel', lambda: page.eval('results.length', gesture=False) == 1)
        self.assertEqual(self.events(page), [['onOperationCancelled', GECKO_ID, False]])
        self.assertTrue(self.is_installed())
        self.load(page, f'{AMO}/button')
        self.wait_button(page, 'Remove')

        page.eval('button.click()')
        self.answer_dialog('Remove', lambda: page.eval('results', gesture=False) == [True])
        self.wait_button(page, 'Add to Firefox')
        self.assertEqual(self.events(page), [['onUninstalled', GECKO_ID, False]])
        self.assertFalse(self.is_installed())

    def test_hears_of_asked_add_ons_only(self):
        page = self.open(f'{AMO}/button')
        self.wait_button(page, 'Add to Firefox')
        self.install('/second.xpi', SECOND_GECKO_ID)
        self.remove(SECOND_GECKO_ID)
        self.install()
        self.remove()
        self.wait_button(page, 'Add to Firefox')
        self.assertEqual(self.events(page), [['onInstalled', GECKO_ID, False],
                                             ['onUninstalled', GECKO_ID, False]])


class AmoHostilePageTest(AmoTest):
    def test_only_the_sites_top_frame(self):
        self.assertTrue(self.open(f'{AMO}/empty').eval(HAS_MANAGER))
        for url in OTHER_URLS:
            with self.subTest(url):
                self.assertFalse(self.open(url).eval(HAS_MANAGER))
        with self.subTest('a subframe of the site'):
            page = self.open(f'{AMO}/framed-amo')
            self.assertEqual(page.eval(f'[{HAS_MANAGER}, '
                                       "'mozAddonManager' in frames[0].navigator]"), [True, False])
        with self.subTest('the site in a frame of another'):
            page = self.open(f'https://{OTHER_HOST}/framed-amo')
            self.assertFalse(page.eval(HAS_MANAGER))
            target = next(t for t in self.browser.targets()
                          if t['type'] == 'iframe' and t['url'] == f'{AMO}/empty')
            self.assertFalse(Page(target).eval(HAS_MANAGER))
        with self.subTest('a private window'):
            page = head.open_private_window(self)
            self.load(page, f'{AMO}/empty')
            self.assertFalse(page.eval(HAS_MANAGER))
            self.browser.close_target(page)

    def test_removal_needs_a_click_and_an_add_on(self):
        self.install()
        self.addCleanup(self.remove)
        page = self.open(f'{AMO}/empty')
        self.assertEqual(sorted(page.eval(
            f"navigator.mozAddonManager.getAddonByID('{GECKO_ID}').then(Object.keys)")),
            ['canUninstall', 'id', 'isActive', 'isEnabled', 'type', 'uninstall'])
        self.load(page, f'{AMO}/empty')  # without a click yet
        self.assertFalse(page.eval(UNINSTALL, gesture=False))
        self.assertEqual(self.dialog_buttons(), [])
        # Only Firefox's IDs: the first is the same add-on's here.
        for other in (gecko_extension_id(GECKO_ID), 'none@oganesson.test', '', '*', 'undefined'):
            self.assertIsNone(
                page.eval(f"navigator.mozAddonManager.getAddonByID('{other}')"), other)
        self.assertTrue(self.is_installed())

    def test_one_question_for_a_click(self):
        self.install()
        self.addCleanup(self.remove)
        page = self.open(f'{AMO}/empty')
        # A page that asks twice at once, and again after each answer.
        page.eval(f"""window.answers = [];
            const ask = name => {UNINSTALL}.then(answer => answers.push([name, answer]));
            ask('first').then(() => ask('again'));
            void ask('second')""")
        self.browser.wait_view('MdTextButton', Text='Remove')
        wait_for(lambda: page.eval('answers', gesture=False) == [['second', False]],
                 what='the second answer')
        self.assertEqual(len(self.dialog_buttons()), 1)
        self.answer_dialog('Cancel', lambda: ['first', False] in page.eval('answers', gesture=False))
        wait_for(lambda: page.eval('answers', gesture=False)
                 == [['second', False], ['first', False], ['again', False]], what='the answers')
        self.assertEqual(self.dialog_buttons(), [])
        self.assertTrue(self.is_installed())

    def test_question_goes_with_the_page(self):
        self.install()
        self.addCleanup(self.remove)
        page = self.open(f'{AMO}/empty')
        # The site's own next page too: the back-forward cache must not keep
        # the page that asked, and its dialog.
        for url in (f'{AMO}/button', f'https://{OTHER_HOST}/empty'):
            with self.subTest(url):
                self.load(page, f'{AMO}/empty')
                page.eval(f'void {UNINSTALL}')
                self.browser.wait_view('MdTextButton', Text='Remove')
                self.load(page, url)
                wait_for(lambda: not self.dialog_buttons(), what='the dialog to close')
        self.assertTrue(self.is_installed())


class AmoCompromisedRendererTest(AmoTest):
    """The browser decides who may ask, not the renderer: with Mojo's JavaScript
    bindings any page can try to reach the interface, as a compromised
    renderer can."""

    extra_args = MOJO_JS

    def test_browser_refuses_other_pages(self):
        self.assertFalse(self.open(f'{AMO}/empty').eval(REFUSED))
        for url in OTHER_URLS:
            with self.subTest(url):
                self.assertTrue(self.open(url).eval(REFUSED))
        with self.subTest('a subframe of the site'):
            page = self.open(f'{AMO}/framed-amo')
            self.assertTrue(page.eval(f'frames[0].eval({json.dumps(REFUSED)})'))
        with self.subTest('the site in a frame of another'):
            self.open(f'https://{OTHER_HOST}/framed-amo')
            target = next(t for t in self.browser.targets()
                          if t['type'] == 'iframe' and t['url'] == f'{AMO}/empty')
            self.assertTrue(Page(target).eval(REFUSED))
        with self.subTest('a private window'):
            page = head.open_private_window(self)
            self.load(page, f'{AMO}/empty')
            self.assertTrue(page.eval(REFUSED))
            self.browser.close_target(page)


class AmoPlainHttpTest(BrowserTest):
    """http://addons.mozilla.org:443 differs from the site's origin in the
    scheme alone. A browser of its own: the port speaks HTTPS in the others."""

    @classmethod
    def setUpClass(cls):
        cls.server = Server({'/empty': (200, HTML, b'<!DOCTYPE html><p>page</p>')})
        cls.addClassCleanup(cls.server.stop)
        cls.browser_args = (f'--host-resolver-rules=MAP {AMO_HOST} 127.0.0.1:{cls.server.port}',
                            *MOJO_JS)
        super().setUpClass()

    def test_plain_http(self):
        page = self.browser.new_tab(f'http://{AMO_HOST}:443/empty')
        page.wait_loaded('the page')
        self.assertEqual(page.eval('origin'), f'http://{AMO_HOST}:443')
        self.assertFalse(page.eval(HAS_MANAGER))
        self.assertTrue(page.eval(REFUSED))


if __name__ == '__main__':
    unittest.main()
