"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_webRequest_documentId.js.

The add-ons' code is Firefox's, as it is. The pages name an empty icon: the
request for a favicon would make the add-on answer twice. Left out: the two
tests of workers. Firefox gives a request that a worker makes no documentId;
Chromium gives a dedicated worker's requests, and a shared worker's script,
the document that made the worker."""

from extension_test_utils import JS, FirefoxTest

HTML = {'Content-Type': 'text/html'}


class WebRequestDocumentIdTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {
        '/page': (200, HTML, b'''<!DOCTYPE html><html><head><link rel="icon" href="data:,"></head><body>
    <img src="/img?resource">
    <img src="/img?resource2">
    <img src="/redirect-source">
    <iframe src="/frame"></iframe>
  </body></html>'''),
        '/frame': (200, HTML, b'''<!DOCTYPE html><html><body>
    <img src="/img?frame-resource">
  </body></html>'''),
        '/img': (200, {'Content-Type': 'image/png'}, b''),
        '/redirect-source': (302, {'Location': '/img?redirect-target'}, b''),
        # Navigation trigger test: one frame navigates its sibling and itself.
        '/nav-trigger-page': (200, HTML, b'''<!DOCTYPE html><html><head><link rel="icon" href="data:,"></head><body>
    <iframe src="/html?nav-target"></iframe>
    <iframe src="/nav-actor"></iframe>
  </body></html>'''),
        # nav-actor navigates /html?nav-target (sibling nav) and itself (self
        # nav) on load.
        '/nav-actor': (200, HTML, b'''<!DOCTYPE html><html><body>
    <script>
      parent.frames[0].location.href = "/html?nav-target-by-sibling";
      window.location.href = "/html?nav-actor-self";
    </script>
  </body></html>'''),
        '/html': (200, HTML, b'Dummy'),
    }

    def check_requests(self, path, **extension_data):
        extension = self.load_extension(**extension_data)
        extension.startup()
        extension.await_message('ready')
        content_page = self.open_tab(f'http://example.com{path}')
        extension.await_message('done')
        self.browser.close_target(content_page)
        extension.unload()

    def test_01_webRequest_documentId(self):
        self.check_requests(
            '/page',
            manifest={
                'permissions': ['webRequest', '*://example.com/*'],
                'content_scripts': [
                    {
                        'matches': ['http://example.com/*'],
                        'js': ['cs.js'],
                        'all_frames': True,
                    },
                ],
            },
            background=JS(r'''function background() {
      const EXPECTED_URLS = [
        "http://example.com/page",
        "http://example.com/img?resource",
        "http://example.com/img?resource2",
        "http://example.com/redirect-source",
        "http://example.com/img?redirect-target",
        "http://example.com/frame",
        "http://example.com/img?frame-resource",
      ];

      let events = new Map();
      let csTopDocId, csFrameDocId;

      function maybeCheck() {
        if (
          !EXPECTED_URLS.every(url => events.has(url)) ||
          !csTopDocId ||
          !csFrameDocId
        ) {
          return;
        }

        let page = events.get("http://example.com/page");
        let resource = events.get("http://example.com/img?resource");
        let resource2 = events.get("http://example.com/img?resource2");
        let redirectSource = events.get("http://example.com/redirect-source");
        let redirectTarget = events.get(
          "http://example.com/img?redirect-target"
        );
        let frame = events.get("http://example.com/frame");
        let frameResource = events.get("http://example.com/img?frame-resource");

        // Navigation requests have no documentId (document not yet committed).
        browser.test.assertEq(
          undefined,
          page.documentId,
          "main_frame has no documentId"
        );
        browser.test.assertEq(
          undefined,
          frame.documentId,
          "sub_frame has no documentId"
        );

        // Multiple requests from the same document share a documentId.
        browser.test.assertEq(
          resource.documentId,
          resource2.documentId,
          "two resources from the same document share a documentId"
        );

        // Resources in different documents have different documentIds.
        browser.test.assertTrue(
          resource.documentId !== frameResource.documentId,
          "different documents have different documentIds"
        );

        // The top-level document has no parent.
        browser.test.assertEq(
          undefined,
          resource.parentDocumentId,
          "top-level resource has no parentDocumentId"
        );

        // Both the sub_frame navigation and its subresource report the
        // top-level document as their parent.
        browser.test.assertEq(
          resource.documentId,
          frame.parentDocumentId,
          "sub_frame parentDocumentId identifies the embedding document"
        );
        browser.test.assertEq(
          resource.documentId,
          frameResource.parentDocumentId,
          "frame resource parentDocumentId identifies the embedding document"
        );

        // A redirected subresource keeps the same documentId across the
        // redirect chain (same channel, same cached ChannelWrapper value).
        browser.test.assertEq(
          resource.documentId,
          redirectSource.documentId,
          "redirected resource has the same documentId as other top-level subresources"
        );
        browser.test.assertEq(
          redirectSource.documentId,
          redirectTarget.documentId,
          "documentId is stable across a redirect"
        );

        // runtime.getDocumentId in a content script must agree with webRequest.
        browser.test.assertEq(
          resource.documentId,
          csTopDocId,
          "webRequest and runtime.getDocumentId agree on top-level document ID"
        );
        browser.test.assertEq(
          frameResource.documentId,
          csFrameDocId,
          "webRequest and runtime.getDocumentId agree on frame document ID"
        );

        browser.test.sendMessage("done");
      }

      browser.runtime.onMessage.addListener(msg => {
        if (msg.type === "top") {
          csTopDocId = msg.documentId;
        } else if (msg.type === "frame") {
          csFrameDocId = msg.documentId;
        }
        maybeCheck();
      });

      browser.webRequest.onBeforeRequest.addListener(
        details => {
          events.set(details.url, details);
          maybeCheck();
        },
        { urls: ["*://example.com/*"] }
      );

      browser.test.sendMessage("ready");
    }'''),
            files={
                'cs.js': JS(r'''function () {
        browser.runtime.sendMessage({
          type: window === window.top ? "top" : "frame",
          documentId: browser.runtime.getDocumentId(window),
        });
      }'''),
            })

    # parentDocumentId must be the embedding document's ID regardless of which
    # document triggered the navigation (self, sibling, or parent).
    def test_02_webRequest_navigation_trigger_parentDocumentId(self):
        self.check_requests(
            '/nav-trigger-page',
            manifest={
                'permissions': ['webRequest', '*://example.com/*'],
            },
            background=JS(r'''function background() {
      const EXPECTED_URLS = [
        "http://example.com/html?nav-target",
        "http://example.com/nav-actor",
        "http://example.com/html?nav-target-by-sibling",
        "http://example.com/html?nav-actor-self",
      ];

      let events = new Map();

      function maybeCheck() {
        if (!EXPECTED_URLS.every(url => events.has(url))) {
          return;
        }

        let navTarget = events.get("http://example.com/html?nav-target");
        let navActor = events.get("http://example.com/nav-actor");
        let navTargetBySibling = events.get(
          "http://example.com/html?nav-target-by-sibling"
        );
        let navActorSelf = events.get("http://example.com/html?nav-actor-self");

        browser.test.assertEq(
          navTarget.parentDocumentId,
          navActor.parentDocumentId,
          "two sibling frames share parentDocumentId"
        );
        browser.test.assertEq(
          navTarget.parentDocumentId,
          navTargetBySibling.parentDocumentId,
          "sibling-triggered navigation has the same parentDocumentId as the initial load"
        );
        browser.test.assertEq(
          navTarget.parentDocumentId,
          navActorSelf.parentDocumentId,
          "self-triggered navigation has the same parentDocumentId as the initial load"
        );

        browser.test.sendMessage("done");
      }

      browser.webRequest.onBeforeRequest.addListener(
        details => {
          events.set(details.url, details);
          maybeCheck();
        },
        { urls: ["*://example.com/*"] }
      );

      browser.test.sendMessage("ready");
    }'''))
