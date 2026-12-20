"""Allows ``python -m text_diff`` alongside the installed script."""

from .cli import main

raise SystemExit(main())
