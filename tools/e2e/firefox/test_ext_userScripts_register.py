"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_userScripts_register.js.

Firefox's containers 1 to 4 are Personal, Work, Banking and Shopping, as this
browser's, whose cookieStoreIds are firefox-container-personal and so on: the
add-on names those. A page in a container or a private window opens as the
user opens one: from a link's "Open link in container" menu, or a private
window's new tab. The scripts match file_sample.html only, not <all_urls>, so
that they don't run in the page with that link and in what it opens. The rest
of the add-on's code is Firefox's, as it is."""

from extension_test_utils import JS, FirefoxTest
from harness import Page, wait_for

HTML = {'Content-Type': 'text/html'}
SAMPLE = b"""<!DOCTYPE HTML>

<html>
<head>
<meta charset="utf-8">
</head>
<body>

<div id="test">Sample text</div>

</body>
</html>
"""
# userContextId: this browser's container.
CONTAINERS = {1: 'Personal', 2: 'Work', 3: 'Banking', 4: 'Shopping'}


class UserScriptsRegisterTest(FirefoxTest):
    routes = {
        '/data/file_sample.html': (200, HTML, SAMPLE),
        '/links': (200, HTML, b'<!DOCTYPE html><a href="/blank">link</a>'),
        '/blank': (200, HTML, b'<!DOCTYPE html>blank'),
    }

    def open_in(self, url, options):
        """ExtensionTestUtils.loadContentPage(url, options): a page in a
        container ({userContextId}, 0 for none) or a private window
        ({privateBrowsing: true})."""
        before = {t['id'] for t in self.browser.targets()}
        private = options.get('privateBrowsing')
        if private:
            self.browser.key('ctrl+shift+n')
        elif options.get('userContextId'):
            links = self.open_tab(self.server.url('/links', host='localhost'))
            try:
                self.browser.click_element(links, 'a', button=3)
                for title in ('Open link in container', CONTAINERS[options['userContextId']]):
                    self.browser.click_view(wait_for(
                        lambda title=title: next((i for menu in self.browser.menus()
                                                  for group in menu for i in group
                                                  if i['Title'] == title), None),
                        what=f'the menu item "{title}"'))
            finally:
                self.browser.close_target(links)
        else:
            return self.open_tab(url)
        page = Page(wait_for(lambda: next((t for t in self.browser.targets()
                                           if t['id'] not in before and t['type'] == 'page'),
                                          None), what='the new tab'))
        if private:
            self.watch(page)
        self.load_url(page, url)
        return page

    def test_01_userscripts_register_cookieStoreId(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['<all_urls>'],
                'user_scripts': {},
            },
            background=JS(r'''async function background() {
  const matches = ["http://localhost/*/file_sample.html"];

  await browser.test.assertRejects(
    browser.userScripts.register({
      js: [{ code: "" }],
      matches,
      cookieStoreId: "not_a_valid_cookieStoreId",
    }),
    /Invalid cookieStoreId/,
    "userScript.register with an invalid cookieStoreId"
  );

  await browser.test.assertRejects(
    browser.userScripts.register({
      js: [{ code: "" }],
      matches,
      cookieStoreId: "",
    }),
    /Invalid cookieStoreId/,
    "userScripts.register with an invalid cookieStoreId"
  );

  let cookieStoreIdJSArray = [
    {
      id: "firefox-container-personal",
      code: `document.body.textContent += "1"`,
    },
    {
      id: ["firefox-container-work", "firefox-container-banking"],
      code: `document.body.textContent += "2-3"`,
    },
    {
      id: "firefox-private",
      code: `document.body.textContent += "private"`,
    },
    {
      id: "firefox-default",
      code: `document.body.textContent += "default"`,
    },
  ];

  for (let { id, code } of cookieStoreIdJSArray) {
    await browser.userScripts.register({
      js: [{ code }],
      matches,
      runAt: "document_end",
      cookieStoreId: id,
    });
  }

  await browser.contentScripts.register({
    js: [
      {
        code: `browser.test.sendMessage("last-content-script");`,
      },
    ],
    matches,
    runAt: "document_end",
  });

  browser.test.sendMessage("background_ready");
}'''),
            incognito_override='spanning')

        extension.startup()
        extension.await_message('background_ready')

        url = self.server.url('/data/file_sample.html', host='localhost')
        for options, expected_text_content in (
                ({'userContextId': 0}, 'default'),
                ({'userContextId': 1}, '1'),
                ({'userContextId': 2}, '2-3'),
                ({'userContextId': 3}, '2-3'),
                ({'userContextId': 4}, ''),
                ({'privateBrowsing': True}, 'private')):
            content_page = self.open_in(url, options)

            extension.await_message('last-content-script')

            # Omit the default content from file_sample.html.
            result = content_page.eval('document.body.textContent').replace(
                '\n\nSample text\n\n\n\n', '')

            self.browser.close_target(content_page)

            self.is_(result, expected_text_content,
                     f'Expected textContent on content page with {options}')

        extension.unload()
