"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_alarms_does_not_fire.js.

The add-on's code is Firefox's, as it is."""

from extension_test_utils import JS, FirefoxTest


class AlarmsDoesNotFireTest(FirefoxTest):

    def test_01_cleared_alarm_does_not_fire(self):
        extension = self.load_extension(
            background=JS('''async function backgroundScript() {
    let ALARM_NAME = "test_ext_alarms";

    browser.alarms.onAlarm.addListener(() => {
      browser.test.fail("cleared alarm does not fire");
      browser.test.notifyFail("alarm-cleared");
    });
    browser.alarms.create(ALARM_NAME, { when: Date.now() + 1000 });

    let wasCleared = await browser.alarms.clear(ALARM_NAME);
    browser.test.assertTrue(wasCleared, "alarm was cleared");

    await new Promise(resolve => setTimeout(resolve, 2000));

    browser.test.notifyPass("alarm-cleared");
  }'''),
            manifest={
                'permissions': ['alarms'],
            })

        extension.startup()
        extension.await_finish('alarm-cleared')
        extension.unload()
