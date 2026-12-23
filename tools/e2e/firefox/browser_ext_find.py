"""Port of Firefox's
browser/components/extensions/test/browser/browser_ext_find.js.

The add-ons' code and file_find_frames.html are Firefox's, as they are.
http://example.com/ is a local server. What is highlighted is read from the
page's CSS.highlights, where Firefox's test reads Gecko's find selection, and
about:home is the new tab page. Left out: testFindAccessRestrictions, which
restricts example.org with a pref of Firefox's; FirefoxFindTest in
test_firefox_add_ons.py has a restricted frame of another kind."""

from extension_test_utils import JS, FirefoxTest
from firefox import head

DIR = '/browser/browser/components/extensions/test/browser'
URL = f'http://example.com{DIR}/file_find_frames.html'
HTML = '''<!DOCTYPE html>
<html><meta charset="utf-8">
<body>

<p>Bánana 0</p>
<iframe src="data:text/html,<p>baNana 2</p>
                            <iframe src='data:text/html,banaNaland 4' height='50' width='100%'></iframe>
                            <iframe src='data:text/html,bananAland 5' height='50' width='100%'></iframe>
                            <p>banAna 3</p>" height="250" width="100%"></iframe>
<p>bAnana 1</p>
<p><b>fru</b>it<i><b>ca</b>ke</i></p>
<p>ang<div>elf</div>ood</p>
<p>This is an example of an example in the same node.</p>
<p>This <span>is an example</span> of <span>an example</span> of ranges in separate nodes.</p>
<iframe src="data:text/html,<p>example within a frame.</p>
  <iframe src='data:text/html,example within a sub-frame' height='50' width='100%'></iframe>" height="250" width="100%">
</iframe>
</body>
</html>
'''.encode()
MANIFEST = {'permissions': ['find', 'tabs']}

