"""Port of Firefox's
toolkit/components/extensions/test/xpcshell/test_ext_native_messaging.js, as
it runs on Linux.

Firefox's setupHosts() (head_native_messaging.js) has Gecko look for the
native applications' manifests in a folder of the test's own. Here they are in
the test profile's NativeMessagingHosts, where this browser looks first
(setup_hosts()). The manifests are Firefox's, and each also has Chromium's
allowed_origins, which this browser reads in place of allowed_extensions, for
the same add-on.

Firefox's getSubprocessCount() and waitForSubprocessExit() count the processes
that Gecko started; here they count the native applications that run with this
browser's profile (native_apps()). Firefox logs an application's stderr to its
console; here it is in the browser's log, its own stderr (test_16).

Firefox's prefs for the size limits are 10 bytes in test_11 and test_12. This
browser's limits are fixed, so the messages are bigger: over 64 MiB to the
application (test_11) and over 1 MiB from it (test_12).

Firefox's optionalPermissionsPromptHandler accepts the prompt that
permissions.request() shows: here the user allows it (allow_request()). In
test_19 and test_20, terminateBackground() is EVENT_PAGE_ARGS' short idle
time. Where Firefox's expects the idle time to start again
(expectStopped: false), the event page stays for longer than that time.

Firefox starts an application with the path of its manifest and the add-on's
Gecko ID as arguments. Here an application is registered with Chromium's
manifest, for Chromium's extensions too, so it gets Chromium's one argument, the
add-on's origin, and test_15 checks that.

Left out, as Gecko internals: AddonTestUtils' setup of Gecko's add-on manager,
app info and certificates; the messages of NativeMessaging, NativeManifests
and Subprocess in Gecko's console (testBrokenApp()'s
expectedConsoleMessages); in test_19 and test_20 the Glean metrics
(eventPageIdleResult and its by-add-on form), the event
background-script-reset-idle and the backgroundContext's
hasActiveNativeAppPorts. The tasks for Windows alone are left out too:
test_relative_path, test_relative_dotdot_path and test_cmd_file.

The add-ons' code is Firefox's, as it is, but for the size of the messages in
test_11 and test_12."""

import hashlib
import json
import sys
import time
from pathlib import Path

from extension_test_utils import EVENT_PAGE_ARGS, JS, FirefoxTest
from harness import processes, wait_for

ID = 'native@tests.mozilla.org'
TYPE_SLUG = 'NativeMessagingHosts'

ECHO_BODY = r'''
import struct
import sys

stdin = getattr(sys.stdin, 'buffer', sys.stdin)
stdout = getattr(sys.stdout, 'buffer', sys.stdout)

while True:
  rawlen = stdin.read(4)
  if len(rawlen) == 0:
    sys.exit(0)
  msglen = struct.unpack('@I', rawlen)[0]
  msg = stdin.read(msglen)

  stdout.write(struct.pack('@I', msglen))
  stdout.write(msg)
'''

INFO_BODY = r'''
import json
import os
import struct
import sys

msg = json.dumps({"args": sys.argv, "cwd": os.getcwd()})
if sys.version_info >= (3,):
  sys.stdout.buffer.write(struct.pack('@I', len(msg)))
else:
  sys.stdout.write(struct.pack('@I', len(msg)))
sys.stdout.write(msg)
sys.exit(0)
'''

DELAYED_ECHO_BODY = r'''
import atexit
import json
import os
import struct
import sys
import time

stdin = getattr(sys.stdin, 'buffer', sys.stdin)
stdout = getattr(sys.stdout, 'buffer', sys.stdout)
pid = os.getpid()

sys.stderr.write("nativeapp with pid %d is running\n" % pid)

def onexit():
  sys.stderr.write("nativeapp with pid %d is exiting\n" % pid)

atexit.register(onexit)

while True:
  rawlen = stdin.read(4)
  if len(rawlen) == 0:
    sys.exit(0)
  msglen = struct.unpack('@I', rawlen)[0]
  msg = stdin.read(msglen)

  sys.stderr.write(
    "nativeapp with pid %d delaying echoing message '%s'\n" %
    (pid, str(msg, 'utf-8'))
  )

  time.sleep(5)
  stdout.write(struct.pack('@I', msglen))
  stdout.write(msg)

  sys.stderr.write(
    "nativeapp with pid %d replied to message '%s'\n" %
    (pid, str(msg, 'utf-8'))
  )
'''

