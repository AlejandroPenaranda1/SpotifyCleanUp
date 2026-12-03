# 🎵 Enhanced Spotify API Explorer

A comprehensive Python application for exploring Spotify's Web API with **personal account access**, enhanced features including data export, interactive CLI, and modular architecture.

## ✨ Features

### 🔍 Public Data Access (No Login Required)
- **Artist Search**: Search for artists and list their albums
- **Track Discovery**: Search for tracks

### 👤 Personal Data Access (Requires Login)
- **Your Profile**: Access your Spotify profile information
- **Your Playlists**: View and manage your personal playlists
- **Your Saved Tracks**: Access your liked songs library
- **Your Top Tracks**: Get your most played tracks (4 weeks, 6 months, all time)
- **Organize Liked Songs**: Build playlists by release year, decade or year range, and split out classical music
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
   - **For personal data**: Add `http://127.0.0.1:8888/callback` to Redirect URIs
     (Spotify no longer accepts `localhost`; the URI must match `.env` exactly)
   - In Development Mode the **app owner needs Spotify Premium**, and anyone else
     who logs in must be added under *User Management* (max 5 users)

2. **Python 3.9+**: Make sure you have Python installed

### Installation

1. **Clone or navigate to the project directory**:
   ```bash
   cd SpotifyCleanUp
   ```

2. **Install dependencies** (in a virtual environment):
   ```bash
   python3 -m venv .venv && source .venv/bin/activate
   pip install -r requirements.txt
   ```

3. **Set up environment variables**:
   Create a `.env` file in the project root:
   ```bash
   CLIENT_ID=your_spotify_client_id_here
   CLIENT_SECRET=your_spotify_client_secret_here
   REDIRECT_URI=http://127.0.0.1:8888/callback
   ```

## 📖 Usage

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
```

#### Personal Data (Requires Login)
```bash
# Get your profile
python cli.py my-profile --export

# Get your playlists
python cli.py my-playlists --export

# Get your saved tracks
python cli.py my-saved-tracks --limit 50 --export

# Get your top tracks
python cli.py my-top-tracks --limit 20 --time-range medium_term --export

# Create a new playlist (private by default; add --public for a public one)
python cli.py create-playlist --name "My New Playlist" --description "Created via API"

# Add tracks to playlist
python cli.py add-to-playlist --playlist-id "playlist_id" --track-uris "spotify:track:track_id1,spotify:track:track_id2"

# Organize your liked songs
python cli.py analyze-saved-tracks
python cli.py create-year-range-playlist --start-year 2000 --end-year 2009
python cli.py create-decade-playlists --decade 1990
python cli.py create-classical-playlist
```

## 🏗️ Project Structure

```
SpotifyCleanUp/
├── spotify_client.py    # Spotify API client (auth, requests, organizing logic)
├── classifier.py        # Classical music rules: classify(track, genres) -> (bool, reasons)
├── tests/               # Unit tests: python -m unittest discover tests
├── data_exporter.py     # Data export utilities
├── cli.py               # Command-line interface
├── setup.py             # Interactive setup helper
├── requirements.txt     # Python dependencies
├── .env                 # Environment variables (create this)
└── README.md            # This file
```

Login tokens are cached in `~/.config/spotify-cleanup/tokens.json` (readable only by you).
Artist genres are cached in `~/.config/spotify-cleanup/artist_genres.json` for 90 days.

### How classical music is detected
1. **Artist genres from Spotify** (main signal): a song is classical if any credited
   artist has a classical genre (`classical`, `baroque`, `opera`, `chamber music`, ...).
   Crossover, neoclassical metal, electronic, rock "orchestras" etc. don't count.
2. If an artist has genres but none are classical, the song is not classical.
3. Only when Spotify has no genres: strict title rules (catalog numbers like `BWV 1007`
   or `Op. 9`, keys like `in C minor`, `Symphony No. 5`, `I. Allegro`), well-known
   composer credits and orchestra names.

Use `debug-saved-track -t "<name>"` to see the exact reasons and genres for a song.

Spotify limits how many artist lookups an app can make per day. On a large library
the first run may stop early; the rest are fetched on later runs, and until then
those songs are classified by the title rules.

### Running playlist commands again
The year, decade and classical playlist commands update a playlist you already own
with the same name, adding only songs it doesn't have yet. Running them twice does
not create duplicates.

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

Uses the Spotify Web API as of the February 2026 changes.

### Public Data Endpoints (Client Credentials Flow)
- **Artist Search**: `GET /v1/search?type=artist` (max 10 results per request)
- **Artist Albums**: `GET /v1/artists/{id}/albums` (max 10 per request)
- **Track Search**: `GET /v1/search?type=track` (paged 10 at a time)
- **Track Details**: `GET /v1/tracks/{id}`

### Personal Data Endpoints (Authorization Code Flow with PKCE)
- **User Profile**: `GET /v1/me`
- **User Playlists**: `GET /v1/me/playlists`
- **Playlist Tracks**: `GET /v1/playlists/{id}/items`
- **Saved Tracks**: `GET /v1/me/tracks`
- **Top Tracks**: `GET /v1/me/top/tracks`
- **Recently Played**: `GET /v1/me/player/recently-played`
- **Create Playlist**: `POST /v1/me/playlists`
- **Add Tracks to Playlist**: `POST /v1/playlists/{id}/items` (batches of 100)
- **Remove Tracks from Playlist**: `DELETE /v1/playlists/{id}/items` (batches of 100)
- **Save / Remove Tracks**: `PUT` / `DELETE /v1/me/library` (batches of 40)

Requests are retried automatically on rate limits (honouring `Retry-After`),
server errors and expired tokens.

## 🔐 Authentication Modes

### Client Credentials Flow (Public Data)
- **No user interaction required**
- Access to public Spotify data only
- Perfect for searching artists, tracks, and public playlists
- No personal data access

### Authorization Code Flow with PKCE (Personal Data)
- **Requires user authentication** in the browser (no client secret needed)
- Access to your personal Spotify data
- Can create and manage your playlists
- Can access your saved tracks and listening history
- Tokens are cached for future use

## 📊 Data Export Features

### CSV Export
- **Track Data**: Name, artist, album, duration, release date, etc.
- **Artist Data**: Name, genres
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
- `search <artist_name>` - Search for an artist and list their albums
- `tracks <query>` - Search for tracks

#### Personal Data Commands
- `profile` - Get your Spotify profile
- `playlists` - Get your playlists
- `saved` - Get your saved tracks
- `top` - Get your top tracks
- `create <name>` - Create a new playlist

#### General Commands
- `help` - Show available commands
- `quit` - Exit the program

## 🔒 Security & Best Practices

- **Environment Variables**: Sensitive data stored in `.env` file
- **Token Management**: Automatic token refresh and secure caching
- **Error Handling**: Comprehensive error handling and user feedback
- **Rate Limiting**: Automatic retry with `Retry-After` on HTTP 429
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
# Test CLI commands (public data)
python cli.py search-artist --name "Test Artist"

# Test CLI commands (personal data)
python cli.py my-profile

# Test interactive mode
python cli.py interactive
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