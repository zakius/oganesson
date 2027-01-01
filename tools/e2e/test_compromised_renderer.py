"""moz-extension: is only what a Firefox add-on's scripts are shown (dubna's
firefox_url.h). The browser knows no such scheme, so it can't tell whose such an
address is, and has to refuse one that a renderer sends instead of handing it to
the add-on.

The test plays a compromised renderer: it overwrites the page's address in the
renderer's memory, from where a message's sender.url comes."""

import unittest
from pathlib import Path

from extension_test_utils import JS, FirefoxTest
from harness import wait_for


def command_line(pid):
    try:
        return Path(f'/proc/{pid}/cmdline').read_bytes()
    except OSError:
        return b''


def web_renderers(browser):
    """The renderers of the process `browser` that run no extension pages."""
    pids = [browser]
    for pid in pids:
        for children in Path(f'/proc/{pid}/task').glob('*/children'):
            pids += map(int, children.read_text().split())
    return [pid for pid in pids if b'--type=renderer' in command_line(pid)
            and b'--extension-process' not in command_line(pid)]


def overwrite(pid, old, new):
    """Replaces `old` in the writable memory of the process `pid`, and returns
    how many times it was there."""
    assert len(old) == len(new)
    count = 0
    try:
        maps = Path(f'/proc/{pid}/maps').read_text().splitlines()
        memory = open(f'/proc/{pid}/mem', 'r+b', 0)
    except (FileNotFoundError, ProcessLookupError):  # It was exiting.
        return 0
    with memory:
        for line in maps:
            area, access = line.split()[:2]
            if not access.startswith('rw'):
                continue
            start, end = (int(n, 16) for n in area.split('-'))
            # ASan's shadow memory, terabytes that hold no page's data.
            if end - start > 1 << 32:
                continue
            try:
                memory.seek(start)
                data = memory.read(end - start)
            except OSError:  # Reserved, without memory behind it.
                continue
            at = data.find(old)
            while at >= 0:
                memory.seek(start + at)
                memory.write(new)
                count += 1
                at = data.find(old, at + len(old))
    return count


class CompromisedRendererTest(FirefoxTest):
    routes = {'/page': (200, {'Content-Type': 'text/html'}, b'<!DOCTYPE html><body>')}

    def sender_url(self, fake):
        """What the add-on gets when a page's renderer sends the address `fake`
        + <the add-on's ID>/popup.html, or None when the browser stops it."""
        extension = self.load_extension(
            manifest={'content_scripts': [{'matches': ['http://127.0.0.1/*'], 'js': ['send.js']}]},
            background=JS('''function background() {
              browser.runtime.onMessage.addListener((message, sender) => {
                browser.test.sendMessage("sender", sender.url);
              });
            }'''),
            files={'send.js': JS('''function send() {
              addEventListener("send", () => browser.runtime.sendMessage("hi"));
              browser.runtime.sendMessage("hi");
            }''')})
        extension.startup()
        try:
            url = self.server.url('/page?' + '-' * 100)
            page = self.open_tab(url)
            self.assertEqual(extension.await_message('sender'), url)
            fake = f'{fake}{extension.id}/popup.html?'
            fake += '-' * (len(url) - len(fake))
            # The tests of a class share the browser and its log.
            logged = self.browser.log_path.stat().st_size
            renderer, = [pid for pid in web_renderers(self.browser.proc.pid)
                         if overwrite(pid, url.encode(), fake.encode())]
            page.eval('void setTimeout(() => dispatchEvent(new Event("send")))')
            try:
                wait_for(lambda: not command_line(renderer), timeout=5)
            except AssertionError:
                return extension.await_message('sender')
            self.assertIn(b'bad IPC message, reason 24',
                          self.browser.log_path.read_bytes()[logged:])
            return None
        finally:
            extension.unload()

    def test_shown_scheme(self):
        self.assertIsNone(self.sender_url('moz-extension://'))

    def test_shown_scheme_in_a_blob_address(self):
        self.assertIsNone(self.sender_url('blob:moz-extension://'))

    def test_real_scheme(self):
        # Chromium's own check, and that the test reaches it.
        self.assertIsNone(self.sender_url('chrome-extension://'))


if __name__ == '__main__':
    unittest.main()
