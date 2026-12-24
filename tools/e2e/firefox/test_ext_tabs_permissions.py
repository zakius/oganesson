"""Port of Firefox's
toolkit/components/extensions/test/mochitest/test_ext_tabs_permissions.html.

The add-ons' code is Firefox's, as it is. grantActiveTab() is a real click on
the add-on's toolbar button, so the add-on with activeTab has one here. Left
out: the task that Firefox itself skips (changeInfo.url with activeTab)."""

from extension_test_utils import JS
from firefox.head_mochitest import DIR, HTML, MochitestTest

URL1 = f'https://www.example.com{DIR}/file_tabs_permission_page1.html'
URL2 = f'https://example.net{DIR}/file_tabs_permission_page2.html'


HELPER_MANIFEST = {'permissions': ['webNavigation', '<all_urls>']}
HELPER_BACKGROUND = JS('''async function() {
    browser.test.onMessage.addListener(async message => {
      switch (message.subject) {
        case "createTab": {
          const tabLoaded = new Promise(resolve => {
            browser.webNavigation.onCompleted.addListener(function listener(
              details
            ) {
              if (details.url === message.data.url) {
                browser.webNavigation.onCompleted.removeListener(listener);
                resolve();
              }
            });
          });

          const tab = await browser.tabs.create({ url: message.data.url });
          await tabLoaded;
          browser.test.sendMessage("tabCreated", tab.id);
          break;
        }

        case "changeTabURL": {
          const tabLoaded = new Promise(resolve => {
            browser.webNavigation.onCompleted.addListener(function listener(
              details
            ) {
              if (details.url === message.data.url) {
                browser.webNavigation.onCompleted.removeListener(listener);
                resolve();
              }
            });
          });

          await browser.tabs.update(message.data.tabId, {
            url: message.data.url,
          });
          await tabLoaded;
          browser.test.sendMessage("tabURLChanged", message.data.tabId);
          break;
        }

        case "changeTabHashAndTitle": {
          const tabChanged = new Promise(resolve => {
            let hasURLChangeInfo = false,
              hasTitleChangeInfo = false;
            browser.tabs.onUpdated.addListener(function listener(
              tabId,
              changeInfo
            ) {
              if (changeInfo.url?.endsWith(message.data.urlHash)) {
                hasURLChangeInfo = true;
              }
              if (changeInfo.title === message.data.title) {
                hasTitleChangeInfo = true;
              }
              if (hasURLChangeInfo && hasTitleChangeInfo) {
                browser.tabs.onUpdated.removeListener(listener);
                resolve();
              }
            });
          });

          await browser.tabs.executeScript(message.data.tabId, {
            code: `
              document.location.hash = ${JSON.stringify(message.data.urlHash)};
              document.title = ${JSON.stringify(message.data.title)};
            `,
          });
          await tabChanged;
          browser.test.sendMessage("tabHashAndTitleChanged");
          break;
        }

        case "removeTab": {
          await browser.tabs.remove(message.data.tabId);
          browser.test.sendMessage("tabRemoved");
          break;
        }

        default:
          browser.test.fail(`Received unexpected message: ${message}`);
      }
    });
  }''')


