"""The browser's own server, for the ports of Firefox's captivePortal tests.
Firefox's captivedetect.canonicalURL is here the server that the user sets for
the browser's traffic (chrome://settings/updates): the checks ask its
/connectivitycheck over HTTP. Without a server the browser makes no check, nor
with the pref helium.services.connectivity_check off, its default, which the
tests turn on."""

import json

from harness import wait_for


def set_server(test, url):
    """The user sets the server."""
    page = test.browser.new_tab('chrome://settings/updates')
    try:
        wait_for(lambda: page.eval("!!customElements.get('settings-browser-traffic-page')"),
                 what='the Browser traffic page')
        saved = page.eval("import('chrome://resources/js/cr.js').then(cr => "
                          f"cr.sendWithPromise('setBrowserTrafficServer', {json.dumps(url)}))")
        test.assertTrue(saved, f'the server {url} saved')
    finally:
        test.browser.close_target(page)
