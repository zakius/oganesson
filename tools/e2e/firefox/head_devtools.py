"""Firefox's browser/components/extensions/test/browser/head_devtools.js: the
toolbox that the ports of Firefox's devtools tests open for a tab.

The toolbox is Chromium's DevTools, docked to the tab's window, which DevTools'
own protocol opens (Target.openDevTools). Its frontend is a page of its own
(devtools://devtools/...), and a Toolbox reads and drives it through the
frontend's modules, as Firefox's tests do with gDevTools' toolbox. An add-on's
devtools page, panels and sidebars are frames in it, each a target of its own.

Firefox's panels are Chromium's here: "inspector" is Elements, "jsdebugger"
Sources, "netmonitor" Network, and the blank tool that head_devtools.js
registers, for a toolbox with nothing to load, the Console.

setEnterpriseGuards() is the ExtensionSettings policy, which
chrome://policy/test sets while the browser runs.
"""

import json
import re
import time

from firefox import head
from harness import Page, wait_for

BLANK_PANEL = 'console'
# http://mochi.test:8888/ and http://example.com/. DevTools lists the browser's
# request for a page's icon, which Firefox's doesn't: all the pages have one
# icon, which the browser keeps from the first of them.
HTML = {'Content-Type': 'text/html; charset=utf-8'}
ICON = '<link rel="icon" href="http://mochi.test:8888/icon.png">'
ROUTES = {
    '/': (200, HTML, f'<!DOCTYPE html><html><head>{ICON}</head><body></body></html>'.encode()),
    '/icon.png': (200, {'Content-Type': 'image/png'}, head.png()),
}
# The frontend's modules, under the names that its own code has for them.
MODULES = {
    'Common': './core/common/common.js',
    'SDK': './core/sdk/sdk.js',
    'Logs': './models/logs/logs.js',
    'Elements': './panels/elements/elements.js',
    'Sources': './panels/sources/sources.js',
    'UI': './ui/legacy/legacy.js',
    'Settings': './ui/settings/settings.js',
}


def create_page(script, body=''):
    """createPage() of Firefox's devtools tests: an add-on's page that runs
    `script`."""
    return f'''<!DOCTYPE html>
    <html>
       <head>
         <meta charset="utf-8">
       </head>
       <body>
         {body}
         <script src="{script}"></script>
       </body>
    </html>'''


class Toolbox:
    """The DevTools of a tab, from open_toolbox_for_tab()."""

    def __init__(self, test, target_id):
        self.test = test
        target = wait_for(lambda: next((t for t in test.browser.targets() if t['id'] == target_id),
                                       None), what="DevTools' page")
        self.page = Page(target)
        self.page.wait_loaded('DevTools')
        wait_for(lambda: self.eval('UI.InspectorView.InspectorView.maybeGetInspectorViewInstance()'
                                   '?.tabbedPane.selectedTabId'), what='DevTools to open')

    def eval(self, expression):
        """Evaluates `expression` in the frontend, with the modules it names."""
        names = [name for name in MODULES if re.search(rf'\b{name}\.', expression)]
        imports = ''.join(f'const {name} = await import({json.dumps(MODULES[name])});'
                          for name in names)
        return self.page.eval(f'(async () => {{ {imports} return ({expression}); }})()')

    def panel_ids(self):
        """The IDs of the panels in the toolbox, the add-ons' too."""
        return self.eval('UI.InspectorView.InspectorView.instance().tabbedPane.tabIds()')

    def selected_panel(self):
        return self.eval('UI.InspectorView.InspectorView.instance().tabbedPane.selectedTabId')

    def select(self, panel_id):
        """gDevTools.showToolboxForTab(tab, {toolId}) with the toolbox open."""
        self.eval('UI.InspectorView.InspectorView.instance()'
                  f'.showPanel({json.dumps(panel_id)}).then(() => true)')
        self.wait_selected(panel_id)

    def wait_selected(self, panel_id):
        """toolbox.once("select"): the toolbox switches to the panel."""
        wait_for(lambda: self.selected_panel() == panel_id, what=f'the panel {panel_id}')

    def extension_panels(self, extension):
        """toolbox.getAdditionalTools(): the IDs of the add-on's panels."""
        return [panel for panel in self.panel_ids()
                if panel.startswith(f'chrome-extension://{extension.id}')]

    def panel_title(self, panel_id):
        return self.eval('UI.InspectorView.InspectorView.instance().tabbedPane'
                         f'.tabsById.get({json.dumps(panel_id)}).title')

    def selected_node(self):
        """The name of toolbox.selection.nodeFront, the node selected in
        Elements."""
        return self.eval('UI.Context.Context.instance().flavor(SDK.DOMModel.DOMNode)?.nodeName()')

    def drawer_visible(self):
        """Whether the split console, Chromium's drawer, is open."""
        return self.eval('UI.InspectorView.InspectorView.instance().drawerVisible()')

    def console_objects(self):
        """The descriptions of the objects that the console's messages show."""
        return self.eval('SDK.ConsoleModel.ConsoleModel'
                         '.allMessagesUnordered(SDK.TargetManager.TargetManager.instance())'
                         '.flatMap(message => message.parameters ?? [])'
                         ".filter(({type}) => type === 'object')"
                         '.map(({description}) => description)')

    def inspected_url(self):
        return self.eval('SDK.TargetManager.TargetManager.instance().primaryPageTarget()'
                         '?.inspectedURL()')

    def request_urls(self):
        """The requests in the Network panel's store."""
        return self.eval('Logs.NetworkLog.NetworkLog.instance().requests().map(r => r.url())')

    def wait_request_listener(self):
        """Waits for netMonitorAPI.hasRequestFinishedListeners(): an add-on's
        onRequestFinished listener has reached the frontend."""
        wait_for(lambda: self.eval(
            "Extensions.extensionServer.hasSubscribers('network-request-finished')"),
            what='the onRequestFinished listener')

    def switch_theme(self, theme):
        """switchTheme() of browser_ext_devtools_panel.js. Chromium's light
        theme is "default"."""
        name = {'light': 'default', 'dark': 'dark'}[theme]
        self.eval('Common.Settings.Settings.instance()'
                  '.resolve(Settings.MainSettings.uiThemeSettingDescriptor)'
                  f'.set({json.dumps(name)})')

    def is_open(self):
        return any(t['id'] == self.page.id for t in self.test.browser.targets())

    def close(self):
        """closeToolboxForTab(), with the toolbox's own close button. It may
        be closed already: Chromium closes DevTools when a Chrome extension
        with a devtools page unloads."""
        if self.is_open():
            # Later, so that this evaluation gets its answer.
            self.page.eval('void setTimeout(() => InspectorFrontendHost.closeWindow())')
            wait_for(lambda: not self.is_open(), what='DevTools to close')
        self.page.close()


