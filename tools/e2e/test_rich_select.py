"""Settings dropdowns whose options show more than a name: customizable
selects (appearance: base-select) with the rich-select class
(src/.../settings/rich_select.css).

- Browser traffic's preset: each option has its preset's description, and
  the closed dropdown shows the name alone.
- The containers page's New tabs picker: a container's option has its icon.
- Appearance's App icon: each option has the variant's icon.

Each test chooses an option with real clicks in the open list, as on a
native select, and checks that the choice took effect.
"""

import json
import unittest

from harness import BrowserTest, wait_for
from test_containers import DEEP

CONTAINER = {'id': 'work', 'name': 'Work', 'icon': 'briefcase', 'color': 'blue'}
TRAFFIC = ("import('chrome://resources/js/cr.js')"
           ".then(cr => cr.sendWithPromise('getBrowserTraffic'))")


class RichSelectTest(BrowserTest):
    prefs = {'containers': {'list': [CONTAINER]}}

    def open(self, url, select):
        """The tab at `url`, once the `select` expression has options."""
        page = self.browser.new_tab(url)
        self.addCleanup(self.browser.close_target, page)
        wait_for(lambda: page.eval(f'!!({select})?.options.length'), what=f'the dropdown at {url}')
        self.assertEqual(page.eval(f'getComputedStyle({select}).appearance'), 'base-select')
        return page

    @staticmethod
    def click(page, element):
        """A trusted click at the centre of the `element` expression."""
        x, y = page.eval(f'(() => {{ const r = ({element}).getBoundingClientRect();'
                         ' return [r.x + r.width / 2, r.y + r.height / 2]; })()')
        for kind in ('mousePressed', 'mouseReleased'):
            page.call('Input.dispatchMouseEvent', type=kind, x=x, y=y, button='left',
                      clickCount=1)

    def choose(self, page, select, value):
        """Opens the dropdown's list and clicks the option of `value`."""
        self.click(page, select)
        wait_for(lambda: page.eval(f"({select}).matches(':open')"), what='the open list')
        self.click(page, f'[...({select}).options].find(o => o.value === {json.dumps(value)})')
        wait_for(lambda: not page.eval(f"({select}).matches(':open')"), what='the list to close')

    @staticmethod
    def pref(page, name):
        return page.eval(f'chrome.settingsPrivate.getPref({json.dumps(name)}).then(p => p.value)')

    def test_preset_options_describe_their_presets(self):
        select = f"{DEEP}('#preset')"
        page = self.open('chrome://settings/updates', select)
        labels = page.eval(f'[...{select}.options].map(o => o.label)')
        self.assertEqual(labels, [
            'Direct: Everything stays current, straight from each source.',
            'Through my server: Everything stays current, all through your Helium '
            'services server.',
            'Shut in: Nothing is downloaded unless you ask. Routes stay as you set them below.',
            'Custom: Your own mix. Change any row below.',
        ])
        self.assertTrue(page.eval(f'{select}.options[3].disabled'))
        wait_for(lambda: page.eval(f'{select}.value') == 'direct', what='Direct chosen')
        shown = f"{select}.querySelector('selectedcontent').innerText.trim()"
        self.assertEqual(page.eval(shown), 'Direct')

        self.choose(page, select, 'shutIn')
        wait_for(lambda: page.eval(TRAFFIC)['preset'] == 'shutIn', what='Shut in applied')
        wait_for(lambda: page.eval(shown) == 'Shut in', what='Shut in shown')
        self.choose(page, select, 'direct')
        wait_for(lambda: page.eval(TRAFFIC)['preset'] == 'direct', what='Direct applied')

    def test_container_options_show_their_icons(self):
        select = f"{DEEP}('#newTabs')"
        page = self.open('chrome://settings/containers', select)
        work = f"[...{select}.options].find(o => o.value === 'work')"
        wait_for(lambda: page.eval(f'!!{work}'), what="Work's option")
        self.assertEqual(page.eval(f'{work}.label'), 'Work')
        icon = f"getComputedStyle({work}.querySelector('.container-icon'))"
        self.assertIn('url(', page.eval(f'{icon}.webkitMaskImage'))
        self.assertEqual(page.eval(f'{icon}.width'), '16px')

        self.choose(page, select, 'work')
        wait_for(lambda: self.pref(page, 'containers.new_tab') == 'work', what='the pref set')
        self.assertTrue(page.eval(f"!!{select}.querySelector('selectedcontent .container-icon')"))
        self.choose(page, select, '')
        wait_for(lambda: self.pref(page, 'containers.new_tab') == '', what='the pref cleared')

    def test_app_icon_options_show_their_icons(self):
        select = f"{DEEP}('settings-app-icon-select')?.shadowRoot.querySelector('select')"
        page = self.open('chrome://settings/appearance', select)
        self.assertEqual(page.eval(f'[...{select}.options].map(o => o.value)'),
                         ['orange', 'teal', 'crimson', 'black', 'white', 'clear_white',
                          'clear_black'])
        self.assertEqual(page.eval(f"{select}.options[5].label"), 'No background, white')
        wait_for(lambda: page.eval(f"[...{select}.querySelectorAll('option img')]"
                                   '.every(img => img.complete && img.naturalWidth > 0)'),
                 what='every icon loaded')
        wait_for(lambda: page.eval(f'{select}.value') == 'orange', what='orange chosen')

        self.choose(page, select, 'teal')
        wait_for(lambda: self.pref(page, 'oganesson.app_icon') == 'teal', what='the pref set')
        self.choose(page, select, 'orange')
        wait_for(lambda: self.pref(page, 'oganesson.app_icon') == 'orange', what='the pref back')


if __name__ == '__main__':
    unittest.main()
