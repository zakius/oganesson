"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_cors_mozextension.js.

The page's code is Firefox's. The port leaves out the scripts with
crossorigin="use-credentials", which `Access-Control-Allow-Origin: *`, the
header Chromium gives an add-on's files, doesn't allow, and those with an
integrity hash."""

import json

from extension_test_utils import FirefoxTest

LOAD_SCRIPT = '''((src, crossOrigin) => {
  const scriptElem = document.createElement("script");
  scriptElem.src = src;
  if (crossOrigin) {
    scriptElem.crossOrigin = crossOrigin;
  }
  return new Promise(resolve => {
    window.status = "initial";
    scriptElem.onload = () => resolve(["load", window.status]);
    scriptElem.onerror = () => resolve(["error", window.status]);
    document.head.append(scriptElem);
  });
})(%s, %s)'''


class CorsMozextensionTest(FirefoxTest):
    hosts = ('example.com', 'x.example.com')
    routes = {'/dummy': (200, {'Content-Type': 'text/html'}, b'dummy')}

    def test_01_load_moz_extension_with_and_without_cors(self):
        extension = self.load_extension(
            manifest={
                'web_accessible_resources': ['ok.js'],
            },
            files={
                'ok.js': "window.status = 'loaded';",
                'deny.js': "window.status = 'unexpected load'",
            })
        extension.startup()
        base_url = f'chrome-extension://{extension.id}'
        for name in ('ok.js', 'deny.js'):
            self.routes[f'/redir/{name}'] = (302, {
                'Access-Control-Allow-Origin': 'http://example.com',
                'Access-Control-Allow-Credentials': 'true',
                'Location': f'{base_url}/{name}',
            }, b'')
        same_origin = 'http://example.com/redir'
        cross_origin = 'http://x.example.com/redir'

        content_page = self.open_tab('http://example.com/dummy')
        for url, cors, expect_load, description in (
                (f'{base_url}/ok.js', None, True, 'web-accessible script, plain load'),
                (f'{base_url}/ok.js', 'anonymous', True, 'web-accessible script, cors'),
                (f'{same_origin}/ok.js', None, True,
                 'same-origin redirect to web-accessible script, plain load'),
                (f'{same_origin}/ok.js', 'anonymous', True,
                 'same-origin redirect to web-accessible script, cors'),
                (f'{cross_origin}/ok.js', None, True,
                 'cross-origin redirect to web-accessible script, plain load'),
                (f'{cross_origin}/ok.js', 'anonymous', True,
                 'cross-origin redirect to web-accessible script, cors'),
                (f'{base_url}/deny.js', None, False, 'non-accessible script, plain load'),
                (f'{base_url}/deny.js', 'anonymous', False, 'non-accessible script, cors'),
                (f'{same_origin}/deny.js', 'anonymous', False,
                 'same-origin redirect to non-accessible script, cors'),
                (f'{cross_origin}/deny.js', 'anonymous', False,
                 'cross-origin redirect to non-accessible script, cors')):
            result = content_page.eval(LOAD_SCRIPT % (json.dumps(url), json.dumps(cors)))
            self.assertEqual(result, ['load', 'loaded'] if expect_load else ['error', 'initial'],
                             description)

        self.browser.close_target(content_page)
        extension.unload()
