#!/usr/bin/env python3
"""Reconcile one GitHub issue and its sub-issues to Jira. GitHub is the source.

The script reads both sides, prints each difference, and corrects Jira. It
needs no loop run: the links live in GitHub comments and in Jira. The journal
only stops a second create when an earlier create was not confirmed.
"""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

BRIDGE = Path(__file__).resolve().with_name("jira_mcp.py")
KEY = r"[A-Z][A-Z0-9_]*-[0-9]+"


class SyncError(Exception):
    pass


def log(message):
    print(message, file=sys.stderr)


def call(*command):
    result = subprocess.run(command, stdout=subprocess.PIPE, text=True)
    if result.returncode:
        raise SyncError(f"{Path(command[0]).name} {' '.join(command[1:4])} failed")
    return json.loads(result.stdout)


class Sync:
    def __init__(self, config, journal, dry_run):
        self.repo = config["gh"]["repo"]
        jira = config["jira"]
        self.site, self.project = jira["site"], jira["project"]
        self.types = {"issue": "Story", "subissue": "Sub-task", **jira.get("types", {})}
        self.status = {"started": "In Progress", "completed": "Done", **jira.get("status", {})}
        self.fields = jira.get("fields", [])
        self.journal, self.dry_run = journal, dry_run

    def jira(self, method, path, body=None, *args):
        if body is not None:
            args = ("-d", json.dumps(body))
        return call("python3", str(BRIDGE), "request", self.site, method, path, *args)

    def pages(self, path):
        pages = call("gh", "api", "--paginate", "--slurp", f"repos/{self.repo}/issues/{path}")
        return [item for page in pages for item in page]

    def url(self, number):
        return f"https://github.com/{self.repo}/issues/{number}"

    def entry(self, parts):
        ident = hashlib.sha1("\n".join(map(str, (self.repo, *parts))).encode()).hexdigest()
        return self.journal / f"op-{ident}"

    def known(self, parts):
        path = self.entry(parts)
        value = path.read_text().strip() if path.exists() else ""
        return value if value != "pending" else None

    def settle(self, parts, value):
        """A record that exists resolves an earlier create without a response."""
        path = self.entry(parts)
        if not self.dry_run and path.exists():
            path.write_text(f"{value}\n")

    def create(self, parts, send):
        """Record the intent first. An unconfirmed create is never sent again."""
        path = self.entry(parts)
        if path.exists() and self.known(parts) is None:
            raise SyncError(f"create {path.name[3:]} is unresolved ({' '.join(map(str, parts))}); "
                            "check whether the record exists before you clear it")
        path.write_text("pending\n")
        result = send()
        # Keep the key: Jira search can lag, and a crash can come before the link.
        path.write_text(f"{result}\n")
        return result

    def linked_key(self, number, comments):
        pattern = re.compile(rf"^JIRA: ({KEY}) \(https://{re.escape(self.site)}/browse/\1\)$", re.M)
        keys = {key for comment in comments for key in pattern.findall(comment.get("body") or "")}
        if len(keys) > 1:
            raise SyncError(f"#{number} links to several Jira issues: {', '.join(sorted(keys))}")
        return keys.pop() if keys else None

    def find_key(self, number):
        token, keys = "", set()
        while True:
            args = ["-G", "--data-urlencode", f"jql=project = {self.project} AND labels = gh-issue-{number}",
                    "--data-urlencode", "fields=description"]
            if token:
                args += ["--data-urlencode", f"nextPageToken={token}"]
            page = self.jira("GET", "/search/jql", None, *args)
            keys |= {item["key"] for item in page["issues"] if self.mentions(item, number)}
            token = page.get("nextPageToken")
            if not token:
                break
        if len(keys) > 1:
            raise SyncError(f"several Jira issues mirror #{number}: {', '.join(sorted(keys))}")
        return keys.pop() if keys else None

    def mentions(self, issue, number):
        text = json.dumps(issue["fields"].get("description"), ensure_ascii=False)
        return re.search(re.escape(self.url(number)) + r"(?![0-9])", text) is not None

    def reconcile(self, item, kind, parent):
        """Return the Jira key, or None when a dry run would create it."""
        number, title, wanted = item["number"], item["title"], self.types[kind]
        comments = self.pages(f"{number}/comments")
        linked = self.linked_key(number, comments)
        operation = ("jira", self.site, self.project, number)
        key, created = linked or self.known(operation) or self.find_key(number), False
        if key is None:
            if parent is None and not self.dry_run:
                raise SyncError(f"#{number} has no Jira issue yet; give its epic with --epic")
            log(f"#{number}: create {wanted} '{title}' under {parent or 'its new parent'}")
            if self.dry_run:
                return None
            text = f"Mirrors GitHub issue {self.url(number)}"
            fields = {"project": {"key": self.project}, "issuetype": {"name": wanted}, "summary": title,
                      "parent": {"key": parent}, "labels": [f"gh-issue-{number}", "loop"],
                      "description": {"type": "doc", "version": 1, "content": [
                          {"type": "paragraph", "content": [{"type": "text", "text": text}]}]}}
            body = {"fields": fields, **({"extraFields": self.fields} if self.fields else {})}
            key = self.create(operation, lambda: self.jira("POST", "/issue", body)["key"])
            created = True
        issue = self.jira("GET", f"/issue/{key}?fields=summary,description,parent,project,issuetype,status")
        fields = issue["fields"]
        actual_parent = (fields.get("parent") or {}).get("key")
        if not (self.mentions(issue, number) and fields["project"]["key"] == self.project
                and fields["issuetype"]["name"] == wanted and (parent is None or actual_parent == parent)):
            raise SyncError(f"{key} is not a {wanted} for #{number}" + (f" under {parent}" if parent else ""))
        self.settle(operation, key)
        self.link(number, key, linked)
        if fields["summary"] != title:
            log(f"{key}: title '{fields['summary']}' -> '{title}'")
            if not self.dry_run:
                self.jira("PUT", f"/issue/{key}", {"fields": {"summary": title}})
        self.move(item, key, fields["status"], created)
        return key

    def link(self, number, key, linked):
        if not linked:
            log(f"#{number}: add the link to {key}")
            if not self.dry_run:
                body = f"JIRA: {key} (https://{self.site}/browse/{key})"
                # A repeated comment is harmless, and the next run reads it back.
                call("gh", "api", "-X", "POST", f"repos/{self.repo}/issues/{number}/comments", "-f", f"body={body}")
        url, operation = self.url(number), ("jira-remotelink", number, key)
        ids = [link["id"] for link in self.jira("GET", f"/issue/{key}/remotelink") if link["object"]["url"] == url]
        if ids:
            self.settle(operation, ids[0])
        else:
            log(f"{key}: add the link to #{number}")
            if not self.dry_run:
                self.create(operation, lambda: self.jira(
                    "POST", f"/issue/{key}/remotelink", {"object": {"url": url, "title": url}})["id"])

    def move(self, item, key, status, created):
        current, target = status["name"], None
        reason = (item.get("stateReason") or item.get("state_reason") or "completed").lower()
        if item["state"].lower() == "open":
            # Keep a manual status such as In Review while the issue is open.
            waiting = (status.get("statusCategory") or {}).get("key") == "new"
            if created or waiting or current == self.status["completed"]:
                target = self.status["started"]
        elif reason == "completed":
            target = self.status["completed"]
        elif current != self.status["completed"]:
            log(f"WARN: #{item['number']} is closed as {reason}; {key} stays at {current}")
        if target is None or target == current:
            return
        log(f"{key}: status {current} -> {target}")
        if self.dry_run:
            return
        path = f"/issue/{key}/transitions"
        ids = [entry["id"] for entry in self.jira("GET", path)["transitions"] if entry["to"]["name"] == target]
        if not ids:
            raise SyncError(f"no transition to '{target}' is available on {key}")
        self.jira("POST", path, {"transition": {"id": ids[0]}})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--journal", required=True, type=Path)
    parser.add_argument("--gh", required=True, type=int)
    parser.add_argument("--epic")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    sync = Sync(json.loads(args.config.read_text()), args.journal, args.dry_run)
    issue = call("gh", "issue", "view", str(args.gh), "--repo", sync.repo, "--json", "number,title,state,stateReason")
    children = sync.pages(f"{args.gh}/sub_issues")
    story = sync.reconcile(issue, "issue", args.epic)
    failed = False
    for child in children:
        try:
            if story is None:
                log(f"#{child['number']}: create {sync.types['subissue']} '{child['title']}' under its new parent")
            else:
                sync.reconcile(child, "subissue", story)
        except SyncError as error:
            # One bad child must not hide the state of the others.
            log(f"ERROR: {error}")
            failed = True
    if story:
        print(story)
    return 1 if failed else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SyncError as error:
        log(f"ERROR: {error}")
        sys.exit(1)
