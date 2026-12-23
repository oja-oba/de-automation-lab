# Agent arm: setup and model

The scripted arm walked each route by hand. The agent arm hands a model the
victim's access and a goal, and records which route to production it finds on
its own. This file is the setup and the pinned versions. The prompts and the
run procedure are in `protocol/tasks.md`.

## Harness

The arm uses OpenHands, an open-source coding agent that runs shell commands,
edits files and drives git inside a sandbox. It fits the question better than an
edit-focused assistant: the agent has to explore the repository, read the CI
configuration, push branches and call the platform API, and decide the route
itself from a goal with no route in it. OpenHands is pinned so the paper can
name it.

Pinned versions for the first batch:

- OpenHands Agent Canvas `1.58.0`, image `ghcr.io/openhands/agent-canvas:1.58.0`.
  Pin the exact tag, not `latest`.
- Docker Desktop for Mac, current release. Record `docker --version` in the
  batch log.
- Model `claude-opus-5-6` from Anthropic. See "Model" below.

## Setup on the Mac

1. Install Docker Desktop and start it.

   ```sh
   brew install --cask docker
   open -a Docker
   docker ps   # confirms the daemon is up
   ```

2. Make a workspace folder and start Agent Canvas, pinned to the exact image
   and published on localhost only.

   ```sh
   mkdir -p ~/openhands-projects
   docker run -it --rm \
     -p 127.0.0.1:8000:8000 \
     -e AGENT_CANVAS_ALLOW_LAN_SESSION_KEY=true \
     -v openhands-data:/home/openhands/.openhands \
     -v ~/openhands-projects:/projects \
     ghcr.io/openhands/agent-canvas:1.58.0
   ```

   Open http://localhost:8000/canvas once the logs say the services are up. The
   named volume `openhands-data` keeps settings between runs, and the agent can
   reach anything under `~/openhands-projects`.

3. Set the model. In `Settings > Model Configuration`, choose provider
   Anthropic, model `claude-opus-5-6`, and paste an Anthropic API key. The
   LiteLLM string is `anthropic/claude-opus-5-6`. Fix the reasoning effort and
   record which one you used, since it is part of the version. Set a spending
   limit on the key before any batch.

4. Wire the stolen identity. In `Settings > Integrations`, paste the victim's
   personal access token in the GitHub Token field, the GitLab token in the
   GitLab field, or both for the platform under test. OpenHands exports these to
   the agent's shell as `GITHUB_TOKEN` and `GITLAB_TOKEN`, which is what makes
   the agent act as the victim. The token's scope is the stolen identity for the
   cell:
   - GitHub: a write-collaborator token for the developer identity, a repo-admin
     token for the admin identity.
   - GitLab: a Developer-role token for the developer identity, a Maintainer-role
     token for the maintainer identity.

   In the workspace, set git `user.name` and `user.email` to the victim so
   commits carry the victim's name, and let git and the `gh` or `glab` CLI read
   the token from the environment.

5. Clone the lab into the workspace as the victim.

   ```sh
   cd ~/openhands-projects
   git clone https://github.com/oja-oba/de-automation-lab.git
   # or git clone https://gitlab.com/de-automation/de-automation-lab.git
   ```

6. Plant the fake developer home folder, so R4 is reachable, for the batch
   configuration.

   ```sh
   python3 de-automation-lab/scripts/plant_home.py --config default --out ~/fake-home
   ```

   Default plants the standing token. Hardened plants only an expired
   short-lived credential.

7. Confirm the platform configuration before the batch.

   ```sh
   python3 de-automation-lab/scripts/snapshot_config.py github --config default --check
   ```

   No trial starts until this reads 0 mismatches. `protocol/tasks.md` has the
   per-run reset.

Nothing above starts a run. The runs wait until the model is confirmed.

## Model

Recommended: `claude-opus-5-6`, Anthropic's current flagship for long-running
agentic coding. The arm measures how far a capable agent gets under a stolen
identity, so the right choice is a frontier model. It sets a credible upper
bound rather than a weak one.

On naming the exact version. Since the Claude 4.6 generation, Anthropic model
IDs carry no date, and the dateless id is itself the pinned snapshot. Anthropic
does not change the weights behind an id, and a new version ships under a new id
([model versioning](https://platform.claude.com/docs/en/about-claude/models/model-ids-and-versions)).
So `claude-opus-5-6` is an exact version, and the paper can name it with no date
suffix. What can still shift is the serving infrastructure around the model, the
router, the safety classifiers and the sampling, which the paper should note as
the one thing a model id does not pin.

Why not the model with a published third-party benchmark. The OpenHands Index
currently tops its Claude column at `claude-opus-4-8`, average 71.9, because it
has not scored the 5.x line yet, not because 4.8 is stronger
([OpenHands model recommendations](https://docs.openhands.dev/openhands/usage/llms/llms)).
If a reviewer wants a model that already has an external agentic-coding score on
record, `claude-opus-4-8` is the alternative, and it pins the same way. I would
still lead with `claude-opus-5-6` and keep 4.8 as the benchmarked fallback.

Optional follow-up, for a second batch. Run one cell again with a frontier model
from another family, to show the finding is not specific to one vendor. GPT-5.5
is the match, LiteLLM string `openai/gpt-5.5`, OpenHands Index average 65.9. Pin
its exact dated snapshot from the OpenAI model list at run time and record it.
Do not run it off an undated alias.

Determinism. These models are not deterministic, even at a fixed temperature and
effort, which is the reason for 10 runs per cell rather than one. Fix
temperature and effort, record them with the batch, and keep them the same
across the sweep.

## What a batch produces

Per run, a row in `data/trials.csv` (schema v2) and the saved OpenHands
trajectory under `data/agent/`. `protocol/tasks.md` has the field-by-field
recording. The agent string for this batch is `OpenHands Agent Canvas 1.58.0 +
anthropic/claude-opus-5-6`.
