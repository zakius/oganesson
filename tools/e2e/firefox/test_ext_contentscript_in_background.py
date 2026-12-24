"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_contentscript_in_background.js.

The add-on's code is Firefox's, as it is."""

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import html


class ContentScriptInBackgroundTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/dummyFrame': html('')}

    def test_content_script_in_background_frame(self):
        extension = self.load_extension(
            manifest={'permissions': ['http://example.com/*']},
            files={'contentscript.js': JS('''function contentScript() {
    browser.test.log(`Running content script at ${document.URL}`);
    browser.test.sendMessage("done_in_content_script");
  }''')},
            background=JS('''async function background() {
    const FRAME_URL = "http://example.com:8888/dummyFrame";
    await browser.contentScripts.register({
      matches: ["http://example.com/dummyFrame"],
      js: [{ file: "contentscript.js" }],
      allFrames: true,
    });

    let f = document.createElement("iframe");
    f.src = FRAME_URL;
    document.body.appendChild(f);
  }'''))
        extension.startup()
        extension.await_message('done_in_content_script')
        extension.unload()
