"""Test package.

The service refuses to start without PHONE_HASH_SALT (see app.main and
app/config.py). pytest imports this package before conftest.py and before any
test module, so the fixed test salt is installed here - early enough for
`pytest` to work on a bare machine with nothing but the repository checked out.
"""

import os

if not os.environ.get("PHONE_HASH_SALT"):
    os.environ["PHONE_HASH_SALT"] = "pytest-salt-2334"
