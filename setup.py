#!/usr/bin/env python3
"""
Setup script for Enhanced Spotify API Explorer
Helps users configure their environment for both public and personal data access
"""

import subprocess
import sys
from pathlib import Path

from private_files import publish_private


def create_env_file():
    """Create .env file with required environment variables"""
    env_content = """# Spotify API Configuration
# Get these from https://developer.spotify.com/dashboard

# Both modes use a client ID. Only public catalog searches need the secret.
CLIENT_ID=your_spotify_client_id_here
CLIENT_SECRET=

# Required for personal data access (Authorization Code with PKCE)
# Add http://127.0.0.1:8888/callback to your Spotify app's Redirect URIs
REDIRECT_URI=http://127.0.0.1:8888/callback
"""

    env_file = Path(".env")
    if env_file.is_file():
        print("Existing .env preserved.")
        return
    publish_private(env_file, lambda stream: stream.write(env_content))
    print("Created a private .env template.")


def check_dependencies():
    """Check if required dependencies are installed"""
    required_packages = [
        "requests",
        "python-dotenv",
        "click",
        "pandas",
        "rich"
    ]

    missing_packages = []

    for package in required_packages:
        try:
            __import__("dotenv" if package == "python-dotenv" else package)
        except ImportError:
            missing_packages.append(package)

    if missing_packages:
        print(f"❌ Missing dependencies: {', '.join(missing_packages)}")
        print("📦 Installing missing dependencies...")
        requirements = Path(__file__).with_name("requirements.txt")
        subprocess.run([sys.executable, "-m", "pip", "install", "-r", str(requirements)], check=True)
        print("✅ Dependencies installed")
    else:
        print("✅ All dependencies are installed")

def print_setup_instructions():
    print("""
SpotifyCleanUp setup

1. Open https://developer.spotify.com/dashboard and create or select your app.
2. Register http://127.0.0.1:8888/callback as the redirect URI.
3. Set CLIENT_ID in .env and keep REDIRECT_URI identical to that address.
   Personal commands use PKCE. Leave CLIENT_SECRET blank for personal use.
   Only public catalog searches using Client Credentials need CLIENT_SECRET.
4. Keep .env private and outside version control.

To check personal login, run python cli.py my-profile.
To preview an organizer, run python cli.py create-classical-playlist --dry-run.
See README.md for export privacy and quota handling.
""")


def main():
    try:
        check_dependencies()
        create_env_file()
    except (OSError, subprocess.CalledProcessError):
        print("Setup failed. Check dependencies and permission to create .env.", file=sys.stderr)
        return 1
    print_setup_instructions()
    return 0


if __name__ == "__main__":
    sys.exit(main())
