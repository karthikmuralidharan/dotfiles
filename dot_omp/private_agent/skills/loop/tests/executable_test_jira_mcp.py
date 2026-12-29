#!/usr/bin/env python3
"""Contract tests for the Jira MCP bridge; the server never contacts Jira."""

import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "lib" / "jira_mcp.py"
SITE = "example.atlassian.net"
RESOURCE = {"cloudId": "cloud-1", "url": "https://" + SITE, "products": [{"id": "jira", "access": "read-write"}]}


class FakeServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.resources = [RESOURCE]
        self.calls = []
        self.results = {}
        self.raw_response = None
        self.lose_tool = None
        self.media = "json"
        self.no_session = False
        self.notification_count = 0


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_payload(self, data, session=False):
        encoded = json.dumps(data).encode()
        media = "application/json"
        if self.server.media == "sse":
            media = "text/event-stream"
            encoded = b"event: message\ndata: " + encoded + b"\n\n"
        self.send_response(200)
        self.send_header("Content-Type", media)
        self.send_header("Content-Length", str(len(encoded)))
        if session and not self.server.no_session:
            self.send_header("Mcp-Session-Id", "test-session")
        self.end_headers()
        self.wfile.write(encoded)

    def do_POST(self):
        size = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(size))
        method = payload.get("method")
        if method == "initialize":
            result = {"protocolVersion": "2025-03-26", "capabilities": {}, "serverInfo": {"name": "fake", "version": "1"}}
            self.send_payload({"jsonrpc": "2.0", "id": payload["id"], "result": result}, session=True)
            return
        if self.headers.get("Mcp-Session-Id") != "test-session" or self.headers.get("MCP-Protocol-Version") != "2025-03-26":
            self.send_error(400)
            return
        if method == "notifications/initialized":
            self.server.notification_count += 1
            self.send_response(202)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if method != "tools/call":
            self.send_error(400)
            return
        name = payload["params"]["name"]
        arguments = payload["params"]["arguments"]
        self.server.calls.append((name, arguments))
        if name == self.server.lose_tool:
            self.connection.shutdown(socket.SHUT_RDWR)
            self.connection.close()
            return
        if self.server.raw_response is not None:
            self.send_payload(self.server.raw_response)
            return
        if name == "Atlassian_getAccessibleAtlassianResources":
            value = {"resources": self.server.resources}
        else:
            result = self.server.results.get(name)
            if callable(result):
                result = result(arguments)
            if isinstance(result, list) and result and result[0] == "pages":
                result = result[1].pop(0)
            value = result
        inner = {"data": value}
        self.send_payload({"jsonrpc": "2.0", "id": payload["id"], "result": {"content": [{"type": "text", "text": json.dumps(inner)}]}})


class JiraMcpTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.server = FakeServer()
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop_server)
        self.config_path = Path(self.temp.name) / ".omp" / "agent" / "mcp.json"
        self.config_path.parent.mkdir(parents=True)
        self.config = {"mcpServers": {"aperture": {"type": "http", "url": "http://127.0.0.1:%s/mcp" % self.server.server_port}}, "disabledServers": []}
        self.save_config()

    def stop_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def save_config(self):
        self.config_path.write_text(json.dumps(self.config), encoding="utf-8")

    def run_bridge(self, *args, ok=True, agent_dir=None):
        env = {**os.environ, "HOME": self.temp.name, "NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost"}
        env.pop("PI_CODING_AGENT_DIR", None)
        if agent_dir is not None:
            env["PI_CODING_AGENT_DIR"] = str(agent_dir)
        proc = subprocess.run([sys.executable, str(SCRIPT), *args], env=env, text=True, capture_output=True, timeout=10)
        if ok:
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertFalse(proc.stderr)
            return proc.stdout.strip()
        self.assertNotEqual(proc.returncode, 0, proc.stdout)
        self.assertEqual(proc.stdout, "")
        self.assertIn("jira_mcp:", proc.stderr)
        return proc.stderr

    def request(self, method, path, *args, ok=True, site=SITE):
        output = self.run_bridge("request", site, method, path, *args, ok=ok)
        return json.loads(output) if ok else output

    def test_site_trust_and_session_headers(self):
        self.server.media = "sse"
        self.assertEqual(self.run_bridge("discover-site"), SITE)
        self.assertEqual(self.run_bridge("verify-site", SITE), SITE)
        self.assertEqual(self.server.notification_count, 2)
        self.run_bridge("verify-site", "other.atlassian.net", ok=False)
        self.server.resources.append({"cloudId": "cloud-2", "url": "https://other.atlassian.net", "products": [{"id": "jira", "access": "read-only"}]})
        self.run_bridge("discover-site", ok=False)
        self.assertEqual(self.run_bridge("verify-site", SITE), SITE)
        self.server.resources = [{"cloudId": "cloud-1", "url": "https://" + SITE, "products": [{"id": "jira", "access": "disabled"}]}]
        self.run_bridge("verify-site", SITE, ok=False)
        self.server.resources = [{"cloudId": "cloud-1", "url": "https://" + SITE + ".evil.example", "products": [{"id": "jira", "access": "read-write"}]}]
        self.run_bridge("verify-site", SITE, ok=False)
        self.config["disabledServers"] = ["aperture"]
        self.save_config()
        self.run_bridge("discover-site", ok=False)

    def test_active_agent_directory_overrides_default(self):
        agent_dir = Path(self.temp.name) / "active-agent"
        agent_dir.mkdir()
        (agent_dir / "mcp.json").write_text(json.dumps(self.config), encoding="utf-8")
        self.config["disabledServers"] = ["aperture"]
        self.save_config()
        self.run_bridge("discover-site", ok=False)
        self.assertEqual(self.run_bridge("discover-site", agent_dir=agent_dir), SITE)
        self.run_bridge("discover-site", agent_dir=agent_dir / "missing", ok=False)

    def test_malformed_and_error_envelopes_fail_closed(self):
        bad = [
            {"jsonrpc": "2.0", "id": 2, "error": {"code": -1, "message": "failed"}},
            {"jsonrpc": "2.0", "id": 2, "result": {"isError": True, "content": [{"type": "text", "text": "failed"}]}},
            {"jsonrpc": "2.0", "id": 2, "result": {"content": [{"type": "text", "text": "not json"}]}},
            {"jsonrpc": "2.0", "id": 2, "result": {"content": [{"type": "text", "text": '{"error":true,"message":"failed"}'}]}},
            {"jsonrpc": "2.0", "id": 2, "result": {"content": [{"type": "text", "text": '{"data":{"error":true,"message":"failed"}}'}]}},
            {"jsonrpc": "2.0", "id": 77, "result": {}},
            {"jsonrpc": "2.0", "id": 2, "result": {}, "error": {"code": -1}},
        ]
        for response in bad:
            with self.subTest(response=response):
                self.server.raw_response = response
                self.run_bridge("discover-site", ok=False)
        self.server.raw_response = None
        self.server.no_session = True
        self.run_bridge("discover-site", ok=False)

    def test_search_pagination_and_selected_fields(self):
        def search(args):
            item = {"key": "ABC-1", "fields": {"summary": "one", "project": {"key": "ABC"}, "parent": {"key": "ABC-9"}, "description": "[source](https://github.com/org/repo/issues/42)"}}
            if "nextPageToken" not in args:
                return {"issues": [item], "nextPageToken": "next", "isLast": False}
            return {"issues": [{"key": "ABC-2", "fields": {"summary": "two", "project": {"key": "ABC"}}}], "isLast": True}
        self.server.results["Atlassian_searchJiraIssuesUsingJql"] = search
        options = ("-G", "--data-urlencode", "jql=project = ABC", "--data-urlencode", "fields=summary,description,parent,project", "--data-urlencode", "maxResults=1")
        first = self.request("GET", "/search/jql", *options)
        self.assertEqual(first["nextPageToken"], "next")
        self.assertIn("\nhttps://github.com/org/repo/issues/42", first["issues"][0]["fields"]["description"])
        second = self.request("GET", "/search/jql", *options, "--data-urlencode", "nextPageToken=next")
        self.assertEqual(second["issues"][0]["key"], "ABC-2")
        calls = [args for name, args in self.server.calls if name == "Atlassian_searchJiraIssuesUsingJql"]
        self.assertEqual(calls[0]["fields"], ["summary", "description", "parent", "project"])
        self.assertEqual(calls[0]["view"], "full")
        self.assertEqual(calls[1]["nextPageToken"], "next")
        self.server.results["Atlassian_searchJiraIssuesUsingJql"] = {"issues": [], "isLast": False}
        self.request("GET", "/search/jql", "-G", "--data-urlencode", "jql=project = ABC", ok=False)

    def test_project_pagination_and_issue_identity_fields(self):
        self.server.results["Atlassian_listJiraProjects"] = lambda a: (
            {"values": [{"key": "ABCX", "name": "Other"}], "isLast": False} if a["startAt"] == 0
            else {"values": [{"key": "ABC", "name": "Project"}], "isLast": True}
        )
        self.assertEqual(self.request("GET", "/project/ABC")["name"], "Project")
        self.server.results["Atlassian_getJiraIssue"] = {"key": "ABC-1", "fields": {"issuetype": {"name": "Story"}, "project": {"key": "ABC"}, "parent": {"key": "ABC-2"}, "description": '<a href="https://github.com/org/repo/issues/1">source</a>', "status": {"name": "Open"}}}
        issue = self.request("GET", "/issue/ABC-1?fields=description,parent,project,issuetype,status")
        self.assertEqual(issue["fields"]["parent"]["key"], "ABC-2")
        self.assertEqual(issue["fields"]["project"]["key"], "ABC")
        self.assertEqual(issue["fields"]["issuetype"]["name"], "Story")
        self.assertTrue(issue["fields"]["description"].endswith("\nhttps://github.com/org/repo/issues/1"))
        self.server.results["Atlassian_getJiraIssue"]["key"] = "ABC-999"
        self.request("GET", "/issue/ABC-1?fields=description", ok=False)

    def test_create_issue_maps_adf_parent_and_type(self):
        self.server.results["Atlassian_createJiraIssue"] = {"key": "ABC-10", "id": "10"}
        body = {"fields": {"project": {"key": "ABC"}, "issuetype": {"name": "Story"}, "summary": "Title", "parent": {"key": "ABC-3"}, "description": {"type": "doc", "version": 1, "content": [{"type": "paragraph", "content": [{"type": "text", "text": "Mirrors https://github.com/org/repo/issues/1"}]}]}, "labels": ["gh-issue-1", "loop"]}}
        result = self.request("POST", "/issue", "-d", json.dumps(body))
        self.assertEqual(result["key"], "ABC-10")
        call = [a for n, a in self.server.calls if n == "Atlassian_createJiraIssue"]
        self.assertEqual(len(call), 1)
        self.assertEqual(call[0]["projectKey"], "ABC")
        self.assertEqual(call[0]["parent"], "ABC-3")
        self.assertEqual(call[0]["issueType"], "Story")
        self.assertEqual(call[0]["description"], "Mirrors https://github.com/org/repo/issues/1")
        body["fields"]["description"]["content"] = [{"type": "unsupported"}]
        self.request("POST", "/issue", "-d", json.dumps(body), ok=False)

    def test_create_passes_extra_fields(self):
        self.server.results["Atlassian_createJiraIssue"] = {"key": "ABC-10", "id": "10"}
        extra = [{"name": "Team", "value": "Platform"}]
        body = {"fields": {"project": {"key": "ABC"}, "issuetype": {"name": "Story"}, "summary": "Title"}, "extraFields": extra}
        self.request("POST", "/issue", "-d", json.dumps(body))
        self.assertEqual([a for n, a in self.server.calls if n == "Atlassian_createJiraIssue"][0]["fields"], extra)

    def test_summary_edit_is_confirmed(self):
        self.server.results["Atlassian_editJiraIssue"] = {"unexpected": "non-error response shape"}
        self.server.results["Atlassian_getJiraIssue"] = {"key": "ABC-1", "fields": {"summary": "New title"}}
        self.request("PUT", "/issue/ABC-1", "-d", '{"fields":{"summary":"New title"}}')
        calls = [a for n, a in self.server.calls if n == "Atlassian_editJiraIssue"]
        self.assertEqual(calls[0]["fields"], [{"id": "summary", "value": "New title"}])
        self.request("PUT", "/issue/ABC-1", "-d", '{"fields":{"summary":"Other"}}', ok=False)
        self.request("PUT", "/issue/ABC-1", "-d", '{"fields":{"priority":"High"}}', ok=False)
        self.assertEqual(len([1 for n, _ in self.server.calls if n == "Atlassian_editJiraIssue"]), 2)

    def test_remote_links_are_normalized_and_created_once(self):
        self.server.results["Atlassian_listJiraIssueRemoteIssueLinks"] = [{"id": 7, "relationship": "links to", "object": {"url": "https://github.com/org/repo/issues/1", "title": "Issue"}}]
        links = self.request("GET", "/issue/ABC-1/remotelink")
        self.assertEqual(links, [{"id": 7, "object": {"url": "https://github.com/org/repo/issues/1", "title": "Issue"}}])
        self.server.results["Atlassian_createJiraIssueRemoteIssueLink"] = {"unexpected": "non-error response shape"}
        self.server.results["Atlassian_listJiraIssueRemoteIssueLinks"] = [{"id": 8, "object": {"url": "https://github.com/org/repo/issues/1", "title": "Issue"}}]
        body = {"globalId": "https://github.com/org/repo/issues/1", "object": {"url": "https://github.com/org/repo/issues/1", "title": "Issue"}}
        self.assertEqual(self.request("POST", "/issue/ABC-1/remotelink", "-d", json.dumps(body)), {"id": 8})
        calls = [a for n, a in self.server.calls if n == "Atlassian_createJiraIssueRemoteIssueLink"]
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["url"], body["object"]["url"])
        self.assertNotIn("globalId", calls[0])
        self.server.results["Atlassian_listJiraIssueRemoteIssueLinks"] = [{"id": 7, "object": {"title": "Issue"}}]
        self.request("GET", "/issue/ABC-1/remotelink", ok=False)

    def test_remote_create_requires_unique_readback(self):
        create = "Atlassian_createJiraIssueRemoteIssueLink"
        self.server.results[create] = {}
        link = {"id": 8, "object": {"url": "https://github.com/org/repo/issues/1", "title": "Issue"}}
        body = {"object": {"url": link["object"]["url"], "title": "Issue"}}
        for index, links in enumerate(([], [link, {**link, "id": 9}]), 1):
            self.server.results["Atlassian_listJiraIssueRemoteIssueLinks"] = links
            self.request("POST", "/issue/ABC-1/remotelink", "-d", json.dumps(body), ok=False)
            self.assertEqual(len([1 for name, _ in self.server.calls if name == create]), index)

    def test_lost_write_response_is_not_retried(self):
        self.server.results["Atlassian_listJiraIssueTransitions"] = {"transitions": [{"id": "31", "name": "Begin", "to": {"name": "In Progress"}}]}
        cases = [
            ("Atlassian_createJiraIssueRemoteIssueLink", "/issue/ABC-1/remotelink", {"object": {"url": "https://github.com/org/repo/issues/1", "title": "Issue"}}),
            ("Atlassian_createJiraIssue", "/issue", {"fields": {"project": {"key": "ABC"}, "issuetype": {"name": "Story"}, "summary": "Title"}}),
            ("Atlassian_transitionJiraIssue", "/issue/ABC-1/transitions", {"transition": {"id": "31"}}),
        ]
        for name, path, body in cases:
            with self.subTest(name=name):
                self.server.lose_tool = name
                self.request("POST", path, "-d", json.dumps(body), ok=False)
                self.assertEqual(len([1 for n, _ in self.server.calls if n == name]), 1)

    def test_transition_preserves_target_and_transition_identity(self):
        self.server.results["Atlassian_listJiraIssueTransitions"] = {"transitions": [{"id": "31", "name": "Begin", "to": {"id": "5", "name": "In Progress"}}]}
        self.assertEqual(self.request("GET", "/issue/ABC-1/transitions")["transitions"][0]["to"]["name"], "In Progress")
        self.server.results["Atlassian_transitionJiraIssue"] = {"unexpected": "non-error response shape"}
        self.server.results["Atlassian_getJiraIssue"] = {"key": "ABC-1", "fields": {"status": {"id": "5", "name": "In Progress"}}}
        result = self.request("POST", "/issue/ABC-1/transitions", "-d", '{"transition":{"id":"31"}}')
        self.assertEqual(result["status"]["name"], "In Progress")
        calls = [a for n, a in self.server.calls if n == "Atlassian_transitionJiraIssue"]
        self.assertEqual(calls[0]["transition"], {"id": "31"})
        self.assertNotIn("targetStatus", calls[0])
        self.assertEqual([name for name, _ in self.server.calls[-3:]], ["Atlassian_listJiraIssueTransitions", "Atlassian_transitionJiraIssue", "Atlassian_getJiraIssue"])
        self.server.results["Atlassian_getJiraIssue"]["fields"]["status"]["id"] = "6"
        self.request("POST", "/issue/ABC-1/transitions", "-d", '{"transition":{"id":"31"}}', ok=False)
        self.request("POST", "/issue/ABC-1/transitions", "-d", '{"transition":{"id":"99"}}', ok=False)
        self.assertEqual(len([1 for name, _ in self.server.calls if name == "Atlassian_transitionJiraIssue"]), 2)

    def test_unsupported_routes_and_parameters_fail(self):
        self.request("DELETE", "/issue/ABC-1", ok=False)
        self.request("GET", "/issue/ABC-1/comments", ok=False)
        self.request("GET", "/myself?expand=groups", ok=False)
        self.request("GET", "/search/jql", "--data-urlencode", "jql=project = ABC", "--data-urlencode", "unknown=x", ok=False)


if __name__ == "__main__":
    unittest.main()
