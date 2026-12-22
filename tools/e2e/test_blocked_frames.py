"""Pages whose ad frames the bundled uBlock Origin blocks. A blocked frame
shows an error page, in a process that error pages share. It stays after its
page goes, for the next page's blocked frames, which then don't wait for a new
process to start (dubna's blocked-subframe-process.patch).
"""

import unittest

from harness import BrowserTest, Page, Server, Session, wait_for

HTML = {'Content-Type': 'text/html', 'Cache-Control': 'no-store'}
AD = 'http://ad.doubleclick.net/adi/'


def page(name):
    # The script's no-store response keeps the page out of the back/forward
    # cache, where it would keep its processes by itself.
    return 200, HTML, (f'<!doctype html><title>{name}</title><iframe src="{AD}{name}"></iframe>'
                       "<script>fetch('/data').then(data => data.text())"
                       '.then(() => document.title += " done")</script>').encode()


class BlockedFramesTest(BrowserTest):
    wait_ubo = True
    # An ad that isn't blocked doesn't reach the network either: nothing listens on port 1.
    browser_args = ('--host-resolver-rules=MAP ad.doubleclick.net 127.0.0.1:1',)

    @classmethod
    def setUpClass(cls):
        cls.server = Server({'/data': (200, HTML, b'data'),
                             **{f'/{name}': page(name) for name in ('first', 'second')}})
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.server.stop()

    def frame_process(self, tab, name, blocked=True):
        """Opens the page, and names the process of its blocked frame: each
        renderer has one isolate for its pages."""
        tab.call('Page.navigate', url=self.server.url(f'/{name}'))
        wait_for(lambda: tab.eval('document.title') == f'{name} done', what=f'the {name} page')
        frame = wait_for(lambda: next(
            (target for target in self.browser.browser_call('Target.getTargets')['targetInfos']
             if target['type'] == 'iframe' and target['url'] == f'{AD}{name}'), None),
            what='the blocked frame')
        session = Session(f'ws://127.0.0.1:{self.browser.port}/devtools/page/{frame["targetId"]}')
        try:
            self.assertEqual(session.call('Runtime.evaluate', expression='origin')['result']['value'],
                             'null', 'an error page has an opaque origin')
            if blocked:
                # A page that failed to load has Chromium's error text.
                text = session.call('Runtime.evaluate',
                                    expression='document.documentElement.textContent')
                self.assertEqual(text['result']['value'], '', "uBO didn't block the frame")
            return session.call('Runtime.getIsolateId')['id']
        finally:
            session.close()

    def test_next_page_uses_the_error_page_process(self):
        tab = self.browser.new_tab('about:blank')
        try:
            first = self.frame_process(tab, 'first')
            self.assertEqual(self.frame_process(tab, 'second'), first,
                             'the next page started another process')
        finally:
            tab.close()

    def test_incognito_keeps_no_error_page_process(self):
        """Closing incognito waits for its processes before the profile goes.
        A DevTools browser context is an incognito profile. Its frames show an
        error page whether uBO blocks them or they fail to connect."""
        context = self.browser.browser_call('Target.createBrowserContext')['browserContextId']
        try:
            target = self.browser.browser_call('Target.createTarget', url='about:blank',
                                               browserContextId=context)['targetId']
            tab = Page({'id': target, 'url': 'about:blank', 'webSocketDebuggerUrl':
                        f'ws://127.0.0.1:{self.browser.port}/devtools/page/{target}'})
            try:
                first = self.frame_process(tab, 'first', blocked=False)
                self.assertNotEqual(self.frame_process(tab, 'second', blocked=False), first,
                                    "the first page's process stayed")
            finally:
                tab.close()
        finally:
            self.browser.browser_call('Target.disposeBrowserContext', browserContextId=context)


if __name__ == '__main__':
    unittest.main()
