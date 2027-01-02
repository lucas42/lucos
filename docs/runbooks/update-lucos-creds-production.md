# Runbook: changing lucos_creds's own settings, and recovering it when it's down

- [Changing one of lucos_creds's own settings](#changing-one-of-lucos_credss-own-settings): the same as for any other system.
- [If `creds.l42.eu` is down](#if-credsl42eu-is-down-nothing-else-in-the-estate-can-build-or-deploy): also covers a bad release, and a host that's been rebuilt.

---

## Changing one of lucos_creds's own settings

1. Change it in the [creds UI](https://creds.l42.eu/system/lucos_creds/production), or with `ssh -p 2202 creds.l42.eu "lucos_creds/production/KEY=value"`.
2. Deploy lucos_creds. If there's nothing to merge, trigger a pipeline on `main` [in CircleCI](https://app.circleci.com/pipelines/github/lucas42/lucos_creds?branch=main).

That's all. The old version is still running when the deploy fetches the settings, so lucos_creds can supply its own.

**If the change doesn't take effect,** check whether [the CircleCI project](https://app.circleci.com/settings/project/github/lucas42/lucos_creds/environment-variables) has a variable called `LUCOS_DEPLOY_ENV_BASE64`. It should only exist during a recovery. If it's been left there, deploys use it instead of the real settings, so delete it and deploy again.

---

## If creds.l42.eu is down: nothing else in the estate can build or deploy

Every project fetches its credentials from `creds.l42.eu`, for builds as well as deploys. **So fix lucos_creds first, before deploying anything else.** That includes lucos_creds's own builds, so you can't fix it by merging something. You have to go back to a version that's already been built.

Use these steps too if lucos_creds is running but can't supply credentials, for example after a bad release.

### 1. Try restarting it

If avalon is up and the container still exists, this may be all it needs:

```bash
ssh avalon.s.l42.eu "docker restart lucos_creds"
```

A restart keeps its settings. If it works, stop here. If it's the wrong version, or the container has gone, carry on.

### 2. Choose which deploy to rerun

Find the [most recent pipeline on `main`](https://app.circleci.com/pipelines/github/lucas42/lucos_creds?branch=main) which:

- **built and deployed successfully**
- **is from before the bad release,** if that's the problem
- **is from 2026-12-28 02:04 UTC or later.** Older ones would deploy the newest release instead of their own, so you'd get the bad one again. Releases from before 2026-12-20 also can't start properly with only `PORT`, as the UI and configy sync needed SSH keys from the settings.

**If there isn't one, don't use an older pipeline.** There's no tested way to recover from that. The closest is to do by hand what the deploy job does, with v1.3.260 or later:

```bash
# Use a fresh clone: an existing checkout may have a development .env, which would reach production
git clone --branch vX.Y.Z https://github.com/lucas42/lucos_creds.git /tmp/lucos_creds_recovery
cd /tmp/lucos_creds_recovery
DOCKER_HOST=ssh://avalon.s.l42.eu COMPOSE_PROJECT_NAME=lucos_creds PORT=8031 VERSION=X.Y.Z \
  docker compose up -d --no-build --wait
```

`COMPOSE_PROJECT_NAME` matters: without it, lucos_creds would start with new, empty volumes. If this works, skip steps 3 to 5.

CircleCI also deletes old pipelines. On 2027-01-02, the oldest one still there was about 90 days old.

### 3. Tell the deploy not to fetch its settings

In [the CircleCI project's environment variables](https://app.circleci.com/settings/project/github/lucas42/lucos_creds/environment-variables), add:

| Name | Value |
|---|---|
| `LUCOS_DEPLOY_ENV_BASE64` | `UE9SVD04MDMxCg==` |

This isn't secret. It's `PORT=8031` in base64, and `PORT` is the only setting lucos_creds needs in order to start. If lucos_creds's `http_port` in [lucos_configy](https://github.com/lucas42/lucos_configy/blob/main/config/systems.yaml) has changed, work out the new value with `printf 'PORT=8031\n' | base64`, using the new number.

### 4. Rerun only the deploy job

**Don't rerun the whole workflow,** as the build would fail. The API can rerun a single job:

```bash
# TOKEN: a CircleCI personal API token
# WORKFLOW_ID: from the URL of the workflow you chose
curl -H "Circle-Token: TOKEN" "https://circleci.com/api/v2/workflow/WORKFLOW_ID/job"

# DEPLOY_JOB_ID: the "id" of lucos/deploy-avalon in that response
curl -X POST \
  -H "Circle-Token: TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"jobs": ["DEPLOY_JOB_ID"]}' \
  "https://circleci.com/api/v2/workflow/WORKFLOW_ID/rerun"
```

**The workflow may be marked as failed even though the deploy worked.** Sending the event to Loganne fails if Loganne is down, or if lucos_creds doesn't have its data back yet. What matters is that:

- the job's `Deploying version:` line shows the version you wanted. If not, go back to step 2 and choose another pipeline
- the "Deploy using docker compose" step passed
- https://creds.l42.eu/_info answers, if the router is up

lucos_creds is now running with only `PORT` set. It can supply credentials, but doesn't send events to Loganne or report its configy sync to lucos_schedule_tracker.

### 5. Delete the variable

**Delete `LUCOS_DEPLOY_ENV_BASE64` from CircleCI now.** Otherwise, every later deploy will leave lucos_creds with only `PORT`.

### 6. Restore its data, if that was lost

Skip this if the `lucos_creds_store` volume survived.

On a rebuilt host, lucos_creds starts with an empty store and new keys, so any other project that deploys now would get missing or wrong credentials. Don't merge anything or rerun any other pipelines until this step is done and checked.

Restore the `lucos_creds_store` volume using the [restore runbook](https://github.com/lucas42/lucos_backups/blob/main/docs/restore-runbook.md). The [September 2026 incident report](../incidents/2026-09-14-avalon-disk-failure.md#restore-three-snags-worth-knowing-next-time) lists three problems to watch for.

### 7. Deploy again, to get its full settings

How depends on what you did earlier:

- **If you reran a deploy job,** rerun the same one, as in step 4.
- **If you deployed by hand after a bad release,** revert the change that caused it. Merging that deploys lucos_creds.
- **If you deployed by hand for any other reason,** trigger a pipeline on `main`, as in [Changing one of lucos_creds's own settings](#changing-one-of-lucos_credss-own-settings).

Each of these fetches the settings from the running lucos_creds. Don't start until step 6 is done, as builds and deploys need its data.

Then check that all three containers are healthy and have their settings back. This prints only the names:

```bash
ssh avalon.s.l42.eu 'for c in lucos_creds lucos_creds_ui lucos_creds_configy_sync; do docker inspect -f "{{.Name}} {{.State.Health.Status}}{{range .Config.Env}} {{index (split . \"=\") 0}}{{end}}" $c; done'
```

Compare them with the `environment` sections of lucos_creds's [`docker-compose.yml`](https://github.com/lucas42/lucos_creds/blob/main/docker-compose.yml). Optional settings, such as `DEBUG`, may be missing.

### 8. Then everything else

- **After a bad release,** revert the change that caused it, if you haven't already. Until then, the next merge to lucos_creds will deploy it again.
- **After losing a host,** restore the rest in the usual order: `lucos_configy`, `lucos_dns`, `lucos_router`, `lucos_firewall`, then everything else.

### What's been tested

- **Used in the September 2026 rebuild:** rerunning only the deploy job. The variable held all of lucos_creds's settings then, not just `PORT`.
- **Tested on 2027-01-02:** starting all three containers with an empty store and only `PORT`, on a local copy, and then deploying again with full settings. Also that a rerun job picks up a newly added variable, on another project.
- **Not tested:** the whole procedure, on the real lucos_creds.

### Don't give other projects their own copy of their credentials

Don't set `LUCOS_DEPLOY_ENV_BASE64` on any other project, even temporarily. lucas42 decided this on lucas42/lucos#299, because several copies of the same credentials drift apart.

---

## Background

Until 2027-01-02, `LUCOS_DEPLOY_ENV_BASE64` permanently held a copy of all of lucos_creds's settings, which had to be updated by hand. A forgotten update prolonged [the 2026-05-09 incident](../incidents/2026-05-09-creds-ssh-key-crlf.md). lucas42/lucos_creds#708 has the reasons for the change.
