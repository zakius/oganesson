"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_contentscript_animate.js.

The add-ons' code is Firefox's, as it is."""

from extension_test_utils import JS, FirefoxTest
from firefox.head_contentscript import html


class ContentScriptAnimateTest(FirefoxTest):
    hosts = ('mochi.test',)
    routes = {'/': html('<!DOCTYPE html><title>mochitest</title>')}

    def run_content_script(self, script, done):
        tab = self.open_tab('http://mochi.test:8888/')
        extension = self.load_extension(
            manifest={'content_scripts': [
                {'matches': ['http://mochi.test/*'], 'js': ['content-script.js']}]},
            files={'content-script.js': script})
        extension.startup()
        extension.await_finish(done)
        extension.unload()
        self.browser.close_target(tab)

    def test_animate(self):
        self.run_content_script(JS('''function () {
        let elem = document.getElementsByTagName("body")[0];
        elem.style.border = "2px solid red";

        let anim = elem.animate({ opacity: [1, 0] }, 2000);
        let frames = anim.effect.getKeyframes();
        browser.test.assertEq(
          frames.length,
          2,
          "frames for Element.animate should be non-zero"
        );
        browser.test.assertEq(
          frames[0].opacity,
          "1",
          "first frame opacity for Element.animate should be specified value"
        );
        browser.test.assertEq(
          frames[0].computedOffset,
          0,
          "first frame offset for Element.animate should be 0"
        );
        browser.test.assertEq(
          frames[1].opacity,
          "0",
          "last frame opacity for Element.animate should be specified value"
        );
        browser.test.assertEq(
          frames[1].computedOffset,
          1,
          "last frame offset for Element.animate should be 1"
        );

        browser.test.notifyPass("contentScriptAnimate");
      }'''), 'contentScriptAnimate')

    def test_keyframe_effect(self):
        self.run_content_script(JS('''function () {
        let elem = document.getElementsByTagName("body")[0];
        elem.style.border = "2px solid red";

        let effect = new KeyframeEffect(
          elem,
          [
            { opacity: 1, offset: 0 },
            { opacity: 0, offset: 1 },
          ],
          { duration: 1000, fill: "forwards" }
        );
        let frames = effect.getKeyframes();
        browser.test.assertEq(
          frames.length,
          2,
          "frames for KeyframeEffect ctor should be non-zero"
        );
        browser.test.assertEq(
          frames[0].opacity,
          "1",
          "first frame opacity for KeyframeEffect ctor should be specified value"
        );
        browser.test.assertEq(
          frames[0].computedOffset,
          0,
          "first frame offset for KeyframeEffect ctor should be 0"
        );
        browser.test.assertEq(
          frames[1].opacity,
          "0",
          "last frame opacity for KeyframeEffect ctor should be specified value"
        );
        browser.test.assertEq(
          frames[1].computedOffset,
          1,
          "last frame offset for KeyframeEffect ctor should be 1"
        );

        let animation = new Animation(effect, document.timeline);
        animation.play();

        browser.test.notifyPass("contentScriptKeyframeEffect");
      }'''), 'contentScriptKeyframeEffect')