class TabsPermissionsTest(MochitestTest):
    https_hosts = ('www.example.com', 'example.net')
    hosts = ('mochi.test',)
    routes = {
        f'{DIR}/file_tabs_permission_page1.html':
            (200, HTML, b'<!DOCTYPE html><title>The Title</title>'),
        f'{DIR}/file_tabs_permission_page2.html':
            (200, HTML, b'<!DOCTYPE html><title>Another Title</title>'),
    }

    def create_tab(self, helper, url):
        helper.send_message({'subject': 'createTab', 'data': {'url': url}})
        return helper.await_message('tabCreated')

    def remove_tab(self, helper, tab_id):
        helper.send_message({'subject': 'removeTab', 'data': {'tabId': tab_id}})
        helper.await_message('tabRemoved')

    def query(self, test_cases, permissions):
        """test_query(): the tabs an add-on finds by url or title with these
        permissions."""
        helper = self.load_extension(manifest=HELPER_MANIFEST, background=HELPER_BACKGROUND)
        manifest = {'permissions': permissions}
        if 'activeTab' in permissions:
            manifest['browser_action'] = {}
        extension = self.load_extension(manifest=manifest, background=JS('''async function() {
      // wait for start message
      const [testCases, tabIdFromURL1, tabIdFromURL2] = await new Promise(
        resolve => {
          browser.test.onMessage.addListener(message => resolve(message));
        }
      );

      for (const testCase of testCases) {
        const query = testCase.query;
        const matchingTabs = testCase.matchingTabs;

        let tabQuery = await browser.tabs.query(query);
        // ignore other tabs in the window
        tabQuery = tabQuery.filter(tab => {
          return tab.id === tabIdFromURL1 || tab.id === tabIdFromURL2;
        });

        browser.test.assertEq(matchingTabs, tabQuery.length, `Tabs queried`);
      }
      // send end message
      browser.test.notifyPass("tabs.query");
    }'''))

        helper.startup()
        extension.startup()

        tab_id_from_url1 = self.create_tab(helper, URL1)
        tab_id_from_url2 = self.create_tab(helper, URL2)

        if 'activeTab' in permissions:
            self.click_browser_action(extension, self.browser.page(URL2))

        extension.send_message([test_cases, tab_id_from_url1, tab_id_from_url2])
        extension.await_finish('tabs.query')

        self.remove_tab(helper, tab_id_from_url1)
        self.remove_tab(helper, tab_id_from_url2)

        extension.unload()
        helper.unload()

    def restricted_properties(self, permissions, has_restricted_properties):
        """test_restricted_properties(): url and title in changeInfo and in the
        tab only with the permission for them."""
        helper = self.load_extension(manifest=HELPER_MANIFEST, background=HELPER_BACKGROUND)
        extension = self.load_extension(
            manifest={'permissions': permissions}, background=JS('''async function() {
      // wait for test start signal and data
      const [
        hasRestrictedProperties,
        tabId,
        urlHash,
        title,
      ] = await new Promise(resolve => {
        browser.test.onMessage.addListener(message => {
          resolve(message);
        });
      });

      let hasURLChangeInfo = false,
        hasTitleChangeInfo = false;
      function onUpdateListener(tabId, changeInfo) {
        if (changeInfo.url?.endsWith(urlHash)) {
          hasURLChangeInfo = true;
        }
        if (changeInfo.title === title) {
          hasTitleChangeInfo = true;
        }
      }
      browser.tabs.onUpdated.addListener(onUpdateListener);

      // wait for test evaluation signal and data
      await new Promise(resolve => {
        browser.test.onMessage.addListener(message => {
          if (message === "collectTestResults") {
            resolve(message);
          }
        });
        browser.test.sendMessage("waitingForTabPropertyChanges");
      });

      // check onUpdate changeInfo
      browser.test.assertEq(
        hasRestrictedProperties,
        hasURLChangeInfo,
        `Has changeInfo property "url"`
      );
      browser.test.assertEq(
        hasRestrictedProperties,
        hasTitleChangeInfo,
        `Has changeInfo property "title"`
      );
      // check tab properties
      const tabGet = await browser.tabs.get(tabId);
      browser.test.assertEq(
        hasRestrictedProperties,
        !!tabGet.url?.endsWith(urlHash),
        `Has tab property "url"`
      );
      browser.test.assertEq(
        hasRestrictedProperties,
        tabGet.title === title,
        `Has tab property "title"`
      );
      // send end message
      browser.test.notifyPass("tabs.restricted_properties");
    }'''))
        url_hash = '#ChangedURL'
        title = 'Changed Title'

        helper.startup()
        extension.startup()

        tab_id = self.create_tab(helper, URL1)

        # send test start signal and data
        extension.send_message([has_restricted_properties, tab_id, url_hash, title])
        extension.await_message('waitingForTabPropertyChanges')

        helper.send_message({
            'subject': 'changeTabHashAndTitle',
            'data': {'tabId': tab_id, 'urlHash': url_hash, 'title': title},
        })
        helper.await_message('tabHashAndTitleChanged')

        # send end signal and evaluate results
        extension.send_message('collectTestResults')
        extension.await_finish('tabs.restricted_properties')

        self.remove_tab(helper, tab_id)

        extension.unload()
        helper.unload()

    def on_update_filter(self, test_cases, permissions):
        """test_onUpdateFilter(): the filters of tabs.onUpdated that need a
        permission."""
        helper = self.load_extension(manifest=HELPER_MANIFEST, background=HELPER_BACKGROUND)
        extension = self.load_extension(
            manifest={'permissions': permissions}, background=JS('''async function() {
      let listenerGotCalled = false;
      function onUpdateListener() {
        listenerGotCalled = true;
      }

      browser.test.onMessage.addListener(async message => {
        switch (message.subject) {
          case "setup": {
            browser.tabs.onUpdated.addListener(
              onUpdateListener,
              message.data.filter
            );
            browser.test.sendMessage("done");
            break;
          }

          case "collectTestResults": {
            browser.test.assertEq(
              message.data.expectEvent,
              listenerGotCalled,
              `Update listener called`
            );
            browser.tabs.onUpdated.removeListener(onUpdateListener);
            listenerGotCalled = false;
            browser.test.sendMessage("done");
            break;
          }

          default:
            browser.test.fail(`Received unexpected message: ${message}`);
        }
      });
    }'''))

        helper.startup()
        extension.startup()

        for test_case in test_cases:
            tab_id = self.create_tab(helper, URL1)

            extension.send_message({
                'subject': 'setup',
                'data': {'filter': test_case['filter']},
            })
            extension.await_message('done')

            helper.send_message({
                'subject': 'changeTabURL',
                'data': {'tabId': tab_id, 'url': URL2},
            })
            helper.await_message('tabURLChanged')

            extension.send_message({
                'subject': 'collectTestResults',
                'data': {'expectEvent': test_case['expectEvent']},
            })
            extension.await_message('done')

            self.remove_tab(helper, tab_id)

        extension.unload()
        helper.unload()

    def test_01_query_with_host_permission_url1(self):
        self.query([
            {'query': { 'url': '*://www.example.com/*' }, 'matchingTabs': 1},
            {'query': { 'url': '<all_urls>' }, 'matchingTabs': 1},
            {'query': { 'url': ['*://www.example.com/*', '*://example.net/*'] }, 'matchingTabs': 1},
            {'query': { 'title': 'The Title' }, 'matchingTabs': 1},
            {'query': { 'title': 'Another Title' }, 'matchingTabs': 0},
            {'query': {}, 'matchingTabs': 2},
        ], ['*://www.example.com/*'])

    def test_02_query_with_host_permission_url2(self):
        self.query([
            {'query': { 'url': '*://www.example.com/*' }, 'matchingTabs': 0},
            {'query': { 'url': '<all_urls>' }, 'matchingTabs': 1},
            {'query': { 'url': ['*://www.example.com/*', '*://example.net/*'] }, 'matchingTabs': 1},
            {'query': { 'title': 'The Title' }, 'matchingTabs': 0},
            {'query': { 'title': 'Another Title' }, 'matchingTabs': 1},
            {'query': {}, 'matchingTabs': 2},
        ], ['*://example.net/*'])

    def test_03_query_with_host_permission_all_urls(self):
        self.query([
            {'query': { 'url': '*://www.example.com/*' }, 'matchingTabs': 1},
            {'query': { 'url': '<all_urls>' }, 'matchingTabs': 2},
            {'query': { 'url': ['*://www.example.com/*', '*://example.net/*'] }, 'matchingTabs': 2},
            {'query': { 'title': 'The Title' }, 'matchingTabs': 1},
            {'query': { 'title': 'Another Title' }, 'matchingTabs': 1},
            {'query': {}, 'matchingTabs': 2},
        ], ['<all_urls>'])

    def test_04_query_with_tabs_permission(self):
        self.query([
            {'query': { 'url': '*://www.example.com/*' }, 'matchingTabs': 1},
            {'query': { 'url': '<all_urls>' }, 'matchingTabs': 2},
            {'query': { 'url': ['*://www.example.com/*', '*://example.net/*'] }, 'matchingTabs': 2},
            {'query': { 'title': 'The Title' }, 'matchingTabs': 1},
            {'query': { 'title': 'Another Title' }, 'matchingTabs': 1},
            {'query': {}, 'matchingTabs': 2},
        ], ['tabs'])

    def test_05_query_with_activeTab_permission(self):
        self.query([
            {'query': { 'url': '*://www.example.com/*' }, 'matchingTabs': 0},
            {'query': { 'url': '<all_urls>' }, 'matchingTabs': 1},
            {'query': { 'url': ['*://www.example.com/*', '*://example.net/*'] }, 'matchingTabs': 1},
            {'query': { 'title': 'The Title' }, 'matchingTabs': 0},
            {'query': { 'title': 'Another Title' }, 'matchingTabs': 1},
            {'query': {}, 'matchingTabs': 2},
        ], ['activeTab'])

    def test_06_query_without_permission(self):
        self.query([
            {'query': { 'url': '*://www.example.com/*' }, 'matchingTabs': 0},
            {'query': { 'url': '<all_urls>' }, 'matchingTabs': 0},
            {'query': { 'url': ['*://www.example.com/*', '*://example.net/*'] }, 'matchingTabs': 0},
            {'query': { 'title': 'The Title' }, 'matchingTabs': 0},
            {'query': { 'title': 'Another Title' }, 'matchingTabs': 0},
            {'query': {}, 'matchingTabs': 2},
        ], [])

    def test_07_has_restricted_properties_with_host_permission_url1(self):
        self.restricted_properties(['*://www.example.com/*'], True)

    def test_08_has_restricted_properties_with_host_permission_url2(self):
        self.restricted_properties(['*://example.net/*'], False)

    def test_09_has_restricted_properties_with_host_permission_all_urls(self):
        self.restricted_properties(['<all_urls>'], True)

    def test_10_has_restricted_properties_with_tabs_permission(self):
        self.restricted_properties(['tabs'], True)

    def test_11_has_restricted_properties_without_permission(self):
        self.restricted_properties([], False)

    def test_12_onUpdateFilter_with_host_permission_url3(self):
        self.on_update_filter([
            {'filter': { 'urls': ['*://mozilla.org/*'] }, 'expectEvent': False},
            {'filter': { 'urls': ['<all_urls>'] }, 'expectEvent': False},
            {'filter': { 'urls': ['*://mozilla.org/*', '*://example.net/*'] }, 'expectEvent': False},
            {'filter': { 'properties': ['title'] }, 'expectEvent': False},
            {'filter': {}, 'expectEvent': True},
        ], ['*://mozilla.org/*'])

    def test_13_onUpdateFilter_with_host_permission_url2(self):
        self.on_update_filter([
            {'filter': { 'urls': ['*://mozilla.org/*'] }, 'expectEvent': False},
            {'filter': { 'urls': ['<all_urls>'] }, 'expectEvent': True},
            {'filter': { 'urls': ['*://mozilla.org/*', '*://example.net/*'] }, 'expectEvent': True},
            {'filter': { 'properties': ['title'] }, 'expectEvent': True},
            {'filter': {}, 'expectEvent': True},
        ], ['*://example.net/*'])

    def test_14_onUpdateFilter_with_host_permission_all_urls(self):
        self.on_update_filter([
            {'filter': { 'urls': ['*://mozilla.org/*'] }, 'expectEvent': False},
            {'filter': { 'urls': ['<all_urls>'] }, 'expectEvent': True},
            {'filter': { 'urls': ['*://mozilla.org/*', '*://example.net/*'] }, 'expectEvent': True},
            {'filter': { 'properties': ['title'] }, 'expectEvent': True},
            {'filter': {}, 'expectEvent': True},
        ], ['<all_urls>'])

    def test_15_onUpdateFilter_with_tabs_permission(self):
        self.on_update_filter([
            {'filter': { 'urls': ['*://mozilla.org/*'] }, 'expectEvent': False},
            {'filter': { 'urls': ['<all_urls>'] }, 'expectEvent': True},
            {'filter': { 'urls': ['*://mozilla.org/*', '*://example.net/*'] }, 'expectEvent': True},
            {'filter': { 'properties': ['title'] }, 'expectEvent': True},
            {'filter': {}, 'expectEvent': True},
        ], ['tabs'])