STDERR_LINES = ['hello stderr', 'this should be a separate line']
STDERR_BODY = r'''
import sys
sys.stderr.write("hello stderr\nthis should be a separate line")
'''

# (name, description, script, what the test changes in the manifest given the
# path of the script).
SCRIPTS = [
    ('echo', 'a native app that echoes back messages it receives', ECHO_BODY, lambda path: {}),
    ('relative.echo', 'a native app that echoes; relative path instead of absolute', ECHO_BODY,
     lambda path: {'path': Path(path).name}),
    ('relative_dotdot.echo', 'a native app that echos; relative path with dot dot', ECHO_BODY,
     lambda path: {'path': '/'.join(['..', *path.split('/')[-2:]])}),
    ('renamed.echo', 'invalid manifest due to name mismatch', ECHO_BODY,
     lambda path: {'name': 'renamed_name_mismatch'}),
    ('nonstdio.echo', 'invalid manifest due to non-stdio type', ECHO_BODY,
     lambda path: {'type': 'pkcs11'}),
    ('forwardslash.echo', 'a native app that echos; with forward slash in path', ECHO_BODY,
     lambda path: {}),
    ('dot.echo', 'a native app that echos; with dot slash in path', ECHO_BODY,
     lambda path: {'path': path.replace('/', '/./')}),
    ('dotdot.echo', 'a native app that echos; with dot dot slash in path', ECHO_BODY,
     lambda path: {'path': path.replace(f'/{TYPE_SLUG}/', f'/{TYPE_SLUG}/../{TYPE_SLUG}/')}),
    ('delayedecho', 'a native app that echo messages received with a small artificial delay',
     DELAYED_ECHO_BODY, lambda path: {}),
    ('info', 'a native app that gives some info about how it was started', INFO_BODY,
     lambda path: {}),
    ('stderr', 'a native app that writes to stderr and then exits', STDERR_BODY,
     lambda path: {}),
]


def chromium_id(gecko_id):
    """The extension ID of the add-on with `gecko_id` (dubna's
    firefox_gecko_id.h)."""
    digest = hashlib.sha256(gecko_id.encode()).hexdigest()[:32]
    return digest.translate(str.maketrans('0123456789abcdef', 'abcdefghijklmnop'))


class NativeMessagingBase(FirefoxTest):
    """The tasks' helpers, which Firefox's other native messaging tests share."""

    scripts = SCRIPTS

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.setup_hosts()

    @classmethod
    def setup_hosts(cls):
        """setupHosts(scripts), in the profile's folder."""
        cls.hosts_dir = cls.browser.profile / TYPE_SLUG
        cls.hosts_dir.mkdir(exist_ok=True)
        for name, description, body, changes in cls.scripts:
            script = cls.hosts_dir / f'{name}.py'
            script.write_text(f'#!{sys.executable} -u\n{body}')
            script.chmod(0o755)
            manifest = {
                'name': name,
                'description': description,
                'path': str(script),
                'type': 'stdio',
                'allowed_extensions': [ID],
                'allowed_origins': [f'chrome-extension://{chromium_id(ID)}/'],
                **changes(str(script)),
            }
            (cls.hosts_dir / f'{name}.json').write_text(json.dumps(manifest))

    def native_apps(self):
        """The native applications that this browser started and that still
        run. The browser's own processes name its root too, but no script."""
        found = []
        for process in processes(self.browser.root.name):
            try:
                args = Path(f'/proc/{process.pid}/cmdline').read_bytes().split(b'\0')
            except OSError:
                continue
            if any(arg.endswith(b'.py') for arg in args):
                found.append(process)
        return found

    def wait_for_subprocess_exit(self):
        wait_for(lambda: not self.native_apps(), what='the native application to exit')

    def allow_request(self, extension, msg, reply):
        """withHandlingUserInput(): `msg` reaches the background with a user
        gesture, and the user allows the prompt that the add-on's
        permissions.request() shows. Returns once the add-on sent `reply`."""
        page = self.browser.extension_background(extension.id)
        try:
            page.eval(f'globalThis.__fxtestDeliver && __fxtestDeliver({json.dumps([msg])})')
        finally:
            page.close()

        # The prompt ignores clicks for a moment after it shows (Chromium's
        # InputEventActivationProtector), so Allow is clicked until the
        # request settles.
        def answered():
            self.read_reports()
            if any(m and m[0] == reply for m in extension.messages):
                return True
            buttons = [view for view in self.browser.views('MdTextButton', Text='Allow')
                       if view.visible]
            if buttons:
                self.browser.click_view(buttons[0])
            return False
        wait_for(answered, interval=0.5, what=reply)
        extension.await_message(reply)


