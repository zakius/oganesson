"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_eventpage_messaging_wakeup.js.

The add-ons' code is Firefox's, as it is, with its dump() calls: Gecko gives
every page and content script a dump(), which the add-ons use so as not to
call an extension API. Firefox's content page
(ExtensionTestUtils.loadContentPage()) is a tab, and its test server for
example.com is `hosts`. Firefox's terminateBackground() is
terminate_background(), quick with EVENT_PAGE_ARGS. Firefox's checks of the
add-on's `backgroundState` (Gecko's) are the port's checks that the add-on
has a background page, or none.

Left out: Gecko's startup promises (ExtensionTestCommon's
resetStartupPromises(), notifyEarlyStartup() and notifyLateStartup()), which
hold back Firefox's event-triggered wakeup until the browser has painted. The
first-run tasks (skipInitialPriming) load the add-on as at the browser's
start (startupReason APP_STARTUP, delayedStartup), so that its event page
never runs before the message and Gecko has primed no persistent listener.
Here an add-on's event page starts as it loads, as on Firefox's install, so
the port lets it stop first, as in the other tasks; Chromium wakes an event
page for a message without a listener it recorded, so the tasks check the
same thing. Firefox unloads the add-ons before it closes the page; the port
closes the page first, since Chromium closes an add-on's tabs as it unloads.
"""

from extension_test_utils import EVENT_PAGE_ARGS, JS, FirefoxTest


class EventPageMessagingWakeupTest(FirefoxTest):
    browser_args = (*FirefoxTest.browser_args, *EVENT_PAGE_ARGS)
    hosts = ('example.com',)
    routes = {'/dummy': (200, {'Content-Type': 'text/html'}, b'')}

    def background_running(self, extension):
        prefix = f'chrome-extension://{extension.id}/'
        return any(target['url'].startswith(prefix) and target['type'] == 'background_page'
                   for target in self.browser.targets())

    def event_page_wakeup(self, background_script, trigger_script,
                          trigger_from_content_script=False,
                          trigger_from_other_extension=False,
                          skip_initial_priming=False):
        """By default the trigger is the add-on's own page, and the event
        page starts and stops before the trigger."""
        def load_extension(gecko_id, with_background, with_trigger):
            manifest = {'browser_specific_settings': {'gecko': {'id': gecko_id}}}
            background = None
            files = None
            if with_background:
                manifest['background'] = {'persistent': False}
                background = background_script
            if with_trigger:
                files = {
                    'trigger.html': '<!DOCTYPE html><script src="trigger.js"></script>',
                    'trigger.js': trigger_script,
                }
                if trigger_from_content_script:
                    # trigger.html unused, use content script instead:
                    manifest['content_scripts'] = [
                        {
                            'js': ['trigger.js'],
                            'run_at': 'document_end',
                            'matches': ['http://example.com/dummy'],
                        },
                    ]
            return self.load_extension(manifest=manifest, background=background, files=files)

        extension = load_extension('@ext', True, not trigger_from_other_extension)
        extension.startup()
        if not skip_initial_priming:
            # Default test behavior is ADDON_INSTALL, which starts up the background.
            self.check(self.background_running(extension), 'Bg started')
            # Suspend event page so we can verify that it wakes up by triggerScript.
            extension.terminate_background()
            self.check(not self.background_running(extension), 'Bg closed')
        else:
            # Event page initially suspended, waiting for event: here it
            # started as the add-on loaded, and stops first.
            extension.terminate_background()
            self.check(not self.background_running(extension), 'Bg inactive')

        extension2 = None
        if trigger_from_other_extension:
            extension2 = load_extension('@other-ext', False, True)
            extension2.startup()

        if trigger_from_content_script:
            url = 'http://example.com/dummy'
        elif trigger_from_other_extension:
            url = f'chrome-extension://{extension2.id}/trigger.html'
        else:
            url = f'chrome-extension://{extension.id}/trigger.html'
        content_page = self.open_tab(url)
        # Waiting for event page to be awakened by event.
        extension.await_message('TRIGGER_TEST_DONE')
        self.browser.close_target(content_page)
        extension.unload()
        if extension2:
            extension2.unload()

    def event_page_wakeup_with_send_message(self, trigger_from_content_script,
                                            trigger_from_other_extension,
                                            skip_initial_priming=False):
        # Note: using dump() instead of browser.test.log for logging, to rule out
        # any side effects from extension API calls.
        if trigger_from_other_extension:
            background_script = JS('''() => {
              dump("Event page started, listening to onMessageExternal\\n");
              browser.runtime.onMessageExternal.addListener(() => {
                browser.test.sendMessage("TRIGGER_TEST_DONE");
              });
            }''')
            trigger_script = JS('''() => {
              dump("Calling sendMessage, expecting onMessageExternal\\n");
              browser.runtime.sendMessage("@ext", "msg");
            }''')
        else:
            background_script = JS('''() => {
              dump("Event page started, listening to onMessage\\n");
              browser.runtime.onMessage.addListener(() => {
                browser.test.sendMessage("TRIGGER_TEST_DONE");
              });
            }''')
            trigger_script = JS('''() => {
              dump("Calling sendMessage, expecting onMessage\\n");
              browser.runtime.sendMessage("msg");
            }''')
        self.event_page_wakeup(background_script, trigger_script,
                               trigger_from_content_script=trigger_from_content_script,
                               trigger_from_other_extension=trigger_from_other_extension,
                               skip_initial_priming=skip_initial_priming)

    def event_page_wakeup_with_connect(self, trigger_from_content_script,
                                       trigger_from_other_extension,
                                       skip_initial_priming=False):
        # Note: using dump() instead of browser.test.log for logging, to rule out
        # any side effects from extension API calls.
        if trigger_from_other_extension:
            background_script = JS('''() => {
              dump("Event page started, listening to onConnectExternal\\n");
              browser.runtime.onConnectExternal.addListener(() => {
                browser.test.sendMessage("TRIGGER_TEST_DONE");
              });
            }''')
            trigger_script = JS('''() => {
              dump("Calling connect, expecting onConnectExternal\\n");
              browser.runtime.connect("@ext", {});
            }''')
        else:
            background_script = JS('''() => {
              dump("Event page started, listening to onConnect\\n");
              browser.runtime.onConnect.addListener(() => {
                browser.test.sendMessage("TRIGGER_TEST_DONE");
              });
            }''')
            trigger_script = JS('''() => {
              dump("Calling connect, expecting onConnect\\n");
              browser.runtime.connect({});
            }''')
        self.event_page_wakeup(background_script, trigger_script,
                               trigger_from_content_script=trigger_from_content_script,
                               trigger_from_other_extension=trigger_from_other_extension,
                               skip_initial_priming=skip_initial_priming)

    def test_01_sendMessage_without_onMessage(self):
        self.event_page_wakeup(
            background_script=JS('''function backgroundScript() {
              // No runtime.onMessage listener here.
            }'''),
            trigger_script=JS('''async function triggerScript() {
              browser.test.assertTrue(
                !browser.extension.getBackgroundPage(),
                "Event page suspended before sendMessage()"
              );
              await browser.test.assertRejects(
                browser.runtime.sendMessage(""),
                "Could not establish connection. Receiving end does not exist.",
                "sendMessage without onMessage should reject"
              );
              browser.test.assertTrue(
                // TODO bug 1852317: This should be "!" instead of "!!", i.e. the event
                // page should not wake up.
                !!browser.extension.getBackgroundPage(),
                "Existence of event page after sendMessage()"
              );
              browser.test.sendMessage("TRIGGER_TEST_DONE");
            }'''),
            # For completeness, start background before suspending. This makes sure
            # that if the persistent listener mechanism is used for runtime.onMessage,
            # that we have started the background at least once to enable the
            # framework to detect (the lack of) persistent listeners, so that it can
            # know that waking the event page doesn't make a difference.
            # (note: persistent listeners are currently not used here: bug 1852317)
            skip_initial_priming=False)

    def test_02_connect_without_onConnect(self):
        self.event_page_wakeup(
            background_script=JS('''function backgroundScript() {
              // No runtime.onConnect listener here.
            }'''),
            trigger_script=JS('''function triggerScript() {
              browser.test.assertTrue(
                !browser.extension.getBackgroundPage(),
                "Event page suspended before sendMessage()"
              );
              let port = browser.runtime.connect({});
              port.onDisconnect.addListener(() => {
                browser.test.assertEq(
                  "Could not establish connection. Receiving end does not exist.",
                  port.error?.message,
                  "connect() without onConnect should disconnect port with an error"
                );
                browser.test.assertTrue(
                  // TODO bug 1852317: This should be "!" instead of "!!", i.e. the
                  // event page should not wake up.
                  !!browser.extension.getBackgroundPage(),
                  "Existence of event page after connect()"
                );
                browser.test.sendMessage("TRIGGER_TEST_DONE");
              });
            }'''),
            # For completeness, start background before suspending. This makes sure
            # that if the persistent listener mechanism is used for runtime.onConnect,
            # that we have started the background at least once to enable the
            # framework to detect (the lack of) persistent listeners, so that it can
            # know that waking the event page doesn't make a difference.
            # (note: persistent listeners are currently not used here: bug 1852317)
            skip_initial_priming=False)

    def test_03_wakeup_onMessage(self):
        self.event_page_wakeup_with_send_message(
            trigger_from_content_script=False,
            trigger_from_other_extension=False)

    def test_04_wakeup_onMessage_on_first_run(self):
        self.event_page_wakeup_with_send_message(
            trigger_from_content_script=False,
            trigger_from_other_extension=False,
            skip_initial_priming=True)

    def test_05_wakeup_onMessage_by_content_script(self):
        self.event_page_wakeup_with_send_message(
            trigger_from_content_script=True,
            trigger_from_other_extension=False)

    def test_06_wakeup_onMessageExternal(self):
        self.event_page_wakeup_with_send_message(
            trigger_from_content_script=False,
            trigger_from_other_extension=True)

    def test_07_wakeup_onMessageExternal_by_content_script(self):
        self.event_page_wakeup_with_send_message(
            trigger_from_content_script=True,
            trigger_from_other_extension=True)

    def test_08_wakeup_onConnect(self):
        self.event_page_wakeup_with_connect(
            trigger_from_content_script=False,
            trigger_from_other_extension=False)

    def test_09_wakeup_onConnect_on_first_run(self):
        self.event_page_wakeup_with_connect(
            trigger_from_content_script=False,
            trigger_from_other_extension=False,
            skip_initial_priming=True)

    def test_10_wakeup_onConnect_by_content_script(self):
        self.event_page_wakeup_with_connect(
            trigger_from_content_script=True,
            trigger_from_other_extension=False)

    def test_11_wakeup_onConnectExternal(self):
        self.event_page_wakeup_with_connect(
            trigger_from_content_script=False,
            trigger_from_other_extension=True)

    def test_12_wakeup_onConnectExternal_by_content_script(self):
        self.event_page_wakeup_with_connect(
            trigger_from_content_script=True,
            trigger_from_other_extension=True)
