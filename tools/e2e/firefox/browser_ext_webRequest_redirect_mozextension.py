"""Port of Firefox's
toolkit/components/extensions/test/browser/browser_ext_webRequest_redirect_mozextension.js.

It is the xpcshell test of the same name with a tab instead of a content page,
which is a tab in this harness too, and so it runs that port."""

from firefox.test_ext_webRequest_redirect_mozextension import (  # noqa: F401
    WebRequestRedirectMozExtensionTest)
