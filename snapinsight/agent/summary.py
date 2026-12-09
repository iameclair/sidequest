"""The daily job summary (GitHub Actions `$GITHUB_STEP_SUMMARY`), as Markdown text.

Built from the agent's result file (`--result-out`). Every run lands in exactly one section:
Published, Refreshed, Waiting for review, Blocked, Skipped, Paused or Nothing to do.
`merge_outcome` is what the workflow's merge step reported: "merged", "failed" or "" (not tried).
"""

from __future__ import annotations

HEADING = "### Content agent"


def _reasons(result: dict) -> list[str]:
    return [f"  - {r}" for r in result.get("reasons") or []]


def render_summary(result: dict | None, merge_outcome: str = "", paused: bool = False) -> str:
    lines = [HEADING]
    if paused:
        lines += ["- **Paused.** The repository variable `AGENT_PAUSED` is `true`, so the agent did nothing: no drafts, "
                  "no refreshes, no merges.", "- To restart it, delete the variable or set it to `false` (Settings, "
                  "Secrets and variables, Actions, Variables)."]
        return "\n".join(lines) + "\n"
    if not result:
        lines.append("- The agent did not finish. See the step log.")
        return "\n".join(lines) + "\n"

    status, ptype = result.get("status"), result.get("post_type") or ""
    title, branch = result.get("title") or result.get("slug") or "", result.get("branch") or ""
    job = result.get("job") or {}
    why = job.get("reason") or ""
    if status == "paused":
        return render_summary(None, paused=True)
    if status in ("drafted", "refreshed"):
        what = "Deal-expiry update" if ptype == "deal_expiry" else f"New `{ptype}` post"
        verb = "Refreshed" if status == "refreshed" else "Published"
        if merge_outcome == "merged":
            lines.append(f"- **{verb}:** {what}: {title}. The pull request was merged automatically and the site build was started.")
        elif merge_outcome == "failed":
            lines.append(f"- **Waiting for review:** {what}: {title}. Auto-merge was tried and failed, so the pull request is open for a person (branch `{branch}`).")
        else:
            off = "" if not result.get("auto_publish") else " (auto-merge was due but did not run)"
            lines.append(f"- **Waiting for review:** {what}: {title}. Pull request on branch `{branch}`; auto-publish is off for `{ptype}`{off}.")
        lines.append(f"- Why: {why}")
    elif status == "blocked":
        lines.append(f"- **Blocked:** the checker stopped the draft, so no pull request was opened.")
        lines.append(f"- Why it was tried: {why}")
        lines += _reasons(result)
    elif status == "refresh":
        lines.append("- **Skipped:** a page needed refreshing but nothing was changed.")
        lines += _reasons(result)
    elif job.get("capped"):
        lines.append("- **Skipped:** a posting cap was reached.")
        lines.append(f"- {why}")
    else:
        lines.append("- **Nothing to do today.**")
        lines.append(f"- {why}")
    return "\n".join(lines) + "\n"
