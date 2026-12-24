"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_contentscript_about_blank.html.

The add-ons' code is Firefox's, as it is. Left out:
- the about:blank and about:srcdoc frames of a blob: page: Chromium matches
  them by the blob: URL, Firefox by its origin;
- tabs.executeScript() in the top-level about:blank after a click on the
  add-on's button: activeTab gives no access to about:blank in Chromium. The
  test reads which scripts ran from the content scripts' world instead."""

from extension_test_utils import JS, FirefoxTest
from firefox.head_mochitest import DIR, MochitestTest
from harness import Page, wait_for

STYLE = '''(() => {
  const styleOf = body => {
    const {color, backgroundColor, textAlign} = body.ownerDocument.defaultView.getComputedStyle(body);
    return [color, backgroundColor, textAlign];
  };
  return [document, document.getElementById("a_b").contentDocument].map(doc => styleOf(doc.body));
})()'''

ANY_URL = '1.matches_any_url_and_blank.js'
EXCLUDES = '2.does_not_care_about_exclude_matches_globs.js'
INCLUDE_GLOBS = '3.should_not_run_because_include_globs_is_set.js'
NO_MATCH_ABOUT_BLANK = '4.should_not_run_because_no_matchAboutBlank.js'
NO_MATCH = '5.should_not_run_because_matches_does_not_match_all_urls.js'


def make_js_file(filename):
    script = f'''
      dump("Running {filename} at " + location + ", origin " + origin + "\\\\n");
      globalThis.seenScripts ??= [];
      globalThis.seenScripts.push("{filename}");
    '''
    if filename == EXCLUDES:
        script += f'''
        // In an initial document, readyState = "complete".
        dump("{filename} ran at readyState " + document.readyState + "\\\\n");
        browser.test.sendMessage("seen_content_script");
      '''
    if filename == NO_MATCH:
        script += '''
    browser.test.sendMessage("legacy-matching-script:executed");
  '''
    return script


