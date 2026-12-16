#!/usr/bin/env python3
"""ChatGPT Web2API gateway entry point.

    python3 chatgpt_web2api.py                    # serve on :6970, dashboard at /admin/
    python3 chatgpt_web2api.py set-password       # set the dashboard password
    python3 chatgpt_web2api.py import-config config.json   # migrate a v1 config
"""

from web2api.server import main

if __name__ == "__main__":
    main()
