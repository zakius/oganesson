"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_alarms_periodic.js.

The add-on's code is Firefox's, as it is."""

from extension_test_utils import JS, FirefoxTest


class AlarmsPeriodicTest(FirefoxTest):

    def test_01_periodic_alarm_fires(self):
        extension = self.load_extension(
            background=JS('''function backgroundScript() {
    const ALARM_NAME = "test_ext_alarms";
    let count = 0;
    let timer;

    browser.alarms.onAlarm.addListener(alarm => {
      browser.test.assertEq(
        alarm.name,
        ALARM_NAME,
        "alarm has the expected name"
      );
      if (count++ === 3) {
        clearTimeout(timer);
        browser.alarms.clear(ALARM_NAME).then(wasCleared => {
          browser.test.assertTrue(wasCleared, "alarm was cleared");

          browser.test.notifyPass("alarm-periodic");
        });
      }
    });

    browser.alarms.create(ALARM_NAME, { periodInMinutes: 0.02 });

    timer = setTimeout(async () => {
      browser.test.fail("alarm fired expected number of times");

      let wasCleared = await browser.alarms.clear(ALARM_NAME);
      browser.test.assertTrue(wasCleared, "alarm was cleared");

      browser.test.notifyFail("alarm-periodic");
    }, 30000);
  }'''),
            manifest={
                'permissions': ['alarms'],
            })

        extension.startup()
        extension.await_finish('alarm-periodic', timeout=40)
        extension.unload()
