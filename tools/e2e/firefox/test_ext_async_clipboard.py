"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_async_clipboard.html.

Use the browser's isolated X display for the clipboard. The helper page
copies or pastes plain text and XSetSelectionOwner clears the selection.
Keep Firefox's errors for a request without user activation."""

import ctypes
import json

from extension_test_utils import JS
from firefox.head_mochitest import DIR, MochitestTest

SHARED = JS('''function shared() {
  this.clipboardWriteText = function(txt) {
    return navigator.clipboard.writeText(txt);
  };

  this.clipboardWrite = function(items) {
    return navigator.clipboard.write(items);
  };

  this.clipboardReadText = function() {
    return navigator.clipboard.readText();
  };

  this.clipboardRead = function() {
    return navigator.clipboard.read();
  };
}''')

WITHOUT_PERMISSION = JS('''async function withoutPermission() {
    const item = new ClipboardItem({
      "text/plain": new Blob(["HI"], {type: "text/plain"})
    });
    await browser.test.assertRejects(
      clipboardRead(),
      "Clipboard read request was blocked due to lack of user activation.",
      "Read should be denied without permission"
    );
    await browser.test.assertRejects(
      clipboardWrite([item]),
      "Clipboard write was blocked due to lack of user activation.",
      "Write should be denied without permission"
    );
    await browser.test.assertRejects(
      clipboardWriteText("blabla"),
      "Clipboard write was blocked due to lack of user activation.",
      "WriteText should be denied without permission"
    );
    await browser.test.assertRejects(
      clipboardReadText(),
      "Clipboard read request was blocked due to lack of user activation.",
      "ReadText should be denied without permission"
    );
    browser.test.sendMessage("ready");
  }''')


class AsyncClipboardTest(MochitestTest):

    def clear_clipboard(self):
        x11 = ctypes.CDLL('libX11.so.6')
        x11.XOpenDisplay.restype = ctypes.c_void_p
        display = ctypes.c_void_p(x11.XOpenDisplay(self.browser.xvfb.display.encode()))
        self.assertTrue(display)
        try:
            clipboard = x11.XInternAtom(display, b'CLIPBOARD', 0)
            x11.XSetSelectionOwner(display, clipboard, 0, 0)
        finally:
            x11.XCloseDisplay(display)

    def test_background_no_permissions(self):
        extension = self.load_extension(background=f'{SHARED}\n{WITHOUT_PERMISSION}')
        extension.startup()
        extension.await_message('ready')
        extension.unload()

    def content(self, script, permission=None, copy=None):
        self.clear_clipboard()
        if copy:
            self.tab.eval(f'''const field = document.body.appendChild(document.createElement("textarea"));
                              field.value = {json.dumps(copy)};
                              field.select();''')
            self.assertTrue(self.tab.eval('document.execCommand("copy")'))
        extension = self.load_extension(
            manifest={
                'permissions': [permission] if permission else [],
                'content_scripts': [{'js': ['shared.js', 'contentscript.js'],
                                     'matches': ['https://example.com/*/file_sample.html']}],
            },
            files={'shared.js': SHARED, 'contentscript.js': script})
        extension.startup()
        page = self.open_tab(f'https://example.com{DIR}/file_sample.html')
        try:
            extension.await_message('ready', timeout=10)
            if permission == 'clipboardWrite':
                page.eval('document.body.appendChild(document.createElement("textarea")).focus()')
                self.browser.key('ctrl+v')
                self.wait_reports(lambda: page.eval('document.activeElement.value') == 'HI',
                                  'HI on the clipboard', timeout=5)
        finally:
            self.browser.close_target(page)
        extension.unload()

    def test_content_no_permission(self):
        self.content(WITHOUT_PERMISSION)

    def test_write_text(self):
        self.content(JS('''function contentScript() {
    let str = "HI";
    clipboardWriteText(str).then(function() {
      // nothing here
      browser.test.sendMessage("ready");
    }, function() {
      browser.test.fail("WriteText promise rejected");
      browser.test.sendMessage("ready");
    }); // clipboardWriteText
  }'''), 'clipboardWrite')

    def test_read_text(self):
        self.content(JS('''function contentScript() {
    let str = "HI";
    clipboardReadText().then(function(strData) {
      if (strData == str) {
        browser.test.succeed("Successfully read from clipboard");
      } else {
        browser.test.fail("ReadText read the wrong thing from clipboard:" + strData);
      }
      browser.test.sendMessage("ready");
    }, function() {
      browser.test.fail("ReadText promise rejected");
      browser.test.sendMessage("ready");
    }); // clipboardReadText
  }'''), 'clipboardRead', 'HI')

    def test_write(self):
        self.content(JS('''function contentScript() {
    const item = new ClipboardItem({
      "text/plain": new Blob(["HI"], {type: "text/plain"})
    });
    clipboardWrite([item]).then(function() {
      // nothing here
      browser.test.sendMessage("ready");
    }, function() { // clipboardWrite promise error function
      browser.test.fail("Write promise rejected");
      browser.test.sendMessage("ready");
    }); // clipboard write
  }'''), 'clipboardWrite')

    def test_read(self):
        self.content(JS('''function contentScript() {
    clipboardRead().then(async function(items) {
      let blob = await items[0].getType("text/plain");
      let s = await blob.text();
      if (s == "HELLO") {
        browser.test.succeed("Read promise successfully read the right thing");
      } else {
        browser.test.fail("Read read the wrong string from clipboard:" + s);
      }
      browser.test.sendMessage("ready");
    }, function() { // clipboardRead promise error function
      browser.test.fail("Read promise rejected");
      browser.test.sendMessage("ready");
    }); // clipboard read
  }'''), 'clipboardRead', 'HELLO')

    def test_empty_text(self):
        self.content(JS('''function contentScript() {
    clipboardReadText().then(function(strData) {
      if (strData == "") {
        browser.test.succeed("ReadText successfully read correct thing from an empty clipboard");
      } else {
        browser.test.fail("ReadText should have read an empty string, but read:" + strData);
      }
      browser.test.sendMessage("ready");
    }, function(err) {
      browser.test.fail("ReadText promise rejected: " + err);
      browser.test.sendMessage("ready");
    });
  }'''), 'clipboardRead')

    def test_empty(self):
        self.content(JS('''function contentScript() {
    clipboardRead().then(function(items) {
      if (items.length) {
        browser.test.fail("Read read the wrong thing from clipboard, " +
          "ClipboardItem has this many entries: " + items[0].types.length);
      } else {
        browser.test.succeed("Read promise successfully resolved");
      }
      browser.test.sendMessage("ready");
    }, function(err) {
      browser.test.fail("Read promise rejected: " + err);
      browser.test.sendMessage("ready");
    });
  }'''), 'clipboardRead')
