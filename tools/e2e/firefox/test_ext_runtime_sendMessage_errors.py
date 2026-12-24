"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_runtime_sendMessage_errors.js.

The add-on's code is Firefox's, except the error of a message that can't be
cloned: Gecko's text names the object's class ("Location object could not be
cloned."), this browser's doesn't ("The object could not be cloned."), so the
test expects what both have."""

from extension_test_utils import JS, FirefoxTest

BACKGROUND = JS(r'''async function background() {
  let circ = {};
  circ.circ = circ;
  let testCases = [
    // [arguments, expected error string],
    [[], "runtime.sendMessage's message argument is missing"],
    [
      [null, null, null, 42],
      "runtime.sendMessage's last argument is not a function",
    ],
    [[null, null, 1], "runtime.sendMessage's options argument is invalid"],
    [
      [1, null, null],
      "runtime.sendMessage's extensionId argument is invalid",
    ],
    [
      [null, null, null, null, null],
      "runtime.sendMessage received too many arguments",
    ],

    // Even when the parameters are accepted, we still expect an error
    // because there is no onMessage listener.
    [
      [null, null, null],
      "Could not establish connection. Receiving end does not exist.",
    ],

    // Structured cloning doesn't work with DOM objects
    [[null, location, null], /object could not be cloned\./],
    [[null, [circ, location], null], /object could not be cloned\./],
  ];

  // Repeat all tests with the undefined value instead of null.
  for (let [args, expectedError] of testCases.slice()) {
    args = args.map(arg => (arg === null ? undefined : arg));
    testCases.push([args, expectedError]);
  }

  for (let [args, expectedError] of testCases) {
    let description = `runtime.sendMessage(${args.map(String).join(", ")})`;

    await browser.test.assertRejects(
      browser.runtime.sendMessage(...args),
      expectedError,
      `expected error message for ${description}`
    );
  }

  browser.test.notifyPass("sendMessage parameter validation");
}''')


class RuntimeSendMessageErrorsTest(FirefoxTest):

    def test_01_sendMessage_error(self):
        extension = self.load_extension(background=BACKGROUND)
        extension.startup()

        extension.await_finish('sendMessage parameter validation')

        extension.unload()
