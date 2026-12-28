"""Firefox's toolkit/components/extensions/test/xpcshell/test_ext_audio_mozextension.js.

Use a silent WAV fixture in place of Firefox's MP3. The test only loads metadata.
"""
import io
import wave

from extension_test_utils import JS, FirefoxTest


class AudioMozExtensionTest(FirefoxTest):
    def test_audio_from_unpacked_moz_extension(self):
        audio = io.BytesIO()
        with wave.open(audio, 'wb') as stream:
            stream.setparams((1, 2, 8000, 0, 'NONE', ''))
            stream.writeframes(bytes(1600))
        extension = self.load_extension(
            manifest={'browser_specific_settings': {'gecko': {'id': 'test@ext'}}},
            files={'test.wav': audio.getvalue()},
            background=JS('''async function background() {
              await new Promise(resolve => {
                const mozExtensionUrl = browser.runtime.getURL("test.wav");
                browser.test.log(`Loading Audio: ${mozExtensionUrl}`);
                let audio = new Audio(mozExtensionUrl);
                audio.onloadedmetadata = resolve;
              });
              browser.test.sendMessage("done");
            }'''))
        extension.startup()
        extension.await_message('done')
        extension.unload()
