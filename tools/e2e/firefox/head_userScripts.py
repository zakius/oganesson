"""What the ports of Firefox's userScripts tests of Manifest V3 share.

In Chromium an add-on has browser.userScripts only after the user turns on
"Allow User Scripts" for it in chrome://extensions. Firefox needs no such
switch: the permission is enough. Here the switch stays, so each port turns it
on before its add-on starts: a first add-on with the same Gecko ID takes the
switch, and the test's add-on then updates it.
"""

import uuid

from firefox.head_contentscript import developer_private
from firefox.head_permissions import EMPTY_PAGE


def allow_user_scripts(test, gecko_id):
    """The user's "Allow User Scripts" for the add-on with `gecko_id`, which
    starts after this and still has to ask for the permission. Returns the
    first add-on."""
    first = test.load_extension(
        manifest={
            'manifest_version': 3,
            'browser_specific_settings': {'gecko': {'id': gecko_id}},
            'optional_permissions': ['userScripts'],
        },
        files=EMPTY_PAGE)
    first.startup()
    developer_private(test, 'updateExtensionConfiguration',
                      {'extensionId': first.id, 'userScriptsAccess': True})
    return first


def grant_user_scripts(test, gecko_id):
    """Firefox's grantUserScriptsPermission(): the add-on with `gecko_id`,
    which starts after this, has the userScripts permission already."""
    first = allow_user_scripts(test, gecko_id)
    page = test.open_tab(f'chrome-extension://{first.id}/empty.html')
    try:
        granted = page.eval("chrome.permissions.request({permissions: ['userScripts']})")
    finally:
        test.browser.close_target(page)
    test.is_(granted, True, 'the add-on has the userScripts permission')


def keep_for_restart(test, extension):
    """The add-on stays in the profile for restart_from_profile(). It isn't
    loaded with --load-extension, which would install it without the user's
    switch."""
    extension.permanent = True
    test.permanent.append(extension.folder)


def restart(test, extension):
    """promiseShutdownManager() and promiseStartupManager(). The add-on's
    event page stays stopped until an event."""
    extension.ready = False
    test.restart_from_profile()


def load_user_scripts_extension(test, manifest, **props):
    """An add-on that asks for the userScripts permission itself, with the
    user's switch on before it starts."""
    gecko_id = '{' + str(uuid.uuid4()) + '}'
    allow_user_scripts(test, gecko_id)
    return test.load_extension(
        manifest={
            'manifest_version': 3,
            'browser_specific_settings': {'gecko': {'id': gecko_id}},
            'optional_permissions': ['userScripts'],
            **manifest,
        },
        **props)
