"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_contentscript_blob.html.

The add-ons' code and the page's are Firefox's, as they are. Left out:
test_contentscript_at_blob_legacy_behavior, for a pref that Firefox is about to
drop."""

from extension_test_utils import JS
from firefox.head_mochitest import MochitestTest

CREATE_BLOB_URL = r'''function createBlobURL() {
  function blobScript() {
    window.onload = () => {
      console.log(`Web page ${document.URL} loaded at origin ${origin}`);
      parent.postMessage(document.URL, "*");
    };
  }
  const html = `<!DOCTYPE html><script>(${blobScript})()<\/script>`;
  return URL.createObjectURL(new Blob([html], { type: "text/html" }));
}'''
CREATE_FRAME_AND_AWAIT_LOAD = '''async function createFrameAndAwaitLoad(blobUrl, sandboxed) {
  let { promise, resolve } = Promise.withResolvers();
  let f = document.createElement("iframe");
  f.src = blobUrl;
  if (sandboxed) {
    f.sandbox = "allow-scripts";
  }

  function onmessage(event) {
    if (event.source === f.contentWindow) {
      is(event.data, blobUrl, "Got message from frame");
      is(event.origin, sandboxed ? "null" : origin, "Frame has correct origin");
      resolve();
    }
  }
  window.addEventListener("message", onmessage);
  document.body.append(f);
  await promise;
  window.removeEventListener("message", onmessage);
  f.remove();
}'''
IS = '''function is(actual, expected, what) {
  if (actual !== expected) {
    throw new Error(`${what}: ${actual}, not ${expected}`);
  }
}'''


class ContentScriptBlobTest(MochitestTest):

    def load_test_extension(self, manifest_version):
        return self.load_extension(
            manifest={
                'name': f'MV{manifest_version}',
                'manifest_version': manifest_version,
                'content_scripts': [
                    {
                        'matches': ['*://mochi.test/*'],
                        # match_origin_as_fallback: false, // false by default
                        'js': ['moaf_false.js'],
                        'all_frames': True,
                        'run_at': 'document_start',
                    },
                    {
                        'matches': ['*://mochi.test/*'],
                        'match_origin_as_fallback': True,
                        'js': ['moaf_true.js'],
                        'all_frames': True,
                        'run_at': 'document_start',
                    },
                ],
            },
            files={
                'moaf_false.js': JS('''() => {
        if (location.protocol == "blob:") {
          const { name } = browser.runtime.getManifest();
          browser.test.log(`moaf_false.js: Ran ${name} at ${document.URL}`);
          browser.test.sendMessage(name + ":moaf_false:" + document.URL);
        }
      }'''),
                'moaf_true.js': JS('''() => {
        if (location.protocol == "blob:") {
          const { name } = browser.runtime.getManifest();
          browser.test.log(`moaf_true.js: Ran ${name} at ${document.URL}`);
          browser.test.sendMessage(name + ":moaf_true:" + document.URL);
        }
      }'''),
            })

    def test_contentscript_at_blob_default(self):
        extension2 = self.load_test_extension(2)
        extension3 = self.load_test_extension(3)
        extension2.startup()
        extension3.startup()

        for sandboxed in ('false', 'true'):
            blob_url = self.tab.eval(f'({CREATE_BLOB_URL})()')
            self.tab.eval(f'(() => {{ {IS}\n{CREATE_FRAME_AND_AWAIT_LOAD}\n'
                          f'return createFrameAndAwaitLoad({blob_url!r}, {sandboxed}); }})()')
            extension2.await_message(f'MV2:moaf_true:{blob_url}')
            extension3.await_message(f'MV3:moaf_true:{blob_url}')

        # A moaf_false message, which nothing awaits, fails the test here.
        extension2.unload()
        extension3.unload()
