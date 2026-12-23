"""What the ports of Firefox's permissions tests share: the user's answer to
the prompt of permissions.request(), where Firefox's tests turn the prompt off
or answer it in its observer (optionalPermissionsPromptHandler)."""

import json

from harness import wait_for


def visible_buttons(test, text):
    """The prompt's visible button `text`, "Allow" or "Deny", in a list."""
    return [view for view in test.browser.views('MdTextButton', Text=text) if view.visible]


def request(test, extension, done, *args, page=None, accept=True):
    """withHandlingUserInput() around extension.sendMessage(*args): `args`
    reach test.onMessage in the add-on's background, or in its `page`, with a
    user gesture, and the user answers the prompt, if one shows, until the
    add-on sends the message `done`. Returns that message's value, and whether
    a prompt showed."""
    target = page or test.browser.extension_background(extension.id)
    try:
        target.eval(f'void globalThis.__fxtestDeliver({json.dumps(args)})')
    finally:
        if not page:
            target.close()
    prompted = False

    # The prompt ignores clicks for a moment after it shows (Chromium's
    # InputEventActivationProtector), so the button is clicked until then.
    def answered():
        nonlocal prompted
        test.read_reports()
        if any(message and message[0] == done for message in extension.messages):
            return True
        buttons = visible_buttons(test, 'Allow' if accept else 'Deny')
        if buttons:
            prompted = True
            test.browser.click_view(buttons[0])
        return False
    wait_for(answered, interval=0.5, what=f'the message {done!r}')
    return extension.await_message(done), prompted


def restart(test, extension):
    """promiseRestartManager() and awaitBackgroundStarted(): the browser
    restarts with the add-on from its profile, as an installed add-on starts,
    and its background runs again. The browser starts an event page only for
    an event, so the port starts it."""
    extension.ready = False
    test.restart_from_profile()
    if extension.manifest['manifest_version'] == 3:
        extension.wakeup_background()
    test.wait_reports(lambda: extension.ready, 'the background to load again')


# The background that answers "getAll", "contains", "request" and "remove"
# isn't the same in any two of Firefox's tests, so each port has its own; an
# add-on without one gets this page, whose permissions the port reads.
EMPTY_PAGE = {'empty.html': '<!DOCTYPE html><meta charset="utf-8">'}


def contains(test, extension, permissions):
    """extension.hasPermission() and policy.canAccessURI(): the answer of
    permissions.contains() in the add-on's empty.html (EMPTY_PAGE)."""
    page = test.open_tab(f'chrome-extension://{extension.id}/empty.html')
    try:
        return page.eval(f'chrome.permissions.contains({json.dumps(permissions)})')
    finally:
        test.browser.close_target(page)
