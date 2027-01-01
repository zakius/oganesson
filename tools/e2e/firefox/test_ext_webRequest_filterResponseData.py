"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_webRequest_filterResponseData.js.

The add-ons' code is Firefox's, as it is. A content page is a tab, and Firefox's
console messages are the page's uncaught errors. The server matches a request's
path, not its query, so each target of a redirect has a path of its own.

Left out: the prefs of Firefox's bytecode cache in
test_08_alternate_cached_data, whose filters may also get the error "Channel is
delivering cached alt-data" in Firefox; here they always get the script."""

import gzip
import json

from extension_test_utils import JS, FirefoxTest

HTML = {'Content-Type': 'text/html'}
SCRIPT = {'Content-Type': 'application/javascript'}
ANY_ORIGIN = {'Access-Control-Allow-Origin': '*'}
# Firefox's data/file_script_good.js and file_script_bad.js.
FILE_SCRIPT = b'''"use strict";

window.%s = true;
window.addEventListener(
  "load",
  () => {
    let el = document.createElement("div");
    el.setAttribute("id", "%s");
    document.body.appendChild(el);
  },
  { once: true }
);
'''
CACHED_SCRIPT = {**SCRIPT, 'Cache-Control': 'max-age=3600'}
FILTER_PERMISSIONS = ['webRequest', 'webRequestBlocking']
# (URL, what a page of example.com gets for it)
FETCHES = [
    ('http://example.com/dummy', 'http://example.com/dummy'),
    ('http://example.org/dummy', 'http://example.org/dummy'),
    ('http://example.net/dummy', 'ok'),
    ('http://example.com/redirect/com?redirect_uri=http://example.com/dummy',
     'http://example.com/dummy'),
    ('http://example.com/redirect/org?redirect_uri=http://example.org/dummy',
     'http://example.org/dummy'),
    ('http://example.com/redirect/net?redirect_uri=http://example.net/dummy', 'ok'),
    ('http://example.net/redirect/com?redirect_uri=http://example.com/dummy',
     'http://example.com/dummy'),
]


def favicon(headers):
    """test_03's filters, on a page of example.com, expect "ok" of every
    response. test_04 filters every response with status 200, and closes its
    page of example.org while the favicon may still load, which would fail that
    filter. Its page can't declare that it has no favicon: the filter empties it."""
    return (404, {}, b'') if headers['Host'] == 'example.org' else (200, {}, b'ok')


