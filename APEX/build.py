#!/usr/bin/env python3
"""
APEX Fisch Macro - Build Script
Packages the application into a standalone .exe using PyInstaller.

Prerequisites:
    pip install pyinstaller

Usage:
    python build.py

Output:
    dist/APEX Fisch Macro.exe
"""

import subprocess
import sys
import os

def main():
    # Ensure we're in the project root
    project_root = os.path.dirname(os.path.abspath(__file__))
    os.chdir(project_root)

    # Check PyInstaller is installed
    try:
        import PyInstaller
        print(f"PyInstaller {PyInstaller.__version__} found")
    except ImportError:
        print("PyInstaller not found. Installing...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "pyinstaller"])

    # Find customtkinter path for data bundling
    import customtkinter
    ctk_path = os.path.dirname(customtkinter.__file__)

    # Build command
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm",
        "--onefile",
        "--windowed",
        "--name", "APEX Fisch Macro",
        "--icon", os.path.join("assets", "APEX macro Icon.png"),
        # Bundle customtkinter assets (themes, etc.)
        "--add-data", f"{ctk_path}{os.pathsep}customtkinter",
        # Bundle the app icon
        "--add-data", f"assets{os.sep}APEX macro Icon.png{os.pathsep}assets",
        # Hidden imports that PyInstaller might miss
        "--hidden-import", "pynput.keyboard._xorg",
        "--hidden-import", "pynput.keyboard._win32",
        "--hidden-import", "pynput.mouse._xorg",
        "--hidden-import", "pynput.mouse._win32",
        "--hidden-import", "PIL._tkinter_finder",
        # Entry point
        "main.py",
    ]

    print("\nBuilding APEX Fisch Macro...")
    print(f"Command: {' '.join(cmd)}\n")

    result = subprocess.run(cmd)

    if result.returncode == 0:
        exe_path = os.path.join("dist", "APEX Fisch Macro.exe")
        if os.path.exists(exe_path):
            size_mb = os.path.getsize(exe_path) / (1024 * 1024)
            print(f"\nBuild successful!")
            print(f"Output: {exe_path} ({size_mb:.1f} MB)")
        else:
            # Linux builds don't have .exe extension
            exe_path = os.path.join("dist", "APEX Fisch Macro")
            if os.path.exists(exe_path):
                size_mb = os.path.getsize(exe_path) / (1024 * 1024)
                print(f"\nBuild successful!")
                print(f"Output: {exe_path} ({size_mb:.1f} MB)")
        print("\nYou can now double-click the file to launch APEX!")
    else:
        print(f"\nBuild failed with code {result.returncode}")
        sys.exit(1)


if __name__ == "__main__":
    main()
