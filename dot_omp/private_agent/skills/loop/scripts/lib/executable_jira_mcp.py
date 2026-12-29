#!/usr/bin/env python3
"""Translate the loop's limited Jira REST calls to the configured Aperture MCP."""

from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


class BridgeError(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


OPENER = build_opener(NoRedirect())
KEY = re.compile(r"[A-Z][A-Z0-9_]*-[0-9]+\Z")
PROJECT = re.compile(r"[A-Z][A-Z0-9_]*\Z")
HOST = re.compile(r"(?=.{1,253}\Z)[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?\Z")
GITHUB_ISSUE = re.compile(r"https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/issues/[0-9]+\Z")


def fail(message):
    raise BridgeError(message)


def json_loads(value):
    def unique_object(pairs):
        result = {}
        for key, item in pairs:
            if key in result:
                fail("duplicate JSON object key")
            result[key] = item
        return result

    def invalid_constant(_):
        fail("non-finite JSON value")

    try:
        return json.loads(value, object_pairs_hook=unique_object, parse_constant=invalid_constant)
    except (ValueError, UnicodeDecodeError):
        fail("malformed JSON from MCP or request")


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def valid_id(value):
    return (isinstance(value, str) and bool(value)) or (isinstance(value, int) and not isinstance(value, bool))


def mcp_config():
    agent_dir = os.environ.get("PI_CODING_AGENT_DIR")
    path = (Path(agent_dir).expanduser() if agent_dir else Path.home() / ".omp" / "agent") / "mcp.json"
    try:
        config = json_loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError):
        fail("cannot read active OMP agent mcp.json")
    if not isinstance(config, dict) or not isinstance(config.get("mcpServers"), dict):
        fail("malformed OMP MCP configuration")
    disabled = config.get("disabledServers", [])
    if not isinstance(disabled, list) or any(not isinstance(x, str) for x in disabled):
        fail("malformed disabled MCP servers")
    server = config["mcpServers"].get("aperture")
    if "aperture" in disabled or not isinstance(server, dict) or server.get("type") != "http":
        fail("active Aperture HTTP MCP server is missing or disabled")
    url = server.get("url")
    if not isinstance(url, str):
        fail("Aperture MCP URL is missing")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        fail("invalid Aperture MCP URL")
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.password or parts.fragment or (port is not None and not 1 <= port <= 65535):
        fail("invalid Aperture MCP URL")
    configured_headers = server.get("headers", {})
    if not isinstance(configured_headers, dict) or any(not isinstance(k, str) or not isinstance(v, str) for k, v in configured_headers.items()):
        fail("invalid Aperture MCP headers")
    reserved = {"accept", "content-type", "mcp-session-id", "mcp-protocol-version"}
    if any(k.lower() in reserved or "\n" in k or "\r" in k or "\n" in v or "\r" in v for k, v in configured_headers.items()):
        fail("invalid or reserved Aperture MCP header")
    return url, configured_headers


def rpc_body(content_type, raw, request_id):
    media = content_type.split(";", 1)[0].strip().lower()
    if media == "application/json":
        responses = [json_loads(raw)]
    elif media == "text/event-stream":
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            fail("invalid UTF-8 in MCP event stream")
        responses, event, data = [], "", []
        for line in (text + "\n\n").splitlines():
            if not line:
                if data and event in ("", "message"):
                    responses.append(json_loads("\n".join(data)))
                event, data = "", []
            elif not line.startswith(":"):
                field, _, value = line.partition(":")
                if value.startswith(" "):
                    value = value[1:]
                if field == "event":
                    event = value
                elif field == "data":
                    data.append(value)
    else:
        fail("unsupported MCP response content type")
    matches = []
    for response in responses:
        if not isinstance(response, dict) or response.get("jsonrpc") != "2.0":
            fail("malformed MCP JSON-RPC envelope")
        if "id" not in response:
            continue
        if type(response["id"]) is not type(request_id) or response["id"] != request_id:
            fail("unexpected MCP response id")
        matches.append(response)
    if len(matches) != 1:
        fail("missing or ambiguous MCP response")
    response = matches[0]
    if ("result" in response) == ("error" in response):
        fail("malformed MCP JSON-RPC result")
    if "error" in response:
        fail("MCP JSON-RPC call failed")
    if not isinstance(response["result"], dict):
        fail("malformed MCP result")
    return response["result"]


