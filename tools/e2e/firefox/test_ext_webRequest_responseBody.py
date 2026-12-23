"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_webRequest_responseBody.js.

The add-ons' code is Firefox's, as it is. The fetches run in one page of
example.com, and what each must return is EXPECTED, from Firefox's verify()."""

import gzip
import json
import time

from extension_test_utils import JS, FirefoxTest

BASE_URL = 'http://example.com'
FETCH_ORIGIN = 'http://example.com/data/file_sample.html'
PARTS = [f'{part}\n' for part in (
    """<!DOCTYPE html>
    <html lang="en">
    <head>
      <meta charset="UTF-8">
      <title></title>
    </head>
    <body>""",
    'Lorem ipsum dolor sit amet, <br>',
    'consectetur adipiscing elit, <br>',
    'sed do eiusmod tempor incididunt ut labore et dolore magna aliqua. <br>',
    'Ut enim ad minim veniam, quis nostrud exercitation ullamco laboris nisi ut aliquip ex ea '
    'commodo consequat. <br>',
    'Duis aute irure dolor in reprehenderit in voluptate velit esse cillum dolore eu fugiat '
    'nulla pariatur. <br>',
    'Excepteur sint occaecat cupidatat non proident, <br>',
    'sunt in culpa qui officia deserunt mollit anim id est laborum.<br>',
    """
    </body>
    </html>""")]
WHOLE = ''.join(PARTS)
MULTIPART = f'--testingtesting\n{WHOLE}--testingtesting--\n'
MULTIPART2 = f'--testingtesting\n{WHOLE}--testingtesting\n{WHOLE}--testingtesting--\n'
# Milliseconds between the parts of the slow response.
TIMEOUT = 800
# Firefox's header, with its mistake.
MULTIPART_TYPE = {
    'Content-Type': 'Content-Type: multipart/x-mixed-replace; boundary="testingtesting"'}
