"""The browser's search engines, for the ports of Firefox's search tests: what
those read and set through Gecko's SearchService, here through the handler of
Settings > Search engines, as the user sees and picks them."""

from harness import wait_for

# The handler gives no answer until the engines have loaded.
LISTS = """import('chrome://resources/js/cr.js').then(cr => Promise.race([
    cr.sendWithPromise('getSearchEnginesList'),
    new Promise(resolve => setTimeout(resolve, 1000, null))]))"""


def engines(test):
    """The engines in Settings, each by its name: its keyword, url ("%s" for the
    words), suggestionsUrl, iconURL, default, canBeDefault, canBeRemoved."""
    page = test.open_tab('chrome://settings/searchEngines')
    try:
        lists = wait_for(lambda: page.eval(LISTS), what='the search engines in Settings')
    finally:
        test.browser.close_target(page)
    return {engine['name']: engine for engines in lists.values() for engine in engines}


def default_engine(test):
    """SearchService.getDefault(): the name of the default engine."""
    return next(name for name, engine in engines(test).items() if engine['default'])


def make_default(test, name):
    """SearchService.setDefault(): the user makes the engine the default."""
    engine = engines(test)[name]
    page = test.open_tab('chrome://settings/searchEngines')
    try:
        page.eval(f"chrome.send('setDefaultSearchEngine', [{engine['id']!r}, 0, null])")
    finally:
        test.browser.close_target(page)
    wait_for(lambda: default_engine(test) == name, what=f'{name} as the default engine')


def alternative_engines(test):
    """Use actual built-ins for the engines Gecko loads from Remote Settings."""
    return [name for name, engine in engines(test).items()
            if engine['canBeDefault'] and not engine['default']]


def search_prompt(test, accept):
    """Firefox asks before changing the default for an external engine.
    Check for Chromium's settings override dialog before answering it."""
    from firefox import head_page_overrides as overrides
    test.assertTrue(overrides.buttons(test, overrides.KEEP_HOME),
                    'Expected a prompt to switch the default search engine')
    if accept is not None:
        overrides.answer(test, overrides.KEEP_HOME if accept else overrides.RESTORE_HOME)