class MCP:
    def __init__(self):
        self.url, configured_headers = mcp_config()
        self.headers = {**configured_headers, "Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        self.next_id = 1
        result, headers = self._rpc("initialize", {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "omp-loop-jira", "version": "1.0"},
        })
        version = result.get("protocolVersion")
        session = headers.get("Mcp-Session-Id")
        if version not in ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25") or not nonempty(session):
            fail("MCP initialization did not establish a supported session")
        self.headers["Mcp-Session-Id"] = session
        self.headers["MCP-Protocol-Version"] = version
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"}, notification=True)

    def _post(self, payload, notification=False):
        req = Request(self.url, data=json.dumps(payload, separators=(",", ":")).encode(), headers=self.headers, method="POST")
        try:
            with OPENER.open(req, timeout=45) as response:
                if response.status not in ((200, 202, 204) if notification else (200,)):
                    fail("unexpected MCP HTTP status")
                body = response.read(16 * 1024 * 1024 + 1)
                if len(body) > 16 * 1024 * 1024:
                    fail("MCP response exceeds size limit")
                if notification and body.strip():
                    fail("unexpected MCP notification response")
                return response.headers, body
        except HTTPError as exc:
            fail("MCP HTTP request failed (%s)" % exc.code)
        except (URLError, OSError, TimeoutError, ValueError):
            fail("MCP request failed or its response was lost")

    def _rpc(self, method, params):
        request_id = self.next_id
        self.next_id += 1
        headers, body = self._post({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params})
        return rpc_body(headers.get("Content-Type", ""), body, request_id), headers

    def call(self, name, arguments):
        result, _ = self._rpc("tools/call", {"name": "Atlassian_" + name, "arguments": arguments})
        if "isError" in result and not isinstance(result["isError"], bool):
            fail("malformed MCP tool error flag")
        if result.get("isError"):
            fail("MCP tool returned an error")
        content = result.get("content")
        if not isinstance(content, list) or len(content) != 1 or not isinstance(content[0], dict) or content[0].get("type") != "text" or not isinstance(content[0].get("text"), str):
            fail("malformed MCP tool content")
        envelope = json_loads(content[0]["text"])
        if not isinstance(envelope, dict) or "data" not in envelope or envelope.get("error") or envelope.get("errors") or envelope.get("errorMessages"):
            fail("MCP tool returned a malformed or error envelope")
        data = envelope["data"]
        if isinstance(data, dict) and (data.get("error") or data.get("errors") or data.get("errorMessages") or data.get("repairHint") or data.get("success") is False):
            fail("MCP tool reported an error")
        return data


def site_hostname(site):
    if not isinstance(site, str) or site != site.lower() or not HOST.fullmatch(site) or ".." in site or any(not label or label.startswith("-") or label.endswith("-") for label in site.split(".")):
        fail("Jira site must be a lowercase hostname")
    return site


def accessible_sites(mcp):
    result = mcp.call("getAccessibleAtlassianResources", {})
    if not isinstance(result, dict) or not isinstance(result.get("resources"), list):
        fail("malformed accessible Atlassian resources")
    sites = set()
    for resource in result["resources"]:
        if not isinstance(resource, dict) or not nonempty(resource.get("cloudId")) or not isinstance(resource.get("products"), list):
            fail("malformed accessible Atlassian resource")
        products = resource["products"]
        if any(not isinstance(p, dict) or not nonempty(p.get("id")) or not nonempty(p.get("access")) for p in products):
            fail("malformed Atlassian product access")
        jira = [p for p in products if p["id"] == "jira" and p["access"] in ("read-only", "read-write")]
        if not jira:
            continue
        try:
            parts = urlsplit(resource.get("url", ""))
            port = parts.port
        except (ValueError, TypeError):
            fail("malformed Atlassian resource URL")
        if parts.scheme != "https" or not parts.hostname or parts.username or parts.password or port is not None or parts.path not in ("", "/") or parts.query or parts.fragment:
            fail("malformed Atlassian resource URL")
        host = site_hostname(parts.hostname)
        if host in sites or len(jira) != 1:
            fail("ambiguous accessible Jira resource")
        sites.add(host)
    return sites