PERMISSIONS = {'permissions': ['webRequest', 'webRequestBlocking', f'{BASE_URL}/']}
TASKS = r'''[
  {
    url: "slow_response.sjs?test_num=0",
    task(filter, resolve, num) {
      let decoder = new TextDecoder("utf-8");

      browser.test.assertEq(
        "uninitialized",
        filter.status,
        `(${num}): Got expected initial status`
      );

      filter.onstart = () => {
        browser.test.assertEq(
          "transferringdata",
          filter.status,
          `(${num}): Got expected onStart status`
        );
      };

      filter.onstop = () => {
        browser.test.fail(
          `(${num}): Got unexpected onStop event while disconnected`
        );
      };

      let n = 0;
      filter.ondata = async event => {
        let str = decoder.decode(event.data, { stream: true });

        if (n < 3) {
          browser.test.assertEq(
            JSON.stringify(PARTS[n]),
            JSON.stringify(str),
            `(${num}): Got expected part`
          );
        }
        n++;

        filter.write(event.data);

        if (n == 3) {
          filter.suspend();

          browser.test.assertEq(
            "suspended",
            filter.status,
            `(${num}): Got expected suspended status`
          );

          let fail = () => {
            browser.test.fail(
              `(${num}): Got unexpected data event while suspended`
            );
          };
          filter.addEventListener("data", fail);

          await delay(TIMEOUT * 3);

          browser.test.assertEq(
            "suspended",
            filter.status,
            `(${num}): Got expected suspended status`
          );

          filter.removeEventListener("data", fail);
          filter.resume();
          browser.test.assertEq(
            "transferringdata",
            filter.status,
            `(${num}): Got expected resumed status`
          );
        } else if (n > 4) {
          filter.disconnect();

          filter.addEventListener("data", () => {
            browser.test.fail(
              `(${num}): Got unexpected data event while disconnected`
            );
          });

          browser.test.assertEq(
            "disconnected",
            filter.status,
            `(${num}): Got expected disconnected status`
          );

          resolve();
        }
      };

      filter.onerror = () => {
        browser.test.fail(
          `(${num}): Got unexpected error event: ${filter.error}`
        );
      };
    },
  },
  {
    url: "slow_response.sjs?test_num=1",
    task(filter, resolve, num) {
      let decoder = new TextDecoder("utf-8");

      filter.onstop = () => {
        browser.test.fail(
          `(${num}): Got unexpected onStop event while disconnected`
        );
      };

      let n = 0;
      filter.ondata = async event => {
        let str = decoder.decode(event.data, { stream: true });

        if (n < 3) {
          browser.test.assertEq(
            JSON.stringify(PARTS[n]),
            JSON.stringify(str),
            `(${num}): Got expected part`
          );
        }
        n++;

        filter.write(event.data);

        if (n == 3) {
          filter.suspend();

          await delay(TIMEOUT * 3);

          filter.disconnect();

          resolve();
        }
      };

      filter.onerror = () => {
        browser.test.fail(
          `(${num}): Got unexpected error event: ${filter.error}`
        );
      };
    },
  },
  {
    url: "slow_response.sjs?test_num=2",
    task(filter, resolve, num) {
      let encoder = new TextEncoder();

      filter.onstop = () => {
        browser.test.fail(
          `(${num}): Got unexpected onStop event while disconnected`
        );
      };

      let n = 0;
      filter.ondata = async event => {
        n++;

        filter.write(event.data);

        function checkState(state) {
          browser.test.assertEq(
            state,
            filter.status,
            `(${num}): Got expected status`
          );
        }
        if (n == 3) {
          filter.resume();
          checkState("transferringdata");
          filter.suspend();
          checkState("suspended");
          filter.suspend();
          checkState("suspended");
          filter.resume();
          checkState("transferringdata");
          filter.suspend();
          checkState("suspended");

          await delay(TIMEOUT * 3);

          checkState("suspended");
          filter.disconnect();
          checkState("disconnected");

          for (let method of ["suspend", "resume", "close"]) {
            browser.test.assertThrows(
              () => {
                filter[method]();
              },
              /.*/,
              `(${num}): ${method}() should throw while disconnected`
            );
          }

          browser.test.assertThrows(
            () => {
              filter.write(encoder.encode("Foo bar"));
            },
            /.*/,
            `(${num}): write() should throw while disconnected`
          );

          filter.disconnect();

          resolve();
        }
      };

      filter.onerror = () => {
        browser.test.fail(
          `(${num}): Got unexpected error event: ${filter.error}`
        );
      };
    },
  },
  {
    url: "slow_response.sjs?test_num=3",
    task(filter, resolve, num) {
      let encoder = new TextEncoder();
      let decoder = new TextDecoder("utf-8");

      filter.onstop = () => {
        browser.test.fail(`(${num}): Got unexpected onStop event while closed`);
      };

      browser.test.assertThrows(
        () => {
          filter.write(encoder.encode("Foo bar"));
        },
        /.*/,
        `(${num}): write() should throw prior to connection`
      );

      let n = 0;
      filter.ondata = async event => {
        n++;

        filter.write(event.data);

        browser.test.log(
          `(${num}): Got part ${n}: ${JSON.stringify(
            decoder.decode(event.data)
          )}`
        );

        function checkState(state) {
          browser.test.assertEq(
            state,
            filter.status,
            `(${num}): Got expected status`
          );
        }
        if (n == 3) {
          filter.close();

          checkState("closed");

          for (let method of ["suspend", "resume", "disconnect"]) {
            browser.test.assertThrows(
              () => {
                filter[method]();
              },
              /.*/,
              `(${num}): ${method}() should throw while closed`
            );
          }

          browser.test.assertThrows(
            () => {
              filter.write(encoder.encode("Foo bar"));
            },
            /.*/,
            `(${num}): write() should throw while closed`
          );

          filter.close();

          resolve();
        }
      };

      filter.onerror = () => {
        browser.test.fail(
          `(${num}): Got unexpected error event: ${filter.error}`
        );
      };
    },
  },
  {
    url: "lorem.html.gz?test_num=4",
    task(filter, resolve, num) {
      let response = "";
      let decoder = new TextDecoder("utf-8");

      filter.onstart = () => {
        browser.test.log(`(${num}): Request start`);
      };

      filter.onstop = () => {
        browser.test.assertEq(
          "finishedtransferringdata",
          filter.status,
          `(${num}): Got expected onStop status`
        );

        filter.close();
        browser.test.assertEq(
          "closed",
          filter.status,
          `Got expected closed status`
        );

        browser.test.assertEq(
          JSON.stringify(PARTS.join("")),
          JSON.stringify(response),
          `(${num}): Got expected response`
        );

        resolve();
      };

      filter.ondata = event => {
        let str = decoder.decode(event.data, { stream: true });
        response += str;

        filter.write(event.data);
      };

      filter.onerror = () => {
        browser.test.fail(
          `(${num}): Got unexpected error event: ${filter.error}`
        );
      };
    },
  },
  {
    url: "multipart?test_num=5",
    task(filter, resolve, num) {
      filter.onstart = () => {
        browser.test.log(`(${num}): Request start`);
      };

      filter.onstop = () => {
        filter.disconnect();
        resolve();
      };

      filter.ondata = event => {
        filter.write(event.data);
      };

      filter.onerror = () => {
        browser.test.fail(
          `(${num}): Got unexpected error event: ${filter.error}`
        );
      };
    },
  },
  {
    url: "multipart2?test_num=6",
    task(filter, resolve, num) {
      filter.onstart = () => {
        browser.test.log(`(${num}): Request start`);
      };

      filter.onstop = () => {
        filter.disconnect();
        resolve();
      };

      filter.ondata = event => {
        filter.write(event.data);
      };

      filter.onerror = () => {
        browser.test.fail(
          `(${num}): Got unexpected error event: ${filter.error}`
        );
      };
    },
  },
]'''
BACKGROUND = r'''function background(TASKS) {
    async function runTest(test, num, details) {
      browser.test.log(`Running test #${num}: ${details.url}`);

      let filter = browser.webRequest.filterResponseData(details.requestId);

      try {
        await new Promise(resolve => {
          test.task(filter, resolve, num, details);
        });
      } catch (e) {
        browser.test.fail(
          `Task #${num} threw an unexpected exception: ${e} :: ${e.stack}`
        );
      }

      browser.test.log(`Finished test #${num}: ${details.url}`);
      browser.test.sendMessage(`finished-${num}`);
    }

    browser.webRequest.onBeforeRequest.addListener(
      details => {
        for (let [num, test] of TASKS.entries()) {
          if (details.url.endsWith(test.url)) {
            runTest(test, num, details);
            break;
          }
        }
      },
      {
        urls: ["http://example.com/*?test_num=*"],
      },
      ["blocking"]
    );
  }'''
