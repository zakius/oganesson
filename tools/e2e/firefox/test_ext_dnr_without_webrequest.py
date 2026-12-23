"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_dnr_without_webrequest.js.

The add-ons' code is Firefox's but for one text: a refused fetch() has
Chromium's text, "Failed to fetch" (head_dnr.py). createHttpServer() is the
class's server (head_dnr.py). Firefox's /never_reached fails the test when it
is reached; here the test's end looks at the server's requests.

Left out of the last task: the message that Gecko logs for a redirect to a
file that isn't web-accessible ("may not load or link to").
"""

from extension_test_utils import JS, FirefoxTest
from firefox import head_dnr
from firefox.head_dnr import CORS, content_fetch


class DnrWithoutWebrequestTest(FirefoxTest):
    hosts = ('example.com', 'example.net', 'example.org', 'redir', 'dummy')
    routes = {
        # The extensions in this test have minimal permissions, so grant CORS to
        # allow them to read the response without host permissions.
        '/cors_202': (202, CORS, b'cors_response'),
        '/': (200, CORS, b'Dummy page'),
    }

    @classmethod
    def setUpClass(cls):
        cls.routes = {**cls.routes, '/preflight_count': cls.preflight_count}
        super().setUpClass()
        head_dnr.serve_every_method(cls.server)

    @classmethod
    def preflight_count(cls, headers):
        cors = {**CORS, 'Access-Control-Allow-Methods': 'NONSIMPLE'}
        if headers['Method'] == 'OPTIONS':
            cls.preflights += 1
            return 200, cors, b''
        # CORS Preflight considers 2xx to be successful. To rule out inadvertent
        # server opt-in to CORS, respond with a non-2xx response.
        return 418, cors, f'count={cls.preflights}'.encode()

    def setUp(self):
        super().setUp()
        type(self).preflights = 0

    def tearDown(self):
        super().tearDown()
        self.assertNotIn('/never_reached', self.server.requests)

    def check_can_fetch_from_other_extension(self):
        other_extension = self.load_extension(
            background=JS('''async function background() {
      let req = await fetch("http://example.com/cors_202", { method: "get" });
      browser.test.assertEq(202, req.status, "not blocked by other extension");
      browser.test.assertEq("cors_response", await req.text());
      browser.test.sendMessage("other_extension_done");
    }'''))
        other_extension.startup()
        other_extension.await_message('other_extension_done')
        other_extension.unload()

    def test_01_block_request_with_dnr(self):
        background = JS('''async function background() {
    await browser.declarativeNetRequest.updateSessionRules({
      addRules: [
        {
          id: 1,
          condition: { requestMethods: ["get"] },
          action: { type: "block" },
        },
        {
          id: 2,
          condition: { requestMethods: ["head"] },
          action: { type: "allow" },
        },
      ],
    });
    {
      // Request not matching DNR.
      let req = await fetch("http://example.com/cors_202", { method: "post" });
      browser.test.assertEq(202, req.status, "allowed without DNR rule");
      browser.test.assertEq("cors_response", await req.text());
    }
    {
      // Request with "allow" DNR action.
      let req = await fetch("http://example.com/cors_202", { method: "head" });
      browser.test.assertEq(202, req.status, "allowed by DNR rule");
      browser.test.assertEq("", await req.text(), "no response for HEAD");
    }

    // Request with "block" DNR action.
    await browser.test.assertRejects(
      fetch("http://example.com/never_reached", { method: "get" }),
      "Failed to fetch",
      "blocked by DNR rule"
    );

    browser.test.sendMessage("tested_dnr_block");
  }''')
        extension = self.load_extension(
            background=background,
            manifest={'manifest_version': 3, 'permissions': ['declarativeNetRequest']})
        extension.startup()
        extension.await_message('tested_dnr_block')

        # DNR should not only work with requests within the extension, but also from
        # web pages.
        self.is_(content_fetch(self, 'http://dummy/', 'http://example.com/never_reached'), {'error': head_dnr.FETCH_ERROR}, 'Blocked by DNR with declarativeNetRequestWithHostAccess')

        # declarativeNetRequest does not allow extensions to block requests from
        # other extensions.
        self.check_can_fetch_from_other_extension()

        extension.unload()

    # Verifies that the "declarativeNetRequestWithHostAccess" permission can only
    # block if it has permission for the initiator.
    def test_02_block_with_declarativeNetRequestWithHostAccess(self):
        extension = self.load_extension(
            background=JS('''async function background() {
      await browser.declarativeNetRequest.updateSessionRules({
        addRules: [{ id: 1, condition: {}, action: { type: "block" } }],
      });
      browser.test.sendMessage("dnr_registered");
    }'''),
            manifest={
                'manifest_version': 3,
                'granted_host_permissions': True,
                'host_permissions': ['<all_urls>'],
                'permissions': ['declarativeNetRequestWithHostAccess'],
            })
        extension.startup()
        extension.await_message('dnr_registered')

        # Initiator "http://dummy" does match "<all_urls>", so DNR rule should apply.
        self.is_(content_fetch(self, 'http://dummy/', 'http://example.com/never_reached'), {'error': head_dnr.FETCH_ERROR}, 'Blocked by DNR with declarativeNetRequestWithHostAccess')

        # Extensions cannot have permissions for another extension and therefore the
        # DNR rule never applies.
        self.check_can_fetch_from_other_extension()

        extension.unload()

    def test_03_block_in_sandboxed_extension_page(self):
        files_with_sandbox = {
            'page_with_sandbox.html': '''<!DOCTYPE html><meta charset="utf-8">
        <script src="page_with_sandbox.js"></script>
        <iframe src="sandbox.html" sandbox="allow-scripts"></iframe>
      ''',
            'page_with_sandbox.js': JS('''() => {
      // Sent by sandbox.js:
      window.onmessage = e => {
        browser.test.assertEq("null", e.origin, "Sender has opaque origin");
        browser.test.sendMessage("fetch_result", e.data);
      };
    }'''),
            'sandbox.html': '<script src="sandbox.js"></script>',
            'sandbox.js': JS('''async () => {
      try {
        // Note that the test server responds with CORS headers, so we should
        // be able to fetch this URL:
        await fetch("http://example.com/?fetch_by_sandbox");
        parent.postMessage("FETCH_ALLOWED", "*");
      } catch (e) {
        // The only way for this to fail in this test is when DNR blocks it.
        parent.postMessage("FETCH_BLOCKED", "*");
      }
    }'''),
        }
        def check_fetch_in_sandboxed_extension_page(ext):
            content_page = self.open_tab(f'chrome-extension://{ext.id}/page_with_sandbox.html')
            result = ext.await_message('fetch_result')
            self.browser.close_target(content_page)
            return result

        extension = self.load_extension(
            background=JS('''async function background() {
      await browser.declarativeNetRequest.updateSessionRules({
        addRules: [{ id: 1, condition: {}, action: { type: "block" } }],
      });
      browser.test.sendMessage("dnr_registered");
    }'''),
            manifest={'manifest_version': 3, 'permissions': ['declarativeNetRequest']},
            files=files_with_sandbox)
        extension.startup()
        extension.await_message('dnr_registered')

        self.is_(check_fetch_in_sandboxed_extension_page(extension), 'FETCH_BLOCKED', 'DNR blocks request from sandboxed page in own extension')

        other_extension = self.load_extension(
            files=files_with_sandbox)
        other_extension.startup()

        # Note: In Firefox, webRequest can intercept requests from opaque origins
        # opened by other extensions. In contrast, that is not the case in Chrome.
        self.is_(check_fetch_in_sandboxed_extension_page(other_extension), 'FETCH_BLOCKED', 'DNR can block request from sandboxed page in other extension')

        extension.unload()

        # As a sanity check, to verify that the tests above do not always return
        # FETCH_BLOCKED, run a test case that returns FETCH_ALLOWED:
        self.is_(check_fetch_in_sandboxed_extension_page(other_extension), 'FETCH_ALLOWED', 'DNR does not affect sandboxed extensions after unloading the DNR extension')

        other_extension.unload()

    # Verifies that upgradeScheme works.
    # The HttpServer helper does not support https (bug 1742061), so in this
    # test we just verify whether the upgrade has been attempted. Coverage that
    # verifies that the upgraded request completes is in:
    # toolkit/components/extensions/test/mochitest/test_ext_dnr_upgradeScheme.html
    def test_04_upgradeScheme_declarativeNetRequestWithHostAccess(self):
        extension = self.load_extension(
            background=JS('''async function background() {
      await browser.declarativeNetRequest.updateSessionRules({
        addRules: [
          {
            id: 1,
            condition: { excludedRequestDomains: ["dummy"] },
            action: { type: "upgradeScheme" },
          },
          {
            id: 2,
            // HttpServer does not support https (bug 1742061).
            // As a work-around, we just redirect the https:-request to http.
            condition: { urlFilter: "|https:*" },
            action: {
              type: "redirect",
              redirect: { url: "http://dummy/cors_202?from_https" },
            },
            // The upgradeScheme and redirect actions have equal precedence. To
            // make sure that the redirect action is executed when both rules
            // match, we assign a higher priority to the redirect action.
            priority: 2,
          },
        ],
      });

      let req = await fetch("http://redir/never_reached");
      browser.test.assertEq(
        "http://dummy/cors_202?from_https",
        req.url,
        "upgradeScheme upgraded to https"
      );
      browser.test.assertEq("cors_response", await req.text());

      browser.test.sendMessage("tested_dnr_upgradeScheme");
    }'''),
            manifest={
                'manifest_version': 3,
                'granted_host_permissions': True,
                'host_permissions': ['*://dummy/*', '*://redir/*'],
                'permissions': ['declarativeNetRequestWithHostAccess'],
            })
        extension.startup()
        extension.await_message('tested_dnr_upgradeScheme')

        # Request to same-origin subresource, which should be upgraded.
        self.is_(content_fetch(self, 'http://redir/', 'http://redir/never_reached').get('url'), 'http://dummy/cors_202?from_https', 'upgradeScheme + host access should upgrade (same-origin request)')

        # Request to cross-origin subresource, which should be upgraded.
        # Note: after the upgrade, a cross-origin redirect happens. Internally, we
        # reflect the Origin request header in the Access-Control-Allow-Origin (ACAO)
        # response header, to ensure that the request is accepted by CORS. See
        # https://github.com/w3c/webappsec-upgrade-insecure-requests/issues/32
        self.is_(content_fetch(self, 'http://dummy/', 'http://redir/never_reached').get('url'), 'http://dummy/cors_202?from_https', 'upgradeScheme + host access should upgrade (cross-origin request)')

        # The DNR extension does not have example.net in host_permissions.
        url_no_host_perms = 'http://example.net/cors_202?missing_host_permission'
        self.is_(content_fetch(self, 'http://dummy/', url_no_host_perms).get('url'), url_no_host_perms, 'upgradeScheme not matched when extension lacks host access')

        extension.unload()

    def test_05_redirect_request_with_dnr(self):
        background = JS('''async function background() {
    await browser.declarativeNetRequest.updateSessionRules({
      addRules: [
        {
          id: 1,
          condition: {
            requestDomains: ["example.com"],
            requestMethods: ["get"],
          },
          action: {
            type: "redirect",
            redirect: {
              url: "http://example.net/cors_202?1",
            },
          },
        },
        {
          id: 2,
          // Note: extension does not have example.org host permission.
          condition: { requestDomains: ["example.org"] },
          action: {
            type: "redirect",
            redirect: {
              url: "http://example.net/cors_202?2",
            },
          },
        },
      ],
    });
    // The extension only has example.com permission, but the redirects to
    // example.net are still due to the CORS headers from the server.
    {
      // Simple GET request.
      let req = await fetch("http://example.com/never_reached");
      browser.test.assertEq(202, req.status, "redirected by DNR (simple)");
      browser.test.assertEq("http://example.net/cors_202?1", req.url);
      browser.test.assertEq("cors_response", await req.text());
    }
    {
      // GeT request should be matched despite having a different case.
      let req = await fetch("http://example.com/never_reached", {
        method: "GeT",
      });
      browser.test.assertEq(202, req.status, "redirected by DNR (GeT)");
      browser.test.assertEq("http://example.net/cors_202?1", req.url);
      browser.test.assertEq("cors_response", await req.text());
    }
    {
      // Host permission missing for request, request not redirected by DNR.
      // Response is readable due to the CORS response headers from the server.
      let req = await fetch("http://example.org/cors_202?noredir");
      browser.test.assertEq(202, req.status, "not redirected by DNR");
      browser.test.assertEq("http://example.org/cors_202?noredir", req.url);
      browser.test.assertEq("cors_response", await req.text());
    }

    browser.test.notifyPass();
  }''')
        extension = self.load_extension(
            background=background,
            manifest={
                'manifest_version': 3,
                'granted_host_permissions': True,
                'host_permissions': ['*://example.com/*'],
                'permissions': ['declarativeNetRequest'],
            })
        extension.startup()
        extension.await_finish()

        other_extension = self.load_extension(
            background=JS('''async function background() {
      // The DNR extension has permissions for example.com, but not for this
      // extension. Therefore the "redirect" action should not apply.
      let req = await fetch("http://example.com/cors_202?other_ext");
      browser.test.assertEq(202, req.status, "not redirected by DNR");
      browser.test.assertEq("http://example.com/cors_202?other_ext", req.url);
      browser.test.assertEq("cors_response", await req.text());
      browser.test.sendMessage("other_extension_done");
    }'''))
        other_extension.startup()
        other_extension.await_message('other_extension_done')
        other_extension.unload()

        extension.unload()

    # Verifies that DNR redirects requiring a CORS preflight behave as expected.
    def test_06_redirect_request_with_dnr_cors_preflight(self):
        # Most other test tasks only test requests within the test extension. This
        # test intentionally triggers requests outside the extension, to make sure
        # that the usual CORS mechanisms is triggered (instead of exceptions from
        # host permissions).
        background = JS('''async function background() {
    await browser.declarativeNetRequest.updateSessionRules({
      addRules: [
        {
          id: 1,
          condition: {
            requestDomains: ["redir"],
            excludedRequestMethods: ["options"],
          },
          action: {
            type: "redirect",
            redirect: {
              url: "http://example.com/preflight_count",
            },
          },
        },
        {
          id: 2,
          condition: {
            requestDomains: ["example.net"],
            excludedRequestMethods: ["nonsimple"], // note: redirects "options"
          },
          action: {
            type: "redirect",
            redirect: {
              url: "http://example.com/preflight_count",
            },
          },
        },
      ],
    });
    let req = await fetch("http://redir/never_reached", {
      method: "NONSIMPLE",
    });
    // Extension has permission for "redir", but not for the redirect target.
    // The request is non-simple (see below for explanation of non-simple), so
    // a preflight (OPTIONS) request to /preflight_count is expected before the
    // redirection target is requested.
    browser.test.assertEq(
      "count=1",
      await req.text(),
      "Got preflight before redirect target because of missing host_permissions"
    );

    browser.test.sendMessage("continue_preflight_tests");
  }''')

        extension = self.load_extension(
            background=background,
            manifest={
                'manifest_version': 3,
                'granted_host_permissions': True,
                # "redir" and "example.net" are needed to allow redirection of these.
                # "dummy" is needed to redirect requests initiated from http://dummy.
                'host_permissions': ['*://redir/*', '*://example.net/*', '*://dummy/*'],
                'permissions': ['declarativeNetRequest'],
            })
        extension.startup()
        extension.await_message('continue_preflight_tests')
        type(self).preflights = 0

        # value already checked before continue_preflight_tests.
        # Simple request (i.e. without preflight requirement), that's redirected to
        # another URL by the DNR rule. The redirect should be accepted, and in
        # particular not be blocked by the same-origin policy. The redirect target
        # (/preflight_count) is readable due to the CORS headers from the server.
        self.is_(content_fetch(self, 'http://dummy/', 'http://redir/never_reached'), {'status': 418, 'url': 'http://example.com/preflight_count', 'body': 'count=0'}, 'Simple request should not have a preflight.')

        # Any request method other than "GET", "POST" and "PUT" (e.g "NONSIMPLE") is
        # a non-simple request that triggers a preflight request ("OPTIONS").
        #
        # Usually, this happens (without extension-triggered redirects):
        # 1. NONSIMPLE /never_reached : is started, but does NOT hit the server yet.
        # 2. OPTIONS /never_reached + Access-Control-Request-Method: NONSIMPLE
        # 3. NONSIMPLE /never_reached : reaches the server if allowed by OPTIONS.
        #
        # With an extension-initiated redirect to /preflight_count:
        # 1. NONSIMPLE /never_reached : is started, but does not hit the server yet.
        # 2. extension redirects to /preflight_count
        # 3. OPTIONS /preflight_count + Access-Control-Request-Method: NONSIMPLE
        #    - This is because the redirect preserves the request method/body/etc.
        # 4. NONSIMPLE /preflight_count : reaches the server if allowed by OPTIONS.
        self.is_(content_fetch(self, 'http://dummy/', 'http://redir/never_reached', {'method': 'NONSIMPLE'}), {'status': 418, 'url': 'http://example.com/preflight_count', 'body': 'count=1'}, 'Initial URL redirected, redirection target has preflight')
        type(self).preflights = 0

        # The "example.net" rule has "excludedRequestMethods": ["nonsimple"], so the
        # initial "NONSIMPLE" request is not immediately redirected. Therefore the
        # preflight request happens. This OPTIONS request is matched by the DNR rule
        # and redirected to /preflight_count. While preflight_count offers a very
        # permissive preflight response, it is not even fetched:
        # Only a 2xx HTTP status is considered a valid response to a pre-flight.
        # A redirect is like a 3xx HTTP status, so the whole request is rejected,
        # and the redirect is not followed for the OPTIONS request.
        self.is_(content_fetch(self, 'http://dummy/', 'http://example.net/never_reached', {'method': 'NONSIMPLE'}), {'error': head_dnr.FETCH_ERROR}, 'Redirect of preflight request (OPTIONS) should be a CORS failure')

        self.is_(self.preflights, 0, 'Preflight OPTIONS has been intercepted')

        extension.unload()

    # Tests that DNR redirect rules can be chained.
    def test_07_redirect_request_with_dnr_multiple_hops(self):
        background = JS('''async function background() {
    // Set up redirects from example.com up until dummy.
    let hosts = ["example.com", "example.net", "example.org", "redir", "dummy"];
    let rules = [];
    for (let i = 1; i < hosts.length; ++i) {
      const from = hosts[i - 1];
      const to = hosts[i];
      const end = hosts.length - 1 === i;
      rules.push({
        id: i,
        condition: { requestDomains: [from] },
        action: {
          type: "redirect",
          redirect: {
            // All intermediate redirects should never hit the server, but the
            // last one should..
            url: end ? `http://${to}/?end` : `http://${to}/never_reached`,
          },
        },
      });
    }
    await browser.declarativeNetRequest.updateSessionRules({ addRules: rules });
    let req = await fetch("http://example.com/never_reached");
    browser.test.assertEq(200, req.status, "redirected by DNR (multiple)");
    browser.test.assertEq("http://dummy/?end", req.url, "Last URL in chain");
    browser.test.assertEq("Dummy page", await req.text());

    browser.test.notifyPass();
  }''')
        extension = self.load_extension(
            background=background,
            manifest={
                'manifest_version': 3,
                'granted_host_permissions': True,
                'host_permissions': ['*://*/*'],
                # matches all in the |hosts| list.
                'permissions': ['declarativeNetRequest'],
            })
        extension.startup()
        extension.await_finish()

        # Test again, but without special extension permissions to verify that DNR
        # redirects pass CORS checks.
        self.is_(content_fetch(self, 'http://dummy/', 'http://redir/never_reached'), {'status': 200, 'url': 'http://dummy/?end', 'body': 'Dummy page'}, 'Multiple redirects by DNR, requested from web origin.')

        extension.unload()

    def test_08_redirect_request_with_dnr_with_redirect_loop(self):
        background = JS(r'''async function background() {
    await browser.declarativeNetRequest.updateSessionRules({
      addRules: [
        {
          id: 1,
          // requestMethods is mutually exclusive with the other rule.
          condition: { regexFilter: "^(.+)$", requestMethods: ["post"] },
          action: {
            type: "redirect",
            redirect: {
              // Appends "?loop" to the request URL
              regexSubstitution: "\\1?loop",
            },
          },
        },
        {
          id: 2,
          // requestMethods is mutually exclusive with the other rule.
          condition: { requestDomains: ["redir"], requestMethods: ["get"] },
          action: {
            type: "redirect",
            redirect: {
              // Despite redirect.url matching the condition, the redirect loop
              // should be caught because of the obvious fact that the URL did
              // not change.
              url: "http://redir/cors_202?loop",
            },
          },
        },
      ],
    });

    // Redirect where the redirect URL changes at every redirect.
    await browser.test.assertRejects(
      fetch("http://redir/cors_202?loop", { method: "post" }),
      "Failed to fetch",
      "Redirect loop caught (redirect target differs at every redirect)"
    );

    async function assertRedirect(url, expected, description) {
      // method: "get" could only match rule 2.
      let res = await fetch(url);
      browser.test.assertDeepEq(
        expected,
        { status: res.status, url: res.url, redirected: res.redirected },
        description
      );
    }

    // Redirect with initially a different URL.
    await assertRedirect(
      "http://redir/never_reached?",
      { status: 202, url: "http://redir/cors_202?loop", redirected: true },
      "Redirect loop caught (initially different URL)"
    );

    // Redirect where redirect is exactly the same URL as requested.
    await assertRedirect(
      "http://redir/cors_202?loop",
      { status: 202, url: "http://redir/cors_202?loop", redirected: false },
      "Redirect loop caught (redirect target same as initial URL)"
    );

    browser.test.notifyPass();
  }''')
        extension = self.load_extension(
            background=background,
            manifest={
                'manifest_version': 3,
                'granted_host_permissions': True,
                'host_permissions': ['*://redir/*'],
                'permissions': ['declarativeNetRequest'],
            })
        extension.startup()
        extension.await_finish()
        extension.unload()

    # Tests that redirect to extensionPath works, provided that the initiator is
    # either the extension itself, or in host_permissions. Moreover, the requested
    # resource must match a web_accessible_resources entry for both the initiator
    # AND the pre-redirect URL.
    def test_09_redirect_request_with_dnr_to_extensionPath(self):
        background = JS('''async function background() {
    await browser.declarativeNetRequest.updateSessionRules({
      addRules: [
        {
          id: 1,
          condition: { requestDomains: ["redir"], requestMethods: ["post"] },
          action: {
            type: "redirect",
            redirect: {
              extensionPath: "/war.txt?1",
            },
          },
        },
        {
          id: 2,
          condition: { requestDomains: ["redir"], requestMethods: ["put"] },
          action: {
            type: "redirect",
            redirect: {
              extensionPath: "/nonwar.txt?2",
            },
          },
        },
      ],
    });
    {
      let req = await fetch("http://redir/never_reached", { method: "post" });
      browser.test.assertEq(200, req.status, "redirected to extensionPath");
      browser.test.assertEq(`${location.origin}/war.txt?1`, req.url);
      browser.test.assertEq("war_ext_res", await req.text());
    }
    // Redirects to extensionPath that is not in web_accessible_resources.
    // While the initiator (extension) would be allowed to read the resource
    // due to it being same-origin, the pre-redirect URL (http://redir) is not
    // matching web_accessible_resources[].matches, so the load is rejected.
    //
    // This behavior differs from Chrome (e.g. at least in Chrome 109) that
    // does allow the load to complete. Extensions who really care about
    // exposing a web-accessible resource to the world can just put an all_urls
    // pattern in web_accessible_resources[].matches.
    await browser.test.assertRejects(
      fetch("http://redir/never_reached", { method: "put" }),
      "Failed to fetch",
      "Redirect to nowar.txt, but pre-redirect host is not in web_accessible_resources[].matches"
    );

    browser.test.notifyPass();
  }''')
        extension = self.load_extension(
            background=background,
            manifest={
                'manifest_version': 3,
                'granted_host_permissions': True,
                'host_permissions': ['*://redir/*', '*://dummy/*'],
                'permissions': ['declarativeNetRequest'],
                'web_accessible_resources': [
                    # *://redir/* is in matches, because that is the pre-redirect host.
                    # *://dummy/* is in matches, because that is an initiator below.
                    {
                        'resources': ['war.txt'],
                        'matches': ['*://redir/*', '*://dummy/*'],
                    },
                    # without "matches", this is almost equivalent to not being listed in
                    # web_accessible_resources at all. This entry is listed here to verify
                    # that the presence of extension_ids does not somehow allow a request
                    # with an extension initiator to complete.
                    {'resources': ['nonwar.txt'], 'extension_ids': ['*']},
                ],
            },
            files={'war.txt': 'war_ext_res', 'nonwar.txt': 'non_war_ext_res'})
        extension.startup()
        extension.await_finish()
        ext_prefix = f'chrome-extension://{extension.id}'

        # Request from origin in host_permissions, for web-accessible resource.
        self.is_(content_fetch(self, 'http://dummy/', 'http://redir/never_reached', {'method': 'post'}), {'status': 200, 'url': f'{ext_prefix}/war.txt?1', 'body': 'war_ext_res'}, 'Should have got redirect to web_accessible_resources (war.txt)')

        # Request from origin in host_permissions, for non-web-accessible resource.
        self.is_(content_fetch(self, 'http://dummy/', 'http://redir/never_reached', {'method': 'put'}),
                 {'error': head_dnr.FETCH_ERROR},
                 'Redirect to nowar.txt, without matching web_accessible_resources[].matches')

        # Request from origin not in host_permissions. DNR rule should not apply.
        self.is_(content_fetch(self, 'http://dummy/', 'http://example.com/cors_202', {'method': 'post'}), {'status': 202, 'url': 'http://example.com/cors_202', 'body': 'cors_response'}, 'Extension should not have redirected, due to lack of host permissions')

        extension.unload()
