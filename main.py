"""
Enhanced Spotify API Project
Main entry point for the Spotify API explorer
"""

from spotify_client import SpotifyClient
from data_exporter import DataExporter
from rich.console import Console
from rich.table import Table

console = Console()

def display_tracks_simple(tracks, title="Tracks"):
    """Display tracks in a simple format """
    console.print(f"\n[bold cyan]{title}[/bold cyan]")
    for idx, track in enumerate(tracks, 1):
        artists = ', '.join([artist['name'] for artist in track.get('artists', [])])
        console.print(f"{idx}. {track.get('name', 'N/A')} - {artists}")

def main():
    """Main function demonstrating the enhanced Spotify API features"""
    try:
        console.print("[bold green]🎵 Spotify API Explorer[/bold green]")
        console.print("=" * 50)
        
        # Initialize client
        client = SpotifyClient()
        
        # Example: Search for an artist
        artist_name = "The Weeknd"
        console.print(f"\n[bold]Searching for artist: {artist_name}[/bold]")
        
        artist = client.search_artist(artist_name)
        if artist:
            console.print(f"[green]Found: {artist['name']}[/green]")
            console.print(f"Followers: {artist.get('followers', {}).get('total', 0):,}")
            console.print(f"Genres: {', '.join(artist.get('genres', []))}")
            
            # Get top tracks
            top_tracks = client.get_artist_top_tracks(artist['id'])
            display_tracks_simple(top_tracks, f"Top Tracks by {artist['name']}")
            
            # Get albums
            albums = client.get_artist_albums(artist['id'], 5)
            console.print(f"\n[bold cyan]Recent Albums by {artist['name']}[/bold cyan]")
            for idx, album in enumerate(albums[:5], 1):
                console.print(f"{idx}. {album.get('name', 'N/A')} ({album.get('album_type', 'N/A')})")
            
            # Get recommendations
            recommendations = client.get_recommendations(seed_artists=[artist['id']], limit=5)
            display_tracks_simple(recommendations, "Recommended Tracks")
            
            # Export data
            exporter = DataExporter()
            tracks_file = exporter.export_tracks_to_csv(top_tracks)
            console.print(f"\n[green]Data exported to: {tracks_file}[/green]")
            
        else:
            console.print(f"[red]No artist found with name '{artist_name}'[/red]")
        
        # Example: Search for tracks
        track_query = "Blinding Lights"
        console.print(f"\n[bold]Searching for tracks: {track_query}[/bold]")
        
        tracks = client.search_tracks(track_query, 5)
        display_tracks_simple(tracks, f"Search Results for '{track_query}'")
        
    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")

if __name__ == "__main__":
    main()