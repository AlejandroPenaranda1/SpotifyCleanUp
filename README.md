# 🎵 Enhanced Spotify API Explorer

A comprehensive Python application for exploring Spotify's Web API with **personal account access**, enhanced features including data export, interactive CLI, and modular architecture.

## ✨ Features

### 🔍 Public Data Access (No Login Required)
- **Artist Search & Analysis**: Search for artists and get detailed information
- **Track Discovery**: Search for tracks and get audio features
- **Recommendations**: Get personalized track recommendations
- **Playlist Analysis**: Explore public playlist contents and metadata

### 👤 Personal Data Access (Requires Login)
- **Your Profile**: Access your Spotify profile information
- **Your Playlists**: View and manage your personal playlists
- **Your Saved Tracks**: Access your liked songs library
- **Your Top Tracks**: Get your most played tracks (4 weeks, 6 months, all time)
- **Recently Played**: See your recently played tracks
- **Create Playlists**: Create new playlists in your account
- **Add/Remove Tracks**: Manage tracks in your playlists
- **Save/Unsave Tracks**: Manage your liked songs

### 📊 Data Export
- Export data to CSV and JSON formats
- Export personal data with privacy controls
- Timestamped files for easy organization

### 🖥️ Interactive CLI
- Rich command-line interface with beautiful formatting
- Support for both public and personal data
- Progress indicators and user feedback

### 📦 Modular Architecture
- Clean, maintainable code structure
- Dual authentication modes (Client Credentials + Authorization Code)
- Robust error handling and validation

### ⚡ Token Management
- Automatic token refresh and caching
- Persistent authentication for personal data
- Secure token storage

## 🚀 Quick Start

### Prerequisites

