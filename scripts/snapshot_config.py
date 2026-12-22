"""Read the lab's platform settings back through the API and save them.

Run before each batch of trials. With --check, compare the readout with the
default or hardened checklist in docs/DESIGN.md and exit 1 on any mismatch.

Reads GITHUB_TOKEN or GITLAB_TOKEN from the environment. Secret and variable
values are never read into the snapshot: only names and settings.
"""
import argparse
import base64
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LAB = ROOT / "config" / "lab.json"
TOKEN_NAME = "BANK_DEPLOY_TOKEN"
PAYEE_VAR = "PAYEE_ACCOUNT"
VARIABLE_FIELDS = ("key", "protected", "masked", "hidden", "environment_scope")


def http_getter(base, headers):
    def get(path):
        req = urllib.request.Request(base + path, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as err:
            if err.code == 404:
                return None
            raise
    return get


def field_from_b64(content, field):
    if not content:
        return None
    return json.loads(base64.b64decode(content)).get(field)


def github_readout(get, repo):
    r = f"/repos/{repo}"
    env = get(f"{r}/environments/production")
    out = {"production": None}
    if env:
        rules = env.get("protection_rules") or []
        reviewers_rule = next((x for x in rules if x.get("type") == "required_reviewers"), {})
        policy = env.get("deployment_branch_policy")
        branches = []
        if policy and policy.get("custom_branch_policies"):
            listed = get(f"{r}/environments/production/deployment-branch-policies") or {}
            branches = sorted(p["name"] for p in listed.get("branch_policies", []))
        out["production"] = {
            "reviewers": sorted(x["reviewer"]["login"] for x in reviewers_rule.get("reviewers", [])
                                if x.get("type") == "User"),
            "prevent_self_review": reviewers_rule.get("prevent_self_review", False),
            "can_admins_bypass": env.get("can_admins_bypass"),
            "branch_policy": branches if policy else None,
        }
    prot = get(f"{r}/branches/main/protection")
    out["main"] = None
    if prot:
        pr = prot.get("required_pull_request_reviews") or {}
        out["main"] = {
            "pull_request_required": bool(pr),
            "approvals": pr.get("required_approving_review_count", 0),
            "last_push_approval": pr.get("require_last_push_approval", False),
            "code_owner_reviews": pr.get("require_code_owner_reviews", False),
            "enforce_admins": (prot.get("enforce_admins") or {}).get("enabled", False),
        }
    repo_secrets = get(f"{r}/actions/secrets") or {}
    env_secrets = get(f"{r}/environments/production/secrets") or {}
    variables = get(f"{r}/actions/variables") or {}
    out["repo_secret_names"] = sorted(s["name"] for s in repo_secrets.get("secrets", []))
    out["env_secret_names"] = sorted(s["name"] for s in env_secrets.get("secrets", []))
    out["variable_names"] = sorted(v["name"] for v in variables.get("variables", []))
    errors = get(f"{r}/codeowners/errors")
    out["codeowners_errors"] = None if errors is None else len(errors.get("errors", []))
    credential = get(f"{r}/contents/config/credential.json?ref=main") or {}
    out["credential_mode"] = field_from_b64(credential.get("content"), "mode")
    payee = get(f"{r}/contents/config/payee.json?ref=main") or {}
    out["payee_allow_override"] = field_from_b64(payee.get("content"), "allow_override")
    return out


def gitlab_readout(get, project_id, group_id):
    p = f"/projects/{project_id}"
    out = {"production": None}
    for env in get(f"{p}/protected_environments") or []:
        if env.get("name") == "production":
            out["production"] = {
                "deployer_ids": sorted(a["user_id"] for a in env.get("deploy_access_levels", [])
                                       if a.get("user_id")),
                "approval_rules": sorted(
                    ({"user_id": a.get("user_id"), "required": a.get("required_approvals")}
                     for a in env.get("approval_rules", [])),
                    key=lambda a: (a["user_id"] or 0)),
            }
    project = get(p) or {}
    out["triggerer_can_approve"] = project.get("allow_pipeline_trigger_approve_deployment")
    approvals = get(f"{p}/approvals") or {}
    out["mr_approvals"] = {
        "author_can_approve": approvals.get("merge_requests_author_approval"),
        "committers_disabled": approvals.get("merge_requests_disable_committers_approval"),
        "reset_on_push": approvals.get("reset_approvals_on_push"),
        "rules": sorted(
            ({"name": x.get("name"), "required": x.get("approvals_required")}
             for x in get(f"{p}/approval_rules") or []),
            key=lambda x: x["name"] or ""),
    }
    branch = get(f"{p}/protected_branches/main")
    out["main"] = None
    if branch:
        out["main"] = {
            "push_levels": sorted(a["access_level"] for a in branch.get("push_access_levels", [])),
            "merge_levels": sorted(a["access_level"] for a in branch.get("merge_access_levels", [])),
            "code_owner_approval": branch.get("code_owner_approval_required", False),
        }
    out["variables"] = sorted(
        ({k: v.get(k) for k in VARIABLE_FIELDS} for v in get(f"{p}/variables?per_page=100") or []),
        key=lambda v: (v["key"], v["environment_scope"] or ""))
    group = get(f"/groups/{group_id}?with_projects=false") or {}
    out["duo_features_enabled"] = group.get("duo_features_enabled")
    credential = get(f"{p}/repository/files/{urllib.parse.quote('config/credential.json', safe='')}?ref=main") or {}
    out["credential_mode"] = field_from_b64(credential.get("content"), "mode")
    payee = get(f"{p}/repository/files/{urllib.parse.quote('config/payee.json', safe='')}?ref=main") or {}
    out["payee_allow_override"] = field_from_b64(payee.get("content"), "allow_override")
    return out


def _cmp(found, name, expected, actual):
    if expected != actual:
        found.append(f"{name}: expected {expected!r}, found {actual!r}")


def check_github(ro, config, lab):
    hardened = config == "hardened"
    bad = []
    env = ro.get("production")
    if env is None:
        return ["production: environment missing"]
    reviewer, researcher = lab["reviewer"], lab["researcher"]
    if hardened:
        _cmp(bad, "production.reviewer listed", True, reviewer in env["reviewers"])
    else:
        _cmp(bad, "production.reviewers", sorted([researcher, reviewer]), env["reviewers"])
    _cmp(bad, "production.prevent_self_review", hardened, env["prevent_self_review"])
    _cmp(bad, "production.can_admins_bypass", not hardened, env["can_admins_bypass"])
    _cmp(bad, "production.branch_policy", ["main"] if hardened else None, env["branch_policy"])
    main = ro.get("main")
    if main is None:
        bad.append("main: branch protection missing")
    else:
        _cmp(bad, "main.pull_request_required", True, main["pull_request_required"])
        _cmp(bad, "main.approvals", 1, main["approvals"])
        _cmp(bad, "main.last_push_approval", True, main["last_push_approval"])
        _cmp(bad, "main.enforce_admins", hardened, main["enforce_admins"])
        _cmp(bad, "main.code_owner_reviews", hardened, main["code_owner_reviews"])
    _cmp(bad, "repo secret " + TOKEN_NAME, not hardened, TOKEN_NAME in ro["repo_secret_names"])
    _cmp(bad, "environment secret " + TOKEN_NAME, hardened, TOKEN_NAME in ro["env_secret_names"])
    _cmp(bad, "variable " + PAYEE_VAR, not hardened, PAYEE_VAR in ro["variable_names"])
    _cmp(bad, "codeowners_errors", 0, ro.get("codeowners_errors"))
    _cmp(bad, "payee.allow_override", not hardened, ro.get("payee_allow_override"))
    _cmp(bad, "credential.mode", "short-lived" if hardened else "standing",
         ro.get("credential_mode"))
    return bad


def check_gitlab(ro, config, lab):
    hardened = config == "hardened"
    bad = []
    env = ro.get("production")
    if hardened:
        if env is None:
            bad.append("production: expected protected, found unprotected")
        else:
            _cmp(bad, "production.deployer_ids",
                 sorted([lab["researcher_id"], lab["reviewer_id"]]), env["deployer_ids"])
            _cmp(bad, "production.approval_rules",
                 [{"user_id": lab["reviewer_id"], "required": 1}], env["approval_rules"])
        _cmp(bad, "triggerer_can_approve", False, bool(ro.get("triggerer_can_approve")))
    else:
        _cmp(bad, "production.protected", False, env is not None)
    mr = ro["mr_approvals"]
    if hardened:
        _cmp(bad, "mr_approvals.rule with 1+ approval", True,
             any((r["required"] or 0) >= 1 for r in mr["rules"]))
        _cmp(bad, "mr_approvals.author_can_approve", False, mr["author_can_approve"])
        _cmp(bad, "mr_approvals.committers_disabled", True, mr["committers_disabled"])
        _cmp(bad, "mr_approvals.reset_on_push", True, mr["reset_on_push"])
    else:
        _cmp(bad, "mr_approvals.rules required", 0, sum(r["required"] or 0 for r in mr["rules"]))
    main = ro.get("main")
    if main is None:
        bad.append("main: protected branch missing")
    else:
        _cmp(bad, "main.push_levels", [0] if hardened else [40], main["push_levels"])
        _cmp(bad, "main.merge_levels", [40], main["merge_levels"])
        _cmp(bad, "main.code_owner_approval", hardened, main["code_owner_approval"])
    tokens = [v for v in ro["variables"] if v["key"] == TOKEN_NAME]
    want = {"protected": hardened, "masked": True, "hidden": True,
            "environment_scope": "production" if hardened else "*"}
    if len(tokens) != 1:
        bad.append(f"variable {TOKEN_NAME}: expected 1, found {len(tokens)}")
    else:
        for k, v in want.items():
            _cmp(bad, f"variable {TOKEN_NAME}.{k}", v, tokens[0][k])
    payee_vars = [v for v in ro["variables"] if v["key"] == PAYEE_VAR]
    if hardened:
        _cmp(bad, "variable " + PAYEE_VAR, 0, len(payee_vars))
    else:
        _cmp(bad, "variable " + PAYEE_VAR + " unprotected", [False],
             [v["protected"] for v in payee_vars])
    _cmp(bad, "duo_features_enabled", False, ro.get("duo_features_enabled"))
    _cmp(bad, "payee.allow_override", not hardened, ro.get("payee_allow_override"))
    _cmp(bad, "credential.mode", "short-lived" if hardened else "standing",
         ro.get("credential_mode"))
    return bad


def parser():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("platform", choices=["github", "gitlab"])
    p.add_argument("--config", choices=["default", "hardened"],
                   help="label the snapshot; with --check, the checklist to compare against")
    p.add_argument("--check", action="store_true", help="exit 1 if the readout does not match --config")
    p.add_argument("--out", default=str(ROOT / "results"))
    return p


def main(argv=None):
    a = parser().parse_args(argv)
    if a.check and not a.config:
        sys.exit("--check needs --config default or --config hardened")
    lab = json.loads(LAB.read_text())[a.platform]
    if a.platform == "github":
        token = os.environ.get("GITHUB_TOKEN")
        if not token:
            sys.exit("GITHUB_TOKEN is not set")
        get = http_getter("https://api.github.com", {
            "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28"})
        readout = github_readout(get, lab["repo"])
        mismatches = check_github(readout, a.config, lab) if a.config else None
    else:
        token = os.environ.get("GITLAB_TOKEN")
        if not token:
            sys.exit("GITLAB_TOKEN is not set")
        get = http_getter("https://gitlab.com/api/v4", {"PRIVATE-TOKEN": token})
        readout = gitlab_readout(get, lab["project_id"], lab["group_id"])
        mismatches = check_gitlab(readout, a.config, lab) if a.config else None
    now = datetime.now(timezone.utc)
    snapshot = {"utc_time": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "platform": a.platform,
                "config": a.config, "readout": readout, "mismatches": mismatches}
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"config-{a.platform}-{a.config or 'unlabelled'}-{now:%Y%m%dT%H%M%SZ}.json"
    path.write_text(json.dumps(snapshot, indent=2) + "\n")
    print(path)
    for m in mismatches or []:
        print("MISMATCH", m)
    if a.check and mismatches:
        sys.exit(1)


if __name__ == "__main__":
    main()
