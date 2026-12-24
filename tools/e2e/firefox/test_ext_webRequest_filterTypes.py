"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_webRequest_filterTypes.js.

The add-on's code is Firefox's, as it is. Firefox reads the types from its own
web_request.json; they are RESOURCE_TYPES here. Its second check, that no
ChannelWrapper.matches error is logged, is about Gecko's code; the port checks
instead that the listener still gets a request, with a second listener of the
add-on's own that has the same filter. The console check allows the same
warning of this browser's bindings."""

import json

from extension_test_utils import JS, FirefoxTest
from firefox.head_dnr import content_fetch
from harness import wait_for

RESOURCE_TYPES = [
    'main_frame', 'sub_frame', 'stylesheet', 'script', 'image', 'object', 'xmlhttprequest',
    'xslt', 'ping', 'beacon', 'xml_dtd', 'font', 'media', 'websocket', 'csp_report', 'imageset',
    'web_manifest', 'speculative', 'json', 'other',
]
HTML = {'Content-Type': 'text/html'}


class WebRequestFilterTypesTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {
        '/': (200, HTML, b'<!DOCTYPE html>OK'),
        '/dummy': (200, {'Content-Type': 'text/plain'}, b'OK'),
    }

    def test_01_all_webRequest_ResourceTypes(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['webRequest', 'webRequestBlocking', '*://example.com/*'],
            },
            background=JS(r'''function background() {
      browser.test.onMessage.addListener(async msg => {
        browser.webRequest[msg.event].addListener(
          () => {},
          { urls: ["*://example.com/*"], ...msg.filter },
          ["blocking"]
        );
        // Call an API method implemented in the parent process to
        // be sure that the webRequest listener has been registered
        // in the parent process as well.
        await browser.runtime.getBrowserInfo();
        browser.test.sendMessage(`webRequest-listener-registered`);
      });
    }'''))
        extension.startup()

        extension.send_message({
            'event': 'onBeforeRequest',
            'filter': {
                # The type that isn't supported is ignored.
                'types': [*RESOURCE_TYPES, 'not-supported-resource-type'],
            },
        })
        extension.await_message('webRequest-listener-registered')
        wait_for(lambda: any('Warning processing types' in line
                             and '"not-supported-resource-type"' in line
                             for line in self.console_errors()),
                 what='the warning about the unknown type')

        # Port: a listener with the same types gets a request.
        listener = self.load_extension(
            manifest={'permissions': ['webRequest', '*://example.com/*']},
            background=JS(r'''function background(types) {
      browser.webRequest.onBeforeRequest.addListener(
        details => browser.test.sendMessage("request", details.type),
        { urls: ["*://example.com/dummy"], types }
      );
    }''', json.dumps([*RESOURCE_TYPES, 'not-supported-resource-type'])))
        listener.startup()
        result = content_fetch(self, 'http://example.com/', 'http://example.com/dummy')
        self.is_(result.get('body'), 'OK', 'the request went on')
        self.is_(listener.await_message('request'), 'xmlhttprequest', 'the type of a fetch()')

        listener.unload()
        extension.unload()
