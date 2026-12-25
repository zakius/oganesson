"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_clipboard.html.

The add-ons' code is Firefox's, as it is. mochi.test is a local server. The
test reads and fills the clipboard as the user does, with Ctrl+V and Ctrl+C in
a page's text field.

The content script without the permission runs in a browser of its own, before
any user gesture: Chromium lets a page copy without the permission for 5
seconds after one, and hands a gesture on from page to page through an add-on.
A page's message to uBlock Origin brings it along, and the page that uBlock
Origin next runs a script in gets it."""

from extension_test_utils import JS, FirefoxTest
from harness import wait_for

HTML = {'Content-Type': 'text/html'}
PAGE = 'http://mochi.test:8888/tests/file_sample.html'
FIELD = 'http://mochi.test:8888/field'
SHARED = JS('''function shared() {
  let field = document.createElement("textarea");
  document.body.appendChild(field);
  field.contentEditable = true;

  this.doCopy = function(txt) {
    field.value = txt;
    field.select();
    return document.execCommand("copy");
  };

  this.doPaste = function() {
    field.select();
    return document.execCommand("paste") && field.value;
  };
}''')
PERMISSIONS_DENIED = '''function backgroundScript() {
    browser.test.assertEq(false, doCopy("whatever"),
                          "copy should be denied without permission");
    browser.test.assertEq(false, doPaste(),
                          "paste should be denied without permission");
    browser.test.sendMessage("ready");
  }'''
COPY = '''function backgroundScript() {
    browser.test.onMessage.addListener(txt => {
      browser.test.assertEq(true, doCopy(txt),
        "copy should be allowed with permission");
    });
    browser.test.sendMessage("ready");
  }'''
PASTE = '''function () {
        browser.test.sendMessage("paste", doPaste());
      }'''


class ClipboardPagesTest(FirefoxTest):
    """The pages and add-ons that both classes below use."""

    hosts = ('mochi.test',)
    routes = {
        '/tests/file_sample.html': (200, HTML, b'<!DOCTYPE html><title>sample</title>Sample text'),
        '/field': (200, HTML, b'<!DOCTYPE html><title>field</title><textarea autofocus></textarea>'),
    }

    def open_field(self, text=''):
        page = self.open_tab(FIELD)
        page.eval(f'const field = document.querySelector("textarea"); field.value = {text!r};'
                  'field.focus(); field.select();')
        return page

    def clipboard_string(self):
        page = self.open_field()
        self.browser.key('ctrl+v')
        text = wait_for(lambda: page.eval('document.querySelector("textarea").value'),
                        what='the pasted text')
        self.browser.close_target(page)
        return text

    def clipboard_copy_string(self, text):
        page = self.open_field(text)
        page.eval('document.addEventListener("copy", () => { globalThis.copied = true; }); 0')
        self.browser.key('ctrl+c')
        wait_for(lambda: page.eval('globalThis.copied === true'), what='the text to be copied')
        self.browser.close_target(page)

    def background_extension(self, source, permissions=()):
        return self.load_extension(manifest={'permissions': list(permissions)},
                                   background=f'{SHARED}\n{JS(source)}')

    def content_script_extension(self, source, permissions=()):
        return self.load_extension(
            manifest={
                'permissions': list(permissions),
                'content_scripts': [{
                    'js': ['shared.js', 'contentscript.js'],
                    'matches': ['*://mochi.test/*/file_sample.html'],
                }],
            },
            files={
                'shared.js': SHARED,
                'contentscript.js': JS(source),
            })


class ContentScriptPermissionsTest(ClipboardPagesTest):

    def test_03_contentscript_clipboard_permissions(self):
        extension = self.content_script_extension(PERMISSIONS_DENIED)
        extension.startup()
        page = self.open_tab(PAGE)
        extension.await_message('ready')
        self.browser.close_target(page)
        extension.unload()


class ClipboardTest(ClipboardPagesTest):

    def check_copy(self, extension, text):
        extension.send_message(text)
        # The add-on gives no answer: its assertion's report comes once it copied.
        extension.flush()
        self.is_(self.clipboard_string(), text, 'the add-on copied the text')

    def test_01_background_clipboard_permissions(self):
        extension = self.background_extension(PERMISSIONS_DENIED)
        extension.startup()
        extension.await_message('ready')
        extension.unload()

    def test_02_background_clipboard_copy(self):
        extension = self.background_extension(COPY, ['clipboardWrite'])
        extension.startup()
        extension.await_message('ready')
        self.check_copy(extension, 'dummy string to copy')
        extension.unload()

    def test_04_contentscript_clipboard_copy(self):
        extension = self.content_script_extension(COPY, ['clipboardWrite'])
        extension.startup()
        page = self.open_tab(PAGE)
        extension.await_message('ready')
        self.check_copy(extension, 'dummy string to copy in content script')
        self.browser.close_target(page)
        extension.unload()

    def test_05_contentscript_clipboard_paste(self):
        extension = self.content_script_extension(PASTE, ['clipboardRead'])

        strange = 'A Strange Thing'
        self.clipboard_copy_string(strange)

        extension.startup()
        page = self.open_tab(PAGE)
        self.is_(extension.await_message('paste'), strange, 'the correct string was pasted')
        self.browser.close_target(page)
        extension.unload()

    def test_06_background_clipboard_paste(self):
        extension = self.background_extension(PASTE, ['clipboardRead'])

        strange = 'Stranger Things'
        self.clipboard_copy_string(strange)

        extension.startup()
        self.is_(extension.await_message('paste'), strange, 'the correct string was pasted')
        extension.unload()
