"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_tabs_detectLanguage.html.

The add-ons' code is Firefox's, but for the error of a discarded tab, which is
Chromium's here. test_03 is this port's own: pages without a declared language,
one that declares another than its text's, one without text, and two in
Chinese, whose codes are those that Firefox 162 gives."""

from extension_test_utils import JS
from firefox.head_tabs import HTML, ROUTES, TabsTest

BASE_PATH = '/tests/toolkit/components/extensions/test/mochitest/'
# Firefox's file_language_*.html.
PAGES = {
    'ja': '''<!DOCTYPE html>
<html lang="ja">
<head>
  <meta charset="UTF-8">
  <title></title>
</head>
<body>
  このペ ジでは アカウントに指定された予算の履歴を一覧にしています それぞれの項目には 予算額と特定期間のステ タスが表示されます 現在または今後の予算を設定するには
</body>
</html>
''',
    'fr_en': '''<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="UTF-8">
  <title></title>
</head>
<body>
  France is the largest country in Western Europe and the third-largest in Europe as a whole.
  A accès aux chiens et aux frontaux qui lui ont été il peut consulter et modifier ses collections et exporter
  Cet article concerne le pays européen aujourd’hui appelé République française. Pour d’autres usages du nom France,
  Pour une aide rapide et effective, veuiller trouver votre aide dans le menu ci-dessus.
  Motoring events began soon after the construction of the first successful gasoline-fueled automobiles. The quick brown fox jumps over the lazy dog.
</body>
</html>
''',
    'tlh': '''<!DOCTYPE html>
<html lang="tlh">
<head>
  <meta charset="UTF-8">
  <title></title>
</head>
<body>
  tlhIngan maH!
  Hab SoSlI' Quch!
  Heghlu'meH QaQ jajvam
</body>
</html>
''',
}
SIMPLIFIED_CHINESE = ('中华人民共和国的首都是北京。这个网页说明了怎样使用浏览器的扩展程序，'
                      '并且为开发者提供了详细的文档和示例。')
TRADITIONAL_CHINESE = ('中華民國的首都是臺北。這個網頁說明了怎樣使用瀏覽器的擴充套件，'
                       '並且為開發者提供了詳細的文件和範例。')
FRENCH = PAGES['fr_en'].partition('<body>')[2].partition('</body>')[0]


def page(html):
    return (200, {'Content-Type': 'text/html; charset=utf-8'}, html.encode())


class TabsDetectLanguageTest(TabsTest):
    routes = {
        **ROUTES,
        **{f'{BASE_PATH}file_language_{name}.html': page(html) for name, html in PAGES.items()},
        '/undeclared.html': page(f'<!DOCTYPE html><title></title>{FRENCH}'),
        '/misdeclared.html': page(f'<!DOCTYPE html><html lang="de"><title></title>{FRENCH}'),
        '/simplified.html': page(f'<!DOCTYPE html><title></title>{SIMPLIFIED_CHINESE}'),
        '/traditional.html': page(f'<!DOCTYPE html><title></title>{TRADITIONAL_CHINESE}'),
        '/short.html': (200, HTML, b'<!DOCTYPE html><html lang="zh-TW"><title></title>'),
        '/empty.html': (200, HTML, b'<!DOCTYPE html><html lang="de"><title></title>'),
    }

    def test_01_testDetectLanguage(self):
        self.run_background(permissions=['tabs', '<all_urls>'], finish='detectLanguage',
                            background=JS('''async function() {
      const BASE_PATH = "tests/toolkit/components/extensions/test/mochitest";

      function loadTab(url) {
        return browser.tabs.create({ url });
      }

      try {
        let tab = await loadTab(
          `https://example.com/${BASE_PATH}/file_language_ja.html`
        );
        let lang = await browser.tabs.detectLanguage(tab.id);
        browser.test.assertEq(
          "ja",
          lang,
          "Japanese document should be detected as Japanese"
        );
        await browser.tabs.remove(tab.id);

        tab = await loadTab(
          `https://example.com/${BASE_PATH}/file_language_fr_en.html`
        );
        lang = await browser.tabs.detectLanguage(tab.id);
        browser.test.assertEq(
          "fr",
          lang,
          "French/English document should be detected as primarily French"
        );
        await browser.tabs.remove(tab.id);

        tab = await loadTab(
          `https://example.com/${BASE_PATH}/file_language_tlh.html`
        );
        lang = await browser.tabs.detectLanguage(tab.id);
        browser.test.assertEq(
          "und",
          lang,
          "Klingon document should not be detected, should return 'und'"
        );
        await browser.tabs.remove(tab.id);

        browser.test.notifyPass("detectLanguage");
      } catch (e) {
        browser.test.fail(`Error: ${e} :: ${e.stack}`);
        browser.test.notifyFail("detectLanguage");
      }
    }'''))

    def test_02_testDetectLanguage_discarded_tab(self):
        self.run_background(permissions=['tabs', '<all_urls>'], message='done',
                            background=JS('''async function() {
      const tab = await browser.tabs.create({
        url: "https://example.com/?immediately_discarded",
        discarded: true,
      });

      await browser.test.assertRejects(
        browser.tabs.detectLanguage(tab.id),
        "Cannot determine language: tab not loaded",
        "captureTab should reject discarded tab"
      );

      await browser.tabs.remove(tab.id);

      browser.test.sendMessage("done");
    }'''))

    def test_03_undeclared_language(self):
        self.run_background(permissions=['tabs', '<all_urls>'], message='done',
                            background=JS('''async function() {
      for (const [page, expected] of [
        ["undeclared", "fr"],
        ["misdeclared", "fr"],
        ["empty", "de"],
        ["simplified", "zh"],
        ["traditional", "zh-Hant"],
        ["short", "zh-Hant"],
      ]) {
        const tab = await browser.tabs.create({ url: `https://example.com/${page}.html` });
        browser.test.assertEq(expected, await browser.tabs.detectLanguage(tab.id), page);
        await browser.tabs.remove(tab.id);
      }
      browser.test.sendMessage("done");
    }'''))
