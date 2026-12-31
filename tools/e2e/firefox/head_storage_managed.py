"""Firefox reads managed data from a native manifest or a third-party
policy. Chromium reads the latter by extension ID and requires a schema."""

from test_firefox_add_ons import gecko_extension_id


def managed_extension(test, gecko_id, data, properties, background=None, script=None):
    test.browser.policies = {'3rdparty': {'extensions': {gecko_extension_id(gecko_id): data}}}
    manifest = {
        'browser_specific_settings': {'gecko': {'id': gecko_id}},
        'permissions': ['storage'],
        'storage': {'managed_schema': 'schema.json'},
    }
    files = {'schema.json': {'type': 'object', 'properties': properties}}
    if script:
        manifest['content_scripts'] = [{'js': ['contentscript.js'], 'matches': ['*://*/*'],
                                       'run_at': 'document_end'}]
        files['contentscript.js'] = script
    extension = test.load_extension(manifest=manifest, files=files, background=background,
                                    use_addon_manager='permanent')
    extension.startup()
    return extension
