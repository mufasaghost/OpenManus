import asyncio
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from typing import Optional

from app.tool.base import BaseTool, ToolResult


GITHUB_API_BASE = "https://api.github.com"


class GitHub(BaseTool):
    name: str = "github"
    description: str = """Interact with the GitHub REST API to fetch public information about repositories.
Use this tool to look up repository details, search repositories, list issues or pull requests, and read file contents.
Set the GITHUB_TOKEN environment variable to raise rate limits and access private repositories you are authorized to view.
"""
    parameters: dict = {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "description": "(required) The GitHub operation to perform.",
                "enum": [
                    "get_repo",
                    "search_repos",
                    "list_issues",
                    "list_pull_requests",
                    "get_file",
                ],
            },
            "repo": {
                "type": "string",
                "description": "(required for get_repo, list_issues, list_pull_requests, get_file) Repository in 'owner/name' format, e.g. 'mannaandpoem/OpenManus'.",
            },
            "query": {
                "type": "string",
                "description": "(required for search_repos) The search query string.",
            },
            "path": {
                "type": "string",
                "description": "(required for get_file) Path to the file within the repository.",
            },
            "ref": {
                "type": "string",
                "description": "(optional for get_file) The branch, tag, or commit SHA. Defaults to the repository's default branch.",
            },
            "state": {
                "type": "string",
                "description": "(optional for list_issues and list_pull_requests) Filter by state. Default is 'open'.",
                "enum": ["open", "closed", "all"],
                "default": "open",
            },
            "num_results": {
                "type": "integer",
                "description": "(optional) Maximum number of items to return for list/search actions. Default is 10.",
                "default": 10,
            },
        },
        "required": ["action"],
    }

    async def execute(
        self,
        action: str,
        repo: Optional[str] = None,
        query: Optional[str] = None,
        path: Optional[str] = None,
        ref: Optional[str] = None,
        state: str = "open",
        num_results: int = 10,
        **kwargs,
    ) -> ToolResult:
        """Execute a GitHub API request and return the result.

        Args:
            action (str): The GitHub operation to perform.
            repo (str, optional): Repository in 'owner/name' format.
            query (str, optional): Search query for the search_repos action.
            path (str, optional): File path within the repository for get_file.
            ref (str, optional): Branch, tag, or commit SHA for get_file.
            state (str, optional): State filter for issues / pull requests.
            num_results (int, optional): Maximum number of items to return.

        Returns:
            ToolResult: The formatted response or an error message.
        """
        try:
            if action == "get_repo":
                if not repo:
                    return ToolResult(error="'repo' is required for get_repo.")
                return await self._get_repo(repo)
            elif action == "search_repos":
                if not query:
                    return ToolResult(error="'query' is required for search_repos.")
                return await self._search_repos(query, num_results)
            elif action == "list_issues":
                if not repo:
                    return ToolResult(error="'repo' is required for list_issues.")
                return await self._list_issues(repo, state, num_results)
            elif action == "list_pull_requests":
                if not repo:
                    return ToolResult(
                        error="'repo' is required for list_pull_requests."
                    )
                return await self._list_pull_requests(repo, state, num_results)
            elif action == "get_file":
                if not repo or not path:
                    return ToolResult(
                        error="'repo' and 'path' are required for get_file."
                    )
                return await self._get_file(repo, path, ref)
            else:
                return ToolResult(error=f"Unknown action: {action}")
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", errors="replace")
            return ToolResult(
                error=f"GitHub API request failed ({e.code} {e.reason}): {detail}"
            )
        except urllib.error.URLError as e:
            return ToolResult(error=f"Network error contacting GitHub: {e.reason}")
        except Exception as e:
            return ToolResult(error=f"Unexpected error: {str(e)}")

    async def _request(self, url: str) -> dict:
        """Perform a GET request against the GitHub API in a thread pool."""
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "OpenManus-GitHubTool",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        token = os.getenv("GITHUB_TOKEN")
        if token:
            headers["Authorization"] = f"Bearer {token}"

        request = urllib.request.Request(url, headers=headers)

        def _send() -> dict:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.loads(response.read().decode("utf-8"))

        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, _send)

    async def _get_repo(self, repo: str) -> ToolResult:
        data = await self._request(f"{GITHUB_API_BASE}/repos/{repo}")
        lines = [
            f"Repository: {data.get('full_name')}",
            f"Description: {data.get('description') or 'N/A'}",
            f"Stars: {data.get('stargazers_count')} | Forks: {data.get('forks_count')} | Open issues: {data.get('open_issues_count')}",
            f"Language: {data.get('language') or 'N/A'}",
            f"Default branch: {data.get('default_branch')}",
            f"URL: {data.get('html_url')}",
        ]
        return ToolResult(output="\n".join(lines))

    async def _search_repos(self, query: str, num_results: int) -> ToolResult:
        params = urllib.parse.urlencode(
            {"q": query, "per_page": max(1, min(num_results, 100))}
        )
        data = await self._request(f"{GITHUB_API_BASE}/search/repositories?{params}")
        items = data.get("items", [])[:num_results]
        if not items:
            return ToolResult(output=f"No repositories found for query: {query}")
        lines = [f"Found {data.get('total_count', 0)} repositories. Top results:"]
        for item in items:
            lines.append(
                f"- {item.get('full_name')} (⭐ {item.get('stargazers_count')}): "
                f"{item.get('description') or 'No description'}"
            )
        return ToolResult(output="\n".join(lines))

    async def _list_issues(
        self, repo: str, state: str, num_results: int
    ) -> ToolResult:
        params = urllib.parse.urlencode(
            {"state": state, "per_page": max(1, min(num_results, 100))}
        )
        data = await self._request(f"{GITHUB_API_BASE}/repos/{repo}/issues?{params}")
        # The issues endpoint also returns pull requests; filter them out.
        issues = [item for item in data if "pull_request" not in item][:num_results]
        if not issues:
            return ToolResult(output=f"No {state} issues found for {repo}.")
        lines = [f"{state.capitalize()} issues for {repo}:"]
        for issue in issues:
            lines.append(
                f"- #{issue.get('number')} {issue.get('title')} "
                f"(by {issue.get('user', {}).get('login')})"
            )
        return ToolResult(output="\n".join(lines))

    async def _list_pull_requests(
        self, repo: str, state: str, num_results: int
    ) -> ToolResult:
        params = urllib.parse.urlencode(
            {"state": state, "per_page": max(1, min(num_results, 100))}
        )
        data = await self._request(f"{GITHUB_API_BASE}/repos/{repo}/pulls?{params}")
        pulls = data[:num_results]
        if not pulls:
            return ToolResult(output=f"No {state} pull requests found for {repo}.")
        lines = [f"{state.capitalize()} pull requests for {repo}:"]
        for pr in pulls:
            lines.append(
                f"- #{pr.get('number')} {pr.get('title')} "
                f"(by {pr.get('user', {}).get('login')})"
            )
        return ToolResult(output="\n".join(lines))

    async def _get_file(
        self, repo: str, path: str, ref: Optional[str]
    ) -> ToolResult:
        import base64

        url = f"{GITHUB_API_BASE}/repos/{repo}/contents/{path.lstrip('/')}"
        if ref:
            url += f"?{urllib.parse.urlencode({'ref': ref})}"
        data = await self._request(url)

        if isinstance(data, list):
            names = "\n".join(f"- {entry.get('name')}" for entry in data)
            return ToolResult(output=f"Directory listing for {path}:\n{names}")

        if data.get("encoding") == "base64" and data.get("content"):
            content = base64.b64decode(data["content"]).decode(
                "utf-8", errors="replace"
            )
            return ToolResult(
                output=f"Contents of {repo}/{path}:\n\n{content}"
            )
        return ToolResult(
            output=f"Could not decode file contents for {repo}/{path}."
        )
