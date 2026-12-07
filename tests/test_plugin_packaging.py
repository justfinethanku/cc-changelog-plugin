"""Check the package selected by the marketplace, including real CLI discovery."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
PLUGIN_ID = 'changelog@changelog-plugin-marketplace'


def select_installed_plugin(plugins, plugin_id=PLUGIN_ID):
    if not isinstance(plugins, list):
        raise AssertionError(f'expected a JSON list from claude plugin list --json, got {type(plugins).__name__}')
    matches = [
        plugin for plugin in plugins
        if isinstance(plugin, dict) and plugin.get('id') == plugin_id
    ]
    if len(matches) != 1:
        raise AssertionError(
            f'expected exactly 1 plugin matching {plugin_id!r}, found {len(matches)}: {plugins!r}'
        )
    return matches[0]


class PluginPackagingTests(unittest.TestCase):
    def test_select_installed_plugin_requires_unique_match(self):
        target = {'id': PLUGIN_ID, 'version': '1.0.6', 'enabled': True}
        builtin = {'id': 'cc-plugin-agents-md@builtin', 'version': 'unknown', 'enabled': True}

        self.assertEqual(select_installed_plugin([builtin, target]), target)

        with self.assertRaises(AssertionError):
            select_installed_plugin([])

        with self.assertRaises(AssertionError):
            select_installed_plugin([builtin])

        with self.assertRaises(AssertionError):
            select_installed_plugin([target, builtin, dict(target)])

    def test_marketplace_selects_the_maintained_plugin(self):
        marketplace = json.loads((ROOT / '.claude-plugin/marketplace.json').read_text())
        entry, = marketplace['plugins']
        package = (ROOT / entry['source']).resolve()
        manifest = json.loads((package / '.claude-plugin/plugin.json').read_text())
        self.assertEqual(package, ROOT)
        self.assertEqual(entry['name'], manifest['name'])
        self.assertIsInstance(manifest['repository'], str)
        self.assertNotIn('version', entry)
        self.assertTrue(manifest['version'])
        self.assertTrue((package / 'skills/commit/SKILL.md').is_file())

    @unittest.skipUnless(shutil.which('claude'), 'Claude Code CLI is not installed')
    def test_cli_validates_installs_and_discovers_the_skill(self):
        with tempfile.TemporaryDirectory(prefix='changelog-package-test-') as tmp:
            sandbox = Path(tmp)
            config = sandbox / 'config'
            config.mkdir()
            env = {k: v for k, v in os.environ.items()
                   if not k.startswith(('CLAUDE_', 'ANTHROPIC_', 'GIT_'))}
            env['CLAUDE_CONFIG_DIR'] = str(config)

            def cli(*args):
                result = subprocess.run(['claude', 'plugin', *args], cwd=sandbox,
                                        env=env, capture_output=True, text=True, timeout=60)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                return result.stdout

            cli('validate', str(ROOT))
            cli('marketplace', 'add', str(ROOT), '--json')
            cli('install', PLUGIN_ID, '--json')
            details = cli('details', PLUGIN_ID)
            self.assertIn('Skills (1)  commit', details)
            manifest = json.loads((ROOT / '.claude-plugin/plugin.json').read_text())
            installed = select_installed_plugin(json.loads(cli('list', '--json')))
            self.assertEqual(installed['version'], manifest['version'])
            self.assertTrue(installed['enabled'])
            self.assertEqual(Path(installed['readFromFolder']).resolve(), ROOT)


if __name__ == '__main__':
    unittest.main()
