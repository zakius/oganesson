"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_dnr_domainType.js.

The add-on's code is Firefox's, as it is. createHttpServer() is the class's
server.

Firefox's test reads from Gecko's channel of each request whether it was
blocked, and by which add-on (http-on-stop-request). Here the server knows
whether the request came: nothing but the test's one add-on blocks any. The
page also sees its fetch() fail. Each answer has Cache-Control: no-store, so
that each load asks the server.
"""

import base64
import json
import urllib.parse

from extension_test_utils import JS, FirefoxTest
from firefox.head_dnr import CORS, FETCH_ERROR, content_fetch, get_dnr_rule

BASE_COM = 'http://example.com'
BASE_COM_SUB = 'http://sub.example.com'
BASE_COM_XHR = f'{BASE_COM}/xhr'
BASE_ORG = 'http://example.org'
HANDLERS = {
    '/': ('text/html', b'<!DOCTYPE html><html></html>'),
    '/xhr': ('text/json', b'{"success": true}'),
    # Small red image.
    '/image.png': ('image/png', base64.b64decode(
        'iVBORw0KGgoAAAANSUhEUgAAAAUAAAAFCAYAAACNbyblAAAAHElEQVQI12'
        'P4//8/w38GIAXDIBKE0DHxgljNBAAO9TXL0Y4OHwAAAABJRU5ErkJggg==')),
    '/script.js': ('text/javascript', b''),
}


class DnrDomainTypeTest(FirefoxTest):
    hosts = ('example.com', 'example.org', 'sub.example.com', 'sub.example.org')
    routes = {path: (200, {'Content-Type': content_type, 'Cache-Control': 'no-store', **CORS}, body)
              for path, (content_type, body) in HANDLERS.items()}

    def get_dnr_test_extension(self):
        return self.load_extension(
            background=JS('''function background() {
  browser.test.onMessage.addListener(async (msg, ...args) => {
    let result;
    let createRejectionHandler = apiName => err => {
      browser.test.fail(`Got unexpected error from ${apiName}: ${err}`);
    };
    switch (msg) {
      case "updateSessionRules": {
        await browser.declarativeNetRequest
          .updateSessionRules(args[0])
          .catch(createRejectionHandler("updateSessionRules"));
        break;
      }
      default:
        browser.test.fail(`Got unexpected test message: ${msg}`);
    }
    browser.test.sendMessage(`${msg}:done`, result);
  });
  browser.test.sendMessage("bg:ready");
}'''),
            manifest={'permissions': ['declarativeNetRequest']})

    def update_session_rules(self, extension, opts):
        extension.send_message('updateSessionRules', opts)
        extension.await_message('updateSessionRules:done')

    def test_01_request_domain_type_xhr(self):
        extension = self.get_dnr_test_extension()
        extension.startup()
        extension.await_message('bg:ready')

        def test_xhr(origin, url, expect_blocked=False):
            msg = f'XHR request {url} from {origin}'
            self.server.requests.clear()
            result = content_fetch(self, f'{origin}/', url)
            if expect_blocked:
                self.is_(result, {'error': FETCH_ERROR}, f'{msg} got rejected as expected')
            else:
                self.is_(result.get('status'), 200, f'{msg} expected to succeed')
            self.is_('/xhr' in self.server.requests, not expect_blocked,
                     f'Got the expected result for {msg}')

        # Sanity checks.
        # Trigger sanity check requests with no active DNR rules
        test_xhr(BASE_COM, BASE_COM_XHR, expect_blocked=False)
        test_xhr(BASE_ORG, BASE_COM_XHR, expect_blocked=False)
        test_xhr(BASE_COM_SUB, BASE_COM_XHR, expect_blocked=False)

        # Update DNR session rules to block firstParty XHR requests
        block_first_party_rule = get_dnr_rule(**{
            'id': 1,
            'action': {'type': 'block'},
            'condition': {
                'domainType': 'firstParty',
                'resourceTypes': ['xmlhttprequest'],
                'urlFilter': f'|{BASE_COM_XHR}',
            },
        })
        self.update_session_rules(extension, {'addRules': [block_first_party_rule]})
        test_xhr(BASE_COM, BASE_COM_XHR, expect_blocked=True)
        test_xhr(BASE_COM_SUB, BASE_COM_XHR, expect_blocked=True)
        test_xhr(BASE_ORG, BASE_COM_XHR, expect_blocked=False)

        # Update DNR session rules to block thirdParty XHR requests
        block_third_party_rule = get_dnr_rule(**{
            'id': 2,
            'action': {'type': 'block'},
            'condition': {
                'domainType': 'thirdParty',
                'resourceTypes': ['xmlhttprequest'],
                'urlFilter': f'|{BASE_COM_XHR}',
            },
        })
        self.update_session_rules(extension, {
            'addRules': [block_third_party_rule],
            'removeRuleIds': [block_first_party_rule['id']],
        })
        test_xhr(BASE_COM, BASE_COM_XHR, expect_blocked=False)
        test_xhr(BASE_COM_SUB, BASE_COM_XHR, expect_blocked=False)
        test_xhr(BASE_ORG, BASE_COM_XHR, expect_blocked=True)

        extension.unload()

    def test_02_request_domain_type_subresources(self):
        extension = self.get_dnr_test_extension()
        extension.startup()
        extension.await_message('bg:ready')

        # Test helper used to test subresource requests triggered by
        # img and script tags.
        def test_tag(tag_name, target_page, target_url, expect_blocked):
            self.server.requests.clear()
            target_page.eval(f'''new Promise(resolve => {{
                const el = document.createElement({json.dumps(tag_name)});
                el.src = {json.dumps(target_url)};
                el.onload = el.onerror = () => resolve();
                document.body.appendChild(el);
            }})''')
            self.is_(urllib.parse.urlparse(target_url).path in self.server.requests,
                     not expect_blocked, f'Got the expected result for {tag_name} {target_url}')

        def test_sub_resources_requests(page_url, test_cases):
            page = self.open_tab(f'{page_url}/')
            for test_case in test_cases:
                test_tag(test_case['tag'], page, test_case['url'], test_case['expectBlocked'])
            self.browser.close_target(page)

        # Sanity check
        test_sub_resources_requests(BASE_COM, [
            {'tag': 'img', 'url': f'{BASE_COM}/image.png', 'expectBlocked': False},
            {'tag': 'img', 'url': f'{BASE_COM_SUB}/image.png', 'expectBlocked': False},
            {'tag': 'img', 'url': f'{BASE_ORG}/image.png', 'expectBlocked': False},
            {'tag': 'script', 'url': f'{BASE_COM}/script.js', 'expectBlocked': False},
            {
                'tag': 'script',
                'url': f'{BASE_COM_SUB}/script.js',
                'expectBlocked': False,
            },
            {'tag': 'script', 'url': f'{BASE_ORG}/script.js', 'expectBlocked': False},
            {'tag': 'iframe', 'url': f'{BASE_COM}/', 'expectBlocked': False},
            {'tag': 'iframe', 'url': f'{BASE_COM_SUB}/', 'expectBlocked': False},
            {'tag': 'iframe', 'url': f'{BASE_ORG}/', 'expectBlocked': False},
        ])

        # Update DNR session rules to block first party image requests
        block_first_party_rule = get_dnr_rule(**{
            'id': 1,
            'action': {'type': 'block'},
            'condition': {
                'domainType': 'firstParty',
                'resourceTypes': ['image', 'script', 'sub_frame'],
            },
        })
        self.update_session_rules(extension, {'addRules': [block_first_party_rule]})
        test_sub_resources_requests(BASE_COM, [
            {'tag': 'img', 'url': f'{BASE_COM}/image.png', 'expectBlocked': True},
            {'tag': 'img', 'url': f'{BASE_COM_SUB}/image.png', 'expectBlocked': True},
            {'tag': 'img', 'url': f'{BASE_ORG}/image.png', 'expectBlocked': False},
            {'tag': 'script', 'url': f'{BASE_COM}/script.js', 'expectBlocked': True},
            {
                'tag': 'script',
                'url': f'{BASE_COM_SUB}/script.js',
                'expectBlocked': True,
            },
            {'tag': 'script', 'url': f'{BASE_ORG}/script.js', 'expectBlocked': False},
            {'tag': 'iframe', 'url': f'{BASE_COM}/', 'expectBlocked': True},
            {'tag': 'iframe', 'url': f'{BASE_COM_SUB}/', 'expectBlocked': True},
            {'tag': 'iframe', 'url': f'{BASE_ORG}/', 'expectBlocked': False},
        ])

        # Update DNR session rules to block third party image requests
        block_third_party_rule = get_dnr_rule(**{
            'id': 2,
            'action': {'type': 'block'},
            'condition': {
                'domainType': 'thirdParty',
                'resourceTypes': ['image', 'script', 'sub_frame'],
            },
        })
        self.update_session_rules(extension, {
            'addRules': [block_third_party_rule],
            'removeRuleIds': [block_first_party_rule['id']],
        })
        test_sub_resources_requests(BASE_COM, [
            {'tag': 'img', 'url': f'{BASE_COM}/image.png', 'expectBlocked': False},
            {'tag': 'img', 'url': f'{BASE_COM_SUB}/image.png', 'expectBlocked': False},
            {'tag': 'img', 'url': f'{BASE_ORG}/image.png', 'expectBlocked': True},
            {'tag': 'script', 'url': f'{BASE_COM}/script.js', 'expectBlocked': False},
            {
                'tag': 'script',
                'url': f'{BASE_COM_SUB}/script.js',
                'expectBlocked': False,
            },
            {'tag': 'script', 'url': f'{BASE_ORG}/script.js', 'expectBlocked': True},
            {'tag': 'iframe', 'url': f'{BASE_COM}/', 'expectBlocked': False},
            {'tag': 'iframe', 'url': f'{BASE_COM_SUB}/', 'expectBlocked': False},
            {'tag': 'iframe', 'url': f'{BASE_ORG}/', 'expectBlocked': True},
        ])

        extension.unload()
