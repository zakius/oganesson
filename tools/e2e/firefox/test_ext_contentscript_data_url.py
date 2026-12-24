"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_contentscript_data_url.html.

The add-on's code is Firefox's, as it is, but its files have no ":" in their
names, which Chromium loads from no add-on. The browser never lets a page open a
data: URL at the top level, which Firefox's test allows with a pref, so the
data: page is a frame here. Left out, as they are about a top-level data: page:
data_url_via_match_about_blank_true and top_level_data_url_without_precursor."""

import json

from extension_test_utils import JS
from firefox.head_mochitest import MochitestTest

DATA_URL_FRAME = 'data:,iframe_data'
DATA_URL = f'data:text/html,<iframe src="{DATA_URL_FRAME}"></iframe>'


class ContentScriptDataUrlTest(MochitestTest):

    def test_data_url_via_match_origin_as_fallback_true(self):
        extension = self.load_extension(
            manifest={'content_scripts': [
                {
                    'match_origin_as_fallback': True,
                    'matches': ['*://mochi.test/*'],
                    'all_frames': True,
                    'js': ['matched_fallback_host.js'],
                    'run_at': 'document_start',
                },
                {
                    # include_globs matches the origin.
                    'match_origin_as_fallback': True,
                    'matches': ['*://mochi.test/*'],
                    'include_globs': ['http*'],
                    'all_frames': True,
                    'js': ['matched_fallback_glob.js'],
                    'run_at': 'document_start',
                },
                {
                    # Sanity check: without matching matches, this should never match.
                    'match_origin_as_fallback': True,
                    'matches': ['*://*/never_matched'],
                    'all_frames': True,
                    'js': ['never_matched.js'],
                    'run_at': 'document_start',
                },
            ]},
            files={
                'matched_fallback_host.js': JS('''() => {
      if (location.protocol === "data:") {
        browser.test.sendMessage("matched_fallback:host", location.href);
      }
    }'''),
                'matched_fallback_glob.js': JS('''() => {
      if (location.protocol === "data:") {
        browser.test.sendMessage("matched_fallback:glob", location.href);
      }
    }'''),
                'never_matched.js': JS('''() => {
      browser.test.fail(`Unexpected match at: ${location.href}`);
    }'''),
            })
        extension.startup()

        self.tab.eval(f'''{{
          const frame = document.createElement('iframe');
          frame.src = {json.dumps(DATA_URL)};
          document.body.append(frame);
        }}''')
        for url in (DATA_URL, DATA_URL_FRAME):
            self.assertEqual(extension.await_message('matched_fallback:host'), url,
                             'match_origin_as_fallback matches the data:-URL via matches')
            self.assertEqual(extension.await_message('matched_fallback:glob'), url,
                             'match_origin_as_fallback matches the data:-URL via glob')
        extension.unload()
