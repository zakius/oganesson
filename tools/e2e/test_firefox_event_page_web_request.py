"""Event pages with webRequest (dubna#32): the page stops when it is idle, and a
request that its listener asked for starts it again and waits for its answer.
Firefox's own test (firefox/test_ext_webRequest_eventPage_StreamFilter.py) checks
only response filters."""

import time
import unittest

from extension_test_utils import EVENT_PAGE_ARGS, JS, FirefoxTest
from firefox.head_contentscript import DUMMY
from harness import wait_for

LISTENER = JS('''() => {
  browser.webRequest.onBeforeRequest.addListener(
    () => ({cancel: true}), {urls: ["http://example.com/blocked*"]}, ["blocking"]);
  browser.webRequest.onBeforeSendHeaders.addListener(
    ({requestHeaders}) => ({requestHeaders: [...requestHeaders, {name: "X-Added", value: "yes"}]}),
    {urls: ["http://example.com/headers*"]}, ["blocking", "requestHeaders"]);
  browser.test.sendMessage("started");
}''')


class EventPageWebRequestTest(FirefoxTest):
    browser_args = (*FirefoxTest.browser_args, *EVENT_PAGE_ARGS)
    hosts = ('example.com',)
    routes = {'/': DUMMY, **{f'/{name}': (200, {}, name.encode())
                             for name in ('blocked', 'headers', 'plain', 'slow')}}

    def load(self, background, version=2, **options):
        permissions = ['webRequest', 'webRequestBlocking', 'storage']
        hosts = ['http://example.com/*']
        extension = self.load_extension(
            manifest={
                'manifest_version': version,
                'background': {} if version == 3 else {'persistent': False},
                'permissions': permissions + (hosts if version == 2 else []),
                **({'host_permissions': hosts} if version == 3 else {}),
            }, background=background, **options)
        extension.startup()
        extension.await_message('started')
        return extension

    def open(self):
        page = self.open_tab('http://example.com/')
        self.addCleanup(self.browser.close_target, page)
        return page

    def fetch(self, page, path):
        return page.eval(f'fetch("/{path}", {{cache: "no-store"}})'
                         '.then(r => r.text(), () => "failed")', gesture=False)

    def runs(self, extension):
        return any(target['type'] == 'background_page' and extension.id in target['url']
                   for target in self.browser.targets())

    def wakes(self, version):
        extension = self.load(LISTENER, version)
        page = self.open()
        self.assertEqual(self.fetch(page, 'blocked'), 'failed')
        self.fetch(page, 'headers')
        self.assertEqual(self.server.headers['/headers'].get('x-added'), 'yes')
        for _ in range(2):
            extension.terminate_background()
            self.assertEqual(self.fetch(page, 'plain'), 'plain')
            self.assertFalse(self.runs(extension), 'a request without a listener starts nothing')
            # Several at once start one page, and each waits for it.
            self.assertEqual(page.eval(
                'Promise.all(["blocked", "headers", "blocked?2"].map(path => '
                'fetch("/" + path, {cache: "no-store"}).then(r => r.text(), () => "failed")))',
                gesture=False), ['failed', 'headers', 'failed'])
            self.assertEqual(self.server.headers['/headers'].get('x-added'), 'yes')
            extension.await_message('started')
            # Once it runs, its listeners get each request once.
            self.assertEqual(self.fetch(page, 'blocked'), 'failed')
        extension.unload()

    def test_wakes_mv2(self):
        self.wakes(2)

    def test_wakes_mv3(self):
        self.wakes(3)

    def test_one_answer_for_each_request(self):
        extension = self.load(JS('''() => {
          browser.webRequest.onBeforeRequest.addListener(
            ({url}) => { browser.test.sendMessage("seen", url.split("/").pop()); },
            {urls: ["http://example.com/plain*"]}, ["blocking"]);
          browser.test.sendMessage("started");
        }'''))
        page = self.open()
        self.assertEqual(self.fetch(page, 'plain'), 'plain')
        self.assertEqual(extension.await_message('seen'), 'plain')
        extension.terminate_background()
        for query in ('plain?1', 'plain?2'):
            self.fetch(page, query)
            self.assertEqual(extension.await_message('seen'), query)
        extension.await_message('started')
        # unload() fails for a message that nothing awaited.
        extension.unload()

    def test_listener_that_does_not_come_back(self):
        """A page that no longer adds its listener as it starts doesn't hold
        the request."""
        extension = self.load(JS('''() => {
          if (!localStorage.ran) {
            localStorage.ran = "yes";
            browser.webRequest.onBeforeRequest.addListener(
              () => ({cancel: true}), {urls: ["http://example.com/blocked"]}, ["blocking"]);
          }
          browser.test.sendMessage("started");
        }'''))
        page = self.open()
        self.assertEqual(self.fetch(page, 'blocked'), 'failed')
        extension.terminate_background()
        self.assertEqual(self.fetch(page, 'blocked'), 'blocked')
        extension.await_message('started')
        extension.unload()

    def test_removed_listener(self):
        extension = self.load(JS('''() => {
          const listener = () => ({cancel: true});
          browser.webRequest.onBeforeRequest.addListener(
            listener, {urls: ["http://example.com/blocked"]}, ["blocking"]);
          browser.webRequest.onBeforeRequest.removeListener(listener);
          browser.test.sendMessage("started");
        }'''))
        page = self.open()
        extension.terminate_background()
        self.assertEqual(self.fetch(page, 'blocked'), 'blocked')
        self.assertFalse(self.runs(extension))
        extension.unload()

    def test_pending_answer(self):
        """A listener's promise keeps the page once, as in Firefox: then it
        stops, and the request goes on."""
        extension = self.load(JS('''() => {
          browser.webRequest.onBeforeRequest.addListener(
            () => globalThis.pending = new Promise(() => {}), {urls: ["http://example.com/slow"]}, ["blocking"]);
          browser.test.sendMessage("started");
        }'''))
        page = self.open()
        page.eval('window.slow = "waits"; fetch("/slow").then(r => r.text()).then(t => slow = t); 0',
                  gesture=False)
        asked = time.monotonic()
        extension.terminate_background()
        # Idle for 10 s twice, then the 5 s that the page has to suspend.
        self.assertGreater(time.monotonic() - asked, 20)
        wait_for(lambda: page.eval('slow', gesture=False) == 'slow', what='the request')
        extension.unload()

    def test_request_while_suspending(self):
        """A request that arrives after runtime.onSuspend keeps the page, which
        then answers it."""
        extension = self.load(JS('''() => {
          browser.webRequest.onBeforeRequest.addListener(
            async ({url}) => {
              await new Promise(resolve => setTimeout(resolve, 200));
              return {cancel: true};
            }, {urls: ["http://example.com/blocked"]}, ["blocking"]);
          browser.webRequest.onBeforeRequest.addListener(({requestId}) => {
            const filter = browser.webRequest.filterResponseData(requestId);
            filter.onstop = () => {
              filter.write(new TextEncoder().encode(" filtered"));
              filter.close();
            };
            filter.ondata = ({data}) => filter.write(data);
          }, {urls: ["http://example.com/plain"]}, ["blocking"]);
          browser.runtime.onSuspend.addListener(() => browser.test.sendMessage("suspends"));
          browser.runtime.onSuspendCanceled.addListener(() => browser.test.sendMessage("stays"));
          browser.test.sendMessage("started");
        }'''))
        page = self.open()
        for path, answer in (('blocked', 'failed'), ('plain', 'plain filtered')):
            extension.await_message('suspends')
            self.assertEqual(self.fetch(page, path), answer)
            extension.await_message('stays')
        # unload() would fail for the "started" of a page that started again.
        extension.await_message('suspends')
        extension.terminate_background()
        extension.unload()

    def test_tab_with_the_same_listener(self):
        """A tab of the add-on that adds the same listener while the page is
        stopped doesn't take its place, and each of the two gets a request
        once."""
        listener = '''const where = location.pathname.split("/").pop();
          browser.webRequest.onBeforeRequest.addListener(async ({url}) => {
            browser.test.sendMessage("seen", where);
            await new Promise(resolve => setTimeout(resolve, 300));
            return {cancel: true};
          }, {urls: ["http://example.com/blocked"]}, ["blocking"]);
          browser.test.sendMessage(where == "tab.html" ? "tab" : "started");'''
        extension = self.load(JS('() => {' + listener + '}'),
                              files={'tab.html': '<script src="tab.js"></script>', 'tab.js': listener})
        page = self.open()
        extension.terminate_background()
        tab = self.open_tab(f'chrome-extension://{extension.id}/tab.html')
        extension.await_message('tab')
        self.assertEqual(self.fetch(page, 'blocked'), 'failed')
        extension.await_message('started')
        seen = {extension.await_message('seen') for _ in range(2)}
        self.assertEqual(len(seen), 2, seen)
        self.browser.close_target(tab)
        extension.terminate_background()
        self.assertEqual(self.fetch(page, 'blocked'), 'failed')
        extension.await_message('started')
        extension.await_message('seen')
        # unload() fails for a message that nothing awaited.
        extension.unload()

    def test_removed_after_a_restart(self):
        """A page that started again can still take its listener back."""
        extension = self.load(JS('''() => {
          const listener = () => ({cancel: true});
          browser.webRequest.onBeforeRequest.addListener(
            listener, {urls: ["http://example.com/blocked"]}, ["blocking"]);
          browser.test.onMessage.addListener(() => {
            browser.webRequest.onBeforeRequest.removeListener(listener);
            browser.test.sendMessage("removed");
          });
          browser.test.sendMessage("started");
        }'''))
        page = self.open()
        extension.terminate_background()
        self.assertEqual(self.fetch(page, 'blocked'), 'failed')
        extension.await_message('started')
        extension.send_message('remove')
        extension.await_message('removed')
        self.assertEqual(self.fetch(page, 'blocked'), 'blocked')
        extension.terminate_background()
        self.assertEqual(self.fetch(page, 'blocked'), 'blocked')
        self.assertFalse(self.runs(extension))
        extension.unload()

    def test_after_a_restart(self):
        """The browser remembers the listener: the page that it opens as it
        starts is blocked."""
        extension = self.load(LISTENER, use_addon_manager='permanent')
        self.restart_from_profile('http://example.com/blocked')
        extension.await_message('started')
        self.assertNotIn('/blocked', self.server.requests)
        extension.unload()


if __name__ == '__main__':
    unittest.main()
