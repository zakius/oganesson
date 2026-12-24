"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_web_accessible_resources_matches.js.

The page loads the elements and frames itself (head_webAccessible.py), and a
frame counts as loaded when the add-on's page in it runs.

What differs from Firefox's test:

- Chromium takes only match patterns with the path "/*". An add-on that has
  another one loads, with a warning, and the pages of that pattern can't load the
  resource (webextensions/README.md in dubna). So the tests that load a
  resource use patterns for the whole host.
- Left out: a sandboxed frame of http://example.com/ can't load a resource whose
  matches has that host alone. Chromium goes by the origin that made the frame,
  so it can.
- The error for an entry without matches and extension_ids is Chromium's.
"""

from extension_test_utils import JS, FirefoxTest
from firefox.head_webAccessible import (FRAME_FILES, FRAME_PAGE, IMAGE, PAGE, fetch, load_element,
                                        load_frame)


class WebAccessibleResourcesMatchesTest(FirefoxTest):
    hosts = ('example.com', 'example.org')
    routes = {'/data/': PAGE}

    def load(self, resources, files=None, **manifest):
        return self.load_extension(
            manifest={'manifest_version': 3, 'web_accessible_resources': resources, **manifest},
            files=files)

    def check_loads(self, resources, message):
        extension = self.load(resources)
        extension.startup()
        self.check(True, message)
        warnings = self.browser.install_warnings(extension.id)
        extension.unload()
        return warnings

    def test_01_web_accessible_resources_matching(self):
        entry = {'resources': ['/accessible.html']}
        with self.assertRaisesRegex(RuntimeError, 'web_accessible_resources'):
            self.load([entry]).startup()

        path = {'matches': ['http://example.com/data/*']}
        ids = {'extension_ids': ['foo@mochitest']}
        for more, message in [
            (path, 'web_accessible_resources with matches loads'),
            (ids, 'web_accessible_resources with extensions loads'),
            ({**path, **ids}, 'web_accessible_resources with matches and extensions loads'),
            ({'extension_ids': []}, 'web_accessible_resources with empty extensions loads'),
            ({**path, 'extension_ids': []},
             'web_accessible_resources with matches and empty extensions loads'),
        ]:
            warnings = self.check_loads([{**entry, **more}], message)
            self.is_(['http://example.com/data/*' in warning for warning in warnings],
                     [True] if 'matches' in more else [],
                     f'{message}: the pattern with a path has a warning')

    def test_02_web_accessible_resources(self):
        extension = self.load([
            {
                'resources': ['/accessible.html', '/frame.js', '/script.js'],
                'matches': ['http://example.com/*'],
            },
            {'resources': ['/image.png'], 'matches': ['<all_urls>']},
        ], files={
            'accessible.html': FRAME_PAGE,
            'inaccessible.html': FRAME_PAGE,
            'image.png': IMAGE,
            'script.js': '// empty script',
            **FRAME_FILES,
        })
        extension.startup()
        base = f'chrome-extension://{extension.id}'

        # Only the image is loadable in example.org.
        for host, can_load in [('example.com', True), ('example.org', False)]:
            page = self.open_tab(f'http://{host}/data/')
            for path in ('accessible.html', 'inaccessible.html'):
                self.is_(load_frame(page, f'{base}/{path}') is not None,
                         can_load and path == 'accessible.html',
                         f'resource loaded {path} in {host}')
            self.is_(load_element(page, 'img', f'{base}/image.png'), True,
                     f'resource loaded image.png in {host}')
            self.is_(load_element(page, 'script', f'{base}/script.js'), can_load,
                     f'resource loaded script.js in {host}')
            self.browser.close_target(page)

        extension.unload()

    def test_03_web_accessible_resources_extensions(self):
        page_files = {
            'page.js': JS(r'''async function pageScript() {
  function test_element_src(data) {
    return new Promise(resolve => {
      let elem = document.createElement(data.elem);
      let elemContext =
        data.content_context && elem.wrappedJSObject
          ? elem.wrappedJSObject
          : elem;
      elemContext.setAttribute("src", data.url);
      elem.addEventListener(
        "load",
        () => {
          browser.test.log(`got load event for ${data.url}`);
          resolve(true);
        },
        { once: true }
      );
      elem.addEventListener(
        "error",
        () => {
          browser.test.log(`got error event for ${data.url}`);
          resolve(false);
        },
        { once: true }
      );
      document.body.appendChild(elem);
    });
  }
  browser.test.onMessage.addListener(async msg => {
    browser.test.log(`testing ${JSON.stringify(msg)}`);
    let loaded = await test_element_src(msg);
    browser.test.assertEq(loaded, msg.shouldLoad, `${msg.name} loaded`);
    browser.test.sendMessage("web-accessible-resources");
  });
  browser.test.sendMessage("page-loaded");
}'''),
            'page.html': '<html><head><meta charset="utf-8">'
                         '<script src="page.js"></script></head><body></body></html>',
        }
        other = self.load_extension(
            manifest={'browser_specific_settings': {'gecko': {'id': 'other@mochitest'}}},
            files=page_files)
        extension = self.load(
            [{'resources': ['/image.png'], 'extension_ids': ['other@mochitest']}],
            browser_specific_settings={'gecko': {'id': 'this@mochitest'}},
            files={'image.png': IMAGE, 'inaccessible.png': IMAGE, **page_files})

        extension.startup()
        base = f'chrome-extension://{extension.id}'
        other.startup()

        page = self.open_tab(f'chrome-extension://{other.id}/page.html')
        other.await_message('page-loaded')
        for name, path, should_load in [
            ('accessible resource', 'image.png', True),
            ('inaccessible resource', 'inaccessible.png', False),
        ]:
            other.send_message({
                'name': name, 'elem': 'img', 'url': f'{base}/{path}', 'shouldLoad': should_load})
            other.await_message('web-accessible-resources')
        self.browser.close_target(page)

        # test that the extension may load it's own web accessible resource
        page = self.open_tab(f'{base}/page.html')
        extension.await_message('page-loaded')
        extension.send_message({
            'name': 'accessible resource', 'elem': 'img', 'url': f'{base}/image.png',
            'shouldLoad': True})
        extension.await_message('web-accessible-resources')
        self.browser.close_target(page)

        extension.unload()
        other.unload()

    # test that a web page not in matches cannot load the resource
    def test_04_web_accessible_resources_inaccessible(self):
        extension = self.load(
            [{'resources': ['/image.png'], 'extension_ids': ['some_other_ext@mochitest']}],
            browser_specific_settings={'gecko': {'id': 'web@mochitest'}},
            host_permissions=['*://example.com/*'], granted_host_permissions=True,
            files={'image.png': IMAGE})
        extension.startup()

        page = self.open_tab('http://example.com/data/')
        self.is_(load_element(page, 'img', f'chrome-extension://{extension.id}/image.png'), False,
                 'cannot access resource')
        self.browser.close_target(page)
        extension.unload()

    def test_05_web_accessible_resources_empty_extension_ids(self):
        extension = self.load(
            [{'resources': ['/file.txt'], 'matches': ['http://example.com/*'],
              'extension_ids': []}],
            files={'file.txt': 'some content'})
        second_extension = self.load_extension(files={'page.html': ''})
        extension.startup()
        second_extension.startup()
        url = f'chrome-extension://{extension.id}/file.txt'

        page = self.open_tab('http://example.com/data/')
        self.is_(fetch(page, url), 'some content', "expected access to the extension's resource")
        self.browser.close_target(page)

        page = self.open_tab(f'chrome-extension://{second_extension.id}/page.html')
        self.is_(fetch(page, url), None,
                 'other extension should not be able to fetch when extension_ids is empty')
        self.browser.close_target(page)

        extension.unload()
        second_extension.unload()

    def test_06_web_accessible_resources_empty(self):
        for resources, message in [
            ([], 'empty web_accessible_resources loads'),
            ([{'resources': [], 'matches': ['*://*/*']}],
             'empty web_accessible_resources[0].resources loads'),
            ([{'resources': [], 'matches': [], 'extension_ids': []}],
             'empty resources, matches & extension_ids loads'),
        ]:
            self.is_(self.check_loads(resources, message), [], f'{message} without a warning')

    def test_07_web_accessible_resources_empty_matches(self):
        extension = self.load([{'resources': ['file.txt'], 'matches': []}],
                              files={'file.txt': 'some content'})
        extension.startup()

        page = self.open_tab('http://example.com/data/')
        self.is_(fetch(page, f'chrome-extension://{extension.id}/file.txt'), None,
                 'empty matches[] = not web-accessible')
        self.browser.close_target(page)
        extension.unload()

    def test_08_web_accessible_resources_from_null_principal(self):
        extension = self.load([
            {'resources': ['/matches_all_urls.txt'], 'matches': ['<all_urls>']},
            {'resources': ['/matches_http(s).txt'], 'matches': ['*://*/*']},
            {'resources': ['/restricted_path.txt'], 'matches': ['*://*/*-*']},
        ], files={
            'matches_all_urls.txt': 'some content',
            'matches_http(s).txt': 'some content',
            'restricted_path.txt': 'restricted content',
        })
        extension.startup()

        page = self.open_tab('http://example.com/data/')
        for path, loads in [
            ('matches_all_urls.txt', True),
            ('matches_http(s).txt', True),
            ('restricted_path.txt', False),
        ]:
            loaded = page.eval('''(url => new Promise(resolve => {
              const iframe = document.createElement("iframe");
              iframe.setAttribute("sandbox", "allow-scripts");
              iframe.srcdoc = `<script>fetch("${url}").then(()=>parent.postMessage(true,"*")).catch(()=>parent.postMessage(false,"*"))</script>`;
              addEventListener("message", e => resolve(e.data), { once: true });
              document.body.appendChild(iframe);
            }))''' + f'("chrome-extension://{extension.id}/{path}")')
            self.is_(loaded, loads, f'sandboxed iframe loads {path}')

        self.browser.close_target(page)
        extension.unload()

    def test_09_web_accessible_resources_from_file_principal(self):
        extension = self.load([
            {'resources': ['/matches_all_urls.txt'], 'matches': ['<all_urls>']},
            {'resources': ['/matches_file.txt'], 'matches': ['file://*/*']},
            {'resources': ['/matches_http(s).txt'], 'matches': ['*://*/*']},
        ], files={
            'matches_all_urls.txt': 'some content',
            'matches_file.txt': 'some content',
            'matches_http(s).txt': 'some content',
        })
        extension.startup()

        dummy = self.browser.root / 'dummy_page.html'
        dummy.write_text('<!DOCTYPE html><html></html>')
        page = self.open_tab(dummy.as_uri())
        base = f'chrome-extension://{extension.id}'
        self.is_(fetch(page, f'{base}/matches_all_urls.txt'), 'some content',
                 'file:-origin can fetch resource for <all_urls>')
        self.is_(fetch(page, f'{base}/matches_file.txt'), 'some content',
                 'file:-origin can fetch resource for file://*/*')
        self.is_(fetch(page, f'{base}/matches_http(s).txt'), None,
                 'file:-origin cannot fetch resource for *://*/*')

        self.browser.close_target(page)
        extension.unload()

    def test_10_web_accessible_resources_unknown_property(self):
        warnings = self.check_loads([{'resources': [], 'matches': [], 'idk': None}],
                                    'an entry with an unknown property loads')
        self.is_(warnings, [
            'Reading manifest: Warning processing web_accessible_resources.0.idk: '
            'An unexpected property was found in the WebExtension manifest.',
        ], 'the unknown property has a warning')
