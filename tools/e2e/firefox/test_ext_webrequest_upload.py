"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_webrequest_upload.html.

The add-on sends what it got in requestBody, and the port compares it with what
Firefox's test expects. The forms load in a frame, not in new tabs. Where
Firefox's names have a broken character (U+FFFD), these have an umlaut.

The order of formData's names isn't checked: Chromium sorts them. Left out:

- The bytes of a body that is a Blob, and the entry for one that is a File:
  Chromium's raw body has no Blobs, and names a file with its path, where
  Firefox says "<file>".
- A name with bytes that aren't UTF-8."""

import json
import tempfile
from pathlib import Path

from extension_test_utils import JS, FirefoxTest

HTML = {'Content-Type': 'text/html; charset=utf-8'}
SPECIAL = '"special" \r\n chärs'

PAGE = '''<!DOCTYPE HTML>
<html>
<head>
<meta charset="utf-8">
<link rel="icon" href="data:,">
</head>
<body>
<iframe name="target"></iframe>
<form method="post" action="/upload" target="target" enctype="multipart/form-data">
<input type="text" name="&quot;special&quot; &#x0D;&#x0A; chärs" value="spëcial">
<input type="file" name="testFile">
<input type="file" name="emptyFile">
<input type="text" name="textInput1" value="value1">
</form>

<form method="post" action="/upload" target="target" enctype="multipart/form-data">
<input type="text" name="textInput2" value="value2">
<input type="text" name="__proto__" value="regression test for bug 2061470">
<input type="file" name="testFile">
<input type="file" name="emptyFile">
</form>

<form method="post" action="/upload" target="target">
<input type="text" name="textInput" value="value1">
<input type="text" name="textInput" value="value2">
</form>
</body>
</html>
'''


class WebRequestUploadTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {
        '/form.html': (200, HTML, PAGE.encode()),
        '/upload': (200, HTML, b'<!DOCTYPE html>uploaded'),
    }

    def await_form_data(self, extension):
        body = json.loads(extension.await_message('requestBody'))
        self.assertNotIn('raw', body)
        return body['formData']

    def test_01_xhr_forms(self):
        extension = self.load_extension(
            manifest={'permissions': ['webRequest', '<all_urls>']},
            background=JS(r'''function background() {
    browser.webRequest.onBeforeRequest.addListener(({requestBody}) => {
      if (requestBody?.raw) {
        requestBody.raw = requestBody.raw.map(r => r.bytes?.byteLength);
      }
      browser.test.sendMessage("requestBody", JSON.stringify(requestBody ?? null));
    }, {urls: ["*://example.com/upload"]}, ["requestBody"]);
  }'''))
        extension.startup()

        folder = tempfile.TemporaryDirectory(prefix='oganesson-upload-')
        self.addCleanup(folder.cleanup)
        test_file = Path(folder.name) / 'testFile.pdf'
        test_file.write_text('Not really a PDF file :)')

        page = self.open_tab('http://example.com/form.html')
        for index in (0, 1):
            element = page.call('Runtime.evaluate',
                                expression=f'document.forms[{index}].elements.testFile')
            page.call('DOM.setFileInputFiles', files=[str(test_file)],
                      objectId=element['result']['objectId'])

        files = {'testFile': ['testFile.pdf'], 'emptyFile': ['']}
        forms = [
            {SPECIAL: ['spëcial'], **files, 'textInput1': ['value1']},
            {'textInput2': ['value2'], '__proto__': ['regression test for bug 2061470'], **files},
            {'textInput': ['value1', 'value2']},
        ]
        for index, expected in enumerate(forms):
            page.eval(f'document.forms[{index}].submit()')
            self.is_(self.await_form_data(extension), expected, f'form {index} matches form data')

            if index == 2:
                continue
            page.eval(f'''(async () => {{
                const data = new FormData(document.forms[{index}]);
                data.append("blobAsFile", new Blob(["A blob sent as a file"], {{type: "text/csv"}}),
                            "blobAsFile.csv");
                data.append("formDataField", "some value");
                await fetch("/upload", {{method: "POST", body: data}});
            }})()''')
            self.is_(self.await_form_data(extension),
                     {**expected, 'blobAsFile': ['blobAsFile.csv'],
                      'formDataField': ['some value']},
                     f'form {index} with a Blob matches form data')

        page.eval('fetch("/upload", {method: "POST", body: new ArrayBuffer(16)}).then(() => 0)')
        self.is_(json.loads(extension.await_message('requestBody')), {'raw': [16]},
                 'Binary upload size matches')

        # Testing the decoding of percent escapes even in cases where the
        # multipart/form-data serializer won't emit them.
        boundary = '-' * 27 + '123456789'
        payload = '\r\n'.join([
            f'--{boundary}',
            'Content-Disposition: form-data; '
            'name="percent escapes other than%20quotes and newlines"',
            '',
            '',
            f'--{boundary}',
            'Content-Disposition: form-data; name="valid UTF-8: %F0%9F%92%A9"',
            '',
            '',
            f'--{boundary}',
            'Content-Disposition: form-data; '
            'name="percent escapes aren\'t decoded in filenames"; filename="%0D%0A%22"',
            'Content-Type: application/octet-stream',
            '',
            '',
            f'--{boundary}--',
            '',
        ])
        options = {
            'method': 'POST',
            'headers': {'Content-Type': f'multipart/form-data; boundary={boundary}'},
            'body': payload,
        }
        page.eval(f'fetch("/upload", {json.dumps(options)}).then(() => 0)')
        self.is_(self.await_form_data(extension), {
            'percent escapes other than quotes and newlines': [''],
            'valid UTF-8: \N{PILE OF POO}': [''],
            "percent escapes aren't decoded in filenames": ['%0D%0A%22'],
        }, 'percent escapes match form data')

        self.browser.close_target(page)
        extension.unload()