class NativeMessagingTest(NativeMessagingBase):
    hosts = ('example.com',)
    routes = {'/dummy': (200, {'Content-Type': 'text/html'}, b'<!DOCTYPE html><html></html>')}

    # Test the basic operation of native messaging with a simple
    # script that echoes back whatever message is sent to it.
    def test_01_happy_path(self):
        extension = self.load_extension(
            background=JS('''async function background() {
              let port;
              browser.test.onMessage.addListener(async (what, payload) => {
                if (what == "request") {
                  await browser.permissions.request({ permissions: ["nativeMessaging"] });
                  // connectNative requires permission
                  port = browser.runtime.connectNative("echo");
                  port.onMessage.addListener(msg => {
                    browser.test.sendMessage("message", msg);
                  });
                  browser.test.sendMessage("ready");
                } else if (what == "send") {
                  if (payload._json) {
                    let json = payload._json;
                    payload.toJSON = () => json;
                    delete payload._json;
                  }
                  port.postMessage(payload);
                }
              });
            }'''),
            manifest={
                'browser_specific_settings': {'gecko': {'id': ID}},
                'optional_permissions': ['nativeMessaging'],
            },
            use_addon_manager='temporary')

        extension.startup()
        self.allow_request(extension, 'request', 'ready')
        tests = [
            {
                'data': 'this is a string',
                'what': 'simple string',
            },
            {
                'data': 'Это юникода',
                'what': 'unicode string',
            },
            {
                'data': {'test': 'hello'},
                'what': 'simple object',
            },
            {
                'data': {
                    'what': 'An object with a few properties',
                    'number': 123,
                    'bool': True,
                    'nested': {'what': 'another object'},
                },
                'what': 'object with several properties',
            },
            {
                'data': {
                    'ignoreme': True,
                    '_json': {'data': 'i have a tojson method'},
                },
                'expected': {'data': 'i have a tojson method'},
                'what': 'object with toJSON() method',
            },
        ]
        for test in tests:
            extension.send_message('send', test['data'])
            response = extension.await_message('message')
            expected = test.get('expected', test['data'])
            self.is_(response, expected, f"Echoed a message of type {test['what']}")

        self.is_(len(self.native_apps()), 1, 'subprocess is still running')
        extension.unload()
        self.wait_for_subprocess_exit()

    def simple_test(self, app):
        """simpleTest(): just test that the given app (which should be the
        echo script above) can be started. Used to test corner cases in how
        the native application is located/launched."""
        extension = self.load_extension(
            background=JS('''function background(appname) {
              let port = browser.runtime.connectNative(appname);
              let MSG = "test";
              port.onMessage.addListener(msg => {
                browser.test.assertEq(MSG, msg, "Got expected message back");
                browser.test.sendMessage("done");
              });
              port.postMessage(MSG);
            }''', json.dumps(app)),
            manifest={
                'browser_specific_settings': {'gecko': {'id': ID}},
                'permissions': ['nativeMessaging'],
            })

        extension.startup()
        extension.await_message('done')

        self.is_(len(self.native_apps()), 1, 'subprocess is still running')
        extension.unload()
        self.wait_for_subprocess_exit()

    def broken_app(self, appname, expected_error, extension_id=ID):
        """testBrokenApp()."""
        extension = self.load_extension(
            background=JS('''function background() {
              browser.test.onMessage.addListener(async (appname, expectedError) => {
                await browser.test.assertRejects(
                  browser.runtime.sendNativeMessage(appname, "dummymsg"),
                  expectedError,
                  "Expected sendNativeMessage error"
                );
                browser.test.sendMessage("done");
              });
            }'''),
            manifest={
                'browser_specific_settings': {'gecko': {'id': extension_id}},
                'permissions': ['nativeMessaging'],
            })

        extension.startup()
        extension.send_message(appname, expected_error)
        extension.await_message('done')
        extension.unload()

        self.is_(len(self.native_apps()), 0, 'No child process was started')

    # On non-Windows, relative paths are not supported.
    def test_02_relative_path_unsupported(self):
        self.broken_app('relative.echo', 'No such native application relative.echo')

    def test_03_relative_dotdot_path_unsupported(self):
        self.broken_app('relative_dotdot.echo',
                        'No such native application relative_dotdot.echo')

    def test_04_absolute_path_dot_one(self):
        self.simple_test('dot.echo')

    def test_05_absolute_path_dotdot(self):
        self.simple_test('dotdot.echo')

    def test_06_error_name_mismatch(self):
        self.broken_app('renamed.echo', 'No such native application renamed.echo')

    def test_07_invalid_manifest_type_not_stdio(self):
        self.broken_app('nonstdio.echo', 'No such native application nonstdio.echo')

    def test_08_forward_slashes_in_path_works(self):
        self.simple_test('forwardslash.echo')

    # Test sendNativeMessage()
    def test_09_sendNativeMessage(self):
        extension = self.load_extension(
            background=JS('''async function background() {
              let MSG = { test: "hello world" };

              // Check error handling
              await browser.test.assertRejects(
                browser.runtime.sendNativeMessage("nonexistent", MSG),
                "No such native application nonexistent",
                "sendNativeMessage() to a nonexistent app failed"
              );

              // Check regular message exchange
              let reply = await browser.runtime.sendNativeMessage("echo", MSG);

              let expected = JSON.stringify(MSG);
              let received = JSON.stringify(reply);
              browser.test.assertEq(expected, received, "Received echoed native message");

              browser.test.sendMessage("finished");
            }'''),
            manifest={
                'browser_specific_settings': {'gecko': {'id': ID}},
                'permissions': ['nativeMessaging'],
            })

        extension.startup()
        extension.await_message('finished')

        # With sendNativeMessage(), the subprocess should be disconnected
        # after exchanging a single message.
        self.wait_for_subprocess_exit()

        extension.unload()

    # Test calling Port.disconnect()
    def test_10_disconnect(self):
        extension = self.load_extension(
            background=JS('''function background() {
              let port = browser.runtime.connectNative("echo");
              port.onMessage.addListener((msg, msgPort) => {
                browser.test.assertEq(
                  port,
                  msgPort,
                  "onMessage handler should receive the port as the second argument"
                );
                browser.test.sendMessage("message", msg);
              });
              port.onDisconnect.addListener(() => {
                browser.test.fail("onDisconnect should not be called for disconnect()");
              });
              browser.test.onMessage.addListener((what, payload) => {
                if (what == "send") {
                  if (payload._json) {
                    let json = payload._json;
                    payload.toJSON = () => json;
                    delete payload._json;
                  }
                  port.postMessage(payload);
                } else if (what == "disconnect") {
                  try {
                    port.disconnect();
                    browser.test.assertThrows(
                      () => port.postMessage("void"),
                      "Attempt to postMessage on disconnected port"
                    );
                    browser.test.sendMessage("disconnect-result", { success: true });
                  } catch (err) {
                    browser.test.sendMessage("disconnect-result", {
                      success: false,
                      errmsg: err.message,
                    });
                  }
                }
              });
              browser.test.sendMessage("ready");
            }'''),
            manifest={
                'browser_specific_settings': {'gecko': {'id': ID}},
                'permissions': ['nativeMessaging'],
            })

        extension.startup()
        extension.await_message('ready')

        extension.send_message('send', 'test')
        response = extension.await_message('message')
        self.is_(response, 'test', 'Echoed a string')

        self.is_(len(self.native_apps()), 1, 'subprocess is running')

        extension.send_message('disconnect')
        response = extension.await_message('disconnect-result')
        self.is_(response['success'], True, 'disconnect succeeded')

        # waiting for subprocess to exit
        self.wait_for_subprocess_exit()

        extension.send_message('disconnect')
        response = extension.await_message('disconnect-result')
        self.is_(response['success'], True, 'second call to disconnect silently ignored')

        extension.unload()

    # Test the limit on message size for writing
    def test_11_write_limit(self):
        extension = self.load_extension(
            background=JS('''function background() {
              const PAYLOAD = "0".repeat(64 * 1024 * 1024);
              let port = browser.runtime.connectNative("echo");
              try {
                port.postMessage(PAYLOAD);
                browser.test.sendMessage("result", null);
              } catch (ex) {
                browser.test.sendMessage("result", ex.message);
              }
            }'''),
            manifest={
                'browser_specific_settings': {'gecko': {'id': ID}},
                'permissions': ['nativeMessaging'],
            })

        extension.startup()

        errmsg = extension.await_message('result')
        self.check(errmsg is not None, 'native postMessage() failed for overly large message')

        extension.unload()
        self.wait_for_subprocess_exit()

    # Test the limit on message size for reading
    def test_12_read_limit(self):
        extension = self.load_extension(
            background=JS('''function background() {
              const PAYLOAD = "0".repeat(1024 * 1024);
              let port = browser.runtime.connectNative("echo");
              port.onDisconnect.addListener(msgPort => {
                browser.test.assertEq(
                  port,
                  msgPort,
                  "onDisconnect handler should receive the port as the first argument"
                );
                browser.test.assertEq(
                  "Native application tried to send a message of 1048578 bytes, which exceeds the limit of 1048576 bytes.",
                  port.error && port.error.message
                );
                browser.test.sendMessage("result", "disconnected");
              });
              port.onMessage.addListener(() => {
                browser.test.sendMessage("result", "message");
              });
              port.postMessage(PAYLOAD);
            }'''),
            manifest={
                'browser_specific_settings': {'gecko': {'id': ID}},
                'permissions': ['nativeMessaging'],
            })

        extension.startup()

        result = extension.await_message('result')
        self.is_(result, 'disconnected', 'native port disconnected on receiving large message')

        extension.unload()
        self.wait_for_subprocess_exit()

    # Test that an extension without the nativeMessaging permission cannot
    # use native messaging.
    def test_13_ext_permission(self):
        extension = self.load_extension(
            background=JS('''function background() {
              browser.test.assertEq(
                chrome.runtime.connectNative,
                undefined,
                "chrome.runtime.connectNative does not exist without nativeMessaging permission"
              );
              browser.test.assertEq(
                browser.runtime.connectNative,
                undefined,
                "browser.runtime.connectNative does not exist without nativeMessaging permission"
              );
              browser.test.assertEq(
                chrome.runtime.sendNativeMessage,
                undefined,
                "chrome.runtime.sendNativeMessage does not exist without nativeMessaging permission"
              );
              browser.test.assertEq(
                browser.runtime.sendNativeMessage,
                undefined,
                "browser.runtime.sendNativeMessage does not exist without nativeMessaging permission"
              );
              browser.test.sendMessage("finished");
            }'''),
            manifest={})

        extension.startup()
        extension.await_message('finished')
        extension.unload()

    # Test that an extension that is not listed in allowed_extensions for
    # a native application cannot use that application.
    def test_14_app_permission(self):
        self.broken_app('echo', 'No such native application echo',
                        extension_id='@id-that-is-not-in-the-allowed_extensions-list')

    # Test that the command-line arguments and working directory for the
    # native application are as expected.
    def test_15_child_process(self):
        extension = self.load_extension(
            background=JS('''function background() {
              let port = browser.runtime.connectNative("info");
              port.onMessage.addListener(msg => {
                browser.test.sendMessage("result", msg);
              });
            }'''),
            manifest={
                'browser_specific_settings': {'gecko': {'id': ID}},
                'permissions': ['nativeMessaging'],
            })

        extension.startup()

        msg = extension.await_message('result')
        self.is_(msg['args'][1:], [f'chrome-extension://{extension.id}/'],
                 'Command line argument is the origin of the calling extension')
        self.is_(msg['cwd'], str(self.hosts_dir.resolve()),
                 'Working directory is the directory containing the native appliation')

        extension.unload()
        self.wait_for_subprocess_exit()

    def test_16_stderr(self):
        start = self.browser.log_path.stat().st_size
        extension = self.load_extension(
            background=JS('''function background() {
              let port = browser.runtime.connectNative("stderr");
              port.onDisconnect.addListener(msgPort => {
                browser.test.assertEq(
                  port,
                  msgPort,
                  "onDisconnect handler should receive the port as the first argument"
                );
                browser.test.assertEq(
                  null,
                  port.error,
                  "Normal application exit is not an error"
                );
                browser.test.sendMessage("finished");
              });
            }'''),
            manifest={
                'browser_specific_settings': {'gecko': {'id': ID}},
                'permissions': ['nativeMessaging'],
            })

        extension.startup()
        extension.await_message('finished')
        extension.unload()

        self.wait_for_subprocess_exit()

        log = self.browser.log_path.read_bytes()[start:].decode(errors='replace').splitlines()
        lines = [next((i for i, line in enumerate(log) if expected in line), -1)
                 for expected in STDERR_LINES]
        self.check(lines[0] != -1, 'Saw first line of stderr output on the console')
        self.check(lines[1] != -1, 'Saw second line of stderr output on the console')
        self.check(lines[0] != lines[1], 'Stderr output lines are separated in the console')

    # Test that calling connectNative() multiple times works
    # (see bug 1313980 for a previous regression in this area)
    def test_17_multiple_connects(self):
        extension = self.load_extension(
            background=JS('''async function background() {
              function once() {
                return new Promise(resolve => {
                  let MSG = "hello";
                  let port = browser.runtime.connectNative("echo");

                  port.onMessage.addListener(msg => {
                    browser.test.assertEq(MSG, msg, "Got expected message back");
                    port.disconnect();
                    resolve();
                  });
                  port.postMessage(MSG);
                });
              }

              await once();
              await once();
              browser.test.notifyPass("multiple-connect");
            }'''),
            manifest={
                'browser_specific_settings': {'gecko': {'id': ID}},
                'permissions': ['nativeMessaging'],
            })

        extension.startup()
        extension.await_finish('multiple-connect')
        extension.unload()

    # Test that native messaging is always rejected on content scripts
    def test_18_connect_native_from_content_script(self):
        # test_17's applications may still be exiting, and the count at the
        # end is of every application.
        self.wait_for_subprocess_exit()
        extension = self.load_extension(
            manifest={
                'content_scripts': [
                    {
                        'run_at': 'document_end',
                        'js': ['test.js'],
                        'matches': ['http://example.com/dummy'],
                    },
                ],
                'browser_specific_settings': {'gecko': {'id': ID}},
                'permissions': ['nativeMessaging'],
            },
            files={
                'test.js': JS('''async function testScript() {
                  let port = browser.runtime.connectNative("echo");
                  port.onDisconnect.addListener(msgPort => {
                    browser.test.assertEq(
                      port,
                      msgPort,
                      "onDisconnect handler should receive the port as the first argument"
                    );
                    browser.test.assertEq(
                      "An unexpected error occurred",
                      port.error && port.error.message
                    );
                    browser.test.sendMessage("result", "disconnected");
                  });
                  port.onMessage.addListener(() => {
                    browser.test.sendMessage("result", "message");
                  });
                  port.postMessage({ test: "test" });
                }'''),
            })

        extension.startup()

        page = self.open_tab('http://example.com/dummy')

        result = extension.await_message('result')
        self.is_(result, 'disconnected', 'connectNative() failed from content script')

        self.browser.close_target(page)
        extension.unload()

        self.is_(len(self.native_apps()), 0, 'No child process was started')


