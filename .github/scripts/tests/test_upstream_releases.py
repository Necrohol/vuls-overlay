import importlib.util
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "update-upstream-releases.py"
SPEC = importlib.util.spec_from_file_location("update_upstream_releases", SCRIPT)
update_upstream_releases = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(update_upstream_releases)


class UpstreamReleaseTests(unittest.TestCase):
    def test_parse_go_sum_deduplicates_and_omits_hashes(self):
        contents = (
            "github.com/example/module v1.2.3 h1:checksum\n"
            "github.com/example/module v1.2.3/go.mod h1:checksum\n"
            "github.com/example/module v1.2.3 h1:checksum\n"
        )
        self.assertEqual(
            update_upstream_releases.parse_go_sum(contents),
            [
                "github.com/example/module v1.2.3",
                "github.com/example/module v1.2.3/go.mod",
            ],
        )

    def test_parse_go_sum_rejects_malformed_rows(self):
        with self.assertRaises(ValueError):
            update_upstream_releases.parse_go_sum("not-a-valid-row")

    def test_replace_ego_sum_updates_only_the_dependency_block(self):
        template = 'EGO_SUM=(\n\t"old/module v1.0.0"\n)\n\ngo-module_set_globals\n'
        updated = update_upstream_releases.replace_ego_sum(
            template, ["new/module v2.0.0", "new/module v2.0.0/go.mod"]
        )
        self.assertIn('"new/module v2.0.0"', updated)
        self.assertNotIn("old/module", updated)
        self.assertIn("go-module_set_globals", updated)

    def test_distfile_for_escapes_module_case_and_slashes(self):
        self.assertEqual(
            update_upstream_releases.distfile_for("github.com/BurntSushi/toml v0.3.0"),
            (
                "github.com%2F!burnt!sushi%2Ftoml%2F@v%2Fv0.3.0.zip",
                "github.com/!burnt!sushi/toml/@v/v0.3.0.zip",
            ),
        )


if __name__ == "__main__":
    unittest.main()
