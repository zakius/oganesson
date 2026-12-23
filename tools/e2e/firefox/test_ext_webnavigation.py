"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_webnavigation.html.

The add-ons' code is Firefox's, as it is. The window that the test opens and
sends to its pages is a tab here, whose own page runs the test's steps: it
sets its location, or its subframe's, as the mochitest does."""

from extension_test_utils import JS
from firefox import head_webNavigation
from firefox.head_webNavigation import MOCHITEST

BASE = f'http://mochi.test:8888{MOCHITEST}'.rstrip('/')
URL = f'{BASE}/file_WebNavigation_page1.html'
FORM_URL = f'{URL}?'
FRAME = f'{BASE}/file_WebNavigation_page2.html'
FRAME2 = f'{BASE}/file_WebNavigation_page3.html'
FRAME_PUSHSTATE = f'{BASE}/file_WebNavigation_page3_pushState.html'
REDIRECT = f'{BASE}/redirection.sjs'
REDIRECTED = f'{BASE}/dummy_page.html'
CLIENT_REDIRECT = f'{BASE}/file_webNavigation_clientRedirect.html'
CLIENT_REDIRECT_HTTPHEADER = f'{BASE}/file_webNavigation_clientRedirect_httpHeaders.html'
FRAME_CLIENT_REDIRECT = f'{BASE}/file_webNavigation_frameClientRedirect.html'
FRAME_REDIRECT = f'{BASE}/file_webNavigation_frameRedirect.html'
FRAME_MANUAL = f'{BASE}/file_webNavigation_manualSubframe.html'
FRAME_MANUAL_PAGE1 = f'{BASE}/file_webNavigation_manualSubframe_page1.html'
FRAME_MANUAL_PAGE2 = f'{BASE}/file_webNavigation_manualSubframe_page2.html'
INVALID_PAGE = 'https://invalid.localhost/'

REQUIRED = [
    'onBeforeNavigate',
    'onCommitted',
    'onDOMContentLoaded',
    'onCompleted',
]


