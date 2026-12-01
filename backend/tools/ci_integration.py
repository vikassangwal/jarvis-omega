"""
JARVIS OMEGA - CI Integration
GitHub Actions, GitLab CI, and other CI/CD platform integration
"""

import asyncio
import base64
import json
import os
import yaml
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Optional

from ..tools.github.client import GitHubAPIClient


class CIPlatform(str, Enum):
    """CI/CD platforms"""
    GITHUB_ACTIONS = "github_actions"
    GITLAB_CI = "gitlab_ci"
    JENKINS = "jenkins"
    CIRCLECI = "circleci"
    AZURE_DEVOPS = "azure_devops"


class WorkflowEvent(str, Enum):
    """GitHub Actions workflow events"""
    PUSH = "push"
    PULL_REQUEST = "pull_request"
    RELEASE = "release"
    SCHEDULE = "schedule"
    WORKFLOW_DISPATCH = "workflow_dispatch"
    REPOSITORY_DISPATCH = "repository_dispatch"


@dataclass
class CIConfig:
    """CI configuration"""
    platform: CIPlatform = CIPlatform.GITHUB_ACTIONS
    # GitHub Actions
    github_repo: str = ""
    github_token: str = ""
    # GitLab
    gitlab_project_id: str = ""
    gitlab_token: str = ""
    gitlab_url: str = "https://gitlab.com"


@dataclass
class WorkflowJob:
    """CI job definition"""
    name: str
    runs_on: str = "ubuntu-latest"
    steps: list[dict] = field(default_factory=list)
    needs: list[str] = field(default_factory=list)
    if_condition: str = ""
    timeout_minutes: int = 60
    env: dict = field(default_factory=dict)
    services: dict = field(default_factory=dict)


@dataclass
class Workflow:
    """CI workflow definition"""
    name: str
    on: dict = field(default_factory=dict)  # Event triggers
    jobs: dict[str, WorkflowJob] = field(default_factory=dict)
    permissions: dict = field(default_factory=dict)
    env: dict = field(default_factory=dict)


@dataclass
class PipelineRun:
    """Pipeline execution result"""
    id: str
    workflow_name: str
    status: str  # queued, in_progress, completed, cancelled
    conclusion: str = ""  # success, failure, cancelled, skipped, timed_out
    branch: str = ""
    commit_sha: str = ""
    started_at: datetime = None
    completed_at: datetime = None
    url: str = ""
    jobs: list[dict] = field(default_factory=list)


