#!/usr/bin/env python3
"""
APEX Fisch Macro - The Ultimate Fishing Macro
Entry point for the application.

All dependencies are verified, open-source PyPI packages:
  - customtkinter (MIT) - Modern UI widgets
  - Pillow (PSF) - Image processing
  - mss (MIT) - Screen capture
  - numpy (BSD) - Array operations
  - pynput (LGPL) - Input control
  - requests (Apache 2.0) - HTTP client
"""

import sys
import os

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.app import APEXApp


def main():
    # Ensure logs directory exists
    os.makedirs("logs", exist_ok=True)

    app = APEXApp()
    app.run()


if __name__ == "__main__":
    main()
