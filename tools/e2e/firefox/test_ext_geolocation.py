"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_geolocation.html.

Use DevTools' geolocation provider instead of the mochitest server.
Wait for the override before requesting a position, without a user gesture.
Only the tab gets an automatic yes to a prompt."""

from extension_test_utils import JS, FirefoxTest


class GeolocationTest(FirefoxTest):

    def locate(self, script, permission=False, tab=False):
        # A listener keeps the request in its original page, after setup.
        start = f'browser.test.onMessage.addListener({script}); browser.test.sendMessage("ready");'
        if tab:
            extension = self.load_extension(
                background=JS('''function () {
      browser.tabs.create({url: "tab.html"});
    }'''),
                files={'tab.html': '<html><head><meta charset="utf-8"><script src="tab.js"></script></head></html>',
                       'tab.js': start})
        else:
            extension = self.load_extension(
                manifest={'permissions': ['geolocation'] if permission else []}, background=start)
        extension.startup()
        extension.await_message('ready')
        if tab:
            page = self.browser.page(f'chrome-extension://{extension.id}/tab.html')
            self.browser.browser_call('Browser.setPermission', permission={'name': 'geolocation'},
                                      setting='granted', origin=f'chrome-extension://{extension.id}')
            self.addCleanup(self.browser.browser_call, 'Browser.resetPermissions')
        else:
            page = self.browser.extension_background(extension.id)
        try:
            page.call('Emulation.setGeolocationOverride', latitude=37.42, longitude=-122.08, accuracy=1)
            extension.send_message('locate')
            extension.await_finish(timeout=10)
        finally:
            if tab:
                self.browser.close_target(page)
            else:
                page.close()
        extension.unload()

    def test_geolocation(self):
        self.locate('''function () {
      navigator.geolocation.getCurrentPosition(() => {
        browser.test.notifyPass("success geolocation call");
      }, (error) => {
        browser.test.notifyFail(`geolocation call ${error}`);
      });
    }''', permission=True)

    def test_geolocation_no_permission(self):
        self.locate('''function () {
      navigator.geolocation.getCurrentPosition(() => {
        browser.test.notifyFail("success geolocation call");
      }, (error) => {
        browser.test.notifyPass(`geolocation call ${error}`);
      });
    }''')

    def test_geolocation_prompt(self):
        self.locate('''() => {
        navigator.geolocation.getCurrentPosition(() => {
          browser.test.notifyPass("success geolocation call");
        }, (error) => {
          browser.test.notifyFail(`geolocation call ${error}`);
        });
      }''', tab=True)
