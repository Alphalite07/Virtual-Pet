#!/usr/bin/env python3
"""VPet — desktop pet ecosystem.

Run:  python main.py

Right-click a pet to feed / play / brush / bathe / photograph it and to
open the Pet Creator (70+ animals, custom colours, patterns, accessories,
art styles, personalities, and free-text custom animal requests).
The system-tray icon manages all pets (add, call, click-through, ...).
Pets, stats and customisation persist between runs.
"""
import sys

# Crash diagnostics first: faulthandler + excepthooks + Qt message handler
# write every fault to <AppData>/VPet/crash.log (even in the windowed exe).
try:
    from vpet.crashlog import install as _install_crashlog
    _install_crashlog()
except Exception:
    pass

from vpet.app import main

if __name__ == "__main__":
    sys.exit(main())
