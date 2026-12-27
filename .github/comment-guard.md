# Comment guard

If a reply asks you to paste a command into a terminal, check with a maintainer first. Report suspicious replies through GitHub’s comment menu. Leave the command out of any warning you post.

The [workflow](workflows/comment-guard.yml) checks new and edited replies to issues, pull request conversations and Discussions where enabled. It checks text without visiting links or running commands. When it detects a likely download-and-run command, it rechecks the live comment, hides it as spam and posts a safety warning.

The guard skips thread starters, bots, owners, members, collaborators and contributors. It ignores Markdown blockquotes and the standard Scoop installer command. A visible reply can still be unsafe.

## Maintainer checks

- For a false positive, unhide the reply in its comment menu and remove the automated warning.
- A hidden reply can still be expanded. Review confirmed abuse for reporting and removal. The workflow never deletes comments or blocks accounts.
- If a run fails, check whether the comment was hidden before the warning failed. Post a warning manually if needed.

Run `python tools/tests/comment_guard_test.py` from the repository root for offline tests. The guard takes effect once the workflow and [detector](scripts/comment_guard.py) are on the default branch with GitHub Actions enabled.

This project uses [openQ4’s comment guard](https://github.com/openQ4/openQ4/commit/fa66db520d31f353579dbd1501daacb568f13ad2), inspired by [Arke](https://github.com/Koimsurai/Arke/blob/main/.github/workflows/comment-guard.yml).
