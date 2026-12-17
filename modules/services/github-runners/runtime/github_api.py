"""Minimal GitHub REST adapter for the runner runtime."""

import json
import time
from datetime import datetime
from threading import Lock
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class GithubRunnerAPI:
    def __init__(self, org, repository, runner_group_id, token, pool_label=None):
        self.org = quote(org, safe="")
        self.repository = quote(repository, safe="")
        self.runner_group_id = int(runner_group_id)
        self.token = token
        self.pool_label = pool_label
        self.http = build_opener(NoRedirects())

    def _request(self, method, path, payload=None):
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = Request(
            f"https://api.github.com{path}",
            data=data,
            method=method,
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {self.token()}",
                "Content-Type": "application/json",
                "User-Agent": "cicd-foundation-runner-runtime",
                "X-GitHub-Api-Version": "2026-03-10",
            },
        )
        try:
            with self.http.open(request, timeout=10) as response:
                return None if response.status == 204 else json.load(response)
        except HTTPError as error:
            if error.code == 401 and isinstance(self.token, InstallationToken):
                self.token.invalidate()
            raise

    def generate_jit_config(self, name):
        return self._request("POST", f"/orgs/{self.org}/actions/runners/generate-jitconfig", {
            "name": name,
            "runner_group_id": self.runner_group_id,
            "labels": ["self-hosted", "linux", "azure-private"] + ([self.pool_label] if self.pool_label else []),
            "work_folder": "_work",
        })

    def get_job(self, job_id):
        return self._request("GET", f"/repos/{self.org}/{self.repository}/actions/jobs/{int(job_id)}")

    def delete_runner_if_present(self, runner_id):
        try:
            self._request("DELETE", f"/orgs/{self.org}/actions/runners/{int(runner_id)}")
        except HTTPError as error:
            if error.code != 404:
                raise

    def group_runner_count(self):
        path = f"/orgs/{self.org}/actions/runner-groups/{self.runner_group_id}/runners"
        if not self.pool_label:
            return int(self._request("GET", path + "?per_page=1")["total_count"])
        count, page = 0, 1
        while True:
            result = self._request("GET", path + f"?per_page=100&page={page}")
            runners = result["runners"]
            for runner in runners:
                labels = {label.get("name", "") for label in runner.get("labels", [])}
                if self.pool_label in labels or not any(name.startswith("pool-") for name in labels):
                    count += 1
            if len(runners) < 100:
                return count
            page += 1


class InstallationToken:
    def __init__(self, app_id, installation_id, key, secondary_key=None):
        self.app_id = int(app_id)
        self.installation_id = int(installation_id)
        self.key = key
        self.secondary_key = secondary_key
        self._lock = Lock()
        self._token = None
        self._expires = 0
        self.http = build_opener(NoRedirects())

    def app_jwt(self, key=None):
        import jwt
        now = int(time.time())
        return jwt.encode({"iss": str(self.app_id), "iat": now - 30, "exp": now + 480},
                          self.key if key is None else key, algorithm="RS256")

    def __call__(self):
        from jwt.exceptions import InvalidKeyError

        with self._lock:
            if self._token and time.time() + 60 < self._expires:
                return self._token
            try:
                response = self._exchange(self.app_jwt())
            except (HTTPError, InvalidKeyError) as error:
                if not self.secondary_key or (isinstance(error, HTTPError) and error.code != 401):
                    raise
                if isinstance(error, HTTPError):
                    error.close()
                response = self._exchange(self.app_jwt(self.secondary_key))
            expires = datetime.fromisoformat(response["expires_at"].replace("Z", "+00:00")).timestamp()
            self._token, self._expires = response["token"], expires
            return self._token

    def invalidate(self):
        with self._lock:
            self._token = None
            self._expires = 0

    def _exchange(self, token):
        request = Request(
            f"https://api.github.com/app/installations/{self.installation_id}/access_tokens",
            data=b"{}", method="POST", headers={
                "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2026-03-10", "Content-Type": "application/json",
            },
        )
        with self.http.open(request, timeout=10) as response:
            return json.load(response)
