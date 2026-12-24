"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_xhr_capabilities.js.

The add-on's code is Firefox's, as it is."""

from extension_test_utils import JS, FirefoxTest
from firefox.head_mochitest import HTML, PAGES

BACKGROUND = JS(r'''function background() {
  let xhr = new XMLHttpRequest();
  xhr.open("GET", browser.runtime.getURL("bad.xml"));

  browser.test.sendMessage("result", {
    name: "Background script XHRs should not be privileged",
    result: xhr.channel === undefined,
  });

  xhr.onload = () => {
    browser.test.sendMessage("result", {
      name: "Background script XHRs should not yield <parsererrors>",
      result: xhr.responseXML === null,
    });
  };
  xhr.send();
}''')

CONTENT_SCRIPT = JS(r'''function () {
  let xhr = new XMLHttpRequest();
  xhr.open("GET", browser.runtime.getURL("bad.xml"));

  browser.test.sendMessage("result", {
    name: "Content script XHRs should not be privileged",
    result: xhr.channel === undefined,
  });

  xhr.onload = () => {
    browser.test.sendMessage("result", {
      name: "Content script XHRs should not yield <parsererrors>",
      result: xhr.responseXML === null,
    });
  };
  xhr.send();
}''')


class XhrCapabilitiesTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/data/file_sample.html': (200, HTML, PAGES['file_sample.html'].encode())}

    def test_01_xhr_capabilities(self):
        extension = self.load_extension(
            background=BACKGROUND,
            manifest={
                'content_scripts': [{
                    'matches': ['http://example.com/data/file_sample.html'],
                    'js': ['content_script.js'],
                }],
                'web_accessible_resources': ['bad.xml'],
            },
            files={
                'bad.xml': '<xml',
                'content_script.js': CONTENT_SCRIPT,
            })

        extension.startup()

        content_page = self.open_tab('http://example.com/data/file_sample.html')

        # We expect four test results from the content/background scripts.
        for _ in range(4):
            result = extension.await_message('result')
            self.check(result['result'], result['name'])

        self.browser.close_target(content_page)
        extension.unload()