def verify_site(mcp, site):
    site = site_hostname(site)
    if site not in accessible_sites(mcp):
        fail("Jira site is not an accessible MCP resource")
    return site


def args_and_path(path, args):
    parts = urlsplit(path)
    if parts.scheme or parts.netloc or parts.fragment or not parts.path.startswith("/"):
        fail("invalid Jira request path")
    try:
        pairs = parse_qsl(parts.query, keep_blank_values=True, strict_parsing=True)
    except ValueError:
        fail("invalid Jira query string")
    body = None
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "-G":
            i += 1
            continue
        if arg in ("--data-urlencode", "-d", "--data", "--data-raw"):
            if i + 1 >= len(args):
                fail("missing curl argument value")
            value = args[i + 1]
            i += 2
            if arg == "--data-urlencode":
                key, sep, val = value.partition("=")
                if not sep or not key:
                    fail("invalid URL-encoded Jira parameter")
                pairs.append((key, val))
            else:
                if body is not None:
                    fail("multiple Jira request bodies")
                body = json_loads(value)
            continue
        fail("unsupported curl argument")
    query = {}
    for key, value in pairs:
        if not key or key in query:
            fail("duplicate or empty Jira query parameter")
        query[key] = value
    return parts.path, query, body


def check_query(query, allowed):
    if set(query) - set(allowed):
        fail("unsupported Jira query parameter")


def fields_arg(query):
    if "fields" not in query:
        return None
    fields = query["fields"].split(",")
    if any(not x or x != x.strip() for x in fields) or len(fields) != len(set(fields)):
        fail("invalid selected Jira fields")
    return fields


class LinkParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.urls = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() == "a":
            for name, value in attrs:
                if name.lower() == "href" and value and GITHUB_ISSUE.fullmatch(value):
                    self.urls.append(value)


def normalize_description(issue):
    fields = issue.get("fields")
    if not isinstance(fields, dict):
        fail("Jira issue has no fields object")
    description = fields.get("description")
    if isinstance(description, str):
        links = re.findall(r"\]\((https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/issues/[0-9]+)\)", description)
        parser = LinkParser()
        try:
            parser.feed(description)
        except (ValueError, AssertionError):
            fail("malformed Jira description HTML")
        links.extend(parser.urls)
        if links:
            fields["description"] = description + "\n" + "\n".join(dict.fromkeys(links))
    return issue


def valid_issue(issue, selected_fields):
    if not isinstance(issue, dict) or not isinstance(issue.get("key"), str) or not KEY.fullmatch(issue["key"]):
        fail("malformed Jira issue")
    issue = normalize_description(issue)
    fields = issue["fields"]
    required = set(selected_fields or ())
    if "summary" in required and not nonempty(fields.get("summary")):
        fail("Jira issue is missing its selected summary")
    for name, member in (("project", "key"), ("issuetype", "name"), ("status", "name")):
        value = fields.get(name)
        if (name in required or value is not None) and (not isinstance(value, dict) or not nonempty(value.get(member))):
            fail("Jira issue is missing its selected " + name)
    parent = fields.get("parent")
    if parent is not None and (not isinstance(parent, dict) or not isinstance(parent.get("key"), str) or not KEY.fullmatch(parent["key"])):
        fail("malformed Jira issue parent")
    description = fields.get("description")
    if description is not None and not isinstance(description, (str, dict, list)):
        fail("malformed Jira issue description")
    return issue


