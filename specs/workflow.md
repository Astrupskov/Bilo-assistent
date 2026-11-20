# Workflow: how we work on Bilo-observatør

Adapted from O-Rens / Bilo-Kort `specs/workflow.md` (first 2026-11-20; brought up to date with O-Rens commit 048703d
on 2026-11-20). Parts that only apply to Bilo-Kort's Windows GUI, PyInstaller build and test users are left out.

Roles: the product owner (the user) decides *what* and accepts the result. The agent decides *how*
inside the approved plan. The agent never changes scope on its own.

## Control points (the user decides)
1. **Requirements:** stories and acceptance criteria in `specs/02-stories.md`.
2. **Plan approval:** no code is written before the user approves the plan.
3. **Acceptance:** the user checks results on real maps and on the iPad. Passing tests are necessary, not sufficient.
4. **Merge:** the user reviews the story branch diff and decides on the merge to `master`. The agent never pushes.
   **The agent only merges if the user specifically asks it to, and suggests merging when it makes sense**
   (e.g. a story is accepted, the iPad app must be on GitHub Pages to be tested, or `specs/next` has specs the next
   story needs).

## The loop for each story
1. User merges `specs/next` into `master` (if it has new specs), creates a branch from `master`:
   `git switch -c story/<id>-<short-name>` and starts a clean session (`/clear`).
2. **Plan (plan mode).** Agent reads `CLAUDE.md`, the story and the relevant code, then proposes: files to change,
   tests to write first, risks, open questions, and the token and time cost. It waits for approval.
   Small changes (describable as one diff in one sentence) may skip the plan.
3. **Implement.** Tests first, then code. While iterating, run only the tests for the changed files plus
   `prep/tests/test_scaffold.py`; before the report, run the full quick suite (`pytest -q`) and the slow tests for
   the changed areas, and iterate until they pass. Never report a story done on a partial quick run.
   For image or map operations save check images in `out/`. For iPad changes: run the page, take and view a screenshot.
4. **Commit** in small steps on the story branch with short, specific messages.
5. **Report** (max 10 lines): what was done, test output, where the images are, anything unverified,
   anything the agent decided that the user should confirm.
6. **Stop.** Update the story status in `specs/02-stories.md`. Do not start the next story.
7. The analyst runs the `acceptance-reviewer` on the story branch (see "Subagents and sessions under the analyst").
   User reads its report next to the diff, reviews the diff and the images, tests on a real map or the iPad, merges,
   then `/clear`.

## Rules for the agent
- If a requirement is ambiguous or two readings are possible, stop and ask (at most two questions at a time).
  Do not guess; a guess written into a spec is marked **ASSUMPTION - confirm**.
- Record decisions that affect behaviour in `specs/decisions.md` (date, decision, reason).
- Out-of-scope ideas go in `specs/parking-lot.md`. Do not build them.
- Never claim something works without having run it. Show the output.
- Never push, force-push, delete branches, or touch `.env`. Never print or log the API key.
- Deleting files: `git rm` for tracked files; any other delete asks the product owner, who checks the path.
- Only merge if the user specifically asks you to. Suggest merging when it makes sense.
- **Pushing is done by the user** (threat model T8). Agents never push. The agent tells the user when a push is a
  good idea (e.g. after a story is merged to `master`, or when the iPad app must be on GitHub Pages to be tested),
  with the exact command to run in `C:\Users\sren\source\repos\Bilo-observatør`, and checks the commits for secrets,
  map data and GPS tracks first.
- **O-Rens is read-only from here.** The agent may read `../O-Rens` and import it; it never edits, commits or
  switches branches there. A change O-Rens needs is written as a note for the O-Rens product owner.
- Keep `CLAUDE.md` short. Propose edits to it instead of making silent ones.

## Roles of the agents
- **Developer agent:** edits `prep/`, `ipad/`, `tools/`; in `specs/` only its own story's status and new rows in
  `decisions.md` and `parking-lot.md`. Runs the commands in the allow list; anything else needs approval.