class CIIntegration:
    """
    CI/CD platform integration.
    Creates, manages, and monitors pipelines.
    """

    def __init__(self, config: CIConfig = None):
        self.config = config or CIConfig()
        self._github_client = None
        if self.config.github_token:
            from ..tools.github.auth import GitHubAuth
            from ..tools.github.client import GitHubAPIClient
            self._github_client = GitHubAPIClient(GitHubAuth.from_token(self.config.github_token))

    # Workflow generation

    def create_python_workflow(
        self,
        name: str = "Python CI",
        python_versions: list[str] = None,
        test_command: str = "pytest",
        lint_command: str = "ruff check .",
        type_check_command: str = "mypy .",
        extra_steps: list[dict] = None,
    ) -> Workflow:
        """Create Python CI workflow"""
        if python_versions is None:
            python_versions = ["3.11", "3.12"]

        jobs = {}

        # Test job matrix
        test_steps = [
            {"uses": "actions/checkout@v4"},
            {"name": "Set up Python", "uses": "actions/setup-python@v5", "with": {"python-version": "${{ matrix.python-version }}"}},
            {"name": "Cache pip", "uses": "actions/cache@v4", "with": {"path": "~/.cache/pip", "key": "${{ runner.os }}-pip-${{ hashFiles('requirements.txt') }}", "restore-keys": "${{ runner.os }}-pip-"}},
            {"name": "Install dependencies", "run": "pip install -r requirements.txt"},
            {"name": "Run tests", "run": test_command},
        ]

        if lint_command:
            test_steps.append({"name": "Lint", "run": lint_command})
        if type_check_command:
            test_steps.append({"name": "Type check", "run": type_check_command})
        if extra_steps:
            test_steps.extend(extra_steps)

        jobs["test"] = WorkflowJob(
            name="Test",
            runs_on="ubuntu-latest",
            steps=test_steps,
            needs=[],
        )

        # Build job (optional)
        if Path("pyproject.toml").exists() or Path("setup.py").exists():
            jobs["build"] = WorkflowJob(
                name="Build",
                runs_on="ubuntu-latest",
                steps=[
                    {"uses": "actions/checkout@v4"},
                    {"name": "Set up Python", "uses": "actions/setup-python@v5", "with": {"python-version": "3.11"}},
                    {"name": "Install build", "run": "pip install build"},
                    {"name": "Build package", "run": "python -m build"},
                    {"name": "Upload artifacts", "uses": "actions/upload-artifact@v4", "with": {"name": "dist", "path": "dist/"}},
                ],
                needs=["test"],
            )

        return Workflow(
            name=name,
            on={
                "push": {"branches": ["main", "master"]},
                "pull_request": {"branches": ["main", "master"]},
            },
            jobs=jobs,
        )

    def create_node_workflow(
        self,
        name: str = "Node CI",
        node_versions: list[str] = None,
        test_command: str = "npm test",
        lint_command: str = "npm run lint",
        build_command: str = "npm run build",
    ) -> Workflow:
        """Create Node.js CI workflow"""
        if node_versions is None:
            node_versions = ["18", "20", "22"]

        jobs = {}

        test_steps = [
            {"uses": "actions/checkout@v4"},
            {"name": "Set up Node", "uses": "actions/setup-node@v4", "with": {"node-version": "${{ matrix.node-version }}", "cache": "npm"}},
            {"name": "Install dependencies", "run": "npm ci"},
            {"name": "Run tests", "run": test_command},
        ]

        if lint_command:
            test_steps.append({"name": "Lint", "run": lint_command})

        jobs["test"] = WorkflowJob(
            name="Test",
            runs_on="ubuntu-latest",
            steps=test_steps,
        )

        if build_command:
            jobs["build"] = WorkflowJob(
                name="Build",
                runs_on="ubuntu-latest",
                steps=[
                    {"uses": "actions/checkout@v4"},
                    {"name": "Set up Node", "uses": "actions/setup-node@v4", "with": {"node-version": "20", "cache": "npm"}},
                    {"name": "Install dependencies", "run": "npm ci"},
                    {"name": "Build", "run": build_command},
                    {"name": "Upload artifacts", "uses": "actions/upload-artifact@v4", "with": {"name": "build", "path": "dist/"}},
                ],
                needs=["test"],
            )

        return Workflow(
            name=name,
            on={"push": {"branches": ["main"]}, "pull_request": {"branches": ["main"]}},
            jobs=jobs,
        )

    def create_docker_workflow(
        self,
        name: str = "Docker CI",
        image_name: str = "",
        registry: str = "ghcr.io",
        dockerfile: str = "Dockerfile",
        platforms: list[str] = None,
    ) -> Workflow:
        """Create Docker build workflow"""
        if not image_name:
            image_name = f"{self.config.github_repo}"

        if platforms is None:
            platforms = ["linux/amd64", "linux/arm64"]

        return Workflow(
            name=name,
            on={
                "push": {"branches": ["main"], "tags": ["v*"]},
                "pull_request": {"branches": ["main"]},
            },
            jobs={
                "build": WorkflowJob(
                    name="Build and Push",
                    runs_on="ubuntu-latest",
                    steps=[
                        {"uses": "actions/checkout@v4"},
                        {"name": "Set up Docker Buildx", "uses": "docker/setup-buildx-action@v3"},
                        {"name": "Login to Registry", "uses": "docker/login-action@v3", "with": {"registry": registry, "username": "${{ github.actor }}", "password": "${{ secrets.GITHUB_TOKEN }}"}},
                        {"name": "Extract metadata", "id": "meta", "uses": "docker/metadata-action@v5", "with": {"images": f"{registry}/{image_name}"}},
                        {"name": "Build and push", "uses": "docker/build-push-action@v5", "with": {"context": ".", "file": dockerfile, "platforms": ",".join(platforms), "push": "${{ github.event_name != 'pull_request' }}", "tags": "${{ steps.meta.outputs.tags }}", "labels": "${{ steps.meta.outputs.labels }}", "cache-from": "type=gha", "cache-to": "type=gha,mode=max"}},
                    ],
                ),
            },
        )

    def create_release_workflow(
        self,
        name: str = "Release",
        build_workflows: list[str] = None,
    ) -> Workflow:
        """Create release workflow"""
        return Workflow(
            name=name,
            on={"release": {"types": ["published"]}},
            jobs={
                "release": WorkflowJob(
                    name="Create Release",
                    runs_on="ubuntu-latest",
                    steps=[
                        {"uses": "actions/checkout@v4"},
                        {"name": "Generate Changelog", "run": "git log --pretty=format:'- %s' $(git describe --tags --abbrev=0)..HEAD > CHANGELOG.md"},
                        {"name": "Upload Release Assets", "uses": "actions/upload-release-asset@v1", "with": {"upload_url": "${{ github.event.release.upload_url }}", "asset_path": "CHANGELOG.md", "asset_name": "CHANGELOG.md", "asset_content_type": "text/markdown"}},
                    ],
                ),
            },
        )

    def workflow_to_yaml(self, workflow: Workflow) -> str:
        """Convert Workflow to YAML"""
        data = {
            "name": workflow.name,
            "on": workflow.on,
            "permissions": workflow.permissions,
            "env": workflow.env,
            "jobs": {},
        }

        for job_name, job in workflow.jobs.items():
            job_data = {
                "name": job.name,
                "runs-on": job.runs_on,
                "steps": job.steps,
            }
            if job.needs:
                job_data["needs"] = job.needs
            if job.if_condition:
                job_data["if"] = job.if_condition
            if job.timeout_minutes != 60:
                job_data["timeout-minutes"] = job.timeout_minutes
            if job.env:
                job_data["env"] = job.env
            if job.services:
                job_data["services"] = job.services

            data["jobs"][job_name] = job_data

        return yaml.dump(data, sort_keys=False, default_flow_style=False)

    def save_workflow(self, workflow: Workflow, path: str = ".github/workflows"):
        """Save workflow to file"""
        workflow_dir = Path(path)
        workflow_dir.mkdir(parents=True, exist_ok=True)

        filename = workflow.name.lower().replace(" ", "-") + ".yml"
        filepath = workflow_dir / filename

        yaml_content = self.workflow_to_yaml(workflow)
        filepath.write_text(yaml_content)

        return filepath

    # GitHub Actions integration

    async def get_workflow_runs(
        self,
        workflow_name: str = None,
        status: str = None,
        limit: int = 20,
    ) -> list[PipelineRun]:
        """Get workflow runs from GitHub Actions"""
        if not self._github_client:
            return []

        runs = await self._github_client.get_workflow_runs(
            self.config.github_repo,
            workflow_id=None,  # Would need to map name to ID
            status=status,
        )

        pipeline_runs = []
        for run in runs[:limit]:
            pipeline_runs.append(PipelineRun(
                id=str(run.id),
                workflow_name=run.name,
                status=run.status,
                conclusion=run.conclusion or "",
                branch=run.head_branch,
                commit_sha=run.head_sha,
                started_at=run.created_at,
                completed_at=run.updated_at,
                url=run.html_url,
            ))

        return pipeline_runs

    async def trigger_workflow(
        self,
        workflow_name: str,
        ref: str = "main",
        inputs: dict = None,
    ) -> bool:
        """Trigger workflow dispatch"""
        if not self._github_client:
            return False

        # Get workflow ID
        workflows = await self._github_client.get_workflow_runs(self.config.github_repo)
        # Would need to find workflow by name
        return False

    async def get_workflow_run_logs(self, run_id: int) -> dict:
        """Get logs for workflow run"""
        if not self._github_client:
            return {}

        # Would use GitHub API to get logs
        return {}

    async def rerun_workflow(self, run_id: int) -> bool:
        """Rerun failed workflow"""
        if not self._github_client:
            return False
        return False

    async def cancel_workflow(self, run_id: int) -> bool:
        """Cancel running workflow"""
        if not self._github_client:
            return False
        return False

    # Status monitoring

    async def wait_for_workflow(
        self,
        workflow_name: str,
        ref: str = "main",
        timeout: int = 600,
        poll_interval: int = 30,
    ) -> PipelineRun:
        """Wait for workflow to complete"""
        start_time = asyncio.get_event_loop().time()

        while (asyncio.get_event_loop().time() - start_time) < timeout:
            runs = await self.get_workflow_runs(workflow_name, limit=5)
            for run in runs:
                if run.branch == ref and run.status == "completed":
                    return run
                elif run.branch == ref and run.status == "in_progress":
                    # Still running
                    pass

            await asyncio.sleep(poll_interval)

        # Timeout
        return PipelineRun(id="", workflow_name=workflow_name, status="timeout")

    async def get_latest_run_status(self, workflow_name: str, branch: str = "main") -> Optional[PipelineRun]:
        """Get latest run status for workflow on branch"""
        runs = await self.get_workflow_runs(workflow_name, limit=10)
        for run in runs:
            if run.branch == branch:
                return run
        return None

    # Artifact management

    async def download_artifacts(self, run_id: int, dest_dir: str = "./artifacts") -> list[str]:
        """Download workflow artifacts"""
        if not self._github_client:
            return []

        # Would use GitHub API to download artifacts
        return []

    async def upload_artifacts(self, run_id: int, files: list[str], name: str = "artifacts") -> bool:
        """Upload artifacts to workflow run"""
        if not self._github_client:
            return False
        return False

    # Auto-merge

    async def enable_auto_merge(
        self,
        pr_number: int,
        merge_method: str = "squash",
    ) -> bool:
        """Enable auto-merge on PR"""
        if not self._github_client:
            return False

        return await self._github_client.trigger_workflow(
            self.config.github_repo,
            0,  # Would need workflow ID
            "main",
            {"pr_number": pr_number, "merge_method": merge_method},
        )

    # Branch protection

    async def setup_branch_protection(
        self,
        branch: str = "main",
        required_status_checks: list[str] = None,
        required_reviews: int = 1,
        dismiss_stale_reviews: bool = True,
        require_code_owner_reviews: bool = False,
    ) -> bool:
        """Setup branch protection rules"""
        if not self._github_client:
            return False

        # Would use GitHub API to set branch protection
        return False