def adf_text(node):
    if not isinstance(node, dict) or not isinstance(node.get("type"), str):
        fail("invalid Jira ADF description")
    kind = node["type"]
    if kind == "text":
        text = node.get("text")
        if not isinstance(text, str):
            fail("invalid Jira ADF text")
        marks = node.get("marks", [])
        if not isinstance(marks, list):
            fail("invalid Jira ADF marks")
        for mark in marks:
            if not isinstance(mark, dict) or mark.get("type") not in ("strong", "em", "underline", "strike", "code", "link"):
                fail("unsupported Jira ADF mark")
            if mark["type"] == "link":
                attrs = mark.get("attrs")
                if not isinstance(attrs, dict) or not nonempty(attrs.get("href")):
                    fail("invalid Jira ADF link")
                if attrs["href"] != text:
                    text += "\n" + attrs["href"] + "\n"
        return text
    if kind == "hardBreak":
        return "\n"
    if kind not in ("doc", "paragraph", "heading", "blockquote", "bulletList", "orderedList", "listItem", "codeBlock"):
        fail("unsupported Jira ADF node")
    children = node.get("content", [])
    if not isinstance(children, list):
        fail("invalid Jira ADF content")
    separator = "\n" if kind in ("doc", "blockquote", "bulletList", "orderedList", "listItem") else ""
    return separator.join(adf_text(child) for child in children)


def issue_create_args(site, body):
    if not isinstance(body, dict) or set(body) - {"extraFields"} != {"fields"} or not isinstance(body["fields"], dict):
        fail("invalid Jira issue creation body")
    extra = body.get("extraFields", [])
    if not isinstance(extra, list) or any(not isinstance(item, dict) or "value" not in item for item in extra):
        fail("invalid extra Jira fields")
    fields = body["fields"]
    if set(fields) - {"project", "issuetype", "summary", "parent", "description", "labels"}:
        fail("unsupported Jira issue creation field")
    project, issue_type = fields.get("project"), fields.get("issuetype")
    if not isinstance(project, dict) or set(project) != {"key"} or not isinstance(project["key"], str) or not PROJECT.fullmatch(project["key"]):
        fail("invalid Jira project in issue creation")
    if not isinstance(issue_type, dict) or set(issue_type) != {"name"} or not nonempty(issue_type["name"]) or not nonempty(fields.get("summary")):
        fail("invalid Jira issue type or summary")
    result = {"cloudId": site, "projectKey": project["key"], "issueType": issue_type["name"], "summary": fields["summary"]}
    if "parent" in fields:
        parent = fields["parent"]
        if not isinstance(parent, dict) or set(parent) != {"key"} or not isinstance(parent["key"], str) or not KEY.fullmatch(parent["key"]):
            fail("invalid Jira issue parent")
        result["parent"] = parent["key"]
    if "description" in fields:
        description = fields["description"]
        if isinstance(description, dict):
            if description.get("type") != "doc" or description.get("version") != 1:
                fail("invalid Jira ADF document")
            description = adf_text(description)
        if not isinstance(description, str):
            fail("invalid Jira issue description")
        result["description"] = description
        result["contentFormat"] = "markdown"
    if "labels" in fields:
        labels = fields["labels"]
        if not isinstance(labels, list) or any(not nonempty(label) for label in labels):
            fail("invalid Jira issue labels")
        result["labels"] = labels
    if extra:
        result["fields"] = extra
    return result


def normalize_links(data):
    if isinstance(data, dict) and isinstance(data.get("links"), list):
        data = data["links"]
    if not isinstance(data, list):
        fail("malformed Jira remote links")
    links = []
    for item in data:
        if not isinstance(item, dict) or not valid_id(item.get("id")):
            fail("malformed Jira remote link id")
        obj = item.get("object", item)
        if not isinstance(obj, dict) or not nonempty(obj.get("url")) or not nonempty(obj.get("title")):
            fail("malformed Jira remote link object")
        links.append({"id": item["id"], "object": {"url": obj["url"], "title": obj["title"]}})
    return links

def get_transitions(mcp, params):
    data = mcp.call("listJiraIssueTransitions", params)
    if not isinstance(data, dict) or not isinstance(data.get("transitions"), list):
        fail("malformed Jira transitions")
    for transition in data["transitions"]:
        if not isinstance(transition, dict) or not valid_id(transition.get("id")) or not nonempty(transition.get("name")) or not isinstance(transition.get("to"), dict) or not nonempty(transition["to"].get("name")):
            fail("malformed Jira transition")
    return data


