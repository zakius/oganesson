"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_sendmessage_frameId.html.

The add-on's code is Firefox's, as it is."""

from extension_test_utils import JS
from firefox.head_mochitest import MochitestTest

HTML = '<!doctype html><meta charset="utf-8"><script src="script.js"></script>'

BACKGROUND = JS(r'''function background() {
  browser.runtime.onMessage.addListener((msg, sender) => {
    browser.test.sendMessage(msg, sender);
  });
  browser.tabs.create({url: "tab.html"});
}''')

SCRIPT = JS(r'''() => {
  browser.runtime.sendMessage(window.top === window ? "tab" : "iframe");
}''')


class SendmessageFrameIdTest(MochitestTest):

    def test_01_sendMessage_frameId(self):
        extension = self.load_extension(
            background=BACKGROUND,
            files={
                'iframe.html': HTML,
                'tab.html': f'{HTML}<iframe src="iframe.html"></iframe>',
                'script.js': SCRIPT,
            })

        extension.startup()

        tab = extension.await_message('tab')
        self.check(tab['url'].endswith('tab.html'), 'Got the message from the tab')
        self.is_(tab['frameId'], 0, 'And sender.frameId is zero')

        iframe = extension.await_message('iframe')
        self.check(iframe['url'].endswith('iframe.html'), 'Got the message from the iframe')
        self.is_(type(iframe['frameId']), int, 'With sender.frameId of type number')
        self.check(iframe['frameId'] > 0, 'And sender.frameId greater than zero')

        extension.unload()
