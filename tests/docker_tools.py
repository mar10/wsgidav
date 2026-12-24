# (c) 2009-2026 Martin Wendt and contributors; see WsgiDAV https://github.com/mar10/wsgidav
# Licensed under the MIT license:
# http://www.opensource.org/licenses/mit-license.php
"""
Helpers for tests that need a Docker container (see the `docker` pytest marker).

The `docker` command is called using `subprocess`, so no extra Python package is
needed.
"""

import os
import subprocess
import sys
import unittest
import uuid

#: Set to '1' to let tests fail (instead of being skipped) if something that
#: they need is not available. This is used by the CI job.
REQUIRE_DOCKER_ENV = "WSGIDAV_REQUIRE_DOCKER"


def skip_or_fail(missing):
    """Skip the current test, or let it fail if `WSGIDAV_REQUIRE_DOCKER` is set.

    `missing` should name what is missing.
    """
    if os.environ.get(REQUIRE_DOCKER_ENV, "") not in ("", "0"):
        raise AssertionError(f"{missing} ({REQUIRE_DOCKER_ENV} is set)")
    raise unittest.SkipTest(missing)


def _docker(*args, timeout=60):
    """Run a docker command and return the CompletedProcess (never raises on errors)."""
    return subprocess.run(
        ["docker", *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def require_docker(image):
    """Skip (or fail) if Docker is not running or `image` cannot be pulled."""
    try:
        res = _docker("version", "--format", "{{.Server.Version}}")
    except FileNotFoundError:
        skip_or_fail("Test requires Docker: `docker` command not found")
    except subprocess.TimeoutExpired:
        skip_or_fail("Test requires Docker: the Docker daemon does not respond")
    if res.returncode != 0:
        skip_or_fail(
            f"Test requires Docker: cannot connect to the daemon: {res.stdout.strip()}"
        )

    # Pull separately, so `docker run` starts fast and only prints test output
    if _docker("image", "inspect", image).returncode != 0:
        try:
            res = _docker("pull", "--quiet", image, timeout=600)
        except subprocess.TimeoutExpired:
            skip_or_fail(f"Test requires Docker image {image}: pull timed out")
        if res.returncode != 0:
            skip_or_fail(f"Test requires Docker image {image}: {res.stdout.strip()}")


def get_host_access():
    """Return `(docker_run_args, host_name)` to reach a server on 127.0.0.1.

    Docker Engine on Linux can share the network of the host. Docker Desktop runs
    containers in a virtual machine, but forwards `host.docker.internal`.
    """
    if sys.platform.startswith("linux"):
        res = _docker("info", "--format", "{{.OperatingSystem}}")
        if "Docker Desktop" not in res.stdout:
            return ["--network", "host"], "127.0.0.1"
    return [], "host.docker.internal"


class DockerContainer:
    """Context manager that runs a container and always removes it on exit.

    The name is chosen before the container is started, so it can also be removed
    if `docker run` is interrupted.
    """

    def __init__(self, image, run_args=()):
        self.image = image
        self.run_args = list(run_args)
        self.name = f"wsgidav-test-{uuid.uuid4().hex[:12]}"

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.remove()

    def run(self, *cmd, timeout):
        """Run `cmd` in the foreground and return the CompletedProcess."""
        return _docker(
            "run",
            "--name",
            self.name,
            *self.run_args,
            self.image,
            *cmd,
            timeout=timeout,
        )

    def start(self):
        """Start the container in the background."""
        res = _docker(
            "run", "--detach", "--name", self.name, *self.run_args, self.image
        )
        if res.returncode != 0:
            raise RuntimeError(f"Could not start {self.image}: {res.stdout.strip()}")

    def get_port(self, container_port):
        """Return the port on 127.0.0.1 that was assigned to `container_port`."""
        res = _docker("port", self.name, str(container_port))
        if res.returncode != 0:
            raise RuntimeError(f"Could not get port: {res.stdout.strip()}")
        return int(res.stdout.split()[0].rpartition(":")[2])

    def remove(self):
        """Stop and remove the container and its volumes, if it exists."""
        _docker("rm", "--force", "--volumes", self.name)
