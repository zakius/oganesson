"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_browsingData_formData.js.

The add-on's code is Firefox's, as it is. Firefox's FormHistory is this
browser's table of what was typed in forms (`autofill` in the profile's Web
Data). Only the browser may write there while it runs, so each setup quits it,
writes the three entries with their dates and starts it again, and the add-on
is a permanent one. The checks read a copy of the database."""

import shutil
import sqlite3
import tempfile
import time
from contextlib import closing
from pathlib import Path

from extension_test_utils import JS, FirefoxTest

BACKGROUND = JS(r'''function background() {
    browser.test.onMessage.addListener(async (msg, options) => {
      if (msg == "removeFormData") {
        await browser.browsingData.removeFormData(options);
      } else {
        await browser.browsingData.remove(options, { formData: true });
      }
      browser.test.sendMessage("formDataRemoved");
    });
  }''')


class BrowsingDataFormDataTest(FirefoxTest):

    def web_data(self):
        return self.browser.profile / 'Default/Web Data'

    def count_entries(self, fieldname, message, expected):
        with tempfile.TemporaryDirectory() as copy:
            for suffix in ('', '-wal', '-journal'):
                if Path(f'{self.web_data()}{suffix}').exists():
                    shutil.copy(f'{self.web_data()}{suffix}', f'{copy}/db{suffix}')
            with closing(sqlite3.connect(f'{copy}/db')) as db:
                (count,), = db.execute('SELECT COUNT(*) FROM autofill WHERE name = ?', (fieldname,))
        self.is_(count, expected, message)

    def setup_form_history(self, extension):
        """Returns REFERENCE_DATE, in milliseconds."""
        self.browser.quit()
        reference = int(time.time())
        with closing(sqlite3.connect(self.web_data())) as db, db:
            db.execute('DELETE FROM autofill')
            db.executemany(
                'INSERT INTO autofill (name, value, value_lower, date_created, date_last_used, count)'
                ' VALUES (?, ?, ?, ?, ?, 1)',
                [(name, value, value, date, date) for name, value, date in (
                    ('reference', 'reference', reference),
                    ('10secondsAgo', '10s', reference - 10),
                    ('10minutesAgo', '10m', reference - 10 * 60))])
        extension.ready = False
        self.restart_browser()
        self.wait_reports(lambda: extension.ready, 'the background to load')

        # Sanity check.
        for name in ('reference', '10secondsAgo', '10minutesAgo'):
            self.count_entries(name, f'Checking for {name} form history entry creation', 1)
        return reference * 1000

    def check_entries(self, reference, seconds, minutes):
        for name, expected in (('reference', reference), ('10secondsAgo', seconds),
                               ('10minutesAgo', minutes)):
            should = 'still exist' if expected else 'be deleted'
            self.count_entries(name, f'{name} form entry should {should}.', expected)

    def test_01_form_data(self):
        extension = self.load_extension(
            use_addon_manager='permanent',
            background=BACKGROUND,
            manifest={
                'permissions': ['browsingData'],
            })

        def test_removal_method(method):
            # Clear form data with no since value.
            self.setup_form_history(extension)
            extension.send_message(method, {})
            extension.await_message('formDataRemoved')
            self.check_entries(0, 0, 0)

            # Clear form data with recent since value.
            reference = self.setup_form_history(extension)
            extension.send_message(method, {'since': reference})
            extension.await_message('formDataRemoved')
            self.check_entries(0, 1, 1)

            # Clear form data with old since value.
            reference = self.setup_form_history(extension)
            extension.send_message(method, {'since': reference - 1000000})
            extension.await_message('formDataRemoved')
            self.check_entries(0, 0, 0)

        extension.startup()

        test_removal_method('removeFormData')
        test_removal_method('remove')

        extension.unload()
