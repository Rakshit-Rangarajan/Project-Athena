"""Jira issue lookup and explicitly confirmed worklogs."""

import base64
import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener


class JiraError(Exception):
    """An error suitable for displaying without credentials or response bodies."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class JiraClient:
    def __init__(self, connection):
        self.cloud = connection["kind"] == "cloud"
        self.base = connection["url"] + ("/rest/api/3" if self.cloud else "/rest/api/2")
        if self.cloud:
            credentials = f'{connection["email"]}:{connection["token"]}'.encode()
            self.authorization = "Basic " + base64.b64encode(credentials).decode("ascii")
        else:
            self.authorization = "Bearer " + connection["token"]
        self.opener = build_opener(NoRedirect())

    def request(self, path, payload=None):
        request = Request(self.base + path, data=None if payload is None else json.dumps(payload).encode(),
                          headers={"Authorization": self.authorization, "Accept": "application/json",
                                   "Content-Type": "application/json"})
        try:
            with self.opener.open(request, timeout=12) as response:
                return json.load(response)
        except HTTPError as error:
            if error.code in (401, 403):
                raise JiraError("Jira rejected access. Check your Quick Connect credentials and Jira permissions.") from None
            raise JiraError(f"Jira returned HTTP {error.code}. Check the Jira URL and issue permissions.") from None
        except (URLError, OSError, ValueError):
            raise JiraError("Athena could not read Jira's response. Check Jira and your network.") from None

    def find_issues(self, description, explicit_key=None):
        if explicit_key:
            issue = self.request("/issue/" + quote(explicit_key, safe="") + "?fields=summary")
            return [(issue["key"], issue["fields"]["summary"])]
        stop_words = {"about", "been", "doing", "fixed", "fixing", "from", "have", "into",
                      "that", "their", "this", "with", "worked", "working"}
        words = list(dict.fromkeys(re.findall(r"\b[a-z0-9]{3,}\b", description.lower())))
        words = [word for word in words if word not in stop_words][:8]
        if not words:
            return []
        jql = " OR ".join(f'summary ~ "{word}"' for word in words) + " ORDER BY updated DESC"
        data = self.request("/search/jql" if self.cloud else "/search", {
            "jql": jql, "fields": ["summary"], "maxResults": 25,
        })
        results = [(issue["key"], issue["fields"]["summary"]) for issue in data["issues"]]
        results.sort(key=lambda issue: -len(set(re.findall(r"\w+", issue[1].lower())) & set(words)))
        return results[:5]

    def log_work(self, issue_key, description, minutes, started):
        comment = description
        if self.cloud:
            comment = {"version": 1, "type": "doc", "content": [
                {"type": "paragraph", "content": [{"type": "text", "text": description}]},
            ]}
        return self.request("/issue/" + quote(issue_key, safe="") + "/worklog?adjustEstimate=leave", {
            "timeSpentSeconds": minutes * 60,
            "started": started.strftime("%Y-%m-%dT%H:%M:%S.000%z"),
            "comment": comment,
        })["id"]