# GitLab CI integration

class GitLabCIIntegration:
    """GitLab CI integration"""

    def __init__(self, project_id: str, token: str, url: str = "https://gitlab.com"):
        self.project_id = project_id
        self.token = token
        self.url = url
        self._headers = {"PRIVATE-TOKEN": token}

    async def get_pipelines(self, status: str = None, limit: int = 20) -> list[dict]:
        """Get pipelines"""
        import aiohttp

        params = {"per_page": limit}
        if status:
            params["status"] = status

        async with aiohttp.ClientSession(headers=self._headers) as session:
            async with session.get(f"{self.url}/api/v4/projects/{self.project_id}/pipelines", params=params) as resp:
                return await resp.json()

    async def trigger_pipeline(self, ref: str, variables: dict = None) -> dict:
        """Trigger pipeline"""
        import aiohttp

        data = {"ref": ref}
        if variables:
            data["variables"] = [{"key": k, "value": v} for k, v in variables.items()]

        async with aiohttp.ClientSession(headers=self._headers) as session:
            async with session.post(f"{self.url}/api/v4/projects/{self.project_id}/pipeline", json=data) as resp:
                return await resp.json()

    async def get_jobs(self, pipeline_id: int) -> list[dict]:
        """Get pipeline jobs"""
        import aiohttp

        async with aiohttp.ClientSession(headers=self._headers) as session:
            async with session.get(f"{self.url}/api/v4/projects/{self.project_id}/pipelines/{pipeline_id}/jobs") as resp:
                return await resp.json()

    async def retry_job(self, job_id: int) -> bool:
        """Retry failed job"""
        import aiohttp

        async with aiohttp.ClientSession(headers=self._headers) as session:
            async with session.post(f"{self.url}/api/v4/projects/{self.project_id}/jobs/{job_id}/retry") as resp:
                return resp.status == 200


