"""For the ports about an add-on's home page and new tab page.

Firefox asks about such a page in a doorhanger, with "Keep Changes" and "Manage
Settings". This browser asks in Chromium's dialogs: the first keeps the page, the
other turns the add-on off."""

import time

from firefox import head
from harness import Page, wait_for

# The buttons of the dialog about a new tab page.
KEEP_NEW_TAB = 'Keep it'
CHANGE_NEW_TAB_BACK = 'Change it back'
# And of the one about a home page.
KEEP_HOME = 'Keep changes'
RESTORE_HOME = 'Restore settings'


def location(page):
    return page.eval('location.href', gesture=False)


def promise_new_tab(test):
    """promiseNewTab(): the user opens a new tab (Ctrl+T); its page."""
    before = {target['id'] for target in test.browser.targets()}
    test.browser.key('ctrl+t')
    page = Page(wait_for(lambda: next((target for target in test.browser.targets()
                                       if target['id'] not in before and target['type'] == 'page'),
                                      None), what='the new tab'))
    page.wait_loaded('the new tab')
    return page


def click_home(test, page, ends_with):
    """BrowserCommands.home(): the user clicks the Home button of the newest
    window, whose tab `page` then shows an address that ends with `ends_with`."""
    test.browser.click_view(head.window_view(test, 'HomeButton'))

    def shown():
        try:
            return location(page).endswith(ends_with)
        except (RuntimeError, AssertionError):  # The document that went away.
            return False
    wait_for(shown, what=f'{ends_with} in the tab')


def close_tab(test, page):
    """Closes the tab, unless it went with the add-on that the user turned off."""
    if any(target['id'] == page.id for target in test.browser.targets()):
        test.browser.close_target(page)


def buttons(test, text):
    return [view for view in test.browser.views('MdTextButton', Text=text) if view.visible]


def answer(test, text):
    """The dialog opens, and the user clicks its button `text`. The dialog
    ignores a click in its first moments."""
    test.browser.wait_view('MdTextButton', Text=text)

    def answered():
        shown = buttons(test, text)
        if shown:
            test.browser.click_view(shown[0])
        return not shown
    wait_for(answered, interval=1, what='the dialog to close')


def check_no_dialog(test, text, message):
    """No dialog with the button `text` opens."""
    time.sleep(1)
    test.is_(len(buttons(test, text)), 0, message)


def set_enabled(test, extension, enabled):
    """addon.disable() and addon.enable(), until the add-on has started."""
    extension.ready = False
    extension.set_enabled(enabled)
    if enabled and extension.has_background():
        test.wait_reports(lambda: extension.ready, 'the background to load')


def page_overrides(test):
    """HomePage.get() and AboutNewTab.newTabURL, as another add-on sees them."""
    reader = test.load_extension(
        manifest={'permissions': ['browserSettings']},
        background='''
          (async () => {
            const {homepageOverride, newTabPageOverride} = browser.browserSettings;
            browser.test.sendMessage("pages", [
              (await homepageOverride.get({})).value,
              (await newTabPageOverride.get({})).value,
            ]);
          })();''')
    reader.startup()
    pages = reader.await_message('pages')
    reader.unload()
    return pages
