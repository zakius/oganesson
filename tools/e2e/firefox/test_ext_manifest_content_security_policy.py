"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_manifest_content_security_policy.js.

Firefox's normalizeManifest() is loading the add-on (normalize_manifest()).
The errors and warnings are Chromium's, so the test looks for the directive or
the key in them. A policy that Firefox leaves out has a warning here too, and
the add-on gets the default one (webextensions/README.md in dubna).

Left out: the normalized values, which only Firefox's schemas give, and the
policy with http://localhost:8080. Chromium takes it without a warning from an
unpacked add-on, which the test's are, and Firefox warns about it.
"""

from extension_test_utils import FirefoxTest

VALID = "script-src 'self'; object-src 'none'"


class ManifestContentSecurityPolicyTest(FirefoxTest):

    def check_refused(self, manifest, key):
        error = self.normalize_manifest(manifest)['error']
        self.check(key in (error or ''), f'{manifest}: Should have an error for {key}, got {error}')

    def check_warning(self, manifest, *texts):
        normalized = self.normalize_manifest(manifest)
        self.is_(normalized['error'], None, f'{manifest}: Should not have an error')
        self.is_(len(normalized['errors']), 1, f"{manifest}: one warning in {normalized['errors']}")
        for text in texts:
            self.check(text in normalized['errors'][0],
                       f"{manifest}: {normalized['errors'][0]!r} must contain {text!r}")

    def check_taken(self, manifest):
        normalized = self.normalize_manifest(manifest)
        self.is_(normalized['error'], None, f'{manifest}: Should not have an error')
        self.is_(normalized['errors'], [], f'{manifest}: Should not have warnings')

    def test_01_manifest_csp(self):
        self.check_taken({'content_security_policy': VALID})
        self.check_warning({'content_security_policy': "object-src 'none'"}, 'script-src')
        self.check_refused({
            'manifest_version': 2,
            'content_security_policy': {'extension_pages': VALID},
        }, 'content_security_policy')

    def test_02_manifest_csp_v3(self):
        self.check_refused({'manifest_version': 3, 'content_security_policy': VALID},
                           'content_security_policy')
        self.check_warning({
            'manifest_version': 3,
            'content_security_policy': {
                'extension_pages': "script-src 'self' 'unsafe-eval'; object-src 'none'",
            },
        }, 'script-src', "'unsafe-eval'")
        self.check_warning({
            'manifest_version': 3,
            'content_security_policy': {'extension_pages': "object-src 'none'"},
        }, 'script-src')

    def sandbox_manifest(self, manifest_version, csp):
        """The manifest with the sandbox's policy, and the policy's key."""
        manifest = {'manifest_version': manifest_version, 'sandbox': {'pages': ['sandbox.html']}}
        if manifest_version < 3:
            manifest['sandbox']['content_security_policy'] = csp
            return manifest, 'sandbox.content_security_policy'
        manifest['content_security_policy'] = {'sandbox': csp}
        return manifest, 'content_security_policy.sandbox'

    def test_03_valid_sandbox_csp(self):
        for manifest_version in (2, 3):
            manifest, _ = self.sandbox_manifest(
                manifest_version,
                "sandbox allow-scripts; script-src 'self' 'unsafe-eval' 'unsafe-inline';")
            self.check_taken(manifest)

    def test_04_invalid_sandbox_csp(self):
        for manifest_version in (2, 3):
            # Empty, without the sandbox directive, and with allow-same-origin.
            for csp in ('', VALID, 'sandbox allow-same-origin;'):
                self.check_refused(*self.sandbox_manifest(manifest_version, csp))
