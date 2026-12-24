"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_subframes_privileges.html.

The add-ons' code is Firefox's, as it is.

Left out: test_webext_contentscript_iframe_subframe_privileges, since Chromium
gives an add-on's page in a website's frame the APIs of its other pages, where
Firefox gives it a content script's; the remote frame of
test_webext_background_remote_subframe_privileges, whose check is a cookie of
mochitest's own page; and test_sub_subframe_conduit_verified_env, which sends
false metadata over Gecko's conduits."""

from extension_test_utils import JS
from firefox.head_mochitest import MochitestTest

BACKGROUND = JS(r'''function background() {
  browser.runtime.onMessage.addListener(async ({msg, success, tabId, error}) => {
    if (msg == "webext-tab-subframe-privileges") {
      if (success) {
        await browser.tabs.remove(tabId);

        browser.test.notifyPass(msg);
      } else {
        browser.test.log(`Got an unexpected error: ${error}`);

        let tabs = await browser.tabs.query({active: true});
        await browser.tabs.remove(tabs[0].id);

        browser.test.notifyFail(msg);
      }
    }
  });
  browser.tabs.create({url: browser.runtime.getURL("/tab.html")});
}''')

TAB_SUBFRAME_SCRIPT = JS(r'''async function tabSubframeScript() {
  browser.test.assertTrue(browser.tabs != undefined,
                          "Subframe of a privileged page has access to privileged APIs");
  if (browser.tabs) {
    try {
      let tab = await browser.tabs.getCurrent();
      browser.runtime.sendMessage({
        msg: "webext-tab-subframe-privileges",
        success: true,
        tabId: tab.id,
      });
    } catch (e) {
      browser.runtime.sendMessage({msg: "webext-tab-subframe-privileges", success: false, error: `${e}`});
    }
  } else {
    browser.runtime.sendMessage({
      msg: "webext-tab-subframe-privileges",
      success: false,
      error: `Privileged APIs missing in WebExtension tab sub-frame`,
    });
  }
}''')

BACKGROUND_SUBFRAME_SCRIPT = JS(r'''function backgroundSubframeScript() {
  browser.test.assertTrue(browser.tabs != undefined,
                          "Subframe of a background page has access to privileged APIs");
  browser.test.notifyPass("webext-background-subframe-privileges");
}''')

TAB_HTML = '''<!DOCTYPE>
          <head>
            <meta charset="utf-8">
          </head>
          <body>
            <iframe src="tab-subframe.html"></iframe>
          </body>
        </html>'''

TAB_SUBFRAME_HTML = '''<!DOCTYPE>
          <head>
            <meta charset="utf-8">
            <script src="tab-subframe.js"></script>
          </head>
        </html>'''

BACKGROUND_HTML = '''<!DOCTYPE>
         <head>
           <meta charset="utf-8">
         </head>
         <body>
           <iframe src="background-subframe.html"></iframe>
         </body>
       </html>'''

BACKGROUND_SUBFRAME_HTML = '''<!DOCTYPE>
         <head>
           <meta charset="utf-8">
           <script src="background-subframe.js"></script>
         </head>
       </html>'''


class SubframesPrivilegesTest(MochitestTest):

    def test_01_webext_tab_subframe_privileges(self):
        extension = self.load_extension(
            background=BACKGROUND,
            files={
                'tab.html': TAB_HTML,
                'tab-subframe.html': TAB_SUBFRAME_HTML,
                'tab-subframe.js': TAB_SUBFRAME_SCRIPT,
            })

        extension.startup()

        extension.await_finish('webext-tab-subframe-privileges')
        extension.unload()

    def test_02_webext_background_subframe_privileges(self):
        extension = self.load_extension(
            manifest={
                'background': {
                    'page': 'background.html',
                },
            },
            files={
                'background.html': BACKGROUND_HTML,
                'background-subframe.html': BACKGROUND_SUBFRAME_HTML,
                'background-subframe.js': BACKGROUND_SUBFRAME_SCRIPT,
            })

        extension.startup()

        extension.await_finish('webext-background-subframe-privileges')
        extension.unload()
