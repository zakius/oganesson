"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_chrome_native_messaging_paths.html,
as it runs on Linux.

Firefox's test reads Gecko's directory service entries XREUserNativeManifests
and XRESysNativeManifests. Here a native application is registered in each of
the two directories, and answers an add-on (test_native_manifests.py). A build
of Firefox reads /usr/lib64/mozilla or /usr/lib/mozilla, by the system it was
built for. This browser runs on any, so it reads both, and the test registers
in the second."""

from firefox.test_ext_native_messaging import TYPE_SLUG
from firefox.test_native_manifests import NativeManifestsBase


class NativeMessagingPathsTest(NativeManifestsBase):

    # Test that the default paths searched for native host manifests
    # are the ones we expect.
    def test_01_default_paths(self):
        self.write_manifest(self.user_test_json, self.template_manifest)
        self.is_(self.lookup_application(),
                 str(self.browser.home / '.mozilla' / TYPE_SLUG / 'test.json'),
                 'user-specific native messaging directory is correct')

        self.user_test_json.unlink()
        self.use_global_dir()
        self.write_manifest(self.global_test_json, self.template_manifest)
        self.is_(self.lookup_application(), f'/usr/lib/mozilla/{TYPE_SLUG}/test.json',
                 'system-wide native messaing directory is correct')
