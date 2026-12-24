"""Port of Firefox's
toolkit/components/extensions/test/browser/browser_ext_extension_page_tab_navigated.js.

The add-ons' code is Firefox's, but for the website, which is at http:// here. A
page that the user goes back to may load again, where Firefox shows the one it
kept: it adds its listener again, and gets the same events. The tab of an
add-on's page goes to a website before it closes, since the browser may not log
what a closing page says."""

import json

from extension_test_utils import JS, FirefoxTest

EXTENSION_PAGE = r'''function (pageName) {
    browser.webRequest.onBeforeRequest.addListener(
      details => {
        browser.test.log(
          `Extension page "${pageName}" got a webRequest event: ${details.url}`
        );
        browser.test.sendMessage(`event-received:${pageName}`);
      },
      { types: ["main_frame"], urls: ["https://example.com/*"] },
      // Use blocking listener to make sure that the webRequest event handler
      // above runs for matching requests, BEFORE the openNewForegroundTab
      // call in triggerWebRequestListener resolves.
      ["blocking"]
    );
    /* eslint-disable mozilla/balanced-listeners */
    window.addEventListener("pageshow", () => {
      browser.test.log(`Extension page "${pageName}" got a pageshow event`);
      browser.test.sendMessage(`pageshow:${pageName}`);
    });
    window.addEventListener("pagehide", () => {
      browser.test.log(`Extension page "${pageName}" got a pagehide event`);
      browser.test.sendMessage(`pagehide:${pageName}`);
    });
    /* eslint-enable mozilla/balanced-listeners */
  }'''


def create_test_ext_page(script):
    return f'''<!DOCTYPE html>
    <html>
      <head>
       <meta charset="utf-8">
       <script src="{script}"></script>
      </head>
    </html>
  '''


class ExtensionPageTabNavigatedTest(FirefoxTest):
    hosts = ('example.com', 'example.net')
    routes = {'/': (200, {'Content-Type': 'text/html'}, b'<!DOCTYPE html><title>example</title>')}

    def load(self, *names):
        extension = self.load_extension(
            manifest={
                'permissions': ['webRequest', 'webRequestBlocking'],
                'host_permissions': ['http://example.com/*'],
            },
            files={
                **{f'{name}.html': create_test_ext_page(f'{name}.js') for name in names},
                **{f'{name}.js': JS(EXTENSION_PAGE.replace('https:', 'http:'), json.dumps(name))
                   for name in names},
            })
        extension.startup()
        return extension

    def trigger_web_request_listener(self):
        """triggerWebRequestListener()"""
        self.browser.close_target(self.open_tab('http://example.com/'))

    def leave(self, tab, extension, name):
        self.load_url(tab, 'http://example.net/')
        extension.await_message(f'pagehide:{name}')
        self.browser.close_target(tab)

    def test_01_extension_page_sameprocess_navigation(self):
        extension = self.load('extpage1', 'extpage2')
        base = f'chrome-extension://{extension.id}/'

        # Opening extension page in a new tab
        tab = self.open_tab(base + 'extpage1.html')
        extension.await_message('pageshow:extpage1')

        self.trigger_web_request_listener()
        extension.await_message('event-received:extpage1')

        # Load a second extension page in the same tab
        self.load_url(tab, base + 'extpage2.html')
        extension.await_message('pagehide:extpage1')
        extension.await_message('pageshow:extpage2')

        # Trigger a web request event and expect extpage2 to be the only one
        # receiving it
        self.trigger_web_request_listener()
        extension.await_message('event-received:extpage2')

        # Navigating back to extpage1 and expect it to be the only one
        # receiving the webRequest event
        tab.back()
        extension.await_message('pageshow:extpage1')
        extension.await_message('pagehide:extpage2')

        # We only expect extpage1 to be able to receive API events.
        self.trigger_web_request_listener()
        extension.await_message('event-received:extpage1')

        self.leave(tab, extension, 'extpage1')
        extension.unload()

    def test_02_extension_page_context_navigated_to_web_page(self):
        extension = self.load('extpage')

        # Opening extension page in a new tab
        tab = self.open_tab(f'chrome-extension://{extension.id}/extpage.html')
        extension.await_message('pageshow:extpage')

        # Navigate the tab from the extension page to a web page, which the
        # add-on's listener doesn't match
        self.load_url(tab, 'http://example.net/')
        extension.await_message('pagehide:extpage')

        # Trigger a webRequest listener, the extension page is expected to
        # not be active, if that isn't the case a test message will be queued
        # and will trigger an explicit test failure.
        self.trigger_web_request_listener()

        # Navigate back to the extension page
        tab.back()
        extension.await_message('pageshow:extpage')

        self.trigger_web_request_listener()
        extension.await_message('event-received:extpage')

        self.leave(tab, extension, 'extpage')
        extension.unload()
