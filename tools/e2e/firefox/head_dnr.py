"""What the ports of Firefox's declarativeNetRequest tests share.

Firefox's prefs extensions.dnr.enabled and extensions.dnr.feedback have no
counterpart here: the API is always there. The text of a refused fetch() is
the web platform's, not the add-on API's, so the ports expect Chromium's
(FETCH_ERROR) where Firefox's tests have Gecko's "NetworkError when attempting
to fetch resource."
"""

import json

FETCH_ERROR = 'Failed to fetch'
CORS = {'Access-Control-Allow-Origin': '*', 'Access-Control-Max-Age': '0'}


class AnyPath(dict):
    """Routes with one answer for every path, as httpd.js's
    registerPrefixHandler('/') gives."""

    def __init__(self, answer):
        super().__init__()
        self.answer = answer

    def get(self, _path, _default=None):
        return self.answer


def serve_every_method(server):
    """httpd.js answers a request of any method, harness.Server only GET and
    POST. A route function reads the method as headers['Method'], and the path
    with its query as headers['Path']."""
    handler = server.httpd.RequestHandlerClass
    answer = handler.do_GET

    def do_get(self):
        self.headers['Method'] = self.command
        self.headers['Path'] = self.path
        answer(self)

    handler.do_GET = do_get
    for method in ('HEAD', 'PUT', 'OPTIONS', 'NONSIMPLE', 'PROPFIND'):
        setattr(handler, f'do_{method}', handler.do_POST)


def get_dnr_rule(id=1, priority=1, action=None, condition=None):
    """head_dnr.js's getDNRRule()."""
    return {'id': id, 'priority': priority, 'action': {'type': 'block', **(action or {})},
            'condition': condition or {}}


def content_fetch(test, initiator_url, url, options=None):
    """What a page at `initiator_url` gets with fetch(url, options)."""
    content_page = test.open_tab(initiator_url)
    result = content_page.eval(f'''(async () => {{
        try {{
            const req = await fetch({json.dumps(url)}, {json.dumps(options or {})});
            return {{status: req.status, url: req.url, body: await req.text()}};
        }} catch (e) {{
            return {{error: e.message}};
        }}
    }})()''')
    test.browser.close_target(content_page)
    return result
