"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_listener_proxies.html.

The add-on's code is Firefox's, as it is. The port leaves out
test_listener_proxies_removed, which counts Gecko's listener proxies."""

from extension_test_utils import JS, FirefoxTest

BACKGROUND = JS(r'''async function background() {
  // Test that adding multiple listeners for the same event works as
  // expected.

  let awaitChanged = () => new Promise(resolve => {
    browser.storage.onChanged.addListener(function listener(changes) {
      browser.test.log(`onChanged fired: ${JSON.stringify(changes)}`);
      browser.storage.onChanged.removeListener(listener);
      resolve();
    });
  });

  let promises = [
    awaitChanged(),
    awaitChanged(),
  ];

  function removedListener() {}
  browser.storage.onChanged.addListener(removedListener);
  browser.storage.onChanged.removeListener(removedListener);

  promises.push(awaitChanged(), awaitChanged());

  browser.test.log("Changing storage, should trigger storage.onChanged")
  // This used to call storage.local.set, but changed to storage.session.set
  // in bug 1979063 because storage.local is known to be prone to race
  // conditions (bug 1977080).
  await browser.storage.session.set({ foo: "bar" });

  browser.test.log("Waiting for storage.onChanged to fire twice")
  await Promise.all(promises);

  browser.test.notifyPass("onchanged-listeners");
}''')


class ListenerProxiesTest(FirefoxTest):
    def test_01_listener_proxies(self):
        extension = self.load_extension(
            use_addon_manager='temporary',
            manifest={
                'permissions': ['storage'],
            },
            background=BACKGROUND)
        extension.startup()
        extension.await_finish('onchanged-listeners')
        extension.unload()
