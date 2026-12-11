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
from vpet.app import main

if __name__ == "__main__":
    sys.exit(main())