# Utility functions

def generate_ci_config(
    project_type: str = "python",
    **kwargs,
) -> str:
    """Generate CI configuration for project type"""
    config = CIConfig()

    if project_type == "python":
        workflow = CIIntegration(config).create_python_workflow(**kwargs)
    elif project_type == "node":
        workflow = CIIntegration(config).create_node_workflow(**kwargs)
    elif project_type == "docker":
        workflow = CIIntegration(config).create_docker_workflow(**kwargs)
    else:
        raise ValueError(f"Unknown project type: {project_type}")

    return CIIntegration(config).workflow_to_yaml(workflow)


async def setup_ci_for_repo(
    repo_path: str,
    project_type: str = "python",
    github_token: str = None,
) -> list[str]:
    """Set up CI for repository"""
    config = CIConfig(github_token=github_token)
    ci = CIIntegration(config)

    workflows = []

    if project_type == "python":
        wf = ci.create_python_workflow()
    elif project_type == "node":
        wf = ci.create_node_workflow()
    elif project_type == "docker":
        wf = ci.create_docker_workflow()
    else:
        wf = ci.create_python_workflow()

    path = ci.save_workflow(wf)
    workflows.append(str(path))

    # Also create release workflow
    release_wf = ci.create_release_workflow()
    path = ci.save_workflow(release_wf)
    workflows.append(str(path))

    return workflows