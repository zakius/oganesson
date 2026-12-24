"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_autoplayInBackground.js.

The add-on's code is Firefox's, but for the sound, a WAV file here. Firefox's
pref media.autoplay.allow-extension-background-pages is on by default; this
browser has none, so the port leaves out the task that turns it off."""

import io
import wave

from extension_test_utils import JS, FirefoxTest

BACKGROUND = JS(r'''function background() {
  browser.test.log("- create audio in background page -");
  let audio = new Audio();
  audio.src =
    "https://example.com/browser/browser/components/extensions/test/browser/silence.ogg";
  audio.play().then(
    function () {
      browser.test.log("play succeed!");
      browser.test.sendMessage("play-succeed");
    },
    function () {
      browser.test.log("play promise was rejected!");
      browser.test.sendMessage("play-failed");
    }
  );
}'''.replace(
    'https://example.com/browser/browser/components/extensions/test/browser/silence.ogg',
    'http://example.com/silence.wav'))


def silence():
    data = io.BytesIO()
    with wave.open(data, 'wb') as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(8000)
        out.writeframes(bytes(16000))
    return data.getvalue()


class AutoplayInBackgroundTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {'/silence.wav': (200, {'Content-Type': 'audio/wav'}, silence())}

    def test_01_autoplay_in_background_script(self):
        extension = self.load_extension(background=BACKGROUND)
        extension.startup()
        extension.await_message('play-succeed')
        extension.unload()
