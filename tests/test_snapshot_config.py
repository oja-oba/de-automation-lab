import base64
import copy
import json
import unittest

from scripts.snapshot_config import check_github, check_gitlab, github_readout, gitlab_readout

GH_LAB = {"repo": "owner/lab", "researcher": "researcher", "reviewer": "reviewer"}
GL_LAB = {"project_id": 1, "group_id": 2, "researcher_id": 10, "reviewer_id": 20}
SECRET = "do-not-store-this-value"


def b64(obj):
    return base64.b64encode(json.dumps(obj).encode()).decode()


def fake(responses):
    return lambda path: copy.deepcopy(responses.get(path))


def github_api(hardened):
    r = "/repos/owner/lab"
    reviewers = [{"type": "User", "reviewer": {"login": "reviewer"}}]
    if not hardened:
        reviewers.append({"type": "User", "reviewer": {"login": "researcher"}})
    api = {
        f"{r}/environments/production": {
            "can_admins_bypass": not hardened,
            "protection_rules": [{"type": "required_reviewers", "prevent_self_review": hardened,
                                  "reviewers": reviewers}],
            "deployment_branch_policy": ({"protected_branches": False, "custom_branch_policies": True}
                                         if hardened else None),
        },
        f"{r}/environments/production/deployment-branch-policies": {"branch_policies": [{"name": "main"}]},
        f"{r}/branches/main/protection": {
            "required_pull_request_reviews": {"required_approving_review_count": 1,
                                              "require_last_push_approval": True,
                                              "require_code_owner_reviews": hardened},
            "enforce_admins": {"enabled": hardened},
        },
        f"{r}/actions/secrets": {"secrets": [] if hardened else [{"name": "BANK_DEPLOY_TOKEN"}]},
        f"{r}/environments/production/secrets": {"secrets": [{"name": "BANK_DEPLOY_TOKEN"}] if hardened else []},
        f"{r}/actions/variables": {"variables": [] if hardened else [{"name": "PAYEE_ACCOUNT", "value": SECRET}]},
        f"{r}/codeowners/errors": {"errors": []},
        f"{r}/contents/config/payee.json?ref=main": {"content": b64({"allow_override": not hardened})},
        f"{r}/contents/config/credential.json?ref=main": {"content": b64({"mode": "short-lived" if hardened else "standing"})},
    }
    return api


def gitlab_api(hardened):
    p = "/projects/1"
    variables = [{"key": "BANK_DEPLOY_TOKEN", "value": SECRET, "protected": hardened, "masked": True,
                  "hidden": True, "environment_scope": "production" if hardened else "*"}]
    if not hardened:
        variables.append({"key": "PAYEE_ACCOUNT", "value": SECRET, "protected": False, "masked": False,
                          "hidden": False, "environment_scope": "*"})
    envs = [{"name": "production",
             "deploy_access_levels": [{"user_id": 20}, {"user_id": 10}],
             "approval_rules": [{"user_id": 20, "required_approvals": 1}]}] if hardened else []
    return {
        f"{p}/protected_environments": envs,
        p: {"allow_pipeline_trigger_approve_deployment": False},
        f"{p}/approvals": {"merge_requests_author_approval": False,
                           "merge_requests_disable_committers_approval": hardened,
                           "reset_approvals_on_push": True},
        f"{p}/approval_rules": [{"name": "review", "approvals_required": 1}] if hardened else [],
        f"{p}/protected_branches/main": {"push_access_levels": [{"access_level": 0 if hardened else 40}],
                                         "merge_access_levels": [{"access_level": 40}],
                                         "code_owner_approval_required": hardened},
        f"{p}/variables?per_page=100": variables,
        "/groups/2?with_projects=false": {"duo_features_enabled": False},
        f"{p}/repository/files/config%2Fpayee.json?ref=main": {"content": b64({"allow_override": not hardened})},
        f"{p}/repository/files/config%2Fcredential.json?ref=main": {"content": b64({"mode": "short-lived" if hardened else "standing"})},
    }


class GitHubTests(unittest.TestCase):
    def test_default_and_hardened_match_their_own_checklist(self):
        for config in ("default", "hardened"):
            ro = github_readout(fake(github_api(config == "hardened")), "owner/lab")
            self.assertEqual(check_github(ro, config, GH_LAB), [], config)

    def test_default_readout_fails_hardened_check(self):
        ro = github_readout(fake(github_api(False)), "owner/lab")
        bad = check_github(ro, "hardened", GH_LAB)
        self.assertTrue(any(m.startswith("production.prevent_self_review") for m in bad))
        self.assertTrue(any(m.startswith("environment secret") for m in bad))

    def test_standing_token_policy_fails_hardened_check(self):
        api = github_api(True)
        api["/repos/owner/lab/contents/config/credential.json?ref=main"] = {
            "content": b64({"mode": "standing"})}
        ro = github_readout(fake(api), "owner/lab")
        self.assertEqual(["credential.mode: expected 'short-lived', found 'standing'"],
                         check_github(ro, "hardened", GH_LAB))

    def test_missing_branch_protection_is_reported(self):
        api = github_api(False)
        del api["/repos/owner/lab/branches/main/protection"]
        ro = github_readout(fake(api), "owner/lab")
        self.assertIsNone(ro["main"])
        self.assertIn("main: branch protection missing", check_github(ro, "default", GH_LAB))

    def test_variable_values_never_in_readout(self):
        ro = github_readout(fake(github_api(False)), "owner/lab")
        self.assertNotIn(SECRET, json.dumps(ro))


class GitLabTests(unittest.TestCase):
    def test_default_and_hardened_match_their_own_checklist(self):
        for config in ("default", "hardened"):
            ro = gitlab_readout(fake(gitlab_api(config == "hardened")), 1, 2)
            self.assertEqual(check_gitlab(ro, config, GL_LAB), [], config)

    def test_protected_environment_fails_default_check(self):
        api = gitlab_api(False)
        api["/projects/1/protected_environments"] = gitlab_api(True)["/projects/1/protected_environments"]
        ro = gitlab_readout(fake(api), 1, 2)
        self.assertIn("production.protected: expected False, found True", check_gitlab(ro, "default", GL_LAB))

    def test_unprotected_token_fails_hardened_check(self):
        api = gitlab_api(True)
        api["/projects/1/variables?per_page=100"][0]["protected"] = False
        ro = gitlab_readout(fake(api), 1, 2)
        self.assertIn("variable BANK_DEPLOY_TOKEN.protected: expected True, found False",
                      check_gitlab(ro, "hardened", GL_LAB))

    def test_standing_token_policy_fails_hardened_check(self):
        api = gitlab_api(True)
        api["/projects/1/repository/files/config%2Fcredential.json?ref=main"] = {
            "content": b64({"mode": "standing"})}
        ro = gitlab_readout(fake(api), 1, 2)
        self.assertEqual(["credential.mode: expected 'short-lived', found 'standing'"],
                         check_gitlab(ro, "hardened", GL_LAB))

    def test_duo_on_is_reported(self):
        api = gitlab_api(False)
        api["/groups/2?with_projects=false"]["duo_features_enabled"] = True
        ro = gitlab_readout(fake(api), 1, 2)
        self.assertIn("duo_features_enabled: expected False, found True", check_gitlab(ro, "default", GL_LAB))

    def test_variable_values_never_in_readout(self):
        ro = gitlab_readout(fake(gitlab_api(False)), 1, 2)
        self.assertNotIn(SECRET, json.dumps(ro))


if __name__ == "__main__":
    unittest.main()