- **Analyst (BA) agent:** reads the whole repo and edits only `specs/` (and `CLAUDE.md` when the product owner
  approves). Temporary files go in `scratch/` in its worktree, never in Temp or outside the repo, and are not
  committed. It runs **no shell commands except git**: `status`, `diff`, `log`, `show`, `branch --show-current`,
  `add`, `commit`, `rm`, and merging master into `specs/next`; never push, rebase, reset or switch branches. Other
  deletes only in `scratch/`, and only after the product owner approves each one. Zips and other files to unpack are
  unpacked by the product owner into `scratch\<name>\`. If it asks to run a command outside its rules, deny it and
  fix its definition.

## Parallel work: developer agent and analyst session
The product owner may run a developer agent on one story while an analyst session works on the next ones.
- **Separate folders, never one shared working copy.** Developer: `C:\Users\sren\source\repos\Bilo-observatør` on its
  story branch. Analyst: git worktree `C:\Users\sren\source\repos\Bilo-observatør-specs` on branch `specs/next`
  (outside the repo folder, so the developer's `git status`/`git add` never sees it).
- **Ownership in `specs/`:** the analyst owns story content (user story, criteria, out of scope, open questions).
  The developer only changes the status of its own story and only **adds rows** to `decisions.md` and
  `parking-lot.md`.
- **Stories file layout:** `02-stories.md` holds open stories in build order with an overview table at the top; the
  developer changes only its story's status. After a story is merged, the analyst moves it unchanged to
  `02-stories-done.md` and updates the overview table.
- **The analyst does not edit the story in development.** Changes to it wait as a note until it is merged.
- **Handover:** before a new story starts, `specs/next` is merged into `master`, and the story branch starts from
  `master`. After each story merge, the analyst suggests merging `master` into `specs/next`. Merges are done by the
  user, or by an agent only when the user specifically asks (merge, never rebase). Conflicts in `decisions.md` /
  `parking-lot.md` are resolved by keeping both rows; `.gitattributes` sets `merge=union` for these two files, so git
  keeps both sides automatically.
- **Commit before stopping:** every session commits all its changes in `specs/` (and elsewhere) before it stops,
  reports or waits for review. Uncommitted changes in the developer's folder block the user's merge of `specs/next`.
- Each session checks `git branch --show-current` before every commit.

## Cost (product owner's standing request)
Every plan states what is cheap and expensive in tokens and in the product owner's time, and how to batch work.
Small notes are batched into one story: most of a story's cost (reading code, plan, test run, review) is the same for
one note or ten.

## Reusable prompts
Start of a story:

> Do story <ID> in specs/02-stories.md. Plan first: list the files you will change, the tests you
> will write first, the risks and the cost. Wait for my approval.

After approval:

> Implement the approved plan. Write tests first, run pytest, save check images in out/,
> commit in small steps on this branch, and update the story status. If a requirement is ambiguous,
> stop and ask. Do not start the next story.

## User's review checklist
- Diff matches the approved plan; no unrelated files changed.
- No secrets, no map tiles or race packages, no GPS tracks, no `.env` in the commits.
- Tests cover each acceptance criterion in the story (read the test names against the criteria).
- Check images looked at on at least one real map area.
- Behaviour decisions in `specs/decisions.md` are acceptable.

## When things go wrong
- After two failed corrections: `/clear`, then write a better first prompt that includes what was learned.
- If the agent ignores a rule, check whether `CLAUDE.md` is too long or the rule is unclear. Fix the spec or
  `CLAUDE.md`, not only the output.
- Undo with Git: discard the branch and start the story again from the plan.

## Subagents and sessions under the analyst
- **Read-only subagents the analyst may use** (they never edit files, never use the key, and report only; the analyst
  writes what it learns into `specs/` itself):
  - **Explore** (Haiku or Sonnet) for code questions before writing a story ("where is X handled, what would this
    story touch?"). Cheap; keeps the analyst's context small.
  - **`acceptance-reviewer`** (`.claude/agents/acceptance-reviewer.md`, Sonnet): after the developer reports a story
    done, checks each acceptance criterion against the branch diff and the tests (COVERED / PARTLY / NOT COVERED),
    plus scope, `CLAUDE.md` rules and housekeeping. It reads the branch through `git diff`/`log`/`show`/`grep` only,
    so it runs from the analyst's worktree. It does not run tests, look at images or use the iPad: that stays with
    the product owner. Cost: about one fresh read of the story and the diff.
  - **`security-reviewer`** (`.claude/agents/security-reviewer.md`): before merging a story and before the iPad app
    is published on GitHub Pages.
- **Developer work is never a subagent:** a subagent runs to the end without stopping, so it cannot wait for plan
  approval or ask when a requirement is unclear, and its report fills the analyst's context.
- **Developer sessions started by the analyst:** when the product owner asks, the analyst may start a developer
  session for a story (its own session and worktree, which the product owner can open and steer), with the
  "Start of a story" prompt above. Before it starts, `specs/next` is merged into `master`; the brief tells the
  developer to create `story/<id>-<short-name>` from `master`, not from the analyst's branch. The product owner
  approves the plan in that session. Token cost is the same as a developer session started by hand; the gain is
  the product owner's time.
- Repeat the key rules in every agent file under `.claude/agents/` and check that the agent respects the deny rules
  in `.claude/settings.json`.