def request(mcp, site, method, path, args):
    path, query, body = args_and_path(path, args)
    if method not in ("GET", "POST", "PUT"):
        fail("unsupported Jira method")
    if (method == "GET") != (body is None):
        fail("invalid Jira request body")
    base = {"cloudId": site}
    if method == "GET" and path == "/myself":
        check_query(query, ())
        result = mcp.call("getJiraCurrentUser", base)
        if not isinstance(result, dict) or not nonempty(result.get("displayName")) or not nonempty(result.get("accountId")):
            fail("malformed Jira identity")
        return result
    match = re.fullmatch(r"/project/([A-Z][A-Z0-9_]*)", path)
    if method == "GET" and match:
        check_query(query, ())
        project = match.group(1)
        start, seen, found = 0, set(), None
        while True:
            page = mcp.call("listJiraProjects", {**base, "query": project, "startAt": start, "maxResults": 100})
            if not isinstance(page, dict) or not isinstance(page.get("values"), list) or not isinstance(page.get("isLast"), bool):
                fail("malformed Jira project page")
            for item in page["values"]:
                if not isinstance(item, dict) or not nonempty(item.get("key")) or not nonempty(item.get("name")):
                    fail("malformed Jira project")
                if item["key"] in seen:
                    fail("ambiguous or repeated Jira project page")
                seen.add(item["key"])
                if item["key"] == project:
                    found = item
            if page["isLast"]:
                if found is None:
                    fail("Jira project is not accessible")
                return found
            count = len(page["values"])
            if count == 0:
                fail("incomplete Jira project pagination")
            start += count
    if method == "GET" and path == "/search/jql":
        check_query(query, ("jql", "fields", "maxResults", "nextPageToken"))
        if not nonempty(query.get("jql")):
            fail("missing Jira JQL")
        params = {**base, "jql": query["jql"], "view": "full"}
        fields = fields_arg(query)
        if fields is not None:
            params["fields"] = fields
        if "maxResults" in query:
            if not re.fullmatch(r"[0-9]+", query["maxResults"]) or not 1 <= int(query["maxResults"]) <= 100:
                fail("invalid Jira search page size")
            params["maxResults"] = int(query["maxResults"])
        if "nextPageToken" in query:
            if not nonempty(query["nextPageToken"]):
                fail("invalid Jira page token")
            params["nextPageToken"] = query["nextPageToken"]
        page = mcp.call("searchJiraIssuesUsingJql", params)
        if not isinstance(page, dict) or not isinstance(page.get("issues"), list) or not isinstance(page.get("isLast"), bool):
            fail("malformed Jira search page")
        if not page["isLast"] and not nonempty(page.get("nextPageToken")):
            fail("incomplete Jira search pagination")
        page["issues"] = [valid_issue(item, fields) for item in page["issues"]]
        if page["isLast"]:
            page.pop("nextPageToken", None)
        return page
    if method == "POST" and path == "/issue":
        check_query(query, ())
        params = issue_create_args(site, body)
        result = mcp.call("createJiraIssue", params)
        if not isinstance(result, dict) or not isinstance(result.get("key"), str) or not KEY.fullmatch(result["key"]) or result["key"].split("-", 1)[0] != params["projectKey"]:
            fail("Jira create response did not identify the created issue")
        return result
    match = re.fullmatch(r"/issue/([A-Z][A-Z0-9_]*-[0-9]+)(?:/(remotelink|transitions))?", path)
    if not match:
        fail("unsupported Jira request path")
    key, operation = match.groups()
    params = {**base, "issueIdOrKey": key}
    if method == "GET" and operation is None:
        check_query(query, ("fields",))
        params["view"] = "full"
        fields = fields_arg(query)
        if fields is not None:
            params["fields"] = fields
        issue = valid_issue(mcp.call("getJiraIssue", params), fields)
        if issue["key"] != key:
            fail("Jira returned a different issue")
        return issue
    check_query(query, ())
    if method == "PUT" and operation is None:
        if not isinstance(body, dict) or set(body) != {"fields"} or not isinstance(body["fields"], dict) or set(body["fields"]) != {"summary"} or not nonempty(body["fields"]["summary"]):
            fail("only the Jira summary can be edited")
        summary = body["fields"]["summary"]
        mcp.call("editJiraIssue", {**params, "fields": [{"id": "summary", "value": summary}]})
        issue = valid_issue(mcp.call("getJiraIssue", {**params, "fields": ["summary"], "view": "full"}), ["summary"])
        if issue["key"] != key or issue["fields"]["summary"] != summary:
            fail("Jira summary edit could not be confirmed")
        return {"key": key}
    if method == "GET" and operation == "remotelink":
        return normalize_links(mcp.call("listJiraIssueRemoteIssueLinks", params))
    if method == "POST" and operation == "remotelink":
        if not isinstance(body, dict) or set(body) - {"globalId", "object", "relationship"} or not isinstance(body.get("object"), dict):
            fail("invalid Jira remote link body")
        obj = body["object"]
        if set(obj) - {"url", "title", "summary"} or not nonempty(obj.get("url")) or not nonempty(obj.get("title")):
            fail("invalid Jira remote link object")
        parsed = urlsplit(obj["url"])
        if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
            fail("invalid Jira remote link URL")
        if "globalId" in body and body["globalId"] != obj["url"]:
            fail("unsupported Jira remote link globalId")
        params.update({"url": obj["url"], "title": obj["title"]})
        for name, source in (("summary", obj), ("relationship", body)):
            if name in source:
                if not nonempty(source[name]):
                    fail("invalid Jira remote link " + name)
                params[name] = source[name]
        mcp.call("createJiraIssueRemoteIssueLink", params)
        links = normalize_links(mcp.call("listJiraIssueRemoteIssueLinks", {**base, "issueIdOrKey": key}))
        matches = [link for link in links if link["object"]["url"] == obj["url"]]
        if len(matches) != 1:
            fail("Jira remote link could not be uniquely confirmed")
        return {"id": matches[0]["id"]}
    if method == "GET" and operation == "transitions":
        return get_transitions(mcp, params)
    if method == "POST" and operation == "transitions":
        if not isinstance(body, dict) or set(body) != {"transition"} or not isinstance(body["transition"], dict) or set(body["transition"]) != {"id"} or not valid_id(body["transition"]["id"]):
            fail("invalid Jira transition body")
        transition_id = str(body["transition"]["id"])
        transitions = get_transitions(mcp, params)["transitions"]
        matches = [transition for transition in transitions if str(transition["id"]) == transition_id]
        if len(matches) != 1:
            fail("Jira transition is unavailable or ambiguous")
        target = matches[0]["to"]
        if "id" in target and not valid_id(target["id"]):
            fail("malformed Jira transition target")
        mcp.call("transitionJiraIssue", {**params, "transition": {"id": transition_id}})
        issue = valid_issue(mcp.call("getJiraIssue", {**params, "fields": ["status"], "view": "full"}), ["status"])
        status = issue["fields"]["status"]
        if issue["key"] != key or status["name"] != target["name"] or ("id" in target and (not valid_id(status.get("id")) or str(status["id"]) != str(target["id"]))):
            fail("Jira transition destination could not be confirmed")
        return {"status": status}
    fail("unsupported Jira request method or path")


def main(argv):
    if not argv or argv[0] not in ("discover-site", "verify-site", "request"):
        fail("usage: jira_mcp.py discover-site | verify-site SITE | request SITE METHOD PATH [curl args]")
    command = argv[0]
    if command == "discover-site" and len(argv) != 1 or command == "verify-site" and len(argv) != 2 or command == "request" and len(argv) < 4:
        fail("invalid jira_mcp.py arguments")
    mcp = MCP()
    if command == "discover-site":
        sites = accessible_sites(mcp)
        if len(sites) != 1:
            fail("expected exactly one accessible Jira site; select a site explicitly")
        print(next(iter(sites)))
    elif command == "verify-site":
        print(verify_site(mcp, argv[1]))
    else:
        site = verify_site(mcp, argv[1])
        print(json.dumps(request(mcp, site, argv[2], argv[3], argv[4:]), ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except BridgeError as exc:
        print("jira_mcp: " + str(exc), file=sys.stderr)
        sys.exit(1)