# The URL of each of TASKS, and the body that the page must get.
EXPECTED = [
    ('slow_response.sjs', WHOLE),
    ('slow_response.sjs', WHOLE),
    ('slow_response.sjs', WHOLE),
    ('slow_response.sjs', ''.join(PARTS[:3])),
    ('lorem.html.gz', WHOLE),
    ('multipart', MULTIPART),
    ('multipart2', MULTIPART2),
]


def slow_response(_headers):
    def body():
        for part in PARTS:
            time.sleep(TIMEOUT / 1000)
            yield part.encode()
        time.sleep(TIMEOUT / 1000)
    return 200, {'Content-Type': 'text/html', 'Cache-Control': 'no-cache'}, body()


class WebRequestResponseBodyTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {
        '/slow_response.sjs': slow_response,
        '/lorem.html.gz': (200, {'Content-Type': 'text/html; charset=utf-8',
                                 'Content-Encoding': 'gzip'}, gzip.compress(WHOLE.encode())),
        '/multipart': (200, MULTIPART_TYPE, MULTIPART.encode()),
        '/multipart2': (200, MULTIPART_TYPE, MULTIPART2.encode()),
        '/data/file_sample.html': (
            200, {'Content-Type': 'text/html', 'Cache-Control': 'max-age=3600'},
            b'<!DOCTYPE HTML><html><body><div id="test">Sample text</div></body></html>'),
    }

    def test_01_tasks(self):
        page = self.open_tab(FETCH_ORIGIN)
        extension = self.load_extension(manifest=PERMISSIONS, background=f"""
      const PARTS = {json.dumps(PARTS)};
      const TIMEOUT = {TIMEOUT};

      function delay(timeout = TIMEOUT) {{
        return new Promise(resolve => setTimeout(resolve, timeout));
      }}

      ({BACKGROUND})({TASKS})""")
        extension.startup()

        urls = [f'{BASE_URL}/{url}?test_num={num}' for num, (url, _) in enumerate(EXPECTED)]
        bodies = self.fetch_all(page, urls)
        for num, (url, expected) in enumerate(EXPECTED):
            extension.await_message(f'finished-{num}')
            self.is_(bodies[num], expected, f'Got expected final HTML of task {num}, {url}')
        extension.unload()

    @staticmethod
    def fetch(page, url):
        """ExtensionTestUtils.fetch(): what `page` gets for `url`."""
        return page.eval(f'fetch({json.dumps(url)}).then(r => r.text())')

    @staticmethod
    def fetch_all(page, urls):
        """The bodies of `urls`, fetched at once."""
        return page.eval(f'Promise.all({json.dumps(urls)}.map(u => fetch(u).then(r => r.text())))')

    # Test that registering a listener for a cached response does not cause a crash.
    def test_02_cachedResponse(self):
        page = self.open_tab(FETCH_ORIGIN)
        extension = self.load_extension(
            manifest=PERMISSIONS,
            background=JS(r'''function background() {
      browser.webRequest.onHeadersReceived.addListener(
        data => {
          let filter = browser.webRequest.filterResponseData(data.requestId);

          filter.onstop = () => {
            filter.close();
          };
          filter.ondata = event => {
            filter.write(event.data);
          };

          if (data.fromCache) {
            browser.test.sendMessage("from-cache");
          }
        },
        {
          urls: ["http://example.com/*/file_sample.html?r=*"],
        },
        ["blocking"]
      );
    }'''))
        extension.startup()
        url = f'{FETCH_ORIGIN}?r={time.time()}'
        self.fetch(page, url)
        self.fetch(page, url)
        extension.await_message('from-cache')
        extension.unload()

    # Test that finishing transferring data doesn't overwrite an existing closing/closed state.
    def test_03_late_close(self):
        page = self.open_tab(FETCH_ORIGIN)
        extension = self.load_extension(
            manifest=PERMISSIONS,
            background=JS(r'''function background() {
      browser.webRequest.onBeforeRequest.addListener(
        data => {
          let filter = browser.webRequest.filterResponseData(data.requestId);

          filter.onstop = () => {
            browser.test.fail("Should not receive onstop after close()");
            browser.test.assertEq(
              "closed",
              filter.status,
              "Filter status should still be 'closed'"
            );
            browser.test.assertThrows(() => {
              filter.close();
            });
          };
          filter.ondata = event => {
            filter.write(event.data);
            filter.close();

            browser.test.sendMessage(`done-${data.url}`);
          };
        },
        {
          urls: ["http://example.com/*/file_sample.html?*"],
        },
        ["blocking"]
      );
    }'''))
        extension.startup()
        # This issue involves a race, so several requests in parallel to
        # increase the chances of triggering it.
        urls = [f'{FETCH_ORIGIN}?r={time.time()}-{i}' for i in range(32)]
        self.fetch_all(page, urls)
        for url in urls:
            extension.await_message(f'done-{url}')
        extension.unload()

    def test_04_permissions(self):
        extension = self.load_extension(
            manifest={'permissions': ['webRequest', f'{BASE_URL}/']},
            background=JS(r'''function background() {
      browser.test.assertEq(
        undefined,
        browser.webRequest.filterResponseData,
        "filterResponseData is undefined without blocking permissions"
      );
    }'''))
        extension.startup()
        extension.unload()

    def test_05_invalidId(self):
        extension = self.load_extension(
            manifest=PERMISSIONS,
            background=JS(r'''async function background() {
      let filter = browser.webRequest.filterResponseData("34159628");

      await new Promise(resolve => {
        filter.onerror = resolve;
      });

      browser.test.assertEq(
        "Invalid request ID",
        filter.error,
        "Got expected error"
      );

      browser.test.notifyPass("invalid-request-id");
    }'''))
        extension.startup()
        extension.await_finish('invalid-request-id')
        extension.unload()
