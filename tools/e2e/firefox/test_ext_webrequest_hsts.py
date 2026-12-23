"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_webrequest_hsts.html.

The add-ons' code is Firefox's, as it is. mochitest's hosts are local servers
here (head_mochitest.py), and redirect_auto.sjs is a redirect to the one page
that the test asks it for. A new profile knows no HSTS host, so there is
nothing to clear first.

Left out:
- That hsts is false for the response that has a host's first
  Strict-Transport-Security header: Firefox gives what it knew before the
  response, this browser what it knows when the add-on asks, so true.
- The two loads of http:// pages that HSTS upgrades. Chromium sends an
  onHeadersReceived event for the upgrade's redirect too. The test loads
  hsts.sjs over https:// a second time instead, for hsts to be true.
- That a Strict-Transport-Security header added by onHeadersReceived counts:
  Chromium has read the server's headers by then.
"""

import random

from extension_test_utils import JS
from firefox.head_mochitest import DIR, HTML, MochitestTest

SAMPLE = f'https://example.org{DIR}/file_sample.html'
HSTS_PAGE = f'https://example.org{DIR}/hsts.sjs'
LOAD = ['onBeforeRequest', 'onBeforeSendHeaders', 'onSendHeaders',
        'onHeadersReceived', 'onResponseStarted', 'onCompleted']


class WebRequestHstsTest(MochitestTest):
    valid_certificate = True
    https_hosts = ('example.org', 'test1.example.org')
    hosts = ('mochi.test',)
    routes = {
        f'{DIR}/redirect_auto.sjs': (302, {
            'Location': f'{SAMPLE}?bustcache1={random.random()}&access_token=here+ya+go'}, b''),
        f'{DIR}/hsts.sjs': (200, {**HTML, 'Strict-Transport-Security': 'max-age=60'},
                            b'<!DOCTYPE html><html><body><p>HSTS page</p></body></html>'),
    }

    def get_extension(self):
        return self.load_extension(
            manifest={
                'permissions': [
                    'tabs',
                    'webRequest',
                    'webRequestBlocking',
                    '<all_urls>',
                ],
            },
            background=JS(r'''async function background() {
  let expect;
  let urls = ["*://*.example.org/tests/*"];
  browser.webRequest.onBeforeRequest.addListener(() => {
    browser.test.assertEq(expect.shift(), "onBeforeRequest");
  }, {urls}, ["blocking"]);
  browser.webRequest.onBeforeSendHeaders.addListener(() => {
    browser.test.assertEq(expect.shift(), "onBeforeSendHeaders");
  }, {urls}, ["blocking", "requestHeaders"]);
  browser.webRequest.onSendHeaders.addListener(() => {
    browser.test.assertEq(expect.shift(), "onSendHeaders");
  }, {urls}, ["requestHeaders"]);

  async function testSecurityInfo(securityInfo, options) {
    if (options.certificateChain) {
      // Some of the tests here only produce a single cert in the chain.
      browser.test.assertTrue(securityInfo.certificates.length >= 1, "have certificate chain");
    } else {
      browser.test.assertTrue(securityInfo.certificates.length == 1, "no certificate chain");
    }
    let cert = securityInfo.certificates[0];
    let now = Date.now();
    browser.test.assertTrue(Number.isInteger(cert.validity.start), "cert start is integer");
    browser.test.assertTrue(Number.isInteger(cert.validity.end), "cert end is integer");
    browser.test.assertTrue(cert.validity.start < now, "cert start validity is correct");
    browser.test.assertTrue(now < cert.validity.end, "cert end validity is correct");
    if (options.rawDER) {
      for (let cert of securityInfo.certificates) {
        browser.test.assertTrue(!!cert.rawDER.length, "have rawDER");
      }
    }
  }

  function stripQuery(url) {
    // In this whole test we are not interested in the query part of the URL.
    // Most tests include a cache buster (bustcache) param in the URL.
    return url.split("?")[0];
  }

  browser.webRequest.onHeadersReceived.addListener(async (details) => {
    browser.test.assertEq(expect.shift(), "onHeadersReceived");

    // We expect all requests to have been upgraded at this point.
    browser.test.assertTrue(details.url.startsWith("https"), "connection is https");
    let securityInfo = await browser.webRequest.getSecurityInfo(details.requestId, {});
    browser.test.assertTrue(securityInfo && securityInfo.state == "secure",
                            "security info reflects https");
    await testSecurityInfo(securityInfo, {});
    securityInfo = await browser.webRequest.getSecurityInfo(details.requestId, {certificateChain: true});
    await testSecurityInfo(securityInfo, {certificateChain: true});
    securityInfo = await browser.webRequest.getSecurityInfo(details.requestId, {rawDER: true});
    await testSecurityInfo(securityInfo, {rawDER: true});
    securityInfo = await browser.webRequest.getSecurityInfo(details.requestId, {certificateChain: true, rawDER: true});
    await testSecurityInfo(securityInfo, {certificateChain: true, rawDER: true});

    browser.test.sendMessage("hsts", securityInfo.hsts);
    let headers = details.responseHeaders || [];
    for (let header of headers) {
      if (header.name.toLowerCase() === "strict-transport-security") {
        return;
      }
    }
    if (details.url.includes("addHsts")) {
      headers.push({
        name: "Strict-Transport-Security",
        value: "max-age=31536000000",
      });
    }
    return {responseHeaders: headers};
  }, {urls}, ["blocking", "responseHeaders"]);
  browser.webRequest.onBeforeRedirect.addListener(() => {
    browser.test.assertEq(expect.shift(), "onBeforeRedirect");
  }, {urls});
  browser.webRequest.onResponseStarted.addListener(() => {
    browser.test.assertEq(expect.shift(), "onResponseStarted");
  }, {urls});
  browser.webRequest.onCompleted.addListener(details => {
    browser.test.assertEq(expect.shift(), "onCompleted");
    browser.test.sendMessage("onCompleted", stripQuery(details.url));
  }, {urls});
  browser.webRequest.onErrorOccurred.addListener(details => {
    browser.test.notifyFail(`onErrorOccurred ${JSON.stringify(details)}`);
  }, {urls});

  async function onUpdated(tabId, tabInfo, tab) {
    if (tabInfo.status !== "complete" || tab.url === "about:blank") {
      return;
    }
    browser.tabs.remove(tabId);
    browser.tabs.onUpdated.removeListener(onUpdated);
    browser.test.sendMessage("tabs-done", stripQuery(tab.url));
  }
  browser.test.onMessage.addListener((url, expected) => {
    expect = expected;
    browser.tabs.onUpdated.addListener(onUpdated);
    browser.tabs.create({url});
  });
}'''))

    # This test makes a request against a server that redirects with a 302.
    def test_01_hsts_request(self):
        extension = self.get_extension()
        extension.startup()

        # simple redirect
        extension.send_message(
            f'https://example.org{DIR}/redirect_auto.sjs?redirect_uri={SAMPLE}',
            ['onBeforeRequest', 'onBeforeSendHeaders', 'onSendHeaders',
             'onHeadersReceived', 'onBeforeRedirect', *LOAD])
        self.is_(extension.await_message('hsts'), False,
                 'First request to this host, not receiving a hsts header')
        self.is_(extension.await_message('hsts'), False,
                 'second (redirected) reqiest to the same host, still no knowledge about the hosts hsts preference')
        # Note: stripQuery strips query string added by redirect_auto.
        self.is_(extension.await_message('tabs-done'), SAMPLE, 'redirection ok')
        self.is_(extension.await_message('onCompleted'), SAMPLE, 'redirection ok')

        # priming hsts
        extension.send_message(HSTS_PAGE, LOAD)
        extension.await_message('hsts')
        self.is_(extension.await_message('tabs-done'), HSTS_PAGE, 'hsts primed')
        self.is_(extension.await_message('onCompleted'), HSTS_PAGE, 'hsts primed')

        extension.send_message(HSTS_PAGE, LOAD)
        self.is_(extension.await_message('hsts'), True,
                 'second request to the same host, we know about the hsts status of the host this time')
        self.is_(extension.await_message('tabs-done'), HSTS_PAGE, 'second load')
        self.is_(extension.await_message('onCompleted'), HSTS_PAGE, 'second load')

        extension.unload()

    # This test makes a priming request and adds the STS header.
    def test_02_hsts_header(self):
        extension = self.get_extension()
        extension.startup()

        # priming hsts, this time there is no STS header, onHeadersReceived adds it.
        page = f'https://test1.example.org{DIR}/file_sample.html'
        extension.send_message(f'{page}?bustcache2={random.random()}&addHsts=true', LOAD)
        self.is_(extension.await_message('hsts'), False,
                 "First reqeuest to this host, we don't know about the hosts STS setting yet")
        self.is_(extension.await_message('tabs-done'), page, 'priming request done')
        self.is_(extension.await_message('onCompleted'), page, 'priming request done')

        extension.unload()

    def test_03_nonBlocking_securityInfo(self):
        extension = self.load_extension(
            manifest={
                'permissions': [
                    'webRequest',
                    '<all_urls>',
                ],
            },
            background=JS(r'''async function background() {
      let tab;
      browser.webRequest.onHeadersReceived.addListener(async (details) => {
        let securityInfo = await browser.webRequest.getSecurityInfo(details.requestId, {});
        browser.test.assertTrue(!securityInfo, "securityInfo undefined on http request");
        browser.tabs.remove(tab.id);
        browser.test.notifyPass("success");
      }, {urls: ["<all_urls>"], types: ["main_frame"]});
      tab = await browser.tabs.create({
        url: `https://example.org/tests/toolkit/components/extensions/test/mochitest/file_sample.html?bustcache4=${Math.random()}`,
      });
    }'''))
        extension.startup()

        extension.await_finish('success')
        extension.unload()
