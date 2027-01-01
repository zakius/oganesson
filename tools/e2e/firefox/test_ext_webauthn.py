"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_webauthn.html.

The virtual CTAP 2.1 authenticator is a DevTools one. DevTools scopes
authenticators to a tab, so give the web tab the same virtual credential
before the add-on makes its web assertion. Check SecurityError by name,
since DOMException messages differ between engines. Hash the manifest's
Gecko ID, which is Firefox's runtime.id, as this browser's is Chromium's ID."""

from extension_test_utils import JS
from firefox.head import HttpsTest

ALLOWED = JS(r'''async function allowed_rpid_script() {
  function parseClientData(cred) {
    return JSON.parse(
      new TextDecoder("utf-8").decode(cred.response.clientDataJSON)
    );
  }

  async function getExpectedOrigin(extensionId) {
    let encoder = new TextEncoder();
    let data = encoder.encode(extensionId);
    let hashBuffer = await crypto.subtle.digest("SHA-256", data);
    let hashHex = new Uint8Array(hashBuffer).toHex();
    let hashEncoded = hashHex.replace(/[0-9a-f]/g, c => {
      return "abcdefghijklmnop"["0123456789abcdef".indexOf(c)];
    });
    return `moz-extension://${hashEncoded}`;
  }

  let expectedOrigin = await getExpectedOrigin(browser.runtime.getManifest().browser_specific_settings.gecko.id);
  let storedCredential = null;

  try {
    let challenge = new Uint8Array(32);
    crypto.getRandomValues(challenge);

    // www.example.com matches the extension's host permissions.
    let cred = await navigator.credentials.create({
      publicKey: {
        rp: { id: "www.example.com", name: "Test" },
        user: {
          id: new Uint8Array(32),
          name: "User",
          displayName: "User",
        },
        pubKeyCredParams: [{ type: "public-key", alg: -7 }],
        challenge,
      },
    });

    browser.test.assertTrue(cred !== null, "credential created");

    let clientData = parseClientData(cred);
    browser.test.assertEq(
      expectedOrigin,
      clientData.origin,
      "correct origin in clientDataJSON for create"
    );

    storedCredential = cred;
  } catch (err) {
    browser.test.fail(`Registration failed: ${err.name}: ${err.message}`);
  }
  browser.test.sendMessage("registration-done");

  try {
    if (!storedCredential) {
      browser.test.fail("No credential stored");
      browser.test.sendMessage("authentication-done");
      return;
    }

    let challenge = new Uint8Array(32);
    crypto.getRandomValues(challenge);

    let assertion = await navigator.credentials.get({
      publicKey: {
        rpId: "www.example.com",
        // Ensure that we use exactly the credential that we created above.
        allowCredentials: [{ type: "public-key", id: storedCredential.rawId }],
        challenge,
      },
    });

    browser.test.assertTrue(assertion !== null, "assertion succeeded");

    let clientData = parseClientData(assertion);
    browser.test.assertEq(
      expectedOrigin,
      clientData.origin,
      "correct origin in clientDataJSON for get"
    );
  } catch (err) {
    browser.test.fail(`Authentication failed: ${err.name}: ${err.message}`);
  }
  browser.test.sendMessage("authentication-done");

  // Verify the credential can also be asserted from a regular web page.
  try {
    let tabReady = new Promise(resolve => {
      browser.tabs.onUpdated.addListener(async (id, { status }) => {
        if (id === tab.id && status === "complete") {
          resolve();
        }
      });
    });
    const tab = await browser.tabs.create({ url: "https://www.example.com/" });
    await tabReady;

    browser.test.sendMessage("web-tab-ready");
    await new Promise(resolve => browser.test.onMessage.addListener(resolve));
    let credentialIdArray = Array.from(new Uint8Array(storedCredential.rawId));
    let [{ result }] = await browser.scripting.executeScript({
      target: { tabId: tab.id },
      func: async credentialIdArray => {
        let challenge = new Uint8Array(32);
        crypto.getRandomValues(challenge);
        let assertion = await navigator.credentials.get({
          publicKey: {
            rpId: "www.example.com",
            allowCredentials: [{ type: "public-key", id: new Uint8Array(credentialIdArray) }],
            challenge,
          },
        });
        let clientData = JSON.parse(new TextDecoder().decode(assertion.response.clientDataJSON));
        return { origin: clientData.origin };
      },
      args: [credentialIdArray],
    });
    await browser.tabs.remove(tab.id);

    browser.test.assertEq(
      "https://www.example.com",
      result.origin,
      "origin in clientDataJSON for web assertion is the web origin"
    );
  } catch (err) {
    browser.test.fail(`Web assertion failed: ${err.name}: ${err.message}`);
  }
  browser.test.sendMessage("web-assertion-done");
}''')