FIND = JS('''async function background() {
    function awaitLoad(tabId, url) {
      return new Promise(resolve => {
        browser.tabs.onUpdated.addListener(
          function listener(tabId_, changed, tab) {
            if (
              tabId == tabId_ &&
              changed.status == "complete" &&
              tab.url == url
            ) {
              browser.tabs.onUpdated.removeListener(listener);
              resolve();
            }
          }
        );
      });
    }

    let url =
      "http://example.com/browser/browser/components/extensions/test/browser/file_find_frames.html";
    let tab = await browser.tabs.update({ url });
    await awaitLoad(tab.id, url);

    let data = await browser.find.find("banana", { includeRangeData: true });
    let rangeData = data.rangeData;

    browser.test.log("Test that `data.count` is the expected value.");
    browser.test.assertEq(
      6,
      data.count,
      "The value returned from `data.count`"
    );

    browser.test.log("Test that `rangeData` has the proper number of values.");
    browser.test.assertEq(
      6,
      rangeData.length,
      "The number of values held in `rangeData`"
    );

    browser.test.log(
      "Test that the text found in the top window and nested frames corresponds to the proper position."
    );
    let terms = ["Bánana", "bAnana", "baNana", "banAna", "banaNa", "bananA"];
    for (let i = 0; i < terms.length; i++) {
      browser.test.assertEq(
        terms[i],
        rangeData[i].text,
        `The text at range position ${i}:`
      );
    }

    browser.test.log("Test that case sensitive match works properly.");
    data = await browser.find.find("baNana", {
      caseSensitive: true,
      includeRangeData: true,
    });
    browser.test.assertEq(1, data.count, "The number of matches found:");
    browser.test.assertEq("baNana", data.rangeData[0].text, "The text found:");

    browser.test.log("Test that diacritic sensitive match works properly.");
    data = await browser.find.find("bánana", {
      matchDiacritics: true,
      includeRangeData: true,
    });
    browser.test.assertEq(1, data.count, "The number of matches found:");
    browser.test.assertEq("Bánana", data.rangeData[0].text, "The text found:");

    browser.test.log("Test that case insensitive match works properly.");
    data = await browser.find.find("banana", { caseSensitive: false });
    browser.test.assertEq(6, data.count, "The number of matches found:");

    browser.test.log("Test that entire word match works properly.");
    data = await browser.find.find("banana", { entireWord: true });
    browser.test.assertEq(
      4,
      data.count,
      'The number of matches found, should skip 2 matches, "banaNaland" and "bananAland":'
    );

    let expectedRangeData = [
      {
        framePos: 0,
        text: "example",
        startTextNodePos: 16,
        startOffset: 11,
        endTextNodePos: 16,
        endOffset: 18,
      },
      {
        framePos: 0,
        text: "example",
        startTextNodePos: 16,
        startOffset: 25,
        endTextNodePos: 16,
        endOffset: 32,
      },
      {
        framePos: 0,
        text: "example",
        startTextNodePos: 19,
        startOffset: 6,
        endTextNodePos: 19,
        endOffset: 13,
      },
      {
        framePos: 0,
        text: "example",
        startTextNodePos: 21,
        startOffset: 3,
        endTextNodePos: 21,
        endOffset: 10,
      },
      {
        framePos: 1,
        text: "example",
        startTextNodePos: 0,
        startOffset: 0,
        endTextNodePos: 0,
        endOffset: 7,
      },
      {
        framePos: 2,
        text: "example",
        startTextNodePos: 0,
        startOffset: 0,
        endTextNodePos: 0,
        endOffset: 7,
      },
    ];

    browser.test.log(
      "Test that word found in the same node, different nodes and different frames returns the correct rangeData results."
    );
    data = await browser.find.find("example", { includeRangeData: true });
    for (let i = 0; i < data.rangeData.length; i++) {
      for (let name in data.rangeData[i]) {
        browser.test.assertEq(
          expectedRangeData[i][name],
          data.rangeData[i][name],
          `rangeData[${i}].${name}:`
        );
      }
    }

    browser.test.log(
      "Test that `rangeData` is not returned if `includeRangeData` is false."
    );
    data = await browser.find.find("banana", {
      caseSensitive: false,
      includeRangeData: false,
    });
    browser.test.assertEq(
      false,
      !!data.rangeData,
      "The boolean cast value of `rangeData`:"
    );

    browser.test.log(
      "Test that `rectData` is not returned if `includeRectData` is false."
    );
    data = await browser.find.find("banana", {
      caseSensitive: false,
      includeRectData: false,
    });
    browser.test.assertEq(
      false,
      !!data.rectData,
      "The boolean cast value of `rectData`:"
    );

    browser.test.log(
      "Test that text spanning multiple inline elements is found."
    );
    data = await browser.find.find("fruitcake");
    browser.test.assertEq(1, data.count, "The number of matches found:");

    browser.test.log(
      "Test that text spanning multiple block elements is not found."
    );
    data = await browser.find.find("angelfood");
    browser.test.assertEq(0, data.count, "The number of matches found:");

    browser.test.log(
      "Test that `highlightResults` returns proper status code."
    );
    await browser.find.find("banana");

    await browser.test.assertRejects(
      browser.find.highlightResults({ rangeIndex: 6 }),
      /index supplied was out of range/,
      "rejected Promise should pass the expected error"
    );

    data = await browser.find.find("xyz");
    await browser.test.assertRejects(
      browser.find.highlightResults({ rangeIndex: 0 }),
      /no search results to highlight/,
      "rejected Promise should pass the expected error"
    );

    // Test highlightResults without any arguments, especially `rangeIndex`.
    data = await browser.find.find("example");
    browser.test.assertEq(6, data.count, "The number of matches found:");
    await browser.find.highlightResults();

    await browser.find.removeHighlighting();

    data = await browser.find.find("banana", { includeRectData: true });
    await browser.find.highlightResults({ rangeIndex: 5 });

    browser.test.sendMessage("test:find:WebExtensionFinished", data.rectData);
  }''')

REMOVE_HIGHLIGHTING = JS('''async function background() {
    function awaitLoad(tabId, url) {
      return new Promise(resolve => {
        browser.tabs.onUpdated.addListener(
          function listener(tabId_, changed, tab) {
            if (
              tabId == tabId_ &&
              changed.status == "complete" &&
              tab.url == url
            ) {
              browser.tabs.onUpdated.removeListener(listener);
              resolve();
            }
          }
        );
      });
    }

    let url =
      "http://example.com/browser/browser/components/extensions/test/browser/file_find_frames.html";
    let tab = await browser.tabs.update({ url });
    await awaitLoad(tab.id, url);

    let data = await browser.find.find("banana", { includeRangeData: true });

    browser.test.log("Test that `data.count` is the expected value.");
    browser.test.assertEq(
      6,
      data.count,
      "The value returned from `data.count`"
    );

    await browser.find.highlightResults({ rangeIndex: 5 });

    browser.find.removeHighlighting();

    browser.test.sendMessage("test:find:WebExtensionFinished");
  }''')

ABOUT_FIND = JS('''async function background() {
    await browser.test.assertRejects(
      browser.find.find("banana"),
      /Unable to search:/,
      "Should not be able to search about tabs"
    );

    browser.test.sendMessage("done");
  }''')

