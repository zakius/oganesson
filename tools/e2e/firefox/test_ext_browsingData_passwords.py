"""Port of Firefox's
browser/components/extensions/test/xpcshell/test_ext_browsingData_passwords.js.

Use dummy logins in the throwaway profile's Login Data database.
Set their times with the browser stopped, including Firefox's account
sentinel. Firefox's two messages both take its remove() branch because
the background tests for "removeHistory". Keep that spelling."""

import sqlite3
import time

from extension_test_utils import JS, FirefoxTest
from harness import wait_for

OLD = 'http://mozilla.org'
NEW = 'http://mozilla.com'
FXA = 'chrome://FirefoxAccounts'


class BrowsingDataPasswordsTest(FirefoxTest):

    def setup_passwords(self):
        page = self.open_tab('chrome://password-manager')
        wait_for(lambda: page.eval('!!chrome.passwordsPrivate'), what='password manager')
        for host in (OLD, NEW, 'https://account.example'):
            page.eval("chrome.passwordsPrivate.addPassword({"
                      f"url: '{host}/', username: 'username', password: 'password', "
                      "note: '', useAccountStore: false})")
        wait_for(lambda: page.eval('chrome.passwordsPrivate.getSavedPasswordList().then(logins => '
                                   'logins.flatMap(login => login.affiliatedDomains).length)') == 3,
                 what='all three saved logins')
        self.browser.quit()
        reference = int(time.time() * 1000)
        try:
            with sqlite3.connect(self.database) as db:
                db.execute('UPDATE logins SET origin_url=?, signon_realm=? WHERE origin_url=?',
                           (FXA, FXA, 'https://account.example/'))
                for host in (OLD, NEW, FXA):
                    # Chromium stores microseconds since 1601.
                    stamp = (reference + 11644473600000 - (10000 if host == OLD else 0)) * 1000
                    result = db.execute(
                        'UPDATE logins SET date_created=?, date_password_modified=? WHERE origin_url=?',
                        (stamp, stamp, host if host == FXA else host + '/'))
                    self.assertEqual(result.rowcount, 1, host)
        finally:
            self.browser.start()
        return reference

    def test_passwords(self):
        self.database = self.browser.profile / 'Default/Login Data'
        for method in ('removePasswords', 'remove'):
            for age in (None, 1000, 20000):
                reference = self.setup_passwords()
                extension = self.load_extension(
                    manifest={'permissions': ['browsingData']},
                    background=JS('''function background() {
    browser.test.onMessage.addListener(async (msg, options) => {
      if (msg == "removeHistory") {
        await browser.browsingData.removePasswords(options);
      } else {
        await browser.browsingData.remove(options, { passwords: true });
      }
      browser.test.sendMessage("passwordsRemoved");
    });
  }'''))
                extension.startup()
                extension.send_message(method, {} if age is None else {'since': reference - age})
                extension.await_message('passwordsRemoved')
                extension.unload()
                self.browser.quit()
                try:
                    with sqlite3.connect(self.database) as db:
                        hosts = sorted(row[0].rstrip('/') for row in db.execute('SELECT origin_url FROM logins'))
                        self.is_(hosts, sorted([FXA, OLD] if age == 1000 else [FXA]),
                                 f'Logins kept after {method}, age {age}')
                        db.execute('DELETE FROM logins')
                finally:
                    self.browser.start()
