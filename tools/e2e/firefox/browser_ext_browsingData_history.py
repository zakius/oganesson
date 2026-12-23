"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_browsingData_history.js.

The add-on's code is Firefox's, as it is. Firefox gives the visits that it
adds with PlacesTestUtils dates of its choice. Here a helper add-on makes and
counts them with the history API, whose addUrl() dates a visit now. So each
setup makes the older visit, then takes the time that the "recent since" step
passes on, then makes the other two."""

from extension_test_utils import JS, FirefoxTest

OLD_URL = 'http://example.com/'
RECENT_URL = 'http://example.com/2/'

BACKGROUND = JS(r'''function background() {
    browser.test.onMessage.addListener(async (msg, options) => {
      if (msg == "removeHistory") {
        await browser.browsingData.removeHistory(options);
      } else {
        await browser.browsingData.remove(options, { history: true });
      }
      browser.test.sendMessage("historyRemoved");
    });
  }''')

# PlacesUtils.history.clear(), PlacesTestUtils.addVisits() and visitsInDB().
# "setup" answers with a time between the first visit and the other two.
PLACES = JS(r'''function background() {
    const sleep = () => new Promise(resolve => setTimeout(resolve, 20));
    browser.test.onMessage.addListener(async (msg, ...urls) => {
      if (msg == "setup") {
        let [oldUrl, recentUrl] = urls;
        await browser.history.deleteAll();
        await browser.history.addUrl({ url: oldUrl });
        await sleep();
        let reference = Date.now();
        await sleep();
        await browser.history.addUrl({ url: oldUrl });
        await browser.history.addUrl({ url: recentUrl });
        browser.test.sendMessage("setup", reference);
      } else {
        let visits = await browser.history.getVisits({ url: urls[0] });
        browser.test.sendMessage("visits", visits.length);
      }
    });
  }''')


class BrowsingDataHistoryTest(FirefoxTest):

    def check_visits(self, recent, old, message):
        for url, expected in ((RECENT_URL, recent), (OLD_URL, old)):
            self.places.send_message('visits', url)
            self.is_(self.places.await_message('visits'), expected, f'{message} ({url})')

    def setup_history(self):
        self.places.send_message('setup', OLD_URL, RECENT_URL)
        reference = self.places.await_message('setup')
        self.check_visits(1, 2, 'Expected number of visits found in history database.')
        return reference

    def test_01_history(self):
        self.places = self.load_extension(
            manifest={'permissions': ['history']}, background=PLACES)
        self.places.startup()

        extension = self.load_extension(
            background=BACKGROUND,
            manifest={
                'permissions': ['browsingData'],
            })
        removed = 'Expected number of visits removed from history database.'

        def test_removal_method(method):
            # Clear history with no since value.
            self.setup_history()
            extension.send_message(method, {})
            extension.await_message('historyRemoved')
            self.check_visits(0, 0, removed)

            # Clear history with recent since value.
            reference = self.setup_history()
            extension.send_message(method, {'since': reference})
            extension.await_message('historyRemoved')
            self.check_visits(0, 1, removed)

            # Clear history with old since value.
            reference = self.setup_history()
            extension.send_message(method, {'since': reference - 100000})
            extension.await_message('historyRemoved')
            self.check_visits(0, 0, removed)

        extension.startup()

        test_removal_method('removeHistory')
        test_removal_method('remove')

        extension.unload()
        self.places.unload()
