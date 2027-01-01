"""Managed data for storage.managed, from a third-party policy or from a
native manifest. Chromium reads the policy by extension ID and requires a
schema."""

import json

from test_firefox_add_ons import gecko_extension_id


def managed_extension(test, gecko_id, data, properties, background):
    """An add-on with a policy, which the browser reads at its start."""
    test.browser.policies = {'3rdparty': {'extensions': {gecko_extension_id(gecko_id): data}}}
    manifest = {
        'browser_specific_settings': {'gecko': {'id': gecko_id}},
        'permissions': ['storage'],
        'storage': {'managed_schema': 'schema.json'},
    }
    files = {'schema.json': {'type': 'object', 'properties': properties}}
    extension = test.load_extension(manifest=manifest, files=files, background=background,
                                    use_addon_manager='permanent')
    extension.startup()
    return extension


def write_manifest(test, gecko_id, data):
    """Firefox's native manifest for the add-on, in the user's folder."""
    path = test.browser.home / '.mozilla/managed-storage' / f'{gecko_id}.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({'name': gecko_id, 'description': 'ignored', 'type': 'storage',
                                'data': data}))
    test.addCleanup(path.unlink, missing_ok=True)
