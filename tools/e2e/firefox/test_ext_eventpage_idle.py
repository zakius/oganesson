"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_eventpage_idle.js.

The add-ons' code is Firefox's, as it is. Firefox's pref
extensions.eventPages.enabled is on by default here: a Manifest V2 add-on's
"persistent": false background, and a Manifest V3 add-on's background
scripts, run as Chromium's event pages. Firefox's idle timeout
(extensions.background.idle.timeout, 0 for the file and 500 ms for some
tasks) is EVENT_PAGE_ARGS here: an idle event page gets runtime.onSuspend
after 10 seconds, and stops 5 seconds later. Those 5 seconds, Chromium's own,
stand for Firefox's extensions.webextensions.runtime.timeout, how long it
waits for a promise that an onSuspend listener returns; Chromium doesn't wait
for the promise. test_08 runs in a browser with Firefox's idle time, as its
add-on's page has to stay up until the task unloads it. Firefox's
promiseExtensionEvent(extension, "shutdown-background-script") is
terminate_background(), which waits for the event page to stop.

Firefox's ExtensionPreferencesManager.setSetting(extension.id,
"allowPopupsForUserEvents", value) sets the setting in the add-on's name,
without running the add-on's code. Here another add-on sets it with
browserSettings.allowPopupsForUserEvents.set() (setting_setter()): the add-on
itself can't, since that runs its code, in its event page or in one of its
pages, whose API calls start the event page's idle time again, which is what
the tasks watch. Firefox's value "click" (the events that may open pop-ups, its
default) is the API's true. test_12 sets it twice, and Firefox fires onChange
for the same value again; here only a change fires it, so the second value is
false.

Left out, as Gecko internals: AddonTestUtils' setup of Gecko's add-on
manager and app info, and PromiseTestUtils' allowed rejections; the Glean
metrics (eventPageRunningTime, eventPageIdleResult and their by-add-on
forms); assertPersistentListeners(), which reads Gecko's primed listeners
(here Chromium's lazy listeners, which the tasks' wake-ups use); Gecko's
background-script-reset-idle event and its reason and pendingListeners count
(test_02, test_03, test_04, test_12, test_14), with test_03's gotIdle
checks of Gecko's bug 1905504; Extension.hasShutdown, which test_08 and
test_09 set by hand, and test_09's check that Gecko's wakeupBackground()
then rejects: test_08 unloads the add-on instead, the shutdown it stands
for; test_10 and test_11's call of Gecko's terminateBackground() just
before unload() and its check that it doesn't reject: the event page stops
only when idle here, so the tasks load the add-on and unload it while its
event page runs; test_13's backgroundContext.runListenerPromises and the
Conduits actor's rejection of the pending listener call; test_15's emits of
Gecko's internal keepalive events and its checks of Gecko's console messages
about them.
"""

from extension_test_utils import EVENT_PAGE_ARGS, JS, FirefoxTest

PENDING_LISTENER_BACKGROUND = JS('''function background() {
  let idx = 0;
  browser.browserSettings.allowPopupsForUserEvents.onChange.addListener(
    async () => {
      const currIdx = idx++;
      await new Promise((resolve, reject) => {
        browser.test.onMessage.addListener(msg => {
          switch (`${msg}-${currIdx}`) {
            case "unblock-promise-0":
              resolve();
              browser.test.sendMessage("allowPopupsForUserEvents:resolved");
              break;
            case "unblock-promise-1":
              reject(new Error("expected-test-rejection"));
              browser.test.sendMessage("allowPopupsForUserEvents:rejected");
              break;
            default:
              browser.test.fail(`Unexpected test message: ${msg}`);
          }
        });
        browser.test.sendMessage("allowPopupsForUserEvents:awaiting");
      });
    }
  );

  browser.runtime.onSuspend.addListener(() => {
    // Raise an error to test error handling in onSuspend
    return browser.test.sendMessage("runtime-on-suspend");
  });

  browser.test.sendMessage("bg-script-ready");
}''')


class EventPageTest(FirefoxTest):
    """The tasks' helpers."""

    def setting_setter(self):
        """An add-on that sets browserSettings.allowPopupsForUserEvents,
        for set_setting()."""
        setter = self.load_extension(
            manifest={
                'permissions': ['browserSettings'],
                'background': {'persistent': True},
            },
            background=JS('''function background() {
              browser.test.onMessage.addListener(async (msg, value) => {
                await browser.browserSettings.allowPopupsForUserEvents.set({ value });
                browser.test.sendMessage("set");
              });
            }'''))
        setter.startup()
        return setter

    def set_setting(self, setter, value):
        """ExtensionPreferencesManager.setSetting() of allowPopupsForUserEvents."""
        setter.send_message('set', value)
        setter.await_message('set')

    def create_pending_listener_test_extension(self):
        return self.load_extension(
            use_addon_manager='permanent',
            manifest={
                'permissions': ['browserSettings'],
                'background': {'persistent': False},
            },
            background=PENDING_LISTENER_BACKGROUND)

    def suspend_shutdown_race(self, manifest_version):
        extension = self.load_extension(
            manifest={
                'manifest_version': manifest_version,
                'background': {'persistent': False} if manifest_version == 2 else {},
                'permissions': ['webRequest', 'webRequestBlocking'],
                'host_permissions': ['*://example.com/*'],
                'granted_host_permissions': True,
            },
            # Define an empty background script.
            background=JS('function background() {}'))

        # startup() waits for the background, as promiseBackgroundStarted().
        extension.startup()
        extension.unload()


