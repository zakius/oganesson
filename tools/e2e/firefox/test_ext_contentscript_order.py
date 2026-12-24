"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_contentscript_order.js.

The scripts and the styles are Firefox's. Left out:
- Firefox's caches: the switch that turns preloading off, the pref
  extensions.webextensions.content_scripts.ordered, and what is in the style
  cache.
- The styles' run_at: Chromium applies all of a page's content styles at
  document_start, whatever their run_at, and only the scripts wait. So
  end_1.css applies at document_start too, and the last style isn't the last
  one of document_end (--css-run-at).
"""

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import html


class ContentScriptOrderTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/hey': html("<html class='start'>")}

    def test_js_order(self):
        extension = self.load_extension(
            manifest={'content_scripts': [
                {'matches': ['*://example.com/hey'], 'js': [name], 'run_at': run_at}
                for name, run_at in (
                    # document_end scripts, should execute after document_start (below).
                    ('3.js', 'document_end'),
                    # 2.js is likely already cached because it ran at document_start.
                    ('2.js', 'document_end'),
                    ('4.js', 'document_end'),
                    # document_start scripts - should execute first.
                    ('1.js', 'document_start'),
                    ('2.js', 'document_start'),
                    # document_idle scripts - should execute last.
                    ('done_check_js.js', 'document_idle'),
                )]},
            files={
                **{f'{n}.js': f"document.documentElement.className += ' _{n}';" for n in range(1, 5)},
                'done_check_js.js': JS('''() => {
        // Note: _2 is run twice; the second time it is expected to be cached.
        browser.test.assertEq(
          "start _1 _2 _3 _2 _4",
          document.documentElement.className,
          "Content script execution order should be: run_at, then array order"
        );
        browser.test.sendMessage("done");
      }'''),
            })
        extension.startup()
        page = self.open_tab('http://example.com/hey')
        extension.await_message('done')
        self.browser.close_target(page)
        extension.unload()

    def test_css_order(self):
        def top(css, script, run_at):
            return {'matches': ['*://example.com/hey?top'], 'css': css, 'js': [script], 'run_at': run_at}

        def frame(run_at, **files):
            return {'all_frames': True, 'matches': ['*://example.com/hey?frame'],
                    'run_at': run_at, **files}

        extension = self.load_extension(
            manifest={'content_scripts': [
                # We'll load a top frame to cache two stylesheets.
                top(['start_1.css', 'start_3.css'], 'check_top_start.js', 'document_start'),
                top(['end_1.css', 'end_3.css'], 'check_top_end.js', 'document_end'),
                *(frame('document_end', css=[f'end_{n}.css']) for n in range(1, 4)),
                *(frame('document_start', css=[f'start_{n}.css']) for n in range(1, 4)),
                # Script runs after above document_start and document_end styles.
                frame('document_end', js=['done_check_css.js']),
            ]},
            files={
                # The order of application is reflected in the CSS variables.
                'start_1.css': ':root { --css-start-12: 1; --css-start-1: 1; }',
                'start_2.css': ':root { --css-start-12: 2; --css-start-23: 2; }',
                'start_3.css': ':root { --css-start-23: 3; --css-run-at: start; }',
                'end_1.css': ':root { --css-end-12: 1; --css-end-1: 1; }',
                'end_2.css': ':root { --css-end-12: 2; --css-end-23: 2; }',
                'end_3.css': ':root { --css-end-23: 3; --css-run-at: end; }',
                'check_top_start.js': JS('''() => {
        const style = getComputedStyle(document.documentElement);
        // Sanity check: non-precompiled style applies.
        browser.test.assertEq(
          "1",
          style.getPropertyValue("--css-start-1"),
          "start_1.css applied at document_start"
        );
        browser.test.sendMessage("done:check_top_start");
      }'''),
                'check_top_end.js': JS('''() => {
        const style = getComputedStyle(document.documentElement);
        browser.test.assertEq(
          "1",
          style.getPropertyValue("--css-end-1"),
          "end_1.css applied at document_end"
        );
        browser.test.sendMessage("done:check_top_end");
      }'''),
                'done_check_css.js': JS('''() => {
        const style = getComputedStyle(document.documentElement);
        // Reminder: declared order is: (cached) 1, (new) 2, (cached) 3.
        let expectations = [
          // These verify that the style application is in the order of the
          // manifest, unaffected by caching order.
          ["--css-start-1", "1"],
          ["--css-start-12", "2"],
          ["--css-start-23", "3"],
          ["--css-end-1", "1"],
          ["--css-end-12", "2"],
          ["--css-end-23", "3"],
        ];
        for (let [cssVar, expected] of expectations) {
          browser.test.assertEq(
            expected,
            style.getPropertyValue(cssVar),
            `Got expected css order: ${cssVar} should be ${expected}`
          );
        }
        browser.test.sendMessage("done");
      }'''),
            })
        extension.startup()

        page = self.open_tab('http://example.com/hey?top')
        extension.await_message('done:check_top_start')
        extension.await_message('done:check_top_end')
        styles = page.eval('''(async () => {
          let f = document.createElement("iframe");
          f.src = "http://example.com/hey?frame";
          await new Promise(resolve => {
            f.onload = resolve;
            document.body.append(f);
          });
          const style = getComputedStyle(f.contentDocument.documentElement);
          return ["start-1", "start-12", "start-23", "end-1"].map(
            name => style.getPropertyValue(`--css-${name}`));
        })()''')
        self.assertEqual(styles, ['1', '2', '3', '1'], 'the styles apply before frame.onload')
        extension.await_message('done')
        self.browser.close_target(page)
        extension.unload()
