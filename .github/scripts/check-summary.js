// Summary of the CRAN-like checks, run by .github/workflows/R-CMD-check.yml
// through actions/github-script.
//
// Reads the JSON results each check job wrote (.github/scripts/cran-check.R and
// cran-extras.R), adds a row for any job that failed before it could write
// results, and writes one table to the run summary. On a pull request it also
// keeps one results comment up to date. When a check fails, the comment is
// posted afresh so that the people in NOTIFY_ON_FAILURE are notified: GitHub
// does not notify people mentioned in an edited comment.

const fs = require('fs');
const path = require('path');

const MARKER = '<!-- sashiny-cran-check -->';

module.exports = async ({ github, context, core, resultsDir, notify }) => {
  const results = [];
  if (fs.existsSync(resultsDir)) {
    for (const f of fs.readdirSync(resultsDir).filter((f) => f.endsWith('.json')).sort()) {
      try {
        results.push(JSON.parse(fs.readFileSync(path.join(resultsDir, f), 'utf8')));
      } catch (e) {
        core.warning(`Could not read ${f}: ${e.message}`);
      }
    }
  }

  // Jobs that failed before writing results (for example a dependency that
  // would not install) still need a row.
  const { owner, repo } = context.repo;
  const runUrl = `${context.serverUrl}/${owner}/${repo}/actions/runs/${context.runId}`;
  const jobs = await github.paginate(github.rest.actions.listJobsForWorkflowRun, {
    owner, repo, run_id: context.runId, per_page: 100,
  });
  const labels = new Set(results.map((r) => r.label));
  for (const job of jobs) {
    if (job.name === process.env.SUMMARY_JOB_NAME || labels.has(job.name)) continue;
    if (job.conclusion === 'failure' || job.conclusion === 'timed_out') {
      results.push({
        label: job.name, r_version: '', status: 'FAIL', errors: null, warnings: null, notes: null,
        messages: { errors: [], warnings: [], notes: [] },
        detail_md: `The job failed before the check ran. See the [job log](${job.html_url}).`,
      });
    }
  }

  const order = { FAIL: 0, WARNING: 1, NOTE: 2, PASS: 3 };
  results.sort((a, b) => (order[a.status] - order[b.status]) || a.label.localeCompare(b.label));

  const gating = results.filter((r) => !r.report_only);
  const failed = gating.some((r) => r.status === 'FAIL' || r.status === 'WARNING');
  const noted = results.some((r) => r.status === 'NOTE');
  const count = (n) => (n === null || n === undefined ? '–' : String(n));
  const rVersion = (r) => (r.r_version ? `${r.r_version}${r.r_status ? ' (devel)' : ''}` : '–');
  const badge = { FAIL: '❌ FAIL', WARNING: '❌ WARNING', NOTE: '⚠️ NOTE', PASS: '✅ PASS' };

  const lines = [];
  lines.push(MARKER);
  lines.push('## CRAN checks');
  lines.push('');
  if (!results.length) {
    lines.push(`No check results were found. See the [workflow run](${runUrl}).`);
  } else {
    lines.push(failed
      ? `**Failed.** At least one platform has an ERROR or WARNING, which CRAN would reject. ${notify}`
      : noted
        ? '**Passed with NOTEs.** CRAN asks for every NOTE to be fixed or explained in `cran-comments.md`.'
        : '**Passed** on every platform.');
    lines.push('');
    lines.push('| Platform | R | Errors | Warnings | Notes | Status |');
    lines.push('| --- | --- | --- | --- | --- | --- |');
    for (const r of results) {
      lines.push(`| ${r.label} | ${rVersion(r)} | ${count(r.errors)} | ${count(r.warnings)} | ${count(r.notes)} | ${badge[r.status] || r.status} |`);
    }
    const detail = results.filter((r) => r.status !== 'PASS');
    if (detail.length) {
      lines.push('');
      for (const r of detail) {
        const msgs = [
          ...(r.messages.errors || []).map((m) => ['ERROR', m]),
          ...(r.messages.warnings || []).map((m) => ['WARNING', m]),
          ...(r.messages.notes || []).map((m) => ['NOTE', m]),
        ];
        if (r.detail_md) {
          lines.push(`**${r.label}:** ${r.detail_md}`);
          lines.push('');
          continue;
        }
        lines.push(`<details><summary>${r.label}: ${msgs.length} message(s)</summary>`);
        lines.push('');
        if (r.report_only) {
          // One-line findings (a URL, a word): a list reads better than code blocks.
          for (const [, m] of msgs) lines.push(`- ${String(m).replace(/\n/g, ' ')}`);
        } else {
          for (const [kind, m] of msgs) {
            lines.push(`**${kind}**`);
            lines.push('```');
            lines.push(String(m).replace(/```/g, "'''"));
            lines.push('```');
          }
        }
        lines.push('');
        lines.push('</details>');
      }
    }
  }
  lines.push('');
  const sha = (context.payload.pull_request ? context.payload.pull_request.head.sha : context.sha).slice(0, 7);
  lines.push(`<sub>Commit ${sha} · [workflow run](${runUrl}) · checks run with CRAN's settings (\`--as-cran\`, \`NOT_CRAN=false\`)</sub>`);
  const body = lines.join('\n');

  await core.summary.addRaw(body.replace(MARKER, '')).write();

  const pr = context.payload.pull_request;
  if (pr) {
    try {
      const comments = await github.paginate(github.rest.issues.listComments, {
        owner, repo, issue_number: pr.number, per_page: 100,
      });
      const previous = comments.filter((c) => c.body && c.body.startsWith(MARKER));
      if (failed || !previous.length) {
        for (const c of previous) await github.rest.issues.deleteComment({ owner, repo, comment_id: c.id });
        await github.rest.issues.createComment({ owner, repo, issue_number: pr.number, body });
      } else {
        await github.rest.issues.updateComment({ owner, repo, comment_id: previous[previous.length - 1].id, body });
      }
    } catch (e) {
      // Pull requests from forks get a read-only token: the run summary still has the table.
      core.warning(`Could not post the results comment: ${e.message}`);
    }
  }

  if (failed) core.setFailed('At least one CRAN check has an ERROR or WARNING.');
};
