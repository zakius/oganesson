"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_popup_select_in_oopif.js.

The add-on's code is Firefox's, as it is. https://example.com is a local
HTTPS server here, whose document-builder.sjs gives the page that Firefox's
builds from its URL. The clicks are real ones, on the add-on's toolbar button
and on the <select> (browser_ext_popup_select.open_select()). The test runs on
X11 (xwininfo). Left out: the setup for macOS, and its place for the list; and
select.focus() before the click, which gives the <select> the focus itself.
"""

import urllib.parse

from firefox import head, head_browserAction, head_pageAction
from firefox.browser_ext_popup_select import close_select, open_select
from harness import Page, wait_for

IFRAME = '''
<html>
  <style>
  html,body {
    margin: 0;
    padding: 0;
  }
  </style>
  <select>
  <option>Foo</option>
  <option>Bar</option>
  <option>Baz</option>
  </select>
</html>'''
IFRAME_SRC = urllib.parse.quote(IFRAME)


class PopupSelectInOopifTest(head.HttpsTest):
    wayland = False
    https_routes = {'/document-builder.sjs': (200, {'Content-Type': 'text/html'}, IFRAME.encode())}

    def test_01_popup_select_popup(self):
        extension = self.load_extension(
            manifest={
                'browser_action': {
                    'default_popup': 'popup.html',
                    'browser_style': False,
                },
            },

            files={
                'popup.html': '''<!DOCTYPE html>
        <html>
          <head><meta charset="utf-8"></head>
          <style>
          html,body {
            margin: 0;
            padding: 0;
          }
          iframe {
            border: none;
          }
          </style>
          <body>
          <iframe src="https://example.com/document-builder.sjs?html=%s">
          </iframe>
          </body>
        </html>''' % IFRAME_SRC,
            })

        extension.startup()

        head.focus_browser_window(self)
        head_browserAction.open_browser_action_panel(self, extension, pinned=True)

        iframe = Page(wait_for(
            lambda: next((t for t in self.browser.targets() if t['type'] == 'iframe'
                          and t['url'].startswith('https://example.com/document-builder.sjs')), None),
            what="the popup's out-of-process iframe"))
        iframe.wait_loaded('the iframe', gesture=False)

        select_rect = iframe.eval('''(() => {
      const select = document.querySelector("select");
      const r = select.getBoundingClientRect();

      return { left: r.left, bottom: r.bottom, x: r.x + r.width / 2, y: r.y + r.height / 2 };
    })()''', gesture=False)
        iframe.close()
        # The iframe is at the popup's origin.
        view = head_pageAction.popup_web_view(self).bounds

        left, top, _, _ = open_select(self, view['x'] + int(select_rect['x']),
                                      view['y'] + int(select_rect['y']))

        self.is_(left, int(view['x'] + select_rect['left']),
                 'Select popup has the correct x origin')
        self.is_(top, int(view['y'] + select_rect['bottom']),
                 'Select popup has the correct y origin')

        close_select(self)

        head_browserAction.close_browser_action(self, extension)

        extension.unload()