class EventPageIdleTest(EventPageTest):
    browser_args = (*EventPageTest.browser_args, *EVENT_PAGE_ARGS)

    def test_01_eventpage_idle(self):
        extension = self.load_extension(
            use_addon_manager='permanent',
            manifest={
                'permissions': ['browserSettings'],
                'background': {'persistent': False},
            },
            background=JS('''function background() {
              browser.browserSettings.allowPopupsForUserEvents.onChange.addListener(
                () => {
                  browser.test.sendMessage("allowPopupsForUserEvents");
                }
              );
              browser.runtime.onSuspend.addListener(async () => {
                let setting =
                  await browser.browserSettings.allowPopupsForUserEvents.get({});
                browser.test.sendMessage("suspended", setting);
              });
            }'''))
        extension.startup()
        setter = self.setting_setter()

        # test idle timeout after startup
        extension.await_message('suspended')
        extension.terminate_background()
        self.set_setting(setter, True)
        extension.await_message('allowPopupsForUserEvents')

        # again after the event is fired
        # test idle timeout after wakeup
        setting = extension.await_message('suspended')
        self.is_(setting['value'], True, 'verify simple async wait works in onSuspend')

        extension.terminate_background()
        self.set_setting(setter, False)
        extension.await_message('allowPopupsForUserEvents')

        extension.unload()
        setter.unload()  # Last: it changes the setting back.

    def test_02_eventpage_runtime_parentApiCall_resets_timeout(self):
        extension = self.load_extension(
            use_addon_manager='permanent',
            manifest={
                'background': {'persistent': False},
            },
            background=JS('''async function background() {
              let start = Date.now();

              browser.runtime.onSuspend.addListener(() => {
                browser.test.sendMessage("done", Date.now() - start);
              });

              browser.runtime.getBrowserInfo();
              // eslint-disable-next-line mozilla/no-arbitrary-setTimeout
              setTimeout(() => browser.runtime.getBrowserInfo(), 50);
            }'''))

        extension.startup()
        extension.terminate_background()

        time = extension.await_message('done')
        self.check(time > 100, f'Background script suspended after {time}ms.')

        extension.unload()

    def test_03_extension_page_reset_idle(self):
        extension = self.load_extension(
            use_addon_manager='permanent',
            manifest={
                'background': {'persistent': False},
                'permissions': ['storage'],
            },
            background=JS('''function background() {
              browser.test.log("background script start");
              browser.runtime.onSuspend.addListener(() => {
                browser.test.sendMessage("suspended");
              });
              browser.test.sendMessage("ready");
            }'''),
            files={
                'page.html': '<meta charset=utf-8><script src=page.js></script>',
                'page.js': JS('''async function page() {
                  await browser.runtime.getBrowserInfo();
                  browser.test.sendMessage("page-done");
                }'''),
                'unrelated_page.html':
                    '<meta charset=utf-8><script src=unrelated_page.js></script>',
                'unrelated_page.js': JS('''function unrelated_page() {
                  browser.storage.session.onChanged.addListener(() => {
                    browser.test.sendMessage("unrelated_page-done");
                  });
                  browser.test.onMessage.addListener(msg => {
                    browser.test.assertEq("test_message", msg, "Expected message");
                    browser.test.sendMessage("test_message_ack");
                  });
                  browser.test.log("Triggering event unrelated to event page");
                  browser.storage.session.set({ x: 1 });
                }'''),
            })

        extension.startup()

        extension.await_message('ready')

        page = self.open_tab(f'chrome-extension://{extension.id}/page.html')
        extension.await_message('page-done')

        # API call from extension page did not reset idle timeout.
        extension.terminate_background()
        extension.await_message('suspended')

        self.browser.close_target(page)

        page2 = self.open_tab(f'chrome-extension://{extension.id}/unrelated_page.html')
        extension.await_message('unrelated_page-done')

        extension.send_message('test_message')
        extension.await_message('test_message_ack')

        self.browser.close_target(page2)
        extension.unload()

    def test_04_persistent_background_reset_idle(self):
        extension = self.load_extension(
            use_addon_manager='permanent',
            manifest={
                'background': {'persistent': True},
            },
            background=JS('''function background() {
              browser.test.onMessage.addListener(async () => {
                await browser.runtime.getBrowserInfo();
                browser.test.sendMessage("done");
              });
              browser.test.sendMessage("ready");
            }'''))

        extension.startup()
        extension.await_message('ready')

        extension.send_message('call-parent-api')

        extension.await_message('done')
        extension.unload()

    def test_05_eventpage_runtime_onSuspend_timeout(self):
        extension = self.load_extension(
            use_addon_manager='permanent',
            manifest={
                'background': {'persistent': False},
            },
            background=JS('''function background() {
              browser.runtime.onSuspend.addListener(() => {
                // return a promise that never resolves
                return new Promise(() => {});
              });
            }'''))
        extension.startup()
        # onSuspend did not block background shutdown
        extension.terminate_background()
        extension.unload()

    def test_06_eventpage_runtime_onSuspend_reject(self):
        extension = self.load_extension(
            use_addon_manager='permanent',
            manifest={
                'background': {'persistent': False},
            },
            background=JS('''function background() {
              browser.runtime.onSuspend.addListener(() => {
                // Raise an error to test error handling in onSuspend
                return Promise.reject("testing reject");
              });
            }'''))
        extension.startup()
        # onSuspend did not block background shutdown
        extension.terminate_background()
        extension.unload()

    def test_09_wakeupBackground_after_extension_hasShutdown(self):
        extension = self.load_extension(
            use_addon_manager='permanent',
            manifest={
                'background': {'persistent': False},
            },
            background=JS('''async function background() {
              browser.test.sendMessage("bg-ready");
            }'''))

        extension.startup()
        extension.await_message('bg-ready')
        extension.terminate_background()

        extension.unload()

    def test_10_mv2_suspend_shutdown_race(self):
        self.suspend_shutdown_race(2)

    def test_11_mv3_suspend_shutdown_race(self):
        self.suspend_shutdown_race(3)

    def test_12_eventpage_idle_reset_on_async_listener_unresolved(self):
        extension = self.create_pending_listener_test_extension()
        extension.startup()
        setter = self.setting_setter()
        extension.await_message('bg-script-ready')

        # Trigger the first API event listener call
        self.set_setting(setter, True)

        extension.await_message('allowPopupsForUserEvents:awaiting')

        # Trigger the second API event listener call
        self.set_setting(setter, False)

        extension.await_message('allowPopupsForUserEvents:awaiting')

        # Resolve the async listener pending on a promise and expect the event
        # page to suspend after the idle timeout
        extension.send_message('unblock-promise')
        # Expect the two promises to be resolved and rejected respectively.
        extension.await_message('allowPopupsForUserEvents:resolved')
        extension.await_message('allowPopupsForUserEvents:rejected')

        # Await for the runtime.onSuspend event to be emitted
        extension.await_message('runtime-on-suspend')
        extension.unload()
        setter.unload()  # Last: it changes the setting back.

    def test_13_pending_async_listeners_promises_rejected_on_shutdown(self):
        extension = self.create_pending_listener_test_extension()
        extension.startup()
        setter = self.setting_setter()
        extension.await_message('bg-script-ready')

        # Trigger the API event listener call
        self.set_setting(setter, True)

        extension.await_message('allowPopupsForUserEvents:awaiting')

        # Shutdown the extension while there is still a pending promise.
        extension.unload()
        setter.unload()  # Last: it changes the setting back.

    def test_14_eventpage_idle_reset_once_on_pending_async_listeners(self):
        extension = self.create_pending_listener_test_extension()
        extension.startup()
        setter = self.setting_setter()
        extension.await_message('bg-script-ready')

        # Trigger the API event listener call
        self.set_setting(setter, True)

        extension.await_message('allowPopupsForUserEvents:awaiting')

        # Await for the runtime.onSuspend event to be emitted on the second
        # idle timeout hit
        extension.await_message('runtime-on-suspend')
        extension.unload()
        setter.unload()  # Last: it changes the setting back.

    def test_15_reset_idle_while_stopped_is_ignored(self):
        extension = self.load_extension(
            manifest={
                'browser_specific_settings': {'gecko': {'id': 'ext@id'}},
                'manifest_version': 3,
            },
            background=JS('''function background() {
              browser.test.sendMessage("wakey");
            }'''))
        extension.startup()
        extension.await_message('wakey')
        extension.terminate_background()

        extension.unload()


