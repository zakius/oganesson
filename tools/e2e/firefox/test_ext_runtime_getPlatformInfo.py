"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_runtime_getPlatformInfo.js.

The add-on's code is Firefox's, as it is."""

from extension_test_utils import JS, FirefoxTest

BACKGROUND = JS(r'''function backgroundScript() {
  browser.runtime.getPlatformInfo(info => {
    let validOSs = ["mac", "win", "android", "cros", "linux", "openbsd"];
    let validArchs = [
      "arm",
      "arm64",
      "ppc64",
      "riscv64",
      "s390x",
      "sparc64",
      "x86-32",
      "x86-64",
    ];

    browser.test.assertTrue(validOSs.includes(info.os), "OS is valid");
    browser.test.assertTrue(
      validArchs.includes(info.arch),
      "Architecture is valid"
    );
    browser.test.notifyPass("runtime.getPlatformInfo");
  });
}''')


class RuntimeGetPlatformInfoTest(FirefoxTest):

    def test_01_getPlatformInfo(self):
        extension = self.load_extension(background=BACKGROUND)
        extension.startup()
        extension.await_finish('runtime.getPlatformInfo')
        extension.unload()
