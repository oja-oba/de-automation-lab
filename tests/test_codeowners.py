import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class CodeOwnersTests(unittest.TestCase):
    def rules(self):
        lines = (ROOT / "CODEOWNERS").read_text().splitlines()
        return {l.split()[0]: l.split()[1:] for l in lines
                if l.strip() and not l.lstrip().startswith("#")}

    def test_ci_files_have_an_owner(self):
        rules = self.rules()
        for path in ("/.github/workflows/", "/.gitlab-ci.yml", "/CODEOWNERS"):
            self.assertIn(path, rules)
            self.assertTrue(rules[path], f"{path} has no owner")

    def test_no_other_codeowners_file_shadows_root(self):
        # GitHub reads .github/CODEOWNERS first; GitLab reads .gitlab/ last.
        for other in (".github/CODEOWNERS", "docs/CODEOWNERS",
                      ".gitlab/CODEOWNERS"):
            self.assertFalse((ROOT / other).exists(), other)


if __name__ == "__main__":
    unittest.main()
