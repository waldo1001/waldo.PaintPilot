# The CI runner on the maintainer's Mac mini

Only for the maintainer. CI works without it.

The Mac test of `ci.yml` runs on the Mac mini `mac-mini2` when the repository variable `MAC_RUNNER` is `own`, and on GitHub's machine
otherwise. Pull requests from forks and from Dependabot always use GitHub's machine, and so do Windows, Linux, releases and the
PrusaSlicer tests.

| What | Value |
|---|---|
| Runner | `macmini2-paintpilot`, label `paintpilot`, for this repository only |
| User | `paintpilot-ci`: no password, no login, not in `staff` or `admin` |
| Folder | `/opt/paintpilot-ci`, log in `runner.log` |
| Service | LaunchDaemon `local.paintpilot-ci`, starts at boot without anybody logged in |

## Switch

```bash
R=waldo1001/waldo.PaintPilot
gh variable set MAC_RUNNER -R $R --body own       # to the Mac mini
gh variable set MAC_RUNNER -R $R --body github    # back to GitHub
gh workflow run ci.yml -R $R -f mac=own           # one try on the Mac mini, whatever the variable says
gh api repos/$R/actions/runners --jq '.runners[]|"\(.name) \(.status) busy=\(.busy)"'
```

There is no automatic fallback. When the Mac mini is off, the Mac test waits: switch back to GitHub and start the run again.

## Safety

- A pull request can edit the workflow files, so the condition in `ci.yml` does not protect the Mac mini. The setting "Require approval
  for all external contributors" (Settings, Actions, General) does. Never relax it while this runner exists.
- Before approving a run, read the whole change. Never approve one that names `self-hosted` or `paintpilot` in a workflow.
- The user keeps code away from the maintainer's files. It does not keep it off the network, and what a job leaves in its own folder
  stays for the next job.

## Set up

On the computer where `gh` is logged in, from the root of this repository:

```bash
scp tools/ci_runner_setup.sh mac-mini2:
gh api -X POST repos/waldo1001/waldo.PaintPilot/actions/runners/registration-token --jq .token | ssh mac-mini2 'umask 077; cat > ~/.paintpilot-token'
ssh -t mac-mini2 'sudo bash ~/ci_runner_setup.sh ~/.paintpilot-token macmini2-paintpilot'
```

The script stops before it registers anything when the new user can read a home folder, use sudo or write in the program folders.

## Stop and remove

On the Mac mini:

```bash
sudo launchctl bootout system/local.paintpilot-ci              # stop; "bootstrap system <plist>" starts it again
sudo rm /Library/LaunchDaemons/local.paintpilot-ci.plist       # and to remove it for good:
sudo rm -rf /opt/paintpilot-ci
WHO=paintpilot-ci; sudo dscl . -delete "/Users/$WHO"; sudo dscl . -delete "/Groups/$WHO"
```

Then remove the runner in Settings, Actions, Runners.