DEFAULT = JS(r'''async function default_rpid_script() {
  let challenge = new Uint8Array(32);
  crypto.getRandomValues(challenge);

  // Without rp.id, the default RP ID is the extension's effective domain
  // (the moz-extension UUID), which is not a valid RP ID.
  await browser.test.assertRejects(
    navigator.credentials.create({
      publicKey: {
        rp: { name: "Test" },
        user: {
          id: new Uint8Array(32),
          name: "User",
          displayName: "User",
        },
        pubKeyCredParams: [{ type: "public-key", alg: -7 }],
        challenge,
      },
    }),
    error => error.name === "SecurityError",
    "create() without rp.id throws SecurityError"
  );
  browser.test.sendMessage("done");
}''')

ORIGIN = JS(r'''async function extension_origin_rpid_script() {
  async function getExpectedOrigin(extensionId) {
    let encoder = new TextEncoder();
    let data = encoder.encode(extensionId);
    let hashBuffer = await crypto.subtle.digest("SHA-256", data);
    let hashHex = new Uint8Array(hashBuffer).toHex();
    let hashEncoded = hashHex.replace(/[0-9a-f]/g, c => {
      return "abcdefghijklmnop"["0123456789abcdef".indexOf(c)];
    });
    return `moz-extension://${hashEncoded}`;
  }

  let expectedOrigin = await getExpectedOrigin(browser.runtime.getManifest().browser_specific_settings.gecko.id);

  let challenge = new Uint8Array(32);
  crypto.getRandomValues(challenge);

  // The extension's origin is not a valid RP ID.
  await browser.test.assertRejects(
    navigator.credentials.create({
      publicKey: {
        rp: { id: expectedOrigin, name: "Test" },
        user: {
          id: new Uint8Array(32),
          name: "User",
          displayName: "User",
        },
        pubKeyCredParams: [{ type: "public-key", alg: -7 }],
        challenge,
      },
    }),
    error => error.name === "SecurityError",
    "create() with extension origin as rpId throws SecurityError"
  );

  crypto.getRandomValues(challenge);

  await browser.test.assertRejects(
    navigator.credentials.get({
      publicKey: {
        rpId: expectedOrigin,
        allowCredentials: [],
        challenge,
      },
    }),
    error => error.name === "SecurityError",
    "get() with extension origin as rpId throws SecurityError"
  );

  // The hash portion of the extension's origin (without the scheme) is also not a valid RP ID.
  let extensionHash = expectedOrigin.replace("moz-extension://", "");

  crypto.getRandomValues(challenge);

  await browser.test.assertRejects(
    navigator.credentials.create({
      publicKey: {
        rp: { id: extensionHash, name: "Test" },
        user: {
          id: new Uint8Array(32),
          name: "User",
          displayName: "User",
        },
        pubKeyCredParams: [{ type: "public-key", alg: -7 }],
        challenge,
      },
    }),
    error => error.name === "SecurityError",
    "create() with extension hash as rpId throws SecurityError"
  );

  crypto.getRandomValues(challenge);

  await browser.test.assertRejects(
    navigator.credentials.get({
      publicKey: {
        rpId: extensionHash,
        allowCredentials: [],
        challenge,
      },
    }),
    error => error.name === "SecurityError",
    "get() with extension hash as rpId throws SecurityError"
  );

  browser.test.sendMessage("done");
}''')

FRAMED = JS(r'''async function framed_rpid_script() {
  if (window.parent !== window) {
    // This instance of test.html is framed by a web page, so it is hosted by
    // the web page's process and cannot claim www.example.com as an RP ID.
    //
    // Note: Bug 2044384 may move extension frames to the extension process,
    // which would make IsWebAuthnAllowedInContext accept this request and
    // cause the test to fail.
    let challenge = new Uint8Array(32);
    crypto.getRandomValues(challenge);

    await browser.test.assertRejects(
      navigator.credentials.get({
        publicKey: {
          rpId: "www.example.com",
          allowCredentials: [
            {
              type: "public-key",
              id: crypto.getRandomValues(new Uint8Array(32)),
            },
          ],
          challenge,
        },
      }),
      error => error.name === "SecurityError",
      "get() from an extension frame in a web page throws SecurityError"
    );

    browser.test.sendMessage("framed-done");
    return;
  }

  let tabReady = new Promise(resolve => {
    browser.tabs.onUpdated.addListener((id, { status }, { url }) => {
      if (status === "complete" && url === "https://www.example.com/") {
        resolve();
      }
    });
  });
  const tab = await browser.tabs.create({ url: "https://www.example.com/" });
  await tabReady;

  browser.test.onMessage.addListener(async () => {
    await browser.tabs.remove(tab.id);
    browser.test.sendMessage("web-tab-closed");
  });

  await browser.scripting.executeScript({
    target: { tabId: tab.id },
    func: frameUrl => {
      let frame = document.createElement("iframe");
      frame.setAttribute("allow", "publickey-credentials-get");
      frame.setAttribute("src", frameUrl);
      document.body.appendChild(frame);
    },
    args: [browser.runtime.getURL("test.html")],
  });
}''')