class WebNavigationTest(head_webNavigation.MochitestTest):

    def start(self, background):
        """An add-on whose "received" messages go to `received`."""
        self.received = []
        extension = self.load_extension(
            manifest={
                'permissions': [
                    'webNavigation',
                ],
            },
            background=background)
        extension.on_message('received', lambda message: self.received.append(message))
        extension.startup()
        extension.await_message('ready')
        self.extension = extension
        self.win = self.open_tab('about:blank')

    def stop(self):
        self.browser.close_target(self.win)
        self.extension.unload()

    def find(self, event, url):
        """received.find()."""
        return next((message for message in self.received
                     if message['event'] == event and message['url'] == url), None)

    def load_and_wait(self, event, url, script):
        """loadAndWait(): `script` runs in the window, and the add-on gets
        `event` for `url`."""
        # The reports of the events before it, which the test reads later
        # than Firefox does.
        self.extension.flush()
        self.received.clear()
        self.run_in(self.win, script)
        self.wait_reports(lambda: self.find(event, url), f'{event} for {url}')

    def navigate_and_wait(self, url, completed=None):
        """loadAndWait() for win.location = url, until `completed`, or `url`,
        has loaded."""
        self.load_and_wait('onCompleted', completed or url, f'window.location = "{url}";')

    def check_committed(self, url, transition_type, qualifier=None):
        """The onCommitted event for `url`, with its transitionType and, with
        `qualifier`, a transitionQualifier."""
        found = self.find('onCommitted', url)
        self.check(found, f'Got the onCommitted event for {url}')
        if not found:
            return
        details = found['details']
        self.is_(details.get('transitionType'), transition_type,
                 f'Got the expected {transition_type!r} transitionType in the OnCommitted event')
        qualifiers = details.get('transitionQualifiers')
        self.check(isinstance(qualifiers, list),
                   'transitionQualifiers found in the OnCommitted events')
        if qualifier:
            self.check(qualifier in (qualifiers or []),
                       f'Got the expected {qualifier!r} transitionQualifiers in the OnCommitted '
                       f'events, Actual: {qualifiers}')

    def check_transition_properties(self, event, url):
        found = self.find(event, url)
        self.check(isinstance(found['details'].get('transitionType'), str),
                   f'Got transitionType in the {event} event')
        self.check(isinstance(found['details'].get('transitionQualifiers'), list),
                   f'Got transitionQualifiers in the {event} event')

    def test_01_webnav_transitions_props(self):
        self.start(JS('''function backgroundScriptTransitions() {
    const EVENTS = [
      "onCommitted",
      "onHistoryStateUpdated",
      "onReferenceFragmentUpdated",
      "onCompleted",
    ];

    function gotEvent(event, details) {
      browser.test.log(`Got ${event} ${details.url} ${details.transitionType} ${details.transitionQualifiers && JSON.stringify(details.transitionQualifiers)}`);

      browser.test.sendMessage("received", {url: details.url, details, event});
    }

    let listeners = {};
    for (let event of EVENTS) {
      listeners[event] = gotEvent.bind(null, event);
      browser.webNavigation[event].addListener(listeners[event]);
    }

    browser.test.sendMessage("ready");
  }'''))

        self.navigate_and_wait(URL)

        # transitionType: reload
        self.load_and_wait('onCompleted', URL, 'location.reload();')
        self.check_committed(URL, 'reload')

        # transitionType: auto_subframe
        self.check_committed(FRAME, 'auto_subframe')

        # transitionType: form_submit
        self.load_and_wait('onCompleted', FORM_URL, 'document.querySelector("form").submit();')
        self.check_committed(FORM_URL, 'form_submit')

        # transitionQualifier: server_redirect
        self.navigate_and_wait(REDIRECT, REDIRECTED)
        self.check_committed(REDIRECTED, 'link', 'server_redirect')

        # transitionQualifier: forward_back
        self.load_and_wait('onCompleted', FORM_URL, 'history.back();')
        self.check_committed(FORM_URL, 'link', 'forward_back')

        # transitionQualifier: client_redirect
        # (from meta http-equiv tag)
        self.navigate_and_wait(CLIENT_REDIRECT, REDIRECTED)
        self.check_committed(REDIRECTED, 'link', 'client_redirect')

        # transitionQualifier: client_redirect
        # (from http headers)
        self.navigate_and_wait(CLIENT_REDIRECT_HTTPHEADER, REDIRECTED)
        self.check_committed(REDIRECTED, 'link', 'client_redirect')

        # transitionQualifier: client_redirect (sub-frame)
        # (from meta http-equiv tag)
        self.navigate_and_wait(FRAME_CLIENT_REDIRECT, REDIRECTED)
        self.check_committed(REDIRECTED, 'auto_subframe', 'client_redirect')

        # transitionQualifier: server_redirect (sub-frame)
        self.navigate_and_wait(FRAME_REDIRECT, REDIRECTED)
        self.check_committed(REDIRECTED, 'auto_subframe', 'server_redirect')

        # transitionType: manual_subframe
        self.navigate_and_wait(FRAME_MANUAL)
        self.check_committed(FRAME_MANUAL_PAGE1, 'auto_subframe')

        self.load_and_wait('onCompleted', FRAME_MANUAL_PAGE2,
                           'document.querySelector("iframe").contentDocument'
                           '.querySelector("a").click();')
        self.check_committed(FRAME_MANUAL_PAGE2, 'manual_subframe')

        # Test transitions properties on onHistoryStateUpdated events.

        self.navigate_and_wait(FRAME2)

        self.load_and_wait('onHistoryStateUpdated', f'{FRAME2}/pushState',
                           f'history.pushState({{}}, "History PushState", "{FRAME2}/pushState");')
        self.check_transition_properties('onHistoryStateUpdated', f'{FRAME2}/pushState')

        # Test transitions properties on onReferenceFragmentUpdated events.

        self.load_and_wait('onReferenceFragmentUpdated', f'{FRAME2}/pushState#ref2',
                           'history.pushState({}, "ReferenceFragment Update", '
                           f'"{FRAME2}/pushState#ref2");')
        self.check_transition_properties('onReferenceFragmentUpdated', f'{FRAME2}/pushState#ref2')

        # cleanup phase
        self.stop()

    def check_required(self, url):
        for event in REQUIRED:
            self.check(self.find(event, url), f'Received event {event} from {url}')

    def check_before(self, action1, action2):
        """Each action is a URL and an event."""
        actions = [(message['url'], message['event']) for message in self.received]
        for action in (action1, action2):
            self.check(action in actions, f'Action {action} happened')
        if action1 in actions and action2 in actions:
            self.check(actions.index(action1) < actions.index(action2),
                       f'Action {action1} happened before {action2}')

    def test_02_webnav_ordering(self):
        self.start(JS('''function backgroundScript() {
  const BASE = "http://mochi.test:8888/tests/toolkit/components/extensions/test/mochitest";
  const URL = BASE + "/file_WebNavigation_page1.html";

  const EVENTS = [
    "onTabReplaced",
    "onBeforeNavigate",
    "onCommitted",
    "onDOMContentLoaded",
    "onCompleted",
    "onErrorOccurred",
    "onReferenceFragmentUpdated",
    "onHistoryStateUpdated",
  ];

  let expectedTabId = -1;

  function gotEvent(event, details) {
    if (!details.url.startsWith(BASE)) {
      return;
    }
    browser.test.log(`Got ${event} ${details.url} ${details.frameId} ${details.parentFrameId}`);

    if (expectedTabId == -1) {
      browser.test.assertTrue(details.tabId !== undefined, "tab ID defined");
      expectedTabId = details.tabId;
    }

    browser.test.assertEq(details.tabId, expectedTabId, "correct tab");

    browser.test.sendMessage("received", {url: details.url, event});

    if (details.url == URL) {
      browser.test.assertEq(0, details.frameId, "root frame ID correct");
      browser.test.assertEq(-1, details.parentFrameId, "root parent frame ID correct");
    } else {
      browser.test.assertEq(0, details.parentFrameId, "parent frame ID correct");
      browser.test.assertTrue(details.frameId != 0, "frame ID probably okay");
    }

    browser.test.assertTrue(details.frameId !== undefined, "frameId != undefined");
    browser.test.assertTrue(details.parentFrameId !== undefined, "parentFrameId != undefined");
  }

  let listeners = {};
  for (let event of EVENTS) {
    listeners[event] = gotEvent.bind(null, event);
    browser.webNavigation[event].addListener(listeners[event]);
  }

  browser.test.sendMessage("ready");
}'''))

        self.navigate_and_wait(URL)

        self.check_required(URL)
        self.check_required(FRAME)

        # As required in the webNavigation API documentation:
        # If a navigating frame contains subframes, its onCommitted is fired before any
        # of its children's onBeforeNavigate; while onCompleted is fired after
        # all of its children's onCompleted.
        self.check_before((URL, 'onCommitted'), (FRAME, 'onBeforeNavigate'))
        self.check_before((FRAME, 'onCompleted'), (URL, 'onCompleted'))

        # As required in the webNAvigation API documentation, check the event sequence:
        # onBeforeNavigate -> onCommitted -> onDOMContentLoaded -> onCompleted
        for before, after in zip(REQUIRED, REQUIRED[1:]):
            self.check_before((URL, before), (URL, after))
            self.check_before((FRAME, before), (FRAME, after))

        self.load_and_wait('onCompleted', FRAME2, f'frames[0].location = "{FRAME2}";')

        self.check_required(FRAME2)

        def push_state(url):
            return f'frames[0].history.pushState({{}}, "History PushState", "{url}");'

        # Each step's action, the URL it waits for, and the event expected.
        navigation_sequence = [
            # clicked an anchor link
            ('frames[0].document.getElementById("elt").click();',
             f'{FRAME2}#ref', 'onReferenceFragmentUpdated'),
            # history.pushState, same pathname, different hash
            (push_state(f'{FRAME2}#ref2'), f'{FRAME2}#ref2', 'onReferenceFragmentUpdated'),
            # history.pushState, same pathname, same hash
            (push_state(f'{FRAME2}#ref2'), f'{FRAME2}#ref2', 'onHistoryStateUpdated'),
            # history.pushState, same pathname, same hash, different query params
            (push_state(f'{FRAME2}?query_param1=value#ref2'),
             f'{FRAME2}?query_param1=value#ref2', 'onHistoryStateUpdated'),
            # history.pushState, same pathname, different hash, different query params
            (push_state(f'{FRAME2}?query_param2=value#ref3'),
             f'{FRAME2}?query_param2=value#ref3', 'onHistoryStateUpdated'),
            # history.pushState, different pathname
            (push_state(FRAME_PUSHSTATE), FRAME_PUSHSTATE, 'onHistoryStateUpdated'),
        ]

        for action, wait_url, expected_event in navigation_sequence:
            self.load_and_wait(expected_event, wait_url, action)

        for i in range(len(navigation_sequence) - 1, 0, -1):
            expected_event = navigation_sequence[i][2]
            wait_url = navigation_sequence[i - 1][1]
            self.load_and_wait(expected_event, wait_url, 'frames[0].history.back();')

        for _, wait_url, expected_event in navigation_sequence[1:]:
            self.load_and_wait(expected_event, wait_url, 'frames[0].history.forward();')

        self.stop()

    def test_03_webnav_error_event(self):
        self.start(JS('''function backgroundScriptErrorEvent() {
    browser.webNavigation.onErrorOccurred.addListener((details) => {
      browser.test.log(`Got onErrorOccurred ${details.url} ${details.error}`);

      browser.test.sendMessage("received", {url: details.url, details, event: "onErrorOccurred"});
    });

    browser.test.sendMessage("ready");
  }'''))

        self.load_and_wait('onErrorOccurred', INVALID_PAGE,
                           f'window.location = "{INVALID_PAGE}";')

        found = self.find('onErrorOccurred', INVALID_PAGE)
        self.assertRegex(found['details']['error'], 'Error code [0-9]+',
                         'Got the expected error string in the onErrorOccurred event')

        # cleanup phase
        self.stop()