class ContentScriptAboutBlankTest(MochitestTest):
    browser_args = (*FirefoxTest.browser_args, '--disable-popup-blocking')

    def test_contentscript_about_blank(self):
        page_url = '*://mochi.test/*/file_with_about_blank.html'
        extension = self.load_extension(
            manifest={'content_scripts': [
                {
                    'match_about_blank': True,
                    'matches': [page_url, 'https://example.com/*/file_with_about_blank.html'],
                    'all_frames': True,
                    'css': ['all.css'],
                    'js': ['all.js'],
                },
                {
                    'matches': [page_url],
                    'css': ['mochi_without.css'],
                    'js': ['mochi_without.js'],
                    'all_frames': True,
                },
                {
                    'match_about_blank': True,
                    'matches': [page_url],
                    'css': ['mochi_with.css'],
                    'js': ['mochi_with.js'],
                    'all_frames': True,
                },
            ]},
            files={
                'all.js': JS('''function() {
      browser.runtime.sendMessage("all");
    }'''),
                'all.css': '''
      body { color: red; }
''',
                'mochi_without.js': JS('''function() {
      browser.runtime.sendMessage("mochi_without");
    }'''),
                'mochi_without.css': '''
      body { background: yellow; }
''',
                'mochi_with.js': JS('''function() {
      browser.runtime.sendMessage("mochi_with");
    }'''),
                'mochi_with.css': '''
      body { text-align: right; }
''',
            },
            background=JS('''function background() {
    browser.runtime.onMessage.addListener((script, {url}) => {
      // In this test, we only load http(s):-URLs at the top level.
      const kind = url.startsWith("http") ? "top" : url;
      browser.test.sendMessage("script", [script, kind, url]);
      browser.test.sendMessage(`${script}:${kind}`);
    });
  }'''))
        extension.startup()

        ran = []
        extension.on_message('script', ran.append)

        def check_scripts(*expected):
            """Exactly the `expected` scripts ran."""
            for script in expected:
                extension.await_message(script)
            self.assertEqual(len(ran), len(expected), ran)
            ran.clear()

        page = self.open_tab(f'https://example.com{DIR}/file_with_about_blank.html')
        check_scripts('all:top', 'all:about:blank', 'all:about:srcdoc')
        self.browser.close_target(page)

        page = self.open_tab(f'http://mochi.test:8888{DIR}/file_with_about_blank.html')
        check_scripts('all:top', 'all:about:blank', 'all:about:srcdoc', 'mochi_without:top',
                      'mochi_with:top', 'mochi_with:about:blank', 'mochi_with:about:srcdoc')
        self.assertEqual(page.eval(STYLE), [
            ['rgb(255, 0, 0)', 'rgb(255, 255, 0)', 'right'],
            ['rgb(255, 0, 0)', 'rgba(0, 0, 0, 0)', 'right'],
        ], "the page's and its about:blank frame's text color, background and text alignment")

        # about:blank toplevel popup.
        page.eval('globalThis.popup = window.open("about:blank"); 0')
        check_scripts('all:about:blank', 'mochi_with:about:blank')
        page.eval('popup.close()')

        # javascript:-URLs are loaded in an about:blank document.
        page.eval("""globalThis.popup = window.open(`javascript:'<iframe srcdoc="x"></iframe>'`); 0""")
        check_scripts('all:about:blank', 'mochi_with:about:blank',
                      'all:about:srcdoc', 'mochi_with:about:srcdoc')
        page.eval('popup.close()')

        self.browser.close_target(page)
        extension.unload()

    def top_level_about_blank(self, run_at):
        content_scripts = [
            {'match_about_blank': True, 'matches': ['*://*/*'], 'js': [ANY_URL]},
            {'match_about_blank': True, 'matches': ['*://*/*'], 'exclude_matches': ['<all_urls>'],
             'exclude_globs': ['*'], 'js': [EXCLUDES]},
            {'match_about_blank': True, 'matches': ['*://*/*'], 'include_globs': ['*'],
             'js': [INCLUDE_GLOBS]},
            {'matches': ['*://*/*'], 'js': [NO_MATCH_ABOUT_BLANK]},
            {'match_about_blank': True, 'matches': ['*://non.matching.example/*'],
             'js': [NO_MATCH]},
        ]
        extension = self.load_extension(
            manifest={
                'content_scripts': [{**script, 'run_at': run_at} for script in content_scripts],
                'browser_action': {},
                'permissions': ['activeTab'],
            },
            files={
                'get_seenScripts.js': JS('''() => {
      globalThis.seenScripts ??= [];
      globalThis.seenScripts.push("get_seenScripts.js");
      return globalThis.seenScripts;
    }'''),
                **{script['js'][0]: make_js_file(script['js'][0]) for script in content_scripts},
            },
            background=JS('''function background() {
    let tabId;
    browser.test.onMessage.addListener(async (msg, expected, description) => {
      if (msg === "openAboutBlankTab") {
        const tab = await browser.tabs.create({ url: "about:blank" });
        tabId = tab.id;
        browser.test.sendMessage("openAboutBlankTab_done");
        return;
      }
      if (msg === "closeAboutBlankTab") {
        await browser.tabs.remove(tabId);
        browser.test.sendMessage("closeAboutBlankTab_done");
        return;
      }
      browser.test.assertEq("seenScripts_check", msg, "Checking seenScripts");
      try {
        browser.test.log("Checking seen content scripts");
        let [ seenScripts ] = await browser.tabs.executeScript(
          tabId,
          {
            matchAboutBlank: true,
            file: "get_seenScripts.js",
          }
        );
        browser.test.assertDeepEq(expected, seenScripts.sort(), description);
      } catch (e) {
        browser.test.assertDeepEq(expected, { error: e.message }, description);
      }
      browser.test.sendMessage("seenScripts_check_done");
    });
    browser.browserAction.onClicked.addListener(tab => {
      browser.test.assertTrue(tab.active, "Active tab should be clicked");
      browser.test.assertEq(tabId, tab.id, "tabId should match");
      // Upon click, activeTab should be granted, so just return control.
      browser.test.sendMessage("got_activeTab");
    });
  }'''))
        extension.startup()
        before = {target['id'] for target in self.browser.targets()}
        extension.send_message('openAboutBlankTab')
        extension.await_message('openAboutBlankTab_done')
        tab = wait_for(lambda: next((target for target in self.browser.targets()
                                     if target['id'] not in before and target['type'] == 'page'), None),
                       what='the about:blank tab')

        extension.send_message('seenScripts_check', {'error': 'Missing host permission for the tab'},
                               "tabs.executeScript without activeTab shouldn't match top-level about:blank")
        extension.await_message('seenScripts_check_done')

        # Exactly one message: another one, which nothing awaits, fails the test.
        extension.await_message('seen_content_script')
        page = Page(tab)
        [world] = extension.content_script_contexts(page)
        seen = page.call('Runtime.evaluate', expression='seenScripts.sort()', contextId=world,
                         returnByValue=True)['result']['value']
        self.assertEqual(seen, [ANY_URL, EXCLUDES],
                         'Only content content scripts that match all URLs and matchAboutBlank should run')

        extension.send_message('closeAboutBlankTab')
        extension.await_message('closeAboutBlankTab_done')
        extension.unload()

    def test_toplevel_aboutblank_at_document_start(self):
        self.top_level_about_blank('document_start')

    def test_toplevel_aboutblank_match_with_permissions(self):
        self.top_level_about_blank('document_end')
