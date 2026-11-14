#!/usr/bin/env python3
"""
Enhanced Example Script
Demonstrates both public data access and personal Spotify data with user authentication
"""

from spotify_client import SpotifyClient
from data_exporter import DataExporter
from rich.console import Console

console = Console()

def main():
    """Enhanced example demonstrating both public and personal Spotify API features"""
    
    console.print("[bold green]🎵 Enhanced Spotify API Project - Personal Data Access[/bold green]")
    console.print("=" * 70)
    
    try:
        # Example 1: Public Data (Client Credentials Flow)
        console.print("\n[bold cyan]1. Public Data Access (No Login Required)[/bold cyan]")
        console.print("=" * 50)
        
        public_client = SpotifyClient(use_user_auth=False)
        console.print("[green]✅ Public client initialized successfully[/green]")
        
        # Search for an artist (public data)
        artist_name = "Drake"
        console.print(f"\nSearching for artist: {artist_name}")
        
        artist = public_client.search_artist(artist_name)
        if artist:
            console.print(f"✅ Found: {artist['name']}")
            console.print(f"   Followers: {artist.get('followers', {}).get('total', 0):,}")
            console.print(f"   Genres: {', '.join(artist.get('genres', [])[:3])}")
            
            # Get top tracks
            top_tracks = public_client.get_artist_top_tracks(artist['id'])
            console.print(f"\n   Top Tracks ({len(top_tracks)} found):")
            for i, track in enumerate(top_tracks[:5], 1):
                artists = ', '.join([a['name'] for a in track.get('artists', [])])
                console.print(f"   {i}. {track.get('name', 'N/A')} - {artists}")
        else:
            console.print(f"❌ No artist found with name '{artist_name}'")
        
        # Example 2: Personal Data (Authorization Code Flow)
        console.print("\n[bold cyan]2. Personal Data Access (Requires Login)[/bold cyan]")
        console.print("=" * 55)
        
        console.print("[yellow]⚠️  This will open your browser for Spotify authentication[/yellow]")
        console.print("You'll need to authorize the app to access your personal data.")
        
        if console.input("\nContinue with personal data access? (y/n): ").lower() == 'y':
            personal_client = SpotifyClient(use_user_auth=True)
            console.print("[green]✅ Personal client initialized successfully[/green]")
            
            # Get user profile
            console.print("\nGetting your Spotify profile...")
            profile = personal_client.get_current_user_profile()
            console.print(f"✅ Profile loaded: {profile['display_name']}")
            console.print(f"   Email: {profile.get('email', 'N/A')}")
            console.print(f"   Country: {profile.get('country', 'N/A')}")
            console.print(f"   Product: {profile.get('product', 'N/A')}")
            
            # Get user's playlists
            console.print("\nGetting your playlists...")
            playlists = personal_client.get_user_playlists(limit=10)
            if playlists:
                console.print(f"✅ Found {len(playlists)} playlists:")
                for i, playlist in enumerate(playlists[:5], 1):
                    console.print(f"   {i}. {playlist['name']} ({playlist['tracks']['total']} tracks)")
            else:
                console.print("❌ No playlists found")
            
            # Get user's saved tracks
            console.print("\nGetting your saved tracks...")
            saved_tracks = personal_client.get_user_saved_tracks(limit=10)
            if saved_tracks:
                console.print(f"✅ Found {len(saved_tracks)} saved tracks:")
                for i, track in enumerate(saved_tracks[:5], 1):
                    artists = ', '.join([a['name'] for a in track.get('artists', [])])
                    console.print(f"   {i}. {track.get('name', 'N/A')} - {artists}")
            else:
                console.print("❌ No saved tracks found")
            
            # Get user's top tracks
            console.print("\nGetting your top tracks...")
            top_tracks = personal_client.get_user_top_tracks(limit=10)
            if top_tracks:
                console.print(f"✅ Found {len(top_tracks)} top tracks:")
                for i, track in enumerate(top_tracks[:5], 1):
                    artists = ', '.join([a['name'] for a in track.get('artists', [])])
                    console.print(f"   {i}. {track.get('name', 'N/A')} - {artists}")
            else:
                console.print("❌ No top tracks found")
            
            # Example 3: Create a playlist
            console.print("\n[bold cyan]3. Playlist Management[/bold cyan]")
            console.print("=" * 30)
            
            if console.input("Create a test playlist? (y/n): ").lower() == 'y':
                playlist_name = "Test Playlist from API"
                console.print(f"Creating playlist: {playlist_name}")
                
                playlist = personal_client.create_playlist(
                    name=playlist_name,
                    description="Created via Spotify API",
                    public=False
                )
                
                console.print(f"✅ Playlist created successfully!")
                console.print(f"   Name: {playlist['name']}")
                console.print(f"   ID: {playlist['id']}")
                console.print(f"   URL: {playlist['external_urls']['spotify']}")
                
                # Add some tracks to the playlist
                if top_tracks:
                    track_uris = [f"spotify:track:{track['id']}" for track in top_tracks[:3]]
                    result = personal_client.add_tracks_to_playlist(playlist['id'], track_uris)
                    console.print(f"✅ Added {len(track_uris)} tracks to playlist")
            
            # Example 4: Data Export
            console.print("\n[bold cyan]4. Data Export[/bold cyan]")
            console.print("=" * 15)
            
            if profile and playlists and saved_tracks:
                exporter = DataExporter()
                
                # Export personal data
                profile_file = exporter.export_to_json(profile)
                playlists_file = exporter.export_to_json(playlists)
                saved_tracks_file = exporter.export_tracks_to_csv(saved_tracks)
                
                console.print(f"✅ Personal data exported:")
                console.print(f"   Profile: {profile_file}")
                console.print(f"   Playlists: {playlists_file}")
                console.print(f"   Saved Tracks: {saved_tracks_file}")
        else:
            console.print("[yellow]Skipping personal data access[/yellow]")
        
        console.print("\n[bold green]🎉 Enhanced example completed successfully![/bold green]")
        console.print("\n[bold]Next steps:[/bold]")
        console.print("• Run 'python cli.py interactive' for interactive mode")
        console.print("• Run 'python cli.py my-profile' to get your profile")
        console.print("• Run 'python cli.py my-playlists' to see your playlists")
        console.print("• Run 'python cli.py create-playlist' to create a new playlist")
        console.print("• Check the exported files for data analysis")
        
    except Exception as e:
        console.print(f"[red]❌ Error: {e}[/red]")
        console.print("\n[bold]Troubleshooting:[/bold]")
        console.print("• Make sure you have a .env file with CLIENT_ID and CLIENT_SECRET")
        console.print("• For personal data, ensure your Spotify app has the correct redirect URI")
        console.print("• Check your Spotify API credentials")
        console.print("• Ensure you're connected to the internet")

if __name__ == "__main__":
    main() 