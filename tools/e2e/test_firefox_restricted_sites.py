"""Mozilla's own sites, such as addons.mozilla.org, are out of a Firefox add-on's
reach, as in Firefox (dubna's extensions/common/firefox_restricted_sites.h),
whatever hosts it may access. Each test does the same on example.org, where the
add-on gets its way."""

import json
import unittest

from extension_test_utils import JS
from firefox.head_mochitest import MochitestTest
from harness import wait_for

NORMAL, RESTRICTED = 'example.org', 'addons.mozilla.org'


class FirefoxRestrictedSitesTest(MochitestTest):
    https_hosts = (NORMAL, RESTRICTED, f'{NORMAL}.', f'{RESTRICTED}.')
    routes = {
        '/page': (200, {'Content-Type': 'text/html'}, b'<!DOCTYPE html><title>page</title>'),
        '/data': (200, {'Content-Type': 'text/plain', 'Access-Control-Allow-Origin': 'null'},
                  b'data'),
        **{path: (200, {'Content-Type': 'text/plain', 'Access-Control-Allow-Origin': '*'}, b'data')
           for path in ('/seen', '/blocked')},
    }

    def test_restricted_sites(self):
        rule = {'id': 1, 'priority': 1, 'action': {'type': 'block'},
                'condition': {'urlFilter': '/blocked'}}
        extension = self.load_extension(
            manifest={
                'permissions': ['<all_urls>', 'tabs', 'webRequest', 'webRequestBlocking',
                                'declarativeNetRequest'],
                'content_scripts': [{'matches': ['<all_urls>'], 'js': ['content.js'],
                                     'run_at': 'document_start'}],
                'declarative_net_request': {'rule_resources': [
                    {'id': 'rules', 'enabled': True, 'path': 'rules.json'}]},
            },
            background=JS(r"""function() {
    const seen = [];
    browser.webRequest.onBeforeRequest.addListener(
      ({url}) => { seen.push(url); }, {urls: ["https://*/*"]}, ["blocking"]);
    const tasks = {
      seen: () => seen.splice(0),
      script: tabId => browser.tabs.executeScript(tabId, {code: "1 + 1"}).then(String, () => "refused"),
      css: tabId => browser.tabs.insertCSS(tabId, {code: "p {}"}).then(() => "done", () => "refused"),
      fetch: url => fetch(url).then(answer => answer.text(), () => "refused"),
    };
    browser.test.onMessage.addListener(async (task, ...args) => {
      browser.test.sendMessage(task, await tasks[task](...args));
    });
    browser.test.sendMessage("ready");
  }"""),
            files={'content.js': 'document.documentElement.dataset.addOn = "here";',
                   'rules.json': json.dumps([rule])})
        extension.startup()
        extension.await_message('ready')

        def run(task, *args):
            extension.send_message(task, *args)
            return extension.await_message(task)

        def results(host):
            run('seen')
            page = self.open_tab(f'https://{host}/page')
            self.addCleanup(self.browser.close_target, page)
            fetched = {path: page.eval(f'fetch("{url}").then(answer => answer.text(), () => "failed")')
                       for path, url in (
                           ('/seen', f'https://{host}/seen'),
                           ('/blocked', f'https://{host}/blocked'),
                           # A request to another site, from this one.
                           ('other', f'https://{NORMAL}/seen?from={host}'))}
            tab = extension_tab(page.eval('location.href'))
            return {
                'content script': page.eval('document.documentElement.dataset.addOn ?? null'),
                'executeScript': run('script', tab),
                'insertCSS': run('css', tab),
                # The add-on's own requests are its own to see.
                'fetch': run('fetch', f'https://{host}/data'),
                'fetch with a dot': run('fetch', f'https://{host}./data'),
                'page fetch': fetched,
                'seen': sorted({url.split('?')[0].rsplit('/', 1)[1] for url in run('seen')
                                if 'data' not in url and 'favicon' not in url}),
            }

        def extension_tab(url):
            background = self.browser.extension_background(extension.id)
            try:
                return background.eval(
                    f'browser.tabs.query({{url: {json.dumps(url)}}}).then(([tab]) => tab.id)')
            finally:
                background.close()

        self.assertEqual(results(NORMAL), {
            'content script': 'here',
            'executeScript': '2',
            'insertCSS': 'done',
            'fetch': 'data',
            'fetch with a dot': 'data',
            'page fetch': {'/seen': 'data', '/blocked': 'failed', 'other': 'data'},
            'seen': ['blocked', 'page', 'seen'],
        })
        self.assertEqual(results(RESTRICTED), {
            'content script': None,
            'executeScript': 'refused',
            'insertCSS': 'refused',
            'fetch': 'refused',
            'fetch with a dot': 'refused',
            'page fetch': {'/seen': 'data', '/blocked': 'data', 'other': 'data'},
            'seen': [],
        })

        # A link away from such a site: the add-on sees the page it opens.
        page = self.open_tab(f'https://{RESTRICTED}/page')
        run('seen')
        page.eval(f'''(() => {{
            const link = document.createElement("a");
            link.href = "https://{NORMAL}/page?left";
            document.body.append(link);
            link.click();
        }})()''')
        wait_for(lambda: page.eval('location.host') == NORMAL, what='the page behind the link')
        self.assertIn(f'https://{NORMAL}/page?left', run('seen'))
        self.browser.close_target(page)
        extension.unload()

    def test_chrome_extension(self):
        """Chromium's rule stays for a Chrome extension: only the Chrome Web
        Store is out of its reach."""
        folder = self.browser.root / 'chrome-extension'
        folder.mkdir()
        (folder / 'manifest.json').write_text(json.dumps({
            'manifest_version': 3, 'name': 'Chrome extension', 'version': '1',
            'content_scripts': [{'matches': ['<all_urls>'], 'js': ['content.js']}]}))
        (folder / 'content.js').write_text('document.documentElement.dataset.addOn = "here";')
        loaded = self.browser.pipe_call('Extensions.loadUnpacked', path=str(folder))['id']
        page = self.open_tab(f'https://{RESTRICTED}/page')
        self.assertEqual(wait_for(lambda: page.eval('document.documentElement.dataset.addOn'),
                                  what='the content script'), 'here')
        self.browser.close_target(page)
        self.browser.pipe_call('Extensions.uninstall', id=loaded)


if __name__ == '__main__':
    unittest.main()