FORBIDDEN = JS(r'''async function forbidden_rpid_script() {
  let challenge = new Uint8Array(32);
  crypto.getRandomValues(challenge);

  // forbidden.example.com does not match the extension's host permissions.
  await browser.test.assertRejects(
    navigator.credentials.create({
      publicKey: {
        rp: { id: "forbidden.example.com", name: "Test" },
        user: {
          id: new Uint8Array(32),
          name: "User",
          displayName: "User",
        },
        pubKeyCredParams: [{ type: "public-key", alg: -7 }],
        challenge,
      },
    }),
    error => error.name === "SecurityError",
    "create() with forbidden rpId throws SecurityError"
  );
  browser.test.sendMessage("create-done");

  crypto.getRandomValues(challenge);

  // forbidden.example.com does not match the extension's host permissions.
  await browser.test.assertRejects(
    navigator.credentials.get({
      publicKey: {
        rpId: "forbidden.example.com",
        allowCredentials: [{ type: "public-key", id: crypto.getRandomValues(new Uint8Array(32)) }],
        challenge,
      },
    }),
    error => error.name === "SecurityError",
    "get() with forbidden rpId throws SecurityError"
  );
  browser.test.sendMessage("assertion-done");
}''')


def authenticator(page):
    page.call('WebAuthn.enable')
    return page.call('WebAuthn.addVirtualAuthenticator', options={
        'protocol': 'ctap2', 'ctap2Version': 'ctap2_1', 'transport': 'internal',
        'hasResidentKey': True, 'hasUserVerification': True,
        'isUserVerified': True, 'automaticPresenceSimulation': True,
    })['authenticatorId']


class WebAuthnTest(HttpsTest):
    https_host = 'www.example.com'

    def start(self, script, **extras):
        extension = self.load_extension(
            manifest={
                'host_permissions': ['https://www.example.com/*'],
                'permissions': ['scripting', 'tabs'],
                'browser_specific_settings': {'gecko': {'id': '@webauthn-test'}},
                **extras,
            },
            files={
                'test.html': '<!DOCTYPE html><meta charset="utf-8"><script src="test.js"></script>',
                'test.js': f'''function run() {{ {script} }}
                if (window !== top) run();''',
            })
        extension.startup()
        self.page = self.open_tab(f'chrome-extension://{extension.id}/test.html')
        self.token = authenticator(self.page)
        # Not with send_message(), which opens a DevTools session of each page:
        # a page's authenticator goes when any of its sessions closes.
        self.page.eval('run(); 0')
        return extension

    def tearDown(self):
        try:
            if hasattr(self, 'page'):
                self.browser.close_target(self.page)
            for extension in list(self.extensions):
                extension.unload()
        finally:
            super().tearDown()

    def test_allowed_rpid(self):
        extension = self.start(ALLOWED)
        extension.await_message('registration-done')
        extension.await_message('authentication-done')
        credentials = self.page.call('WebAuthn.getCredentials', authenticatorId=self.token)['credentials']
        self.assertEqual(len(credentials), 1, 'Expected one stored credential')
        extension.await_message('web-tab-ready')
        web = self.browser.page('https://www.example.com/')
        try:
            web.call('WebAuthn.addCredential', authenticatorId=authenticator(web), credential=credentials[0])
            self.page.eval("__fxtestDeliver(['continue']); 0")
            extension.await_message('web-assertion-done')
        finally:
            web.close()

    def test_default_rpid(self):
        self.start(DEFAULT).await_message('done')

    def test_extension_origin_rpid(self):
        self.start(ORIGIN).await_message('done')

    def test_framed_rpid(self):
        extension = self.start(FRAMED, web_accessible_resources=['test.html'])
        extension.await_message('framed-done')
        extension.send_message('close-web-tab')
        extension.await_message('web-tab-closed')

    def test_forbidden_rpid(self):
        extension = self.start(FORBIDDEN)
        extension.await_message('create-done')
        extension.await_message('assertion-done')