INCOGNITO_FIND = JS('''async function background() {
    await browser.test.assertRejects(
      browser.find.find("banana"),
      /Unable to search:/,
      "Should not be able to search private window"
    );
    await browser.test.assertRejects(
      browser.find.highlightResults(),
      /Unable to search:/,
      "Should not be able to highlight in private window"
    );
    await browser.test.assertRejects(
      browser.find.removeHighlighting(),
      /Invalid tab ID:/,
      "Should not be able to remove highlight in private window"
    );

    browser.test.sendMessage("done");
  }''')

INCOGNITO_FIND_ALLOWED = JS('''async function background() {
    await browser.find.find("banana");
    await browser.find.highlightResults({ rangeIndex: 0 });
    await browser.find.removeHighlighting();

    browser.test.sendMessage("done");
  }''')


# What is highlighted in a document, and where.
HIGHLIGHTED = """(() => {
  const range = [...(CSS.highlights.get('firefox-add-on-find') || [])][0];
  if (!range) return {text: ''};
  const {top, left} = range.getBoundingClientRect();
  return {text: range.toString(), top, left};
})()"""
# Where one of a document's frames starts in it.
FRAME_OFFSET = """(() => {
  const frame = document.querySelectorAll('iframe')[%d];
  const {top, left} = frame.getBoundingClientRect();
  return {top: top + frame.clientTop, left: left + frame.clientLeft};
})()"""


class FindTest(FirefoxTest):
    hosts = ('example.com',)
    routes = {
        f'{DIR}/file_find_frames.html': (200, {'Content-Type': 'text/html; charset=utf-8'}, HTML),
        '/': (200, {'Content-Type': 'text/html'}, b'<title>mochitest index /</title>'),
    }

    def eval_in(self, page, frame_id, expression):
        world = page.call('Page.createIsolatedWorld', frameId=frame_id)
        result = page.call('Runtime.evaluate', expression=expression, returnByValue=True,
                           contextId=world['executionContextId'])
        return result['result']['value']

    def highlighted(self, page):
        """What is highlighted in the second frame of the page's first frame, and where on
        the page."""
        tree = page.call('Page.getFrameTree')['frameTree']
        frame = tree['childFrames'][0]
        subframe = frame['childFrames'][1]
        result = self.eval_in(page, subframe['frame']['id'], HIGHLIGHTED)
        if result['text']:
            for offset in (self.eval_in(page, frame['frame']['id'], FRAME_OFFSET % 1),
                           page.eval(FRAME_OFFSET % 0), page.eval('({top: scrollY, left: scrollX})')):
                result['top'] += offset['top']
                result['left'] += offset['left']
        return result

    def test_01_find(self):
        page = self.open_tab('about:blank')
        extension = self.load_extension(manifest=MANIFEST, background=FIND)
        extension.startup()
        rect_data = extension.await_message('test:find:WebExtensionFinished')
        rect = rect_data[5]['rectsAndTexts']['rectList'][0]
        extension.unload()

        result = self.highlighted(page)
        self.is_(result['text'], 'bananA', 'Test that text was highlighted properly.')
        # Read after the scroll to the match, which moves the frames' own documents.
        self.assertAlmostEqual(result['left'], rect['left'], delta=1)
        self.browser.close_target(page)

    def test_02_remove_highlighting(self):
        page = self.open_tab('about:blank')
        extension = self.load_extension(manifest=MANIFEST, background=REMOVE_HIGHLIGHTING)
        extension.startup()
        extension.await_message('test:find:WebExtensionFinished')
        extension.unload()
        self.is_(self.highlighted(page)['text'], '', 'Test that highlight was cleared properly.')
        self.browser.close_target(page)

    def test_03_about_find(self):
        page = self.open_tab('chrome://newtab/')
        extension = self.load_extension(manifest=MANIFEST, background=ABOUT_FIND)
        extension.startup()
        extension.await_message('done')
        extension.unload()
        self.browser.close_target(page)

    def test_04_incognito_find(self):
        page = head.open_private_window(self)
        self.load_url(page, 'http://example.com/')
        extension = self.load_extension(manifest=MANIFEST, background=INCOGNITO_FIND)
        extension.startup()
        extension.await_message('done')
        extension.unload()
        head.close_window(self, head.window_of(self, page))

    def test_05_incognito_find_allowed(self):
        page = head.open_private_window(self)
        self.load_url(page, URL)
        extension = self.load_extension(manifest=MANIFEST, background=INCOGNITO_FIND_ALLOWED,
                                        incognito_override='spanning')
        extension.startup()
        extension.await_message('done')
        extension.unload()
        head.close_window(self, head.window_of(self, page))