class EventPageSuspendCanceledTest(EventPageTest):
    """test_07, whose steps run while the event page suspends: Firefox's
    runtime.timeout of 1000 ms is Chromium's suspending time here,
    5 seconds."""

    browser_args = (*EventPageTest.browser_args, *EVENT_PAGE_ARGS)

    def test_07_eventpage_runtime_onSuspend_canceled(self):
        extension = self.load_extension(
            use_addon_manager='permanent',
            manifest={
                'permissions': ['browserSettings'],
                'background': {'persistent': False},
            },
            background=JS('''function background() {
              let resolveSuspend;
              browser.browserSettings.allowPopupsForUserEvents.onChange.addListener(
                () => {
                  browser.test.sendMessage("allowPopupsForUserEvents");
                }
              );
              browser.runtime.onSuspend.addListener(() => {
                browser.test.sendMessage("suspending");
                return new Promise(resolve => {
                  resolveSuspend = resolve;
                });
              });
              browser.runtime.onSuspendCanceled.addListener(() => {
                browser.test.sendMessage("suspendCanceled");
              });
              browser.test.onMessage.addListener(() => {
                resolveSuspend();
              });
            }'''))
        extension.startup()
        setter = self.setting_setter()
        extension.await_message('suspending')
        # While suspending, cause an event
        self.set_setting(setter, True)
        extension.send_message('resolveSuspend')
        extension.await_message('allowPopupsForUserEvents')
        extension.await_message('suspendCanceled')

        extension.await_message('suspending')
        extension.terminate_background()
        extension.unload()
        setter.unload()  # Last: it changes the setting back.


class EventPageShutdownTest(EventPageTest):
    """test_08, with Firefox's idle time, 30 seconds: the add-on's event page has
    to run until the task unloads the add-on, as Firefox's does."""

    def test_08_terminateBackground_after_extension_hasShutdown(self):
        extension = self.load_extension(
            use_addon_manager='permanent',
            manifest={
                'background': {'persistent': False},
            },
            background=JS('''async function background() {
              browser.runtime.onSuspend.addListener(() => {
                browser.test.fail(
                  `runtime.onSuspend listener should have not been called`
                );
              });

              // Call an API method implemented in the parent process (to be sure runtime.onSuspend
              // listener is going to be fully registered from a parent process perspective by the
              // time we will send the "bg-ready" test message).
              await browser.runtime.getBrowserInfo();

              browser.test.sendMessage("bg-ready");
            }'''))

        extension.startup()
        extension.await_message('bg-ready')

        # The add-on shuts down while its event page runs: Firefox's stand-in
        # sets Extension.hasShutdown and terminates the background.
        extension.unload()
