"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_sandbox_csp.js.

Firefox's test runs its scripts in the sandboxed page from outside; DevTools,
which the harness uses, is not bound by the page's CSP, so for test_sandbox_csp
the page's own script runs them. The port leaves out:
- the default sandbox CSP's text, which is Chromium's own, and the web page in
  a sandboxed page's frame, which that CSP blocks;
- `chrome`, which web pages have in Chromium: it checks `browser` alone;
- the remote script, and `data:` in Manifest Version 2, which Chromium takes
  out of that version's sandbox CSP;
- the four tests of an add-on's page in a sandboxed page's frame: the harness
  puts its `browser` with the test API in each of the add-on's pages."""

from extension_test_utils import FirefoxTest
from harness import wait_for

SANDBOX_CSP = "sandbox allow-scripts; script-src 'self'"

SANDBOX_JS = '''
window.violations = [];
document.addEventListener("securitypolicyviolation", e => {
  window.violations.push(e.violatedDirective);
});
window.injections = {
  eval() {
    try {
      return window.eval("true");
    } catch (e) {
      return false;
    }
  },
  inline() {
    const script = document.createElement("script");
    script.textContent = "window.testInlineScript = true;";
    document.body.append(script);
    return window.testInlineScript ?? false;
  },
  data() {
    return new Promise(resolve => {
      const script = document.createElement("script");
      script.src =
        "data:text/javascript;base64," +
        window.btoa("window.testDataURLScript = true;");
      script.onload = () => {
        resolve(window.testDataURLScript ?? false);
      };
      script.onerror = () => resolve(false);
      document.body.append(script);
    });
  },
};
window.onload = async () => {
  window.result = await window.injections[document.title]();
};
'''


def sandbox_manifest(manifest_version, pages, csp=None):
    manifest = {'manifest_version': manifest_version, 'sandbox': {'pages': pages}}
    if csp and manifest_version == 2:
        manifest['sandbox']['content_security_policy'] = csp
    elif csp:
        manifest['content_security_policy'] = {'sandbox': csp}
    return manifest


class SandboxCspTest(FirefoxTest):
    routes = {
        '/return_origin_header': lambda headers: (
            200, {'Content-Type': 'text/plain', 'Access-Control-Allow-Origin': '*'},
            headers.get('Origin', '').encode()),
    }

    def open_page(self, extension, path):
        return self.open_tab(f'chrome-extension://{extension.id}/{path}')

    def test_02_sandbox_null_origin(self):
        for manifest_version in (2, 3):
            extension = self.load_extension(
                # The harness puts the test API in .html files.
                manifest=sandbox_manifest(manifest_version, ['sandbox.xhtml']),
                files={
                    'sandbox.xhtml': '<html xmlns="http://www.w3.org/1999/xhtml">'
                                     '<head><title>x</title></head><body/></html>',
                })
            extension.startup()
            content_page = self.open_page(extension, 'sandbox.xhtml')

            self.assertEqual(content_page.eval('typeof browser'), 'undefined',
                             'Check that extension API is not exposed')
            self.assertEqual(content_page.eval('window.origin'), 'null', 'Check window origin')
            url = self.server.url('/return_origin_header', host='localhost')
            self.assertEqual(
                content_page.eval(f'fetch("{url}").then(response => response.text())'), 'null',
                'Check origin request header')

            self.browser.close_target(content_page)
            extension.unload()

    def check_injection(self, name, csp, allowed, violated_directive):
        for manifest_version in (3,) if 'data:' in csp else (2, 3):
            extension = self.load_extension(
                manifest=sandbox_manifest(manifest_version, ['sandbox.html'], csp),
                files={
                    'sandbox.html': f'<!DOCTYPE html><title>{name}</title>'
                                    '<body><script src="sandbox.js"></script>',
                    'sandbox.js': SANDBOX_JS,
                })
            extension.startup()
            content_page = self.open_page(extension, 'sandbox.html')

            result = wait_for(lambda: content_page.eval('JSON.stringify(window.result)'),
                              what="the script's result")
            self.assertEqual(result, 'true' if allowed else 'false',
                             f'{name} in Manifest Version {manifest_version} with {csp}')
            if not allowed:
                wait_for(lambda: content_page.eval('window.violations.length'), what='a violation')
                self.assertEqual(content_page.eval('window.violations[0]'), violated_directive,
                                 'violation in correct directive')

            self.browser.close_target(content_page)
            extension.unload()

    def test_03_sandbox_csp(self):
        for name, source, violated_directive in (
                ('eval', "'unsafe-eval'", 'script-src'),
                ('inline', "'unsafe-inline'", 'script-src-elem'),
                ('data', 'data:', 'script-src-elem')):
            self.check_injection(name, f'{SANDBOX_CSP} {source};', True, None)
            self.check_injection(name, SANDBOX_CSP, False, violated_directive)

    def test_08_sandbox_pages(self):
        for pages, page01, page02 in (
                ([], False, False),
                (['page01.html'], True, False),
                (['/page01.html'], True, False),
                (['/page01.html', '/page02.html'], True, True),
                (['/page*.html'], True, True),
                (['*'], True, True),
                (['/page??.html'], False, False)):
            for manifest_version in (2, 3):
                extension = self.load_extension(
                    manifest=sandbox_manifest(manifest_version, pages),
                    files={
                        'page01.html': '<!DOCTYPE html><title>01</title>',
                        'page02.html': '<!DOCTYPE html><title>02</title>',
                    })
                extension.startup()
                for path, sandboxed in (('page01.html', page01),
                                        ('page02.html?test=param#testHash', page02)):
                    content_page = self.open_page(extension, path)
                    self.assertEqual(content_page.eval('window.origin') == 'null', sandboxed,
                                     f'{path} is sandboxed with {pages}')
                    self.browser.close_target(content_page)
                extension.unload()