class WebRequestFilterResponseDataTest(FirefoxTest):
    hosts = ('example.com', 'example.org', 'example.net')
    routes = {
        '/dummy': (200, ANY_ORIGIN, b'ok'),
        '/favicon.ico': favicon,
        **{f'/redirect/{name}': (
            302, {**ANY_ORIGIN, 'Location': f'http://example.{name}/dummy'}, b'')
           for name in ('com', 'org', 'net')},
        '/redirect301': (301, {**ANY_ORIGIN, 'Location': 'http://example.org/dummy'}, b''),
        '/script302.js': (302, {'Location': 'http://example.com/script.js'}, b''),
        '/script.js': (200, SCRIPT, b'console.log("HELLO!");'),
        '/302.html': (200, HTML, b'<script src="/script302.js"></script>'),
        '/dummy.xhtml': (200, {'Content-Type': 'application/xhtml+xml'}, b"""<?xml version="1.0"?>
    <html xmlns="http://www.w3.org/1999/xhtml" xml:lang="en">
      <head/>
      <body/>
    </html>
  """),
        '/lorem.html.gz': (200, {**HTML, 'Content-Encoding': 'gzip'},
                           gzip.compress(b'<!DOCTYPE html><body>Lorem ipsum dolor sit amet, <br>')),
        '/data/file_script.html': (200, HTML, b"""<!DOCTYPE HTML>
<html><head>
<script type="application/javascript" src="file_script_good.js"></script>
<script type="application/javascript" src="file_script_bad.js"></script>
</head><body><div id="test">Sample text</div></body></html>"""),
        '/data/file_script_good.js': (200, CACHED_SCRIPT, FILE_SCRIPT % (b'success', b'good')),
        '/data/file_script_bad.js': (200, CACHED_SCRIPT, FILE_SCRIPT % (b'failure', b'bad')),
    }

    @staticmethod
    def errors(page):
        """The uncaught errors of `page` so far. An error of another origin's
        script has no exception object, only its text."""
        page.call('Runtime.enable')
        details = [event['params']['exceptionDetails'] for event in page.events
                   if event.get('method') == 'Runtime.exceptionThrown']
        return [f"{each['text']} {each.get('exception', {}).get('description', '')}"
                for each in details]

    # Test re-encoding the data stream for bug 1590898.
    def test_01_stream_encoding_data(self):
        extension = self.load_extension(
            manifest={'permissions': [*FILTER_PERMISSIONS, 'http://example.com/']},
            background=JS(r'''function background() {
      browser.webRequest.onBeforeRequest.addListener(
        request => {
          let filter = browser.webRequest.filterResponseData(request.requestId);
          let decoder = new TextDecoder("utf-8");
          let encoder = new TextEncoder();

          filter.ondata = event => {
            let str = decoder.decode(event.data, { stream: true });
            filter.write(encoder.encode(str));
            filter.disconnect();
          };
        },
        {
          urls: ["http://example.com/lorem.html.gz"],
          types: ["main_frame"],
        },
        ["blocking"]
      );
    }'''))
        extension.startup()
        page = self.open_tab('http://example.com/lorem.html.gz')
        content = page.eval('document.body.textContent')
        self.assertIn('Lorem ipsum dolor sit amet', content, 'expected content received')
        self.browser.close_target(page)
        extension.unload()

    # Tests that the stream filter blocks an XML document's load event until
    # after the filter stops sending data.
    def test_02_xml_document_loadgroup_blocking(self):
        extension = self.load_extension(
            manifest={
                'permissions': [*FILTER_PERMISSIONS, 'http://example.com/'],
                'content_scripts': [{
                    'matches': ['http://example.com/dummy.xhtml'],
                    'run_at': 'document_start',
                    'js': ['content_script.js'],
                }],
            },
            background=JS(r'''function background() {
      browser.webRequest.onBeforeRequest.addListener(
        request => {
          let filter = browser.webRequest.filterResponseData(request.requestId);

          let data = [];
          filter.ondata = event => {
            data.push(event.data);
          };
          filter.onstop = async () => {
            browser.test.sendMessage("phase", "original-onstop");

            // Make a few trips through the event loop.
            for (let i = 0; i < 10; i++) {
              await new Promise(resolve => setTimeout(resolve, 0));
            }

            for (let buffer of data) {
              filter.write(buffer);
            }
            browser.test.sendMessage("phase", "filter-onstop");
            filter.close();
          };
        },
        {
          urls: ["http://example.com/dummy.xhtml"],
        },
        ["blocking"]
      );
    }'''),
            files={'content_script.js': JS(r'''function () {
        browser.test.sendMessage("phase", "content-script-start");
        window.addEventListener(
          "DOMContentLoaded",
          () => {
            browser.test.sendMessage("phase", "content-script-domload");
          },
          { once: true }
        );
        window.addEventListener(
          "load",
          () => {
            browser.test.sendMessage("phase", "content-script-load");
          },
          { once: true }
        );
      }''')})
        extension.startup()

        expected = ['original-onstop', 'filter-onstop', 'content-script-start',
                    'content-script-domload', 'content-script-load']
        phases = []
        extension.on_message('phase', phases.append)
        page = self.browser.new_tab('http://example.com/dummy.xhtml')
        self.wait_reports(lambda: len(phases) >= len(expected), 'every phase')
        self.assertEqual(phases, expected, 'Things happened, and in the right order')
        self.browser.close_target(page)
        extension.unload()

    def test_03_filter_content_fetch(self):
        page = self.open_tab('http://example.com/dummy')
        extension = self.load_extension(
            manifest={'permissions': [*FILTER_PERMISSIONS, 'http://example.com/',
                                      'http://example.org/']},
            background=JS(r'''function background() {
      let pending = [];

      browser.webRequest.onBeforeRequest.addListener(
        data => {
          let filter = browser.webRequest.filterResponseData(data.requestId);

          let url = new URL(data.url);

          if (url.searchParams.get("redirect_uri")) {
            pending.push(
              new Promise(resolve => {
                filter.onerror = resolve;
              }).then(() => {
                browser.test.assertEq(
                  "Channel redirected",
                  filter.error,
                  "Got correct error for redirected filter"
                );
              })
            );
          }

          filter.onstart = () => {
            filter.write(new TextEncoder().encode(data.url));
          };
          filter.ondata = event => {
            let str = new TextDecoder().decode(event.data);
            browser.test.assertEq(
              "ok",
              str,
              `Got unfiltered data for ${data.url}`
            );
          };
          filter.onstop = () => {
            filter.close();
          };
        },
        {
          urls: ["<all_urls>"],
        },
        ["blocking"]
      );

      browser.test.onMessage.addListener(async msg => {
        if (msg === "done") {
          await Promise.all(pending);
          browser.test.notifyPass("stream-filter");
        }
      });
    }'''))
        extension.startup()
        urls = json.dumps([url for url, _ in FETCHES])
        texts = page.eval(f'Promise.all({urls}.map(url => fetch(url).then(r => r.text())))')
        for (url, expected), text in zip(FETCHES, texts):
            self.is_(text, expected, f'Expected response for {url}')
        extension.send_message('done')
        extension.await_finish('stream-filter')
        extension.unload()

    def test_04_filter_301(self):
        extension = self.load_extension(
            manifest={'permissions': [*FILTER_PERMISSIONS, 'http://example.com/',
                                      'http://example.org/']},
            background=JS(r'''function background() {
      browser.webRequest.onHeadersReceived.addListener(
        data => {
          if (data.statusCode !== 200) {
            return;
          }
          let filter = browser.webRequest.filterResponseData(data.requestId);

          filter.onstop = () => {
            filter.close();
            browser.test.notifyPass("stream-filter");
          };
          filter.onerror = () => {
            browser.test.fail(`unexpected ${filter.error}`);
          };
        },
        {
          urls: ["<all_urls>"],
        },
        ["blocking"]
      );
    }'''))
        extension.startup()
        page = self.browser.new_tab('http://example.com/redirect301')
        extension.await_finish('stream-filter')
        self.browser.close_target(page)
        extension.unload()

    def test_05_filter_302(self):
        extension = self.load_extension(
            manifest={'permissions': [*FILTER_PERMISSIONS, 'http://example.com/']},
            background=JS(r'''function background() {
      browser.webRequest.onBeforeRequest.addListener(
        details => {
          let filename = details.url.split("/").pop();
          let filter = browser.webRequest.filterResponseData(details.requestId);
          browser.test.sendMessage("filter-created");

          filter.ondata = () => {
            const script = "forceError();";
            filter.write(new Uint8Array(new TextEncoder().encode(script)));
            filter.close();
            browser.test.assertEq("script.js", filename, "Is redirect target");
            browser.test.sendMessage("filter-ondata");
          };

          filter.onerror = () => {
            browser.test.assertEq(filter.error, "Channel redirected");
            browser.test.assertEq("script302.js", filename, "Is initial file");
            browser.test.sendMessage("filter-redirect");
          };
        },
        {
          urls: ["http://example.com/*.js"],
        },
        ["blocking"]
      );
    }'''))
        extension.startup()
        page = self.open_tab('http://example.com/302.html')
        for message in ('filter-created', 'filter-redirect', 'filter-created', 'filter-ondata'):
            extension.await_message(message)
        self.assertIn('forceError is not defined', ''.join(self.errors(page)))
        self.browser.close_target(page)
        extension.unload()

    def check_filter_302_cross_origin(self, with_full_permissions):
        # The origin of the initiator and of the URL before the redirect, and
        # that of the redirect's target.
        origins = ['http://example.net/', 'http://example.com/']
        extension = self.load_extension(
            manifest={'permissions': [
                *FILTER_PERMISSIONS, *(origins if with_full_permissions else origins[:1])]},
            background=JS(r'''function background() {
      let requestId;
      function checkStreamFilter(hasRedirected) {
        let prefix = hasRedirected ? "AFTER: " : "BEFORE: ";
        let filter = browser.webRequest.filterResponseData(requestId);
        filter.onstart = () => {
          const script = "forceAfterRedirError();";
          filter.write(new Uint8Array(new TextEncoder().encode(script)));
          filter.disconnect();
          browser.test.sendMessage("filter-result", prefix + "onstart_fired");
        };
        filter.onerror = () => {
          browser.test.sendMessage("filter-result", prefix + filter.error);
        };
      }
      browser.test.onMessage.addListener((msg, otherRequestId) => {
        // The test calls us when the request has redirected.
        browser.test.assertEq("checkStreamFilter", msg, "expected msg");
        browser.test.assertEq(requestId, otherRequestId, "Same requestId");
        checkStreamFilter(/* hasRedirected */ true);
        browser.test.sendMessage("checkStreamFilter_initialized");
      });
      browser.webRequest.onBeforeRequest.addListener(
        details => {
          requestId = details.requestId;
          browser.test.log(`Seen request ${details.url} (${requestId})`);
          checkStreamFilter(/* hasRedirected */ false);
          browser.test.sendMessage("seenRequest");
        },
        { urls: ["http://example.net/script302.js"] },
        ["blocking"]
      );
    }'''))
        # Detects the request after the redirect.
        helper_extension = self.load_extension(
            manifest={'permissions': [*FILTER_PERMISSIONS, *origins]},
            background=JS(r'''function background() {
      const { promise, resolve } = Promise.withResolvers();
      browser.test.onMessage.addListener(msg => {
        browser.test.assertEq("continueRedirect", msg, "Got continueRedirect");
        resolve();
      });
      browser.webRequest.onBeforeRequest.addListener(
        async details => {
          browser.test.sendMessage("detectedRedirect", details.requestId);
          browser.test.log(`Suspending request to ${details.url}`);
          await promise;
        },
        { urls: ["http://example.com/script.js"] },
        ["blocking"]
      );
    }'''))
        extension.startup()
        helper_extension.startup()

        # helper_extension suspends the script's request, so the page doesn't
        # complete its load yet.
        page = self.browser.new_tab('http://example.net/302.html')
        extension.await_message('seenRequest')
        request_id = helper_extension.await_message('detectedRedirect')
        extension.send_message('checkStreamFilter', request_id)
        extension.await_message('checkStreamFilter_initialized')
        if not with_full_permissions:
            # The refusal comes at once.
            self.is_(extension.await_message('filter-result'), 'AFTER: Invalid request ID',
                     'Without permission, filter is not created after redirect')

        # The other events of a filter come after onHeadersReceived.
        helper_extension.send_message('continueRedirect')
        self.is_(extension.await_message('filter-result'), 'BEFORE: Channel redirected',
                 'The filter from before the redirect is disconnected')
        if with_full_permissions:
            self.is_(extension.await_message('filter-result'), 'AFTER: onstart_fired',
                     'With permission, filter registered after redirect is connected')
        page.wait_loaded('http://example.net/302.html')
        self.is_('forceAfterRedirError is not defined' in ''.join(self.errors(page)),
                 with_full_permissions, "The page got the filter's script")
        self.browser.close_target(page)
        helper_extension.unload()
        extension.unload()

    def test_06_filter_302_cross_origin_and_full_permissions(self):
        self.check_filter_302_cross_origin(True)

    def test_07_filter_302_cross_origin_and_missing_permissions(self):
        self.check_filter_302_cross_origin(False)

    def test_08_alternate_cached_data(self):
        extension = self.load_extension(
            manifest={'permissions': [*FILTER_PERMISSIONS, 'http://example.com/*']},
            background=JS(r'''function background() {
      browser.webRequest.onBeforeRequest.addListener(
        details => {
          let filter = browser.webRequest.filterResponseData(details.requestId);
          let decoder = new TextDecoder("utf-8");
          let encoder = new TextEncoder();

          filter.ondata = event => {
            let str = decoder.decode(event.data, { stream: true });
            filter.write(encoder.encode(str));
            filter.disconnect();
            browser.test.assertTrue(
              str.startsWith(`"use strict";`),
              "ondata received decoded data"
            );
            browser.test.sendMessage("onBeforeRequest");
          };

          filter.onerror = () => {
            // onBeforeRequest will always beat the cache race, so we should always
            // get valid data in ondata.
            browser.test.fail("error-received", filter.error);
          };
        },
        {
          urls: ["http://example.com/data/file_script_good.js"],
        },
        ["blocking"]
      );
      browser.webRequest.onHeadersReceived.addListener(
        details => {
          let filter = browser.webRequest.filterResponseData(details.requestId);
          let decoder = new TextDecoder("utf-8");
          let encoder = new TextEncoder();

          // Because cache is always a race, intermittently we will succesfully
          // beat the cache, in which case we pass in ondata.  If cache wins,
          // we pass in onerror.
          // Running the test with --verify hits this cache race issue, as well
          // it seems that the cache primarily looses on linux1804.
          let gotone = false;
          filter.ondata = event => {
            browser.test.assertFalse(gotone, "cache lost the race");
            gotone = true;
            let str = decoder.decode(event.data, { stream: true });
            filter.write(encoder.encode(str));
            filter.disconnect();
            browser.test.assertTrue(
              str.startsWith(`"use strict";`),
              "ondata received decoded data"
            );
            browser.test.sendMessage("onHeadersReceived");
          };

          filter.onerror = () => {
            browser.test.assertFalse(gotone, "cache won the race");
            gotone = true;
            browser.test.assertEq(
              filter.error,
              "Channel is delivering cached alt-data"
            );
            browser.test.sendMessage("onHeadersReceived");
          };
        },
        {
          urls: ["http://example.com/data/file_script_bad.js"],
        },
        ["blocking"]
      );

      browser.webRequest.handlerBehaviorChanged().then(() => {
        browser.test.sendMessage("cache_stabilized");
      });
    }'''))
        # Load the page once, so that its scripts are in the cache.
        self.browser.close_target(self.open_tab('http://example.com/data/file_script.html'))
        extension.startup()
        extension.await_message('cache_stabilized')
        page = self.browser.new_tab('http://example.com/data/file_script.html')
        extension.await_message('onBeforeRequest')
        extension.await_message('onHeadersReceived')
        self.browser.close_target(page)
        extension.unload()

    def test_09_webRequestFilterResponse_permission(self):
        background = JS(r'''function background() {
    browser.test.onMessage.addListener(async (msg, ...args) => {
      if (msg !== "testFilterResponseData") {
        browser.test.fail(`Unexpected test message: ${msg}`);
        return;
      }

      const [{ expectMissingPermissionError }] = args;

      if (expectMissingPermissionError) {
        browser.test.assertThrows(
          () => browser.webRequest.filterResponseData("fake-response-id"),
          /Missing required "webRequestFilterResponse" permission/,
          "Expected missing webRequestFilterResponse permission error"
        );
      } else {
        // Expect the generic error raised on invalid response id
        // if the missing permission error isn't expected.
        browser.test.assertTrue(
          browser.webRequest.filterResponseData("fake-response-id"),
          "Expected no missing webRequestFilterResponse permission error"
        );
      }

      browser.test.notifyPass();
    });
  }''')
        # Only a Manifest V3 add-on needs webRequestFilterResponse.
        for version, permissions, missing in (
                (2, FILTER_PERMISSIONS, False),
                (3, FILTER_PERMISSIONS, True),
                (3, [*FILTER_PERMISSIONS, 'webRequestFilterResponse'], False)):
            with self.subTest(manifest_version=version, permissions=permissions):
                extension = self.load_extension(
                    manifest={'manifest_version': version, 'permissions': permissions},
                    background=background)
                extension.startup()
                extension.send_message('testFilterResponseData', {'expectMissingPermissionError': missing})
                extension.await_finish()
                extension.unload()
