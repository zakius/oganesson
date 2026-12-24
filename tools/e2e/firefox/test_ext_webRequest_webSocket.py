"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_webRequest_webSocket.js.

The add-on's code is Firefox's, as it is. As in Firefox, the server answers the
WebSocket's request with a page, so the connection fails."""

from extension_test_utils import JS, FirefoxTest


class WebRequestWebSocketTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/dummy': (200, {}, b'ok')}

    def test_01_webSocket(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['webRequest', 'webRequestBlocking', '<all_urls>'],
            },
            background=JS(r'''function background() {
      browser.webRequest.onBeforeRequest.addListener(
        details => {
          browser.test.assertEq(
            "ws:",
            new URL(details.url).protocol,
            "ws protocol worked"
          );
          browser.test.notifyPass("websocket");
        },
        { urls: ["ws://example.com/*"] },
        ["blocking"]
      );

      browser.test.onMessage.addListener(() => {
        let ws = new WebSocket("ws://example.com/dummy");
        ws.onopen = () => {
          ws.send("data");
        };
        ws.onclose = () => {};
        ws.onerror = () => {};
        ws.onmessage = () => {
          ws.close();
        };
      });
      browser.test.sendMessage("ready");
    }'''))
        extension.startup()
        extension.await_message('ready')
        extension.send_message('go')
        extension.await_finish('websocket')
        extension.unload()
