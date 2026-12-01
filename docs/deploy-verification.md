# Deployment verification

Every deployment target (spec §6.8) is **generated only** until someone deploys the
`examples/general` demo to the real platform and records the result here. Do not advertise a
target as supported before then.

Generated files are checked automatically:
- the R and Python suites compare them with the hand-written fixtures byte for byte;
- the `deploy` workflow lints them with hadolint, `az bicep build`, cfn-lint and yamllint.

That proves the files are well formed. It does not prove that the platform accepts them.

## Checklist (per target)

1. Deploy `examples/general` with `sas_deploy()` or `sashiny.deploy.deploy()`, then follow the
   generated guide (or use `apply = TRUE`). Use a SAS ODA or SAS Viya account you are licensed for.
2. Open the app URL. The program's inputs are shown.
3. Click **Summarise**. The run finishes with status `success`, and the tables and graphs appear.
4. Open the **SAS log** output. The log is from this run: check the run id and the timestamps.
5. Reload the page and run again. The session reconnects and the run still works. With more than
   one replica, check that the browser stays on one replica (session affinity).
6. Check the platform's logs and environment. No secret value appears in them: SAS credentials and
   API keys show by name only.
7. Record one row below, then remove the deployment, unless it is meant to keep running.

## Record

Testing is split by platform. Igor covers the container, Azure, AWS and Databricks targets;
Shreya covers the three Snowflake targets, which share one Snowflake account setup.

