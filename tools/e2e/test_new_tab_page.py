"""The new tab page (patches/oganesson/ui/ntp-eager-render.patch): its
shortcuts and Customize button, all that Helium's page shows, render in the
page's first pass, and lazy_load.js still loads for the rest of the page.
"""

from harness import BrowserTest, wait_for

APP = "document.querySelector('ntp-app')"


class NewTabPageTest(BrowserTest):
    def test_shortcuts_and_customize_button_render_and_the_rest_loads(self):
        page = self.browser.new_tab('chrome://newtab/')
        wait_for(lambda: page.eval(f"!!{APP}?.shadowRoot?.querySelector('#mostVisited')"
                                   "?.shadowRoot?.querySelector('#addShortcut')"),
                 what='the shortcuts')
        self.assertTrue(page.eval(f"!!{APP}.shadowRoot.querySelector('#customizeButtons')"
                                  ".shadowRoot.querySelector('#customizeButton')"))
        # The theme comes through a listener the app adds once connected, so
        # an exception while it connects leaves the page without it.
        wait_for(lambda: page.eval(f"!!{APP}.theme_"), what='the theme')
        # The app marks the end of its lazy render, which also registers the
        # Customize button's help bubble.
        self.assertEqual(page.eval("document.documentElement.getAttribute('lazy-loaded')"), 'true')
        # lazy_load.js holds the modules element, which nothing else defines.
        wait_for(lambda: page.eval("customElements.get('ntp-modules') !== undefined"),
                 what='lazy_load.js')
