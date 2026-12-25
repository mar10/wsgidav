# (c) 2009-2024 Martin Wendt and contributors; see WsgiDAV https://github.com/mar10/wsgidav
# Licensed under the MIT license:
# http://www.opensource.org/licenses/mit-license.php
r"""
Run the [Litmus test suite](http://www.webdav.org/neon/litmus/) against WsgiDAV
server.

## Usage

[Install Docker](https://docs.docker.com/get-started/get-docker/), make sure that it
is running, and run

```bash
$ pytest -m docker tests/test_litmus.py
```

This starts a WsgiDAV server on a free port of 127.0.0.1, and runs litmus in a
temporary container (the image is pulled on first use).
The litmus output is printed if a test fails. Pass `-rP` to see it in any case.

The tests are not part of a normal `pytest` or `tox` run, and they are skipped if
Docker is not available. Set the environment variable `WSGIDAV_REQUIRE_DOCKER=1` to
let them fail instead.

See here for details on the Docker image: https://github.com/mar10/docker-litmus
"""

import subprocess
import tempfile
import unittest

import pytest

from tests.docker_tools import DockerContainer, get_host_access, require_docker
from tests.util import WsgiDavTestServer

LITMUS_IMAGE = "mar10/docker-litmus"
#: Seconds (the image is emulated and slower on non-amd64 systems)
LITMUS_TIMEOUT = 600

# ========================================================================
# WsgiDAVServerTest
# ========================================================================


@pytest.mark.docker
class WsgiDAVLitmusTest(unittest.TestCase):
    """Run litmus test suite against builtin server."""

    def _run_litmus(self, *, with_auth, with_ssl):
        require_docker(LITMUS_IMAGE)
        run_args, host = get_host_access()
        scheme = "https" if with_ssl else "http"
        credentials = ["tester", "secret"] if with_auth else []

        with tempfile.TemporaryDirectory(prefix="wsgidav-litmus-") as share_path:
            with WsgiDavTestServer(
                with_auth=with_auth, with_ssl=with_ssl, port=0, share_path=share_path
            ) as server, DockerContainer(LITMUS_IMAGE, run_args) as container:
                try:
                    res = container.run(
                        f"{scheme}://{host}:{server.port}/",
                        *credentials,
                        timeout=LITMUS_TIMEOUT,
                    )
                except subprocess.TimeoutExpired as e:
                    # The output so far: may be None, and is not decoded on POSIX
                    output = e.stdout or ""
                    if isinstance(output, bytes):
                        output = output.decode("utf-8", errors="replace")
                    raise self.failureException(
                        f"litmus suite timed out after {LITMUS_TIMEOUT} seconds, "
                        f"see output:\n{output}"
                    ) from None
        print(res.stdout)
        self.assertEqual(
            res.returncode, 0, f"litmus suite failed, see output:\n{res.stdout}"
        )

    def test_litmus_with_authentication(self):
        """Run litmus test suite on HTTP with basic authentication."""
        self._run_litmus(with_auth=True, with_ssl=False)

    def test_litmus_anonymous(self):
        """Run litmus test suite on HTTP without authentication."""
        self._run_litmus(with_auth=False, with_ssl=False)

    def test_litmus_with_ssl_and_authentication(self):
        """Run litmus test suite on SSL / HTTPS with basic authentication."""
        self._run_litmus(with_auth=True, with_ssl=True)


# ========================================================================
# suite
# ========================================================================

if __name__ == "__main__":
    unittest.main()
