"""The pages of toolkit/components/extensions/test/xpcshell/data/ that the ports
of Firefox's content script tests load, and the user's choices for an add-on's
site access."""

import json

from harness import wait_for

HTML = {'Content-Type': 'text/html'}

# Firefox's files, as they are.
DATA = {
    'file_sample.html': '''<!DOCTYPE HTML>

<html>
<head>
<meta charset="utf-8">
</head>
<body>

<div id="test">Sample text</div>

</body>
</html>
''',
    'file_document_open.html': '''<!DOCTYPE HTML>
<html>
<head>
<meta charset="utf-8">
</head>
<body>

  <iframe id="iframe"></iframe>

  <script type="text/javascript">
    "use strict";
    addEventListener("load", () => {
      let iframe = document.getElementById("iframe");
      let doc = iframe.contentDocument;
      doc.open("text/html");
      doc.write("Hello.");
      doc.close();
    }, {once: true});
  </script>
</body>
</html>
''',
    'file_document_write.html': '''<!DOCTYPE HTML>
<html>
<head>
<meta charset="utf-8">
</head>
<body>
  <iframe id="iframe"></iframe>

  <script type="text/javascript">
    "use strict";
    addEventListener("load", () => {
      // Send a heap-minimize observer notification so our script cache is
      // cleared, and our content script isn't available for synchronous
      // insertion.
      window.dispatchEvent(new CustomEvent("MozHeapMinimize"));

      let iframe = document.getElementById("iframe");
      let doc = iframe.contentDocument;
      let win = iframe.contentWindow;
      doc.open("text/html");
      // We need to do two writes here. The first creates the document element,
      // which normally triggers parser blocking. The second triggers the
      // creation of the element we're about to query for, which would normally
      // happen asynchronously if the parser were blocked.
      doc.write("<div id=meh>");
      doc.write("<div id=beer></div>");

      let elem = doc.getElementById("beer");
      top.postMessage(elem instanceof win.HTMLDivElement ? "ok" : "fail",
                      "*");

      doc.close();
    }, {once: true});
  </script>
</body>
</html>
''',
    'file_simple_inline_script.html': '''<!DOCTYPE HTML>

<html>
<head>
<meta charset="utf-8">
<title>file simple inline script</title>
</head>
<body>

<script>
"use strict";
// This file defines a global variable that tests can use to confirm that the
// script they are running is running in the context of the page.

var varInPage = "varInPage"; // eslint-disable-line no-unused-vars
</script>

</body>
</html>
''',
    'file_iframe.html': '''<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title>Iframe document</title>
</head>
<body>
</body>
</html>
''',
    'file_with_xorigin_frame.html': '''<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title>Document with example.org frame</title>
</head>
<body>
  <iframe src="http://example.org/data/file_iframe.html"></iframe>
</body>
</html>
''',
    'file_content_script_errors.html': '''<!DOCTYPE html>
<html>
  <head>
    <meta charset="utf-8">
  </head>
  <body>Content script errors</body>
</html>
''',
}


def data_routes(*names):
    """createHttpServer().registerDirectory("/data/"), of the files `names`."""
    return {f'/data/{name}': (200, HTML, DATA[name].encode()) for name in names}


def html(text):
    """A route with the page `text`."""
    return (200, HTML, text.encode())


DUMMY = html('<!DOCTYPE html><html></html>')


def developer_private(test, function, *args):
    """What the user does in chrome://extensions: a call of its API."""
    page = test.browser.new_tab('chrome://extensions')
    try:
        wait_for(lambda: page.eval('!!chrome.developerPrivate'), what='chrome://extensions')
        page.eval(f'chrome.developerPrivate.{function}({", ".join(map(json.dumps, args))})')
    finally:
        test.browser.close_target(page)


def set_site_access(test, extension, access):
    """The user's choice for the add-on's site access: "ON_CLICK",
    "ON_SPECIFIC_SITES" (none of them yet) or "ON_ALL_SITES"."""
    developer_private(test, 'updateExtensionConfiguration',
                      {'extensionId': extension.id, 'hostAccess': access})


def start_with_error_reports(extension, *scripts):
    """Report a thrown error even when it prevents the script from sending
    the message the test awaits. Keep synchronous scripts synchronous."""
    extension.on_message('script-error', extension.test.fail)
    for name in scripts:
        script = extension.files[name]
        extension.files[name] = f'''(async () => {{
  try {{
    await {script}
  }} catch (e) {{
    browser.test.sendMessage("script-error", String(e));
  }}
}})();'''
    extension.startup()
