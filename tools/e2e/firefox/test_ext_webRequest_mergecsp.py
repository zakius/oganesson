"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_webRequest_mergecsp.js.

The add-on's code is Firefox's, as it is.

Left out: cspJSON, Gecko's list of a document's policies.

A difference kept on purpose: when one add-on sets a policy and another removes
the page's, the first add-on's stays. In Firefox it depends on the order of the
add-ons, and Firefox's case, in which the later one removes both, loads
everything."""

from extension_test_utils import JS, FirefoxTest

SCRIPT = {'Content-Type': 'text/javascript'}
IMAGE = (200, {'Content-Type': 'image/svg+xml'},
         b'<svg xmlns="http://www.w3.org/2000/svg" width="8" height="8"/>')
SITE = {'csp': None}


def page(headers):
    """The page, with the site's policy of the case that runs."""
    csp = {'Content-Security-Policy': SITE['csp']} if SITE['csp'] else {}
    return 200, {'Content-Type': 'text/html', 'Cache-Control': 'no-store', **csp}, b'''<!DOCTYPE html>
  <link rel="icon" href="data:,">
  <body>
  <script id="script1" src="/data/file_script_good.js"></script>
  <script id="script3" src="//example.com/data/file_script_bad.js"></script>
  <img id="img1" src='/data/file_image_good.svg'>
  <img id="img3" src='//example.com/data/file_image_good.svg'>
'''


BACKGROUND = JS(r'''function background() {
    let csp_value = undefined;
    browser.test.onMessage.addListener(function (msg) {
      csp_value = msg;
      browser.test.sendMessage("csp-set");
    });
    browser.webRequest.onHeadersReceived.addListener(
      e => {
        browser.test.log(`onHeadersReceived ${e.requestId} ${e.url}`);
        if (csp_value === undefined) {
          browser.test.assertTrue(false, "extension called before CSP was set");
        }
        if (csp_value !== null) {
          e.responseHeaders = e.responseHeaders.filter(
            i => i.name.toLowerCase() != "content-security-policy"
          );
          if (csp_value !== "") {
            e.responseHeaders.push({
              name: "Content-Security-Policy",
              value: csp_value,
            });
          }
        }
        return { responseHeaders: e.responseHeaders };
      },
      { urls: ["*://example.net/*"] },
      ["blocking", "responseHeaders"]
    );
  }''')
MV2 = {'permissions': ['webRequest', 'webRequestBlocking', '*://example.net/*']}
MV3 = {
    'manifest_version': 3,
    'permissions': ['webRequest', 'webRequestBlocking'],
    'host_permissions': ['*://example.net/*'],
    'granted_host_permissions': True,
}


class WebRequestMergeCspTest(FirefoxTest):
    hosts = ('example.net', 'example.com')
    routes = {
        '/': page,
        '/data/file_script_good.js': (200, SCRIPT, b'window.good = true;'),
        '/data/file_script_bad.js': (200, SCRIPT, b'window.bad = true;'),
        '/data/file_image_good.svg': IMAGE,
    }

    def check_cases(self, cases, manifests=(MV2, MV2)):
        """test_csp() for each case, with an add-on of each manifest: the site's policy, the first and the second
        add-on's ('' removes the page's, None leaves it), and whether the first
        party's image, the third party's, and each one's script load."""
        extensions = [self.load_extension(manifest=manifest, background=BACKGROUND)
                      for manifest in manifests]
        for extension in extensions:
            extension.startup()
        for site_csp, *csps, expected in cases:
            with self.subTest(site=site_csp, add_ons=csps):
                SITE['csp'] = site_csp
                for extension, csp in zip(extensions, csps):
                    extension.send_message(csp)
                    extension.await_message('csp-set')
                content_page = self.open_tab('http://example.net/')
                results = content_page.eval('''(() => {
                    const loaded = id => {
                        const image = document.getElementById(id);
                        return image.complete && image.naturalWidth > 0;
                    };
                    return [loaded('img1'), loaded('img3'), !!window.good, !!window.bad];
                })()''')
                self.browser.close_target(content_page)
                self.assertEqual(results, expected)
        for extension in extensions:
            extension.unload()

    def test_01_webRequest_mergecsp(self):
        cases = [
            ('default-src *', "script-src 'none'", None, [True, True, False, False]),
            (None, "script-src 'none'", None, [True, True, False, False]),
            ('default-src *', "script-src 'none'", "img-src 'none'", [False] * 4),
            (None, "script-src 'none'", "img-src 'none'", [False] * 4),
            ('default-src *', 'img-src example.com', 'img-src example.org',
             [False, False, True, True]),
        ]
        for manifests in ((MV2, MV2), (MV3, MV3), (MV3, MV2), (MV2, MV3)):
            with self.subTest(versions=[manifest.get('manifest_version', 2) for manifest in manifests]):
                self.check_cases(cases, manifests)

    def test_02_remove_and_replace_csp_mv2(self):
        self.check_cases([
            # CSP removed, CSP added.
            ("img-src 'self'", '', 'img-src example.com', [False, True, True, True]),
            # CSP removed, CSP added.
            ("default-src 'none'", '', 'img-src example.com', [False, True, True, True]),
            # CSP replaced - regression test for bug 1635781.
            ("default-src 'none'", 'img-src example.com', None, [False, True, True, True]),
            # CSP unchanged, CSP replaced - regression test for bug 1635781.
            ("default-src 'none'", None, 'img-src example.com', [False, True, True, True]),
            # CSP replaced, CSP removed. Port: Firefox loads the first image too.
            ("default-src 'none'", 'img-src example.com', '', [False, True, True, True]),
        ])

    def test_03_remove_and_replace_csp_mv3(self):
        """A Manifest V3 add-on can't remove or replace the site's policy."""
        self.check_cases([
            ("img-src 'self'", '', 'img-src example.com', [False, False, True, True]),
            ("default-src 'none'", '', 'img-src example.com', [False] * 4),
            ("default-src 'none'", 'img-src example.com', None, [False] * 4),
            ("default-src 'none'", 'img-src example.com', '', [False] * 4),
            # But it makes it stricter.
            ('default-src *', "default-src 'none'", None, [False] * 4),
        ], (MV3, MV3))
