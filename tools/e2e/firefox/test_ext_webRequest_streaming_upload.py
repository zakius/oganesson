"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/
test_ext_webRequest_streaming_upload.js.

The add-on's and the page's code is Firefox's, as it is. Firefox's server is
node's HTTP/2 server; here it is http2_server.py, since browsers stream
uploads only over HTTP/2, with --ignore-certificate-errors for its own
certificate. Each test loads the add-on and the page anew, where Firefox's
tasks share them, so that messages a failed test leaves don't fail the next.

Left out: Firefox's setup turns on the pref dom.fetch.streaming_upload, and
Chromium has streaming uploads always on."""

import json
import tempfile
from pathlib import Path

from extension_test_utils import JS, FirefoxTest
from http2_server import Http2Server
from test_browser_traffic import certificate


def echo(headers, body):
    """Replies with what the server received."""
    reply = {'body': body.decode(), 'header': headers.get('x-ext')}
    return 200, {'Content-Type': 'application/json'}, json.dumps(reply).encode()


ROUTES = {
    '/': (200, {'Content-Type': 'text/html'},
          b'<!DOCTYPE html><title>streaming upload</title>'),
    '/echo': echo,
}

# Enqueued upfront, so the body is already waiting in the upload pipe by the
# time the webRequest listeners run.
CHUNKS = ['a' * 16384, 'b' * 16384, 'c' * 16384]
EXPECTED_BODY = ''.join(CHUNKS)

# Runs in the content page.
CONTENT_UPLOAD = r'''function contentUpload(url, chunks) {
  const encoder = new TextEncoder();
  const body = new ReadableStream({
    start(controller) {
      for (const chunk of chunks) {
        controller.enqueue(encoder.encode(chunk));
      }
      controller.close();
    },
  });
  return fetch(url, { method: "POST", body, duplex: "half" }).then(
    async resp =>
      JSON.stringify({
        status: resp.status,
        echo: JSON.parse(await resp.text()),
      }),
    e => JSON.stringify({ error: e.name })
  );
}'''

BACKGROUND = JS(r'''function background() {
  const report = (event, details) =>
    browser.test.sendMessage(event, {
      url: details.url,
      method: details.method,
      error: details.error,
      requestBody: details.requestBody,
    });

  // Keeps the request suspended until the test sends "resume".
  let resume = null;
  browser.test.onMessage.addListener(msg => {
    if (msg == "resume") {
      browser.test.assertTrue(!!resume, "a request is suspended");
      const resolve = resume;
      resume = null;
      resolve();
    }
  });
  const waitForResume = () => {
    browser.test.assertEq(null, resume, "no other request is suspended");
    const promise = new Promise(resolve => {
      resume = resolve;
    });
    browser.test.sendMessage("suspended");
    return promise;
  };

  browser.webRequest.onBeforeRequest.addListener(
    details => report("requestBody", details),
    { urls: ["*://*/echo?requestBody"] },
    ["requestBody"]
  );

  browser.webRequest.onBeforeRequest.addListener(
    async details => {
      report("requestBody", details);
      await waitForResume();
      return {};
    },
    { urls: ["*://*/echo?blockingRequestBody"] },
    ["blocking", "requestBody"]
  );

  browser.webRequest.onBeforeRequest.addListener(
    async () => {
      await waitForResume();
      return {};
    },
    { urls: ["*://*/echo?suspend"] },
    ["blocking"]
  );

  browser.webRequest.onBeforeRequest.addListener(
    () => ({ cancel: true }),
    { urls: ["*://*/echo?cancel"] },
    ["blocking"]
  );

  browser.webRequest.onBeforeRequest.addListener(
    details => ({
      redirectUrl: details.url.replace("?redirect", "?redirected"),
    }),
    { urls: ["*://*/echo?redirect"] },
    ["blocking"]
  );

  browser.webRequest.onBeforeSendHeaders.addListener(
    async details => {
      await waitForResume();
      details.requestHeaders.push({ name: "X-Ext", value: "added" });
      return { requestHeaders: details.requestHeaders };
    },
    { urls: ["*://*/echo?headers"] },
    ["blocking", "requestHeaders"]
  );

  browser.webRequest.onCompleted.addListener(
    details => report("completed", details),
    { urls: ["*://*/echo*"] }
  );
  browser.webRequest.onErrorOccurred.addListener(
    details => report("error", details),
    { urls: ["*://*/echo*"] }
  );
}''')


class StreamingUploadTest(FirefoxTest):

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix='oganesson-streaming-upload-'))
        cls.http2 = Http2Server(ROUTES, tls=certificate(cls.folder, 'localhost'))
        cls.browser_args = (*cls.browser_args, '--ignore-certificate-errors')
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.http2.stop()

    def setUp(self):
        super().setUp()
        self.extension = self.load_extension(
            manifest={'permissions': ['webRequest', 'webRequestBlocking', '<all_urls>']},
            background=BACKGROUND)
        self.extension.startup()
        self.page = self.open_tab(self.url('/'))

    def url(self, path):
        return self.http2.url(path, 'localhost')

    def echo_requests(self):
        """getServerRequests(): the requests that reached the echo handler."""
        return [path for path in self.http2.requests if path.startswith('/echo')]

    def start_upload(self, mode):
        """Starts upload(mode), whose result finish_upload() returns."""
        self.page.eval(f'globalThis.uploaded = ({CONTENT_UPLOAD})('
                       f'{json.dumps(self.url(f"/echo?{mode}"))}, {json.dumps(CHUNKS)}); 0')

    def finish_upload(self):
        return json.loads(self.page.eval('globalThis.uploaded'))

    def upload(self, mode):
        self.start_upload(mode)
        return self.finish_upload()

    def upload_while_suspended(self, mode):
        """Uploads while a blocking listener keeps the request suspended."""
        self.start_upload(mode)
        self.extension.await_message('suspended')
        self.extension.send_message('resume')
        return self.finish_upload()

    def assert_body_intact(self, result, mode):
        self.is_(result.get('status'), 200, f'{mode}: status')
        body = result.get('echo', {}).get('body', '')
        self.is_(len(body), len(EXPECTED_BODY), f'{mode}: the server received the whole body')
        self.check(body == EXPECTED_BODY, f'{mode}: the server received the body unaltered')

    def check_request_body(self, mode, blocking):
        """Asking for the request body must neither consume the upload nor
        expose a partial copy of it: the body does not exist yet when
        onBeforeRequest fires."""
        result = self.upload_while_suspended(mode) if blocking else self.upload(mode)
        details = self.extension.await_message('requestBody')
        self.assert_body_intact(result, mode)

        request_body = details.get('requestBody') or {}
        self.check(not request_body.get('raw'), f'{mode}: no raw upload data is reported')
        self.check(not request_body.get('formData'), f'{mode}: no form data is reported')
        self.is_(request_body.get('error'), 'The request body is streamed and cannot be read',
                 f'{mode}: the request body is reported as unavailable')

        completed = self.extension.await_message('completed')
        self.is_(completed.get('url'), self.url(f'/echo?{mode}'), f'{mode}: completed')
        self.extension.unload()

    def test_01_requestBody(self):
        self.check_request_body('requestBody', blocking=False)

    def test_02_blocking_requestBody(self):
        self.check_request_body('blockingRequestBody', blocking=True)

    # The remaining tests check that the other ways webRequest interferes with
    # a request still work, and don't lose or corrupt the streamed body.

    def test_03_suspended_in_onBeforeRequest(self):
        # Suspending the channel delays the upload; the queued body must still
        # be sent.
        result = self.upload_while_suspended('suspend')
        self.assert_body_intact(result, 'suspend')
        completed = self.extension.await_message('completed')
        self.is_(completed.get('method'), 'POST', 'completed POST request')
        self.extension.unload()

    def test_04_modified_request_headers(self):
        # Modifying the request headers must not drop or replace the upload
        # stream.
        result = self.upload_while_suspended('headers')
        self.assert_body_intact(result, 'headers')
        self.is_(result.get('echo', {}).get('header'), 'added', 'the added header was sent')
        self.extension.await_message('completed')
        self.extension.unload()

    def test_05_cancel(self):
        # Cancelling must reject the fetch without sending any of the body.
        requests_before = len(self.echo_requests())
        result = self.upload('cancel')
        self.is_(result.get('error'), 'TypeError', 'the cancelled fetch rejects')

        error = self.extension.await_message('error')
        self.is_(error.get('url'), self.url('/echo?cancel'), 'onErrorOccurred url')
        self.is_(error.get('error'), 'NS_ERROR_ABORT', 'onErrorOccurred error')

        self.is_(self.echo_requests()[requests_before:], [],
                 'the cancelled request never reached the server')
        self.extension.unload()

    def test_06_redirect(self):
        # A body that is a stream cannot be replayed, so it can't follow a
        # redirect that preserves the method.
        requests_before = len(self.echo_requests())
        result = self.upload('redirect')
        self.is_(result.get('error'), 'TypeError', 'the redirected fetch rejects')
        self.is_(self.echo_requests()[requests_before:], [],
                 'neither the original nor the redirect target received the request')

        # Last, since the test stops here when no error comes.
        error = self.extension.await_message('error')
        self.is_(error.get('url'), self.url('/echo?redirected'),
                 'the error is reported for the redirect target')
        self.extension.unload()
