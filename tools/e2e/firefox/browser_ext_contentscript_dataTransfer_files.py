"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_contentscript_dataTransfer_files.js.

The test page uses the DragEvent constructor here for Firefox's
initDragEvent. The content script exports the results callback with
exportFunction (dubna#100)."""

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import html, start_with_error_reports

PATH = '/browser/browser/components/extensions/test/browser/file_dataTransfer_files.html'


class DataTransferFilesTest(FirefoxTest):
    hosts = ('mochi.test',)
    routes = {PATH: html('''<!DOCTYPE html>
<html>
  <head>
  </head>
  <body>
    <div id="result-content-script"></div>
    <div id="result-user-script"></div>
    <div id="result-page-script"></div>
    <script>
      "use strict";

      document.body.addEventListener('drop', function(e) {
        const files = e.dataTransfer.files || [];
        document.querySelector("#result-page-script").textContent = files[0]?.name;
        window.testDone();
      }, { once: true });

      const dataTransfer = new DataTransfer();
      dataTransfer.dropEffect = "move";
      dataTransfer.items.add(new File(
        ['<b>test file</b>'],
        "testfile.html",
        {type: "text/html"}
      ));
      const event = new DragEvent("drop", {
        bubbles: true, cancelable: true, view: window,
        relatedTarget: document.body, dataTransfer
      });
      document.body.dispatchEvent(event);
    </script>
  </body>
</html>''')}

    def test_content_and_user_scripts_data_transfer_files(self):
        extension = self.load_extension(
            manifest={'permissions': ['http://mochi.test/'], 'user_scripts': {}},
            background=JS('''async function () {
      await browser.contentScripts.register({
        js: [{ file: "content_script.js" }],
        matches: ["http://mochi.test/*"],
        runAt: "document_start",
      });

      await browser.userScripts.register({
        js: [{ file: "user_script.js" }],
        matches: ["http://mochi.test/*"],
        runAt: "document_start",
      });

      browser.test.sendMessage("scripts-registered");
    }'''),
            files={
                'content_script.js': JS('''function () {
        document.addEventListener(
          "drop",
          function (e) {
            const files = e.dataTransfer.files || [];
            document.querySelector("#result-content-script").textContent =
              files[0]?.name;
          },
          { once: true, capture: true }
        );

        // Export a function that will be called by the drop event listener subscribed
        // by the test page itself, which is the last one to be registered and then
        // executed. This function retrieve the test results and send them to be
        // asserted for the expected filenames.
        this.exportFunction(
          () => {
            const results = {
              contentScript: document.querySelector("#result-content-script")
                .textContent,
              userScript: document.querySelector("#result-user-script")
                .textContent,
              pageScript: document.querySelector("#result-page-script")
                .textContent,
            };
            browser.test.sendMessage("test-done", results);
          },
          window,
          { defineAs: "testDone" }
        );
      }'''),
                'user_script.js': JS('''function () {
        document.addEventListener(
          "drop",
          function (e) {
            const files = e.dataTransfer.files || [];
            document.querySelector("#result-user-script").textContent =
              files[0]?.name;
          },
          { once: true, capture: true }
        );
      }'''),
            })
        start_with_error_reports(extension, 'content_script.js')
        extension.await_message('scripts-registered')
        page = self.open_tab('http://mochi.test:8888' + PATH)
        self.assertEqual(extension.await_message('test-done'), {
            'contentScript': 'testfile.html',
            'userScript': 'testfile.html',
            'pageScript': 'testfile.html',
        }, 'Got the expected drag and drop filenames')
        self.browser.close_target(page)
        extension.unload()
