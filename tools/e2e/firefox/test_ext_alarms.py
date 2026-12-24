"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_alarms.js.

The add-ons' code is Firefox's, as it is.

Left out: assertPersistentListeners() and the events around the background's
start, Gecko internals, and the pref for the jitter of Firefox's timers."""

import json
import time

from extension_test_utils import EVENT_PAGE_ARGS, JS, FirefoxTest


class AlarmsTest(FirefoxTest):

    browser_args = (*FirefoxTest.browser_args, *EVENT_PAGE_ARGS)

    def run_background(self, finish, source, *args, permissions=('alarms',)):
        extension = self.load_extension(
            background=JS(source, *args),
            manifest={
                'permissions': list(permissions),
            })
        extension.startup()
        extension.await_finish(finish)
        extension.unload()

    def test_01_alarm_without_permissions(self):
        self.run_background('alarms_permission', '''function backgroundScript() {
      browser.test.assertTrue(
        !browser.alarms,
        "alarm API is not available when the alarm permission is not required"
      );
      browser.test.notifyPass("alarms_permission");
    }''', permissions=())

    def test_02_alarm_clear_non_matching_name(self):
        self.run_background('alarm-clear', '''async function backgroundScript() {
    let ALARM_NAME = "test_ext_alarms";

    browser.alarms.create(ALARM_NAME, { when: Date.now() + 2000000 });

    let wasCleared = await browser.alarms.clear(ALARM_NAME + "1");
    browser.test.assertFalse(wasCleared, "alarm was not cleared");

    let alarms = await browser.alarms.getAll();
    browser.test.assertEq(1, alarms.length, "alarm was not removed");
    browser.test.notifyPass("alarm-clear");
  }''')

    def test_03_alarm_get_and_clear_single_argument(self):
        self.run_background('alarm-single-arg', '''async function backgroundScript() {
    browser.alarms.create({ when: Date.now() + 2000000 });

    let alarm = await browser.alarms.get();
    browser.test.assertEq("", alarm.name, "expected alarm returned");

    let wasCleared = await browser.alarms.clear();
    browser.test.assertTrue(wasCleared, "alarm was cleared");

    let alarms = await browser.alarms.getAll();
    browser.test.assertEq(0, alarms.length, "alarm was removed");

    browser.test.notifyPass("alarm-single-arg");
  }''')

    def test_04_alarm_name_arg_null_or_undefined(self):
        """This test case covers the behavior of browser.alarms.create when the
        first optional argument (the alarm name) is passed explicitly as null
        or undefined instead of being omitted."""
        for alarm_name in ('null', 'undefined'):
            self.run_background('alarm-test-done', '''async function backgroundScript(alarmName) {
    browser.alarms.create(alarmName, { when: Date.now() + 2000000 });

    let alarm = await browser.alarms.get();
    browser.test.assertTrue(alarm, "got an alarm");
    browser.test.assertEq("", alarm.name, "expected alarm returned");

    let wasCleared = await browser.alarms.clear();
    browser.test.assertTrue(wasCleared, "alarm was cleared");

    let alarms = await browser.alarms.getAll();
    browser.test.assertEq(0, alarms.length, "alarm was removed");

    browser.test.notifyPass("alarm-test-done");
  }''', alarm_name)

    def test_05_get_get_all_clear_all_alarms(self):
        extension = self.load_extension(
            background=JS('''async function backgroundScript() {
    const ALARM_NAME = "test_alarm";

    let suffixes = [0, 1, 2];

    for (let suffix of suffixes) {
      browser.alarms.create(ALARM_NAME + suffix, {
        when: Date.now() + (suffix + 1) * 10000,
      });
    }

    let alarms = await browser.alarms.getAll();
    browser.test.assertEq(
      suffixes.length,
      alarms.length,
      "expected number of alarms were found"
    );
    alarms.forEach((alarm, index) => {
      browser.test.assertEq(
        ALARM_NAME + index,
        alarm.name,
        "alarm has the expected name"
      );
    });

    for (let suffix of suffixes) {
      let alarm = await browser.alarms.get(ALARM_NAME + suffix);
      browser.test.assertEq(
        ALARM_NAME + suffix,
        alarm.name,
        "alarm has the expected name"
      );
      browser.test.sendMessage(`get-${suffix}`);
    }

    let wasCleared = await browser.alarms.clear(ALARM_NAME + suffixes[0]);
    browser.test.assertTrue(wasCleared, "alarm was cleared");

    alarms = await browser.alarms.getAll();
    browser.test.assertEq(2, alarms.length, "alarm was removed");

    let alarm = await browser.alarms.get(ALARM_NAME + suffixes[0]);
    browser.test.assertEq(undefined, alarm, "non-existent alarm is undefined");
    browser.test.sendMessage(`get-invalid`);

    let result = await browser.alarms.clearAll();
    browser.test.assertEq(undefined, result, "clearAll returns undefined");

    alarms = await browser.alarms.getAll();
    browser.test.assertEq(0, alarms.length, "no alarms exist");
    browser.test.sendMessage("clearAll");
    browser.test.sendMessage("clear");
    browser.test.sendMessage("getAll");
  }'''),
            manifest={
                'permissions': ['alarms'],
            })

        extension.startup()
        for message in ('getAll', 'get-0', 'get-1', 'get-2', 'clear', 'get-invalid', 'clearAll'):
            extension.await_message(message)
        extension.unload()

    def get_alarm_extension(self, alarm_create_options, persistent=True, use_addon_manager=None):
        """getAlarmExtension()."""
        return self.load_extension(
            use_addon_manager=use_addon_manager,
            # Pass the alarms.create options to the background page.
            background=JS('''function backgroundScript(createOptions) {
    let ALARM_NAME = "test_ext_alarms";
    let timer;

    browser.alarms.onAlarm.addListener(alarm => {
      browser.test.assertEq(
        ALARM_NAME,
        alarm.name,
        "alarm has the expected name"
      );
      clearTimeout(timer);
      browser.test.sendMessage("alarms-create-with-options");
    });

    browser.alarms.create(ALARM_NAME, createOptions);

    timer = setTimeout(async () => {
      browser.test.fail("alarm fired within expected time");
      let wasCleared = await browser.alarms.clear(ALARM_NAME);
      browser.test.assertTrue(wasCleared, "alarm was cleared");
      browser.test.sendMessage("alarms-create-with-options");
    }, 10000);
  }''', json.dumps(alarm_create_options)),
            manifest={
                'permissions': ['alarms'],
                'background': {'persistent': persistent},
            })

    def test_06_alarm_fires(self):
        for options in ({'delayInMinutes': 0.01}, {'when': time.time() * 1000 + 1000},
                        {'delayInMinutes': -10}, {'when': time.time() * 1000 - 1000}):
            extension = self.get_alarm_extension(options)
            extension.startup()
            extension.await_message('alarms-create-with-options')
            extension.unload()

    def test_07_alarm_persists(self):
        # The next alarm comes later than the event page stops, or the alarms
        # keep it running. Firefox's test stops it itself.
        extension = self.get_alarm_extension(
            {'delayInMinutes': 0.05, 'periodInMinutes': 0.5}, persistent=False,
            use_addon_manager='permanent')
        extension.startup()
        extension.await_message('alarms-create-with-options', timeout=60)

        extension.terminate_background()

        # waiting for alarm to wake background
        extension.await_message('alarms-create-with-options', timeout=60)

        extension.unload()

    def test_08_alarms_create_return(self):
        extension = self.load_extension(
            manifest={
                'permissions': ['alarms'],
            },
            background=JS('''function background() {
    const ALARM_NAME = "test_ext_alarms";
    const when = Date.now() + 2000000;

    // test callback return
    browser.alarms.create(ALARM_NAME, { when }, result => {
      browser.test.assertEq(undefined, result, "no callback params");
      browser.test.sendMessage("callback done");
    });

    // test promise return
    browser.alarms.create(ALARM_NAME + 1, { when }).then(result => {
      browser.test.assertEq(undefined, result, "no promise params");
      browser.test.sendMessage("promise done");
    });
  }'''))

        extension.startup()
        extension.await_message('callback done')
        extension.await_message('promise done')
        extension.unload()