1. **Spotify Developer Account**: 
   - Go to [Spotify Developer Dashboard](https://developer.spotify.com/dashboard)
   - Create a new application
   - Get your `CLIENT_ID` and `CLIENT_SECRET`
   - **For personal data**: Add `http://localhost:8888/callback` to Redirect URIs

2. **Python 3.8+**: Make sure you have Python installed

### Installation

1. **Clone or navigate to the project directory**:
   ```bash
   cd /Users/alejandropenaranda/Projects/SpotifyAPI
   ```

2. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

3. **Set up environment variables**:
   Create a `.env` file in the project root:
   ```bash
   CLIENT_ID=your_spotify_client_id_here
   CLIENT_SECRET=your_spotify_client_secret_here
   REDIRECT_URI=http://localhost:8888/callback
   ```

## 📖 Usage

### Basic Usage

Run the enhanced example to see both public and personal data access:
```bash
python example.py
```

### Interactive CLI

Start the interactive command-line interface:
```bash
python cli.py interactive
```

### Command-Line Options

#### Public Data (No Login Required)
```bash
# Search for an Artist
python cli.py search-artist --name "The Weeknd" --export

# Search for Tracks
python cli.py search-tracks --query "Blinding Lights" --limit 10 --export

# Get Recommendations
python cli.py get-recommendations --artist "The Weeknd" --limit 20 --export
```

#### Personal Data (Requires Login)
```bash
# Get your profile
python cli.py my-profile --export

# Get your playlists
python cli.py my-playlists --limit 50 --export

# Get your saved tracks
python cli.py my-saved-tracks --limit 50 --export

# Get your top tracks
python cli.py my-top-tracks --limit 20 --time-range medium_term --export

# Create a new playlist
python cli.py create-playlist --name "My New Playlist" --description "Created via API"

# Add tracks to playlist
python cli.py add-to-playlist --playlist-id "playlist_id" --track-uris "spotify:track:track_id1,spotify:track:track_id2"
```

## 🏗️ Project Structure

```
SpotifyAPI/
├── main.py              # Main entry point with examples
├── spotify_client.py    # Enhanced Spotify API client (dual auth modes)
├── data_exporter.py     # Data export utilities
├── cli.py              # Enhanced interactive command-line interface
├── example.py          # Enhanced example with personal data
├── requirements.txt     # Python dependencies
├── .env                # Environment variables (create this)
├── .spotify_tokens.json # Cached authentication tokens (auto-generated)
└── README.md           # This file
```

## 🔧 Core Components

### Enhanced SpotifyClient Class
The enhanced client supports both authentication modes:

```python
from spotify_client import SpotifyClient

# Public data access (no login required)
public_client = SpotifyClient(use_user_auth=False)
artist = public_client.search_artist("The Weeknd")

# Personal data access (requires login)
personal_client = SpotifyClient(use_user_auth=True)
profile = personal_client.get_current_user_profile()
playlists = personal_client.get_user_playlists()

# Create and manage playlists
playlist = personal_client.create_playlist("My New Playlist")
personal_client.add_tracks_to_playlist(playlist['id'], ["spotify:track:track_id"])
```

### DataExporter Class
Handles exporting data to various formats:

```python
from data_exporter import DataExporter

exporter = DataExporter()

# Export tracks to CSV
filename = exporter.export_tracks_to_csv(tracks)

# Export to JSON
filename = exporter.export_to_json(data)
```

## 🎯 Available API Endpoints

### Public Data Endpoints (Client Credentials Flow)
- **Artist Search**: `GET /v1/search?type=artist`
- **Artist Top Tracks**: `GET /v1/artists/{id}/top-tracks`
- **Artist Albums**: `GET /v1/artists/{id}/albums`
- **Track Search**: `GET /v1/search?type=track`
- **Audio Features**: `GET /v1/audio-features/{id}`
- **Recommendations**: `GET /v1/recommendations`
- **Public Playlist Details**: `GET /v1/playlists/{id}`

### Personal Data Endpoints (Authorization Code Flow)
- **User Profile**: `GET /v1/me`
- **User Playlists**: `GET /v1/me/playlists`
- **Saved Tracks**: `GET /v1/me/tracks`
- **Top Tracks**: `GET /v1/me/top/tracks`
- **Recently Played**: `GET /v1/me/player/recently-played`
- **Create Playlist**: `POST /v1/users/{user_id}/playlists`
- **Add Tracks to Playlist**: `POST /v1/playlists/{id}/tracks`
- **Remove Tracks from Playlist**: `DELETE /v1/playlists/{id}/tracks`
- **Save Track**: `PUT /v1/me/tracks`
- **Remove Saved Track**: `DELETE /v1/me/tracks`

## 🔐 Authentication Modes

### Client Credentials Flow (Public Data)
- **No user interaction required**
- Access to public Spotify data only
- Perfect for searching artists, tracks, and public playlists
- No personal data access

### Authorization Code Flow (Personal Data)
- **Requires user authentication**
- Access to your personal Spotify data
- Can create and manage your playlists
- Can access your saved tracks and listening history
- Tokens are cached for future use

## 📊 Data Export Features

### CSV Export
- **Track Data**: Name, artist, album, duration, popularity, etc.
- **Artist Data**: Name, followers, genres, popularity
- **Audio Features**: Danceability, energy, tempo, etc.
- **Personal Data**: Your playlists, saved tracks, top tracks

### JSON Export
- **Full API Responses**: Complete data structures
- **Custom Formats**: Tailored data structures
- **Metadata**: Export timestamps and summaries
- **Personal Data**: Your profile, playlists, and listening data

## 🎨 Interactive CLI Features

### Rich Formatting
- **Color-coded output**: Different colors for different data types
- **Progress indicators**: Spinners for long-running operations
- **Formatted tables**: Beautiful table layouts
- **Panels**: Information displayed in bordered panels

### Available Commands

#### Public Data Commands
- `search <artist_name>` - Search for artists
- `tracks <query>` - Search for tracks
- `recommend <artist_name>` - Get recommendations

#### Personal Data Commands
- `profile` - Get your Spotify profile
- `playlists` - Get your playlists
- `saved` - Get your saved tracks
- `top` - Get your top tracks
- `create <name>` - Create a new playlist
- `add <playlist_id> <track_uris>` - Add tracks to playlist

#### General Commands
- `help` - Show available commands
- `quit` - Exit the program

## 🔒 Security & Best Practices

- **Environment Variables**: Sensitive data stored in `.env` file
- **Token Management**: Automatic token refresh and secure caching
- **Error Handling**: Comprehensive error handling and user feedback
- **Rate Limiting**: Built-in request throttling
- **Input Validation**: Proper validation of user inputs
- **Privacy**: Personal data access requires explicit user consent

## 🛠️ Development

### Adding New Features

1. **Extend SpotifyClient**: Add new methods to `spotify_client.py`
2. **Update CLI**: Add new commands to `cli.py`
3. **Add Export Support**: Extend `data_exporter.py` if needed
4. **Update Documentation**: Keep this README current

### Testing

```bash
# Test basic functionality
python example.py

# Test CLI commands (public data)
python cli.py search-artist --name "Test Artist"

# Test CLI commands (personal data)
python cli.py my-profile

# Test interactive mode
python cli.py interactive
```

## 📝 Example Output

```
🎵 Enhanced Spotify API Project - Personal Data Access
======================================================

1. Public Data Access (No Login Required)
==========================================

✅ Public client initialized successfully

Searching for artist: Drake
✅ Found: Drake
   Followers: 52,345,678
   Genres: hip hop, rap, canadian hip hop

   Top Tracks (10 found):
   1. God's Plan - Drake
   2. One Dance - Drake, WizKid, Kyla
   3. In My Feelings - Drake
   4. Hotline Bling - Drake
   5. Started From the Bottom - Drake

2. Personal Data Access (Requires Login)
========================================

⚠️  This will open your browser for Spotify authentication
You'll need to authorize the app to access your personal data.

Continue with personal data access? (y/n): y

✅ Personal client initialized successfully

Getting your Spotify profile...
✅ Profile loaded: John Doe
   Email: john.doe@example.com
   Country: US
   Product: premium

Getting your playlists...
✅ Found 15 playlists:
   1. My Favorites (45 tracks)
   2. Workout Mix (23 tracks)
   3. Chill Vibes (67 tracks)
   4. Party Hits (34 tracks)
   5. Study Music (12 tracks)

Getting your saved tracks...
✅ Found 234 saved tracks:
   1. Blinding Lights - The Weeknd
   2. As It Was - Harry Styles
   3. Bad Habit - Steve Lacy
   4. Late Night Talking - Harry Styles
   5. Hold Me Closer - Elton John, Britney Spears

Getting your top tracks...
✅ Found 20 top tracks:
   1. Good 4 U - Olivia Rodrigo
   2. As It Was - Harry Styles
   3. Bad Habit - Steve Lacy
   4. Late Night Talking - Harry Styles
   5. Hold Me Closer - Elton John, Britney Spears

3. Playlist Management
======================

Create a test playlist? (y/n): y
Creating playlist: Test Playlist from API
✅ Playlist created successfully!
   Name: Test Playlist from API
   ID: 37i9dQZF1DXcBWIGoYBM5M
   URL: https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M
✅ Added 3 tracks to playlist

4. Data Export
==============

✅ Personal data exported:
   Profile: spotify_data_20241220_143022.json
   Playlists: spotify_data_20241220_143023.json
   Saved Tracks: tracks_20241220_143024.csv

🎉 Enhanced example completed successfully!
```

## 🤝 Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Add tests if applicable
5. Submit a pull request

## 📄 License

This project is for educational purposes. Please respect Spotify's API terms of service.

## 🙏 Acknowledgments

- [Spotify Web API](https://developer.spotify.com/documentation/web-api/)
- [Rich](https://github.com/Textualize/rich) for beautiful CLI formatting
- [Click](https://click.palletsprojects.com/) for CLI framework
- [Requests](https://requests.readthedocs.io/) for HTTP requests

## 📞 Support

If you encounter any issues or have questions:

1. Check the [Spotify API Documentation](https://developer.spotify.com/documentation/web-api/)
2. Verify your environment variables are set correctly
3. For personal data access, ensure your redirect URI is configured
4. Ensure you have the latest dependencies installed

---

**Happy coding! 🎵✨** 