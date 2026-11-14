#!/usr/bin/env python3
"""
Setup script for Enhanced Spotify API Explorer
Helps users configure their environment for both public and personal data access
"""

import os
import sys
from pathlib import Path

def create_env_file():
    """Create .env file with required environment variables"""
    env_content = """# Spotify API Configuration
# Get these from https://developer.spotify.com/dashboard

# Required for both public and personal data access
CLIENT_ID=your_spotify_client_id_here
CLIENT_SECRET=your_spotify_client_secret_here

# Required for personal data access (Authorization Code Flow)
# Add http://localhost:8888/callback to your Spotify app's Redirect URIs
REDIRECT_URI=http://localhost:8888/callback
"""
    
    env_file = Path(".env")
    if env_file.exists():
        print("⚠️  .env file already exists. Skipping creation.")
        return
    
    with open(".env", "w") as f:
        f.write(env_content)
    
    print("✅ Created .env file")
    print("📝 Please edit .env file with your Spotify API credentials")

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
            __import__(package.replace("-", "_"))
        except ImportError:
            missing_packages.append(package)
    
    if missing_packages:
        print(f"❌ Missing dependencies: {', '.join(missing_packages)}")
        print("📦 Installing missing dependencies...")
        os.system(f"pip install {' '.join(missing_packages)}")
        print("✅ Dependencies installed")
    else:
        print("✅ All dependencies are installed")

def print_setup_instructions():
    """Print setup instructions for users"""
    print("\n" + "="*60)
    print("🎵 Enhanced Spotify API Explorer - Setup Instructions")
    print("="*60)
    
    print("\n📋 Step 1: Spotify Developer Account Setup")
    print("1. Go to https://developer.spotify.com/dashboard")
    print("2. Log in with your Spotify account")
    print("3. Click 'Create App'")
    print("4. Fill in the app details:")
    print("   - App name: 'Spotify API Explorer'")
    print("   - App description: 'Personal Spotify data access'")
    print("   - Redirect URI: http://localhost:8888/callback")
    print("   - Website: http://localhost:8888")
    print("5. Click 'Save'")
    print("6. Copy your Client ID and Client Secret")
    
    print("\n📝 Step 2: Configure Environment Variables")
    print("1. Edit the .env file in this directory")
    print("2. Replace the placeholder values with your credentials:")
    print("   CLIENT_ID=your_actual_client_id")
    print("   CLIENT_SECRET=your_actual_client_secret")
    print("   REDIRECT_URI=http://localhost:8888/callback")
    
    print("\n🧪 Step 3: Test the Setup")
    print("1. Test public data access (no login required):")
    print("   python cli.py search-artist --name 'Drake'")
    print("\n2. Test personal data access (requires login):")
    print("   python cli.py my-profile")
    print("\n3. Run the interactive mode:")
    print("   python cli.py interactive")
    
    print("\n📚 Available Commands")
    print("Public Data (no login required):")
    print("  python cli.py search-artist --name 'Artist Name'")
    print("  python cli.py search-tracks --query 'Song Name'")
    print("  python cli.py get-recommendations --artist 'Artist Name'")
    
    print("\nPersonal Data (requires login):")
    print("  python cli.py my-profile")
    print("  python cli.py my-playlists")
    print("  python cli.py my-saved-tracks")
    print("  python cli.py my-top-tracks")
    print("  python cli.py create-playlist --name 'My Playlist'")
    
    print("\n🎯 Example Usage")
    print("1. Search for an artist:")
    print("   python cli.py search-artist --name 'The Weeknd'")
    print("\n2. Get your playlists:")
    print("   python cli.py my-playlists")
    print("\n3. Create a playlist:")
    print("   python cli.py create-playlist --name 'My New Playlist'")
    print("\n4. Interactive mode:")
    print("   python cli.py interactive")
    
    print("\n🔒 Security Notes")
    print("• Never commit your .env file to version control")
    print("• Keep your Client Secret secure")
    print("• The app will cache your authentication tokens locally")
    print("• You can revoke access anytime in your Spotify account settings")
    
    print("\n❓ Troubleshooting")
    print("• If you get authentication errors, check your .env file")
    print("• If personal data doesn't work, verify your redirect URI")
    print("• If you get rate limit errors, wait a moment and try again")
    print("• For more help, check the README.md file")

def main():
    """Main setup function"""
    print("🎵 Enhanced Spotify API Explorer - Setup")
    print("="*50)
    
    # Check dependencies
    print("\n📦 Checking dependencies...")
    check_dependencies()
    
    # Create .env file
    print("\n📝 Creating environment file...")
    create_env_file()
    
    # Print instructions
    print_setup_instructions()
    
    print("\n🎉 Setup complete! You're ready to explore Spotify data.")
    print("Happy coding! 🎵✨")

if __name__ == "__main__":
    main() 