# Testing native app messaging against idle timeout.
class NativeMessagingIdleTest(NativeMessagingBase):
    browser_args = (*NativeMessagingBase.browser_args, *EVENT_PAGE_ARGS)

    def background_target(self, extension):
        """The event page's DevTools target, which stands for the contextId of
        Firefox's backgroundContext, or None."""
        prefix = f'chrome-extension://{extension.id}/'
        return next((t['id'] for t in self.browser.targets()
                     if t['url'].startswith(prefix) and t['type'] == 'background_page'), None)

    def startup_extension_and_request_permission(self):
        extension = self.load_extension(
            use_addon_manager='temporary',
            manifest={
                'browser_specific_settings': {'gecko': {'id': ID}},
                'optional_permissions': ['nativeMessaging'],
                'background': {'persistent': False},
            },
            background=JS('''async function background() {
              browser.runtime.onSuspend.addListener(() => {
                browser.test.sendMessage("bgpage:suspending");
              });

              let port;
              browser.test.onMessage.addListener(async (msg, ...args) => {
                switch (msg) {
                  case "request-permission": {
                    await browser.permissions.request({
                      permissions: ["nativeMessaging"],
                    });
                    break;
                  }
                  case "delayedecho-sendmessage": {
                    browser.runtime
                      .sendNativeMessage("delayedecho", args[0])
                      .then(msg =>
                        browser.test.sendMessage(
                          `delayedecho-sendmessage:got-reply`,
                          msg
                        )
                      );
                    break;
                  }
                  case "connectNative": {
                    if (port) {
                      browser.test.fail(`Unexpected already connected NativeApp port`);
                    } else {
                      port = browser.runtime.connectNative("echo");
                    }
                    break;
                  }
                  case "disconnectNative": {
                    if (!port) {
                      browser.test.fail(`Unexpected undefined NativeApp port`);
                    }
                    port?.disconnect();
                    break;
                  }
                  default:
                    browser.test.fail(`Got an unexpected test message: ${msg}`);
                }

                browser.test.sendMessage(`${msg}:done`);
              });
              browser.test.sendMessage("bg:ready");
            }'''))
        extension.startup()
        extension.await_message('bg:ready')
        context_id = self.background_target(extension)
        self.check(context_id is not None, 'Got a contextId for the background context')

        self.allow_request(extension, 'request-permission', 'request-permission:done')

        return extension, context_id

    def expect_terminate_background_to_reset_idle(self, extension, context_id):
        # Longer than EVENT_PAGE_ARGS' second to go idle and second to stop,
        # and shorter than delayedecho's 5 seconds.
        time.sleep(3)
        self.read_reports()
        self.check(not any(m[0] == 'bgpage:suspending' for m in extension.messages),
                   'The event page does not suspend')
        self.is_(self.background_target(extension), context_id,
                 'Initial background context is still available as expected')

    def terminated_after_idle(self, extension):
        """The task's last steps: the background stops, after
        runtime.onSuspend."""
        extension.await_message('bgpage:suspending')
        extension.terminate_background()
        self.wait_for_subprocess_exit()
        extension.unload()

    def test_19_pending_sendNativeMessageReply_resets_bgscript_idle_timeout(self):
        extension, context_id = self.startup_extension_and_request_permission()
        extension.send_message('delayedecho-sendmessage', 'delayed-echo')
        extension.await_message('delayedecho-sendmessage:done')

        self.expect_terminate_background_to_reset_idle(extension, context_id)

        self.is_(extension.await_message('delayedecho-sendmessage:got-reply'), 'delayed-echo',
                 'Got the expected reply for the first message sent')

        self.terminated_after_idle(extension)

    def test_20_open_connectNativePort_resets_bgscript_idle_timeout(self):
        extension, context_id = self.startup_extension_and_request_permission()
        extension.send_message('connectNative')
        extension.await_message('connectNative:done')

        self.expect_terminate_background_to_reset_idle(extension, context_id)

        # Disconnect the NativeApp and confirm that the background page
        # will be suspending as expected.
        extension.send_message('disconnectNative')
        extension.await_message('disconnectNative:done')

        self.terminated_after_idle(extension)