| Target | Tester | Status | Date | Platform and region | SAS profile | Image digest or bundle id | SAShiny commit | Result and notes |
|---|---|---|---|---|---|---|---|---|
| `container` (Python) | Igor (@igor-procogia) | verified | 2026-11-17 | Local Docker 27.3.1, `linux/amd64` (emulated on Apple silicon) | ODA `us1` (IOM) | `sha256:459722c8d98f` | PyPI `sashiny` 0.3.0; Dockerfile from branch `fix/deploy-container-images` | Steps 1–7 pass: two runs (`69e84800`, `e28ea426`) with a reload between, SAS log timestamps match each run, no secret value in the container logs. Docker has no secret store, so `docker inspect` shows the SAS credentials to anyone with Docker access on the host; use the platform's secret store in production. |
| `container` (R) | Igor (@igor-procogia) | failed | 2026-11-17 | Local Docker 27.3.1, `linux/amd64` (emulated on Apple silicon) | ODA `us1` (IOM) | | branch `fix/deploy-container-images` | Step 1 fails as generated: the image installs `procogia/SAShiny/R@r-v<VERSION>` and no `r-v*` tag exists. With `R/` installed from source instead, the image passed a live ODA run. **Unblocked by `r-v0.3.1` (2026-11-20); re-verify.** |
| `azure_container_apps` (Python) | Igor (@igor-procogia) | failed | 2026-11-24 | Azure Container Apps, Canada Central, 1 replica (2 vCPU / 4 GiB), existing registry `acrsashinypoc` and Key Vault `kv-sashiny-poc` (RBAC); image built with `az acr build` (`linux/amd64`) | ODA `us1` (IOM) | `sha256:649bbb13db37` | PyPI `sashiny` 0.4.1; generated from `main` at `87ae9bf` | Fails as generated: the first `az deployment group create` stops at the container app with `Unable to get value using Managed identity .../sashiny-app-id for secret sashiny-sas-password`. Azure resolves the Key Vault references while it creates the app, but the template gives the identity only `AcrPull`; the guide grants Key Vault access "after the first deployment", which can't succeed. After granting the identity "Key Vault Secrets User" on the vault and running the same deployment again (template unchanged), steps 1–6 pass: two runs (`bcff0b18`, `224a56c1`) on SAS 9.04.01M9P060525 with a reload between, SAS log time matches each run, CSV and PDF downloads work, `acaAffinity` cookie set (sticky sessions). The SAS credentials are Key Vault references (`secretRef`); the app stores no value and the container logs show none. Container Apps allows all outbound traffic by default, so the ODA session ports (#177) are not an issue here. Deploying needs a role that can assign `AcrPull` and `Key Vault Secrets User` (Contributor alone can't). |
| `azure_container_apps` (R) | Igor (@igor-procogia) | failed | 2026-11-24 | Same app and resource group as the Python row, image switched to R | ODA `us1` (IOM) | `sha256:dbbeca803c24` | `install_github("procogia/SAShiny/R@r-v0.4.1")`; generated from `main` at `87ae9bf` (template identical to Python) | Same as Python: fails as generated (Key Vault access); with the role granted, steps 1–6 pass: two runs (`a0b54b88`, `ec9da898`) on SAS 9.04.01M9P060525 with a reload between, the SAS log shows each run's id and time, CSV and PDF downloads work, no secret value in the app or logs. |
| `aws_ecs_express` (Python) | Igor (@igor-procogia) | verified | 2026-11-24 | AWS ECS on Fargate, `ca-central-1`, 1 task, ALB with a self-signed certificate imported into ACM; image built with Docker 27.3.1, `linux/amd64` (emulated on Apple silicon) | ODA `us1` (IOM) | `sashiny-app:py-0.4.1` | PyPI `sashiny` 0.4.1; generated from #182 (branch `fix/oda-ecs-deploy-177-179-180` at `a973bca`, with the health check of `791d556`), merged to `main` as `8a2cbf8` | Steps 1–6 pass with the template as generated, with options `role_name_prefix = "sashiny-app-"`, `permissions_boundary` and `public_ip = true`, deployed with the generated command (`CAPABILITY_NAMED_IAM`, no `PrivateSubnetIds`): two runs `success` on SAS 9.04.01M9P060525 with a reload between, SAS log timestamps match each run, CSV and PDF downloads work, `AWSALB` stickiness cookie set. ODA workspace egress (TCP 8800–8999) works, with no `getConnection` errors. Both roles are created as `sashiny-app-execution` and `sashiny-app-task` with the permissions boundary. Tasks run in the public subnets with public IPs. The task is `HEALTHY` in ECS and `healthy` in the ALB. No secret value appears in the task definition or the CloudWatch logs. As generated at `a973bca`, the ECS health check ran `curl`, which the Python image lacks, so ECS replaced the task in a loop; `791d556` fixed this before the merge. Earlier run (2026-11-23, `main` at `c10400b`): failed as generated, because the SAS session port was blocked; that led to #177, #179 and #180. |
| `aws_ecs_express` (R) | Igor (@igor-procogia) | failed | 2026-11-23 | Same stack and account as the Python row, image switched to R | ODA `us1` (IOM) | `sha256:6d759496d415` | `install_github("procogia/SAShiny/R@r-v0.4.1")`; generated from `main` at `c10400b` | Same as Python: fails as generated (SAS session port blocked); with the same 4 template changes, steps 1–6 pass: two runs (`58e22bfe`, `2827a9ae`) on SAS 9.04.01M9P060525 with a reload between, the SAS log shows each run's id and time, CSV and PDF downloads work, no secret value in the task definition or logs. The R image builds from the `r-v0.4.1` tag as generated. **The 4 template changes are generated since #182 (2026-11-26); re-verify with the generated template.** |
| `snowflake_spcs` (Python) | Shreya (@shreya-sharma-procogia) | verified | 2026-11-18 | Snowflake SPCS, `AWS_US_WEST_2`, compute pool `CPU_X64_S` (1 instance); image built with Docker 29.1.2, `linux/amd64` (emulated on Apple silicon) | ODA `us2` (IOM) | `sha256:5fbee0a6679b` | PyPI `sashiny` 0.3.0; Dockerfile generated from `main` at `c452ba8` | Python app only. Steps 1–6 pass: two runs (`4ec33f27`, `ea781b54`) on SAS 9.04.01M8P022223 with a reload between, and the SAS log matches each run. The SAS credentials are a Snowflake `PASSWORD` secret passed with `secretKeyRef`; no secret value appears in `SYSTEM$GET_SERVICE_LOGS`. Deployed with a dedicated role that has only `CREATE DATABASE`, `CREATE WAREHOUSE`, `CREATE COMPUTE POOL`, `CREATE INTEGRATION` and `BIND SERVICE ENDPOINT`. saspy logs `Did not find key oda in authinfo file` before connecting; this is harmless, because the credentials come from the environment. |
| `snowflake_spcs` (R) | Shreya (@shreya-sharma-procogia) | generated only | | | | | | Not deployed: the generated R image installs `procogia/SAShiny/R@r-v<VERSION>`, and no `r-v*` release tag exists yet (#126). **Unblocked by `r-v0.3.1` (2026-11-20); re-verify.** |
| `posit_snowflake` | Shreya (@shreya-sharma-procogia) | generated only | | | | | | |
| `streamlit_snowflake` | Shreya (@shreya-sharma-procogia) | generated only | | | | | | |
| `databricks_apps` | Igor (@igor-procogia) | generated only | | | | | | |

When a deployment passes every step, change its status to **verified**. If any step fails, set it to
**failed** and open an issue.