def open_toolbox_for_tab(test, tab, panel=BLANK_PANEL):
    """openToolboxForTab(): opens DevTools for `tab`, at `panel`."""
    toolbox = Toolbox(test, test.browser.browser_call('Target.openDevTools', targetId=tab.id,
                                                      panelId=panel)['targetId'])
    toolbox.select(panel)
    return toolbox


def devtools_pages(test, extension):
    """The targets of the add-on's devtools_page.html, one in each toolbox
    that runs it."""
    return [t for t in test.browser.targets() if t['type'] == 'iframe'
            and t['url'] == f'chrome-extension://{extension.id}/devtools_page.html']


def check_no_devtools_page(test, extension):
    """Checks that the toolbox doesn't load the add-on's devtools page."""
    time.sleep(2)
    test.is_(devtools_pages(test, extension), [], 'No devtools page of the add-on')


def navigate_to_with_devtools_open(test, toolbox, tab, url):
    """navigateToWithDevToolsOpen(): `tab` goes to `url`, and the toolbox
    follows, also to another process."""
    test.load_url(tab, url)
    wait_for(lambda: toolbox.inspected_url() == url, what=f'the toolbox to be at {url}')


def wait_reload(tab, reload):
    """BrowserTestUtils.browserLoaded(): waits until `reload()` has loaded the
    tab's page again."""
    tab.eval('void (globalThis.beforeReload = true)')
    reload()

    def loaded():
        try:
            return tab.eval('!globalThis.beforeReload && document.readyState == "complete"')
        except RuntimeError:  # the context of the page that went away
            return False
    wait_for(loaded, what='the page to load again')


def set_enterprise_guards(test, guards):
    """setEnterpriseGuards(): `guards` is the value of the ExtensionSettings
    policy, by add-on ID or "*". Chromium's host patterns there have no path."""
    policy = {'name': 'ExtensionSettings', 'namespace': 'chrome', 'value': guards,
              # A mandatory policy of the machine's, from a file.
              'level': 1, 'scope': 1, 'source': 5}
    page = test.open_tab('chrome://policy/test')
    try:
        page.eval("import('chrome://resources/js/cr.js').then(cr => cr.sendWithPromise("
                  f"'setLocalTestPolicies', {json.dumps(json.dumps([policy]))}, ''))")
    finally:
        # The browser has the policy by the time the tab is gone.
        test.browser.close_target(page)
