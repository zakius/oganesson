"""What the ports of Firefox's web_accessible_resources tests share: a page that
loads a resource of an add-on, and tells whether it could.

Firefox's tests load the elements from a content script, through
wrappedJSObject, so that the loads are the page's own. Here the port asks the
page itself through DevTools.
"""

import base64
import json

from firefox.head_contentscript import html

IMAGE = base64.b64decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABAQMAAAAl21bKAAAAA1BMVEUAA'
    'ACnej3aAAAAAXRSTlMAQObYZgAAAApJREFUCNdjYAAAAAIAAeIhvDMAAAAASUVORK5CYII=')

# A frame's page says that it runs: a frame fires "load" here for a page that
# the browser refuses too.
FRAME_FILES = {
    'frame.js': 'parent.postMessage({ url: location.href, api: typeof browser !== "undefined" }, "*");',
}
FRAME_PAGE = ('<!DOCTYPE html><html><head><meta charset="utf-8">'
              '<script src="frame.js"></script></head></html>')

LOADER = '''
async function loadElement(name, src) {
  const element = document.createElement(name);
  const loaded = new Promise(resolve => {
    element.addEventListener("load", () => resolve(true), { once: true });
    element.addEventListener("error", () => resolve(false), { once: true });
  });
  element.setAttribute("src", src);
  document.body.append(element);
  return loaded;
}

// The message of the add-on's page in a frame, or null if it didn't run.
async function loadFrame(src, sandbox = null) {
  const frame = document.createElement("iframe");
  if (sandbox !== null) {
    frame.setAttribute("sandbox", sandbox);
  }
  let message = null;
  const listener = event => {
    if (event.source === frame.contentWindow) {
      message = event.data;
    }
  };
  window.addEventListener("message", listener);
  const loaded = new Promise(resolve => {
    frame.addEventListener("load", resolve, { once: true });
  });
  frame.src = src;
  document.body.append(frame);
  await loaded;
  await new Promise(resolve => setTimeout(resolve, 300));
  window.removeEventListener("message", listener);
  frame.remove();
  return message;
}
'''
PAGE = html(f'<!DOCTYPE html><html><head><meta charset="utf-8"><script>{LOADER}</script></head>'
            '<body></body></html>')


def load_element(page, name, src):
    """Whether `page` can load `src` in an element `name`: "img" or "script"."""
    return page.eval(f'loadElement({json.dumps(name)}, {json.dumps(src)})')


def load_frame(page, src, sandbox=None):
    """The {url, api} of the add-on's page at `src` in a frame of `page`, or
    None if the browser refuses it."""
    return page.eval(f'loadFrame({json.dumps(src)}, {json.dumps(sandbox)})')


def fetch(page, url):
    """ExtensionTestUtils.fetch(): the text that `page` gets, or None."""
    return page.eval(f'fetch({json.dumps(url)}).then(response => response.text(), () => null)')
