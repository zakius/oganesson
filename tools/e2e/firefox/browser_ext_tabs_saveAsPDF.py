"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_tabs_saveAsPDF.js.

The add-on's code is Firefox's, as it is. http://example.net/ is a local
server. For Firefox's MockFilePicker the test presses Return or Escape in the
real save dialog, which opens in the Downloads folder of the browser's
temporary HOME, so the file has the name that the dialog proposes: the page's
title. That name ends in .pdf here, where Firefox leaves the extension to its
file picker.

A save dialog can't choose a folder's name for a file, as Firefox's picker does
for "not_saved": here the folder that the file would go to is read-only."""

from extension_test_utils import JS, FirefoxTest


class TabsSaveAsPDFTest(FirefoxTest):
    hosts = ('example.net',)
    routes = {'/': (200, {'Content-Type': 'text/html'}, b'<title>mochitest index /</title>')}

    def check_return_status(self, expected_status):
        """testReturnStatus(): tabs.saveAsPDF() returns the correct status."""
        tab = self.open_tab('http://example.net/')
        save_dir = self.browser.home / 'Downloads'
        save_file = save_dir / 'mochitest index _.pdf'
        exists = expected_status in ('replaced', 'not_replaced')
        save_file.unlink(missing_ok=True)
        if exists:
            save_file.touch()
        if expected_status == 'not_replaced':
            save_file.chmod(0o444)
        elif expected_status == 'not_saved':
            save_dir.chmod(0o555)
        # Also after a failure, which would leave the next tests a read-only folder.
        self.addCleanup(save_dir.chmod, 0o755)

        extension = self.load_extension(
            manifest={'description': expected_status},
            background=JS('''async function () {
      let pageSettings = {};

      let expected = chrome.runtime.getManifest().description;

      let status = await browser.tabs.saveAsPDF(pageSettings);

      browser.test.assertEq(expected, status, "Got expected status");

      browser.test.notifyPass("tabs.saveAsPDF");
    }'''))
        extension.startup()
        self.browser.answer_save_dialog(
            key='Escape' if expected_status == 'canceled' else 'Return', replace=exists)
        extension.await_finish('tabs.saveAsPDF')
        extension.unload()

        if expected_status in ('saved', 'replaced'):
            self.assertEqual(save_file.read_bytes()[:4], b'%PDF', 'Got correct magic number - %PDF')
        self.browser.close_target(tab)

    def test_01_saved(self):
        self.check_return_status('saved')

    def test_02_replaced(self):
        self.check_return_status('replaced')

    def test_03_canceled(self):
        self.check_return_status('canceled')

    def test_04_not_saved(self):
        self.check_return_status('not_saved')

    def test_05_not_replaced(self):
        self.check_return_status('not_replaced')

    def check_file_name(self, expected_file_name):
        """testFileName(): tabs.saveAsPDF() saves with the correct filename."""
        tab = self.open_tab('http://example.net/')
        save_file = self.browser.home / 'Downloads' / f'{expected_file_name}.pdf'
        save_file.unlink(missing_ok=True)

        extension = self.load_extension(
            manifest={'description': expected_file_name},
            background=JS('''async function () {
      let pageSettings = {};

      let expected = chrome.runtime.getManifest().description;

      if (expected == "definedFileName") {
        pageSettings.toFileName = expected;
      }

      let status = await browser.tabs.saveAsPDF(pageSettings);

      browser.test.assertEq("saved", status, "Got expected status");

      browser.test.notifyPass("tabs.saveAsPDF");
    }'''))
        extension.startup()
        self.browser.answer_save_dialog()
        extension.await_finish('tabs.saveAsPDF')
        extension.unload()

        self.assertEqual(save_file.read_bytes()[:4], b'%PDF', 'Got correct magic number - %PDF')
        self.browser.close_target(tab)

    def test_06_defined_filename(self):
        self.check_file_name('definedFileName')

    def test_07_undefined_filename(self):
        # If pageSettings.toFileName is undefined, the expected filename will
        # be the test page title "mochitest index /" with the "/" replaced by
        # "_".
        self.check_file_name('mochitest index _')
