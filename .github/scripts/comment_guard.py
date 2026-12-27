"""Hide unsafe download-and-run commands. Never evaluate comment text."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import unicodedata


TRUSTED = {"OWNER", "MEMBER", "COLLABORATOR", "CONTRIBUTOR"}
WARNING = """⚠️ **Please don't run the command in the hidden comment.** It matches a pattern used to disguise unsafe code as a fix. If you got an error, please don't retry it.

If you already ran it and think it connected, disconnect that device from the network and get help from a trusted security professional. If this looks like a false alarm, a maintainer can review the comment and unhide it."""

# Match command syntax, not a particular account, domain or exact spelling.
FETCH = r"(?:irm|iwr|invoke-(?:restmethod|webrequest)|(?:curl|wget)(?:\.exe)?|start-bitstransfer)\b"
EXEC = r"(?:iex|invoke-expression)\b"
SHELL = r"(?:sh|bash|zsh|(?:powershell|pwsh)(?:\.exe)?)\b"
BOUNDARY = r"(?<![\w-])"
DOWNLOAD = re.compile(BOUNDARY + FETCH + r"""(?=\s|[("'])|\.download(?:string|data)\s*\(""")
EXPRESSION = re.compile(BOUNDARY + EXEC + r"""\s*(?:-command\s+)?(?=["'($@&])|\[scriptblock\]::create\s*\(""")
PIPE = re.compile(r"""\|\s*(?:&\s*)?["'(]*(?:""" + EXEC + "|" + SHELL + ")")
REMOTE_APP = re.compile(BOUNDARY + r"""mshta(?:\.exe)?\s+["']?(?:https?:|javascript:|vbscript:|\\\\)""")
ENCODED = re.compile(r"""-(?:enc(?:odedcommand)?|ec|e)\s+['"]?[a-z0-9+/]{40}""")
POWERSHELL = re.compile(BOUNDARY + r"(?:powershell|pwsh)(?:\.exe)?\s")
SCOOP = re.compile(
    r"""(?:irm|iwr|invoke-restmethod|invoke-webrequest)(?:\s+-(?:uri|useb|usebasicparsing))*"""
    r"""\s+["']?(?:https://)?get\.scoop\.sh/?["']?\s*\|\s*""" + EXEC
)
ASSIGN = re.compile(r"(\$\w+)\s*=\s*$")
RUN_VAR = re.compile(BOUNDARY + EXEC + r"\s+(\$\w+)")
STRIP = re.compile(r"[\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff`^]")


def suspicious(body: str) -> bool:
    fence = None
    downloads = set()
    for raw in body.splitlines():
        raw = raw.strip()
        if raw.startswith(">"):
            continue
        if raw.startswith(("```", "~~~")) and raw.count(raw[:3]) == 1:
            fence = None if fence == raw[:3] else raw[:3]
            downloads.clear()
            continue
        line = STRIP.sub("", unicodedata.normalize("NFKC", raw)).lower().strip()
        if SCOOP.fullmatch(line):
            continue
        if REMOTE_APP.search(line) or (POWERSHELL.search(line) and ENCODED.search(line)):
            return True

        source = DOWNLOAD.search(line)
        if source:
            execute = EXPRESSION.search(line)
            if PIPE.search(line, source.end()) or (execute and DOWNLOAD.search(line, execute.end())):
                return True
            if fence:
                assignment = ASSIGN.search(line, 0, source.start())
                if assignment:
                    downloads.add(assignment[1])
        if downloads and any(m[1] in downloads for m in RUN_VAR.finditer(line)):
            return True
    return False


READ = """
query CurrentComment($id: ID!) {
  node(id: $id) {
    ... on Minimizable { isMinimized viewerCanMinimize }
    ... on IssueComment { body issue { id } }
    ... on DiscussionComment { body discussion { id } }
  }
}"""
HIDE = """
mutation Hide($id: ID!) {
  minimizeComment(input: {subjectId: $id, classifier: SPAM}) {
    minimizedComment { isMinimized }
  }
}"""
WARN_ISSUE = """
mutation WarnThread($thread: ID!, $text: String!) {
  addComment(input: {subjectId: $thread, body: $text}) { commentEdge { node { id } } }
}"""
WARN_DISCUSSION = """
mutation WarnDiscussion($thread: ID!, $text: String!) {
  addDiscussionComment(input: {discussionId: $thread, body: $text}) { comment { id } }
}"""


def graphql(query, **variables):
    # Only opaque IDs and our fixed warning leave this process. Don't log user text.
    result = subprocess.run(
        ["gh", "api", "graphql", "--input", "-"],
        input=json.dumps({"query": query, "variables": variables}),
        capture_output=True, encoding="utf-8", timeout=30,
    )
    if result.returncode:
        raise RuntimeError("GitHub request failed. Check the workflow token permissions.")
    response = json.loads(result.stdout)
    if response.get("errors") or not response.get("data"):
        raise RuntimeError("GitHub returned a GraphQL error.")
    return response["data"]


def moderate(event, api=graphql):
    comment = event["comment"]
    kind = "discussion" if "discussion" in event else "issue"
    thread = event[kind]
    user = comment["user"]
    if (user["type"] == "Bot" or comment.get("author_association") in TRUSTED
            or user["id"] == thread["user"]["id"]):
        return "Trusted author or thread starter."
    if not suspicious(comment.get("body") or ""):
        return "No matching command."

    # GitHub may deliver edits out of order. Only act on the live version.
    ident = comment["node_id"]
    current = api(READ, id=ident)["node"]
    if not current or current["isMinimized"]:
        return "Already hidden or gone."
    if current[kind]["id"] != thread["node_id"]:
        raise RuntimeError("Comment belongs to a different thread.")
    if not suspicious(current["body"]):
        return "The author removed the command."
    if not current["viewerCanMinimize"]:
        raise RuntimeError("The workflow token cannot hide this comment.")

    result = api(HIDE, id=ident)
    if not result["minimizeComment"]["minimizedComment"]["isMinimized"]:
        raise RuntimeError("GitHub did not confirm the hide.")
    print(f"Hidden as spam: {kind} #{thread['number']}, comment {comment['id']}.", flush=True)
    if kind == "discussion":
        result = api(WARN_DISCUSSION, thread=thread["node_id"], text=WARNING)
        posted = result["addDiscussionComment"]["comment"]
    else:
        result = api(WARN_ISSUE, thread=thread["node_id"], text=WARNING)
        posted = result["addComment"]["commentEdge"]
    if not posted:
        raise RuntimeError("Comment hidden, but GitHub did not confirm the warning.")
    return "Posted a safety warning."


if __name__ == "__main__":
    with Path(os.environ["GITHUB_EVENT_PATH"]).open(encoding="utf-8") as source:
        print(moderate(json.load(source)))
