"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_readerMode.js.

The add-on's code is Firefox's, as it is. http://example.com/ is a local
server here, with an article at readerModeArticle.html and a page without one
at readerModeNonArticle.html."""

from extension_test_utils import JS, FirefoxTest

HTML = {'Content-Type': 'text/html'}
PARAGRAPH = (b'<p>' + b'Lorem ipsum dolor sit amet, consectetur adipiscing elit, sed do eiusmod '
             b'tempor incididunt ut labore et dolore magna aliqua. ' * 6 + b'</p>')
READER_MODE_PREFIX = 'about:reader'


class TabsReaderModeTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {
        '/readerModeArticle.html': (200, HTML, (
            b'<!DOCTYPE html><title>Article title</title><article><h1>Article title</h1>'
            + PARAGRAPH * 4 + b'</article>')),
        '/readerModeNonArticle.html': (200, HTML, (
            b'<!DOCTYPE html><title>Non article title</title><p>Not an article</p>')),
    }

    def test_01_reader_mode(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['tabs'],
            },
            background=JS('''async function background() {
      let tab;
      let tabId;
      let expected = { isInReaderMode: false };
      let testState = {};
      browser.test.onMessage.addListener(async (msg, ...args) => {
        switch (msg) {
          case "updateUrl":
            expected.isArticle = args[0];
            expected.url = args[1];
            tab = await browser.tabs.update({ url: expected.url });
            tabId = tab.id;
            break;
          case "enterReaderMode":
            expected.isArticle = !args[0];
            expected.isInReaderMode = true;
            tab = await browser.tabs.get(tabId);
            browser.test.assertEq(
              false,
              tab.isInReaderMode,
              "The tab is not in reader mode."
            );
            if (args[0]) {
              browser.tabs.toggleReaderMode(tabId);
            } else {
              await browser.test.assertRejects(
                browser.tabs.toggleReaderMode(tabId),
                /The specified tab cannot be placed into reader mode/,
                "Toggle fails with an unreaderable document."
              );
              browser.test.assertEq(
                false,
                tab.isInReaderMode,
                "The tab is still not in reader mode."
              );
              browser.test.sendMessage("enterFailed");
            }
            break;
          case "leaveReaderMode":
            expected.isInReaderMode = false;
            tab = await browser.tabs.get(tabId);
            browser.test.assertTrue(
              tab.isInReaderMode,
              "The tab is in reader mode."
            );
            browser.tabs.toggleReaderMode(tabId);
            break;
        }
      });

      browser.tabs.onUpdated.addListener(async (tabId, changeInfo, tab) => {
        if (changeInfo.status === "complete") {
          testState.url = tab.url;
          let urlOk = expected.isInReaderMode
            ? testState.url.startsWith("about:reader")
            : expected.url == testState.url;
          if (urlOk && expected.isArticle == testState.isArticle) {
            browser.test.sendMessage("tabUpdated", tab);
          }
          return;
        }
        if (
          changeInfo.isArticle == expected.isArticle &&
          changeInfo.isArticle != testState.isArticle
        ) {
          testState.isArticle = changeInfo.isArticle;
          let urlOk = expected.isInReaderMode
            ? testState.url.startsWith("about:reader")
            : expected.url == testState.url;
          if (urlOk && expected.isArticle == testState.isArticle) {
            browser.test.sendMessage("isArticle", tab);
          }
        }
      });
    }'''))
        test_path = 'http://example.com/'
        extension.startup()

        extension.send_message('updateUrl', True, f'{test_path}readerModeArticle.html')
        tab = extension.await_message('isArticle')
        self.assertFalse(tab['url'].startswith(READER_MODE_PREFIX),
                         'Tab url does not indicate reader mode.')
        self.assertTrue(tab['isArticle'], 'Tab is readerable.')

        extension.send_message('enterReaderMode', True)
        tab = extension.await_message('tabUpdated')
        self.assertTrue(tab['url'].startswith(READER_MODE_PREFIX),
                        'Tab url indicates reader mode.')
        self.assertTrue(tab['isInReaderMode'], 'tab.isInReaderMode indicates reader mode.')

        extension.send_message('leaveReaderMode')
        tab = extension.await_message('tabUpdated')
        self.assertFalse(tab['url'].startswith(READER_MODE_PREFIX),
                         'Tab url does not indicate reader mode.')
        self.assertFalse(tab['isInReaderMode'],
                         'tab.isInReaderMode does not indicate reader mode.')

        extension.send_message('updateUrl', False, f'{test_path}readerModeNonArticle.html')
        tab = extension.await_message('tabUpdated')
        self.assertFalse(tab['url'].startswith(READER_MODE_PREFIX),
                         'Tab url does not indicate reader mode.')
        self.assertFalse(tab['isArticle'], 'Tab is not readerable.')
        self.assertFalse(tab['isInReaderMode'],
                         'tab.isInReaderMode does not indicate reader mode.')

        extension.send_message('enterReaderMode', False)
        extension.await_message('enterFailed')

        extension.unload()
