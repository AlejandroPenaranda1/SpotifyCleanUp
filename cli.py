"""
Enhanced Interactive CLI for Spotify API
Provides a command-line interface for exploring Spotify data with personal account access
"""

import click
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.text import Text
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.prompt import Prompt, Confirm
import sys

from spotify_client import SpotifyClient
from data_exporter import DataExporter

console = Console()

def display_tracks_table(tracks, title="Tracks"):
    """Display tracks in a formatted table"""
    table = Table(title=title, show_header=True, header_style="bold magenta")
    table.add_column("#", style="dim", width=3)
    table.add_column("Track Name", style="cyan")
    table.add_column("Artist", style="green")
    table.add_column("Album", style="yellow")
    table.add_column("Duration", style="blue")
    table.add_column("Popularity", style="red")
    
    for idx, track in enumerate(tracks, 1):
        duration_min = round(track.get('duration_ms', 0) / 60000, 2)
        artists = ', '.join([artist['name'] for artist in track.get('artists', [])])
        
        table.add_row(
            str(idx),
            track.get('name', 'N/A'),
            artists,
            track.get('album', {}).get('name', 'N/A'),
            f"{duration_min} min",
            str(track.get('popularity', 0))
        )
    
    console.print(table)

def display_artists_table(artists, title="Artists"):
    """Display artists in a formatted table"""
    table = Table(title=title, show_header=True, header_style="bold magenta")
    table.add_column("#", style="dim", width=3)
    table.add_column("Artist Name", style="cyan")
    table.add_column("Genres", style="green")
    table.add_column("Popularity", style="yellow")
    table.add_column("Followers", style="blue")
    
    for idx, artist in enumerate(artists, 1):
        genres = ', '.join(artist.get('genres', [])[:3])  # Show first 3 genres
        followers = artist.get('followers', {}).get('total', 0)
        
        table.add_row(
            str(idx),
            artist.get('name', 'N/A'),
            genres,
            str(artist.get('popularity', 0)),
            f"{followers:,}"
        )
    
    console.print(table)

def display_playlists_table(playlists, title="Playlists"):
    """Display playlists in a formatted table"""
    table = Table(title=title, show_header=True, header_style="bold magenta")
    table.add_column("#", style="dim", width=3)
    table.add_column("Playlist Name", style="cyan")
    table.add_column("Owner", style="green")
    table.add_column("Tracks", style="yellow")
    table.add_column("Public", style="blue")
    
    for idx, playlist in enumerate(playlists, 1):
        table.add_row(
            str(idx),
            playlist.get('name', 'N/A'),
            playlist.get('owner', {}).get('display_name', 'N/A'),
            str(playlist.get('tracks', {}).get('total', 0)),
            "Yes" if playlist.get('public', False) else "No"
        )
    
    console.print(table)

@click.group()
def cli():
    """Enhanced Spotify API Explorer - Interactive CLI for exploring Spotify data with personal account access"""
    pass

# Public data commands (work with client credentials)
@cli.command()
@click.option('--name', '-n', prompt='Artist name', help='Name of the artist to search for')
@click.option('--export', '-e', is_flag=True, help='Export results to CSV')
def search_artist(name, export):
    """Search for an artist and display their information (public data)"""
    try:
        with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}")) as progress:
            task = progress.add_task("Searching for artist...", total=None)
            
            client = SpotifyClient(use_user_auth=False)  # Use client credentials
            artist = client.search_artist(name)
            
            if not artist:
                console.print(f"[red]No artist found with name '{name}'[/red]")
                return
            
            progress.update(task, description="Getting artist details...")
            
            # Get top tracks
            top_tracks = client.get_artist_top_tracks(artist['id'])
            
            # Get albums
            albums = client.get_artist_albums(artist['id'])
            
            progress.update(task, description="Displaying results...")
        
        # Display artist info
        console.print(Panel(
            f"[bold cyan]{artist['name']}[/bold cyan]\n"
            f"Followers: {artist.get('followers', {}).get('total', 0):,}\n"
            f"Popularity: {artist.get('popularity', 0)}\n"
            f"Genres: {', '.join(artist.get('genres', []))}",
            title="Artist Information"
        ))
        
        # Display top tracks
        if top_tracks:
            display_tracks_table(top_tracks, f"Top Tracks by {artist['name']}")
        
        # Display albums
        if albums:
            table = Table(title=f"Albums by {artist['name']}", show_header=True, header_style="bold magenta")
            table.add_column("#", style="dim", width=3)
            table.add_column("Album Name", style="cyan")
            table.add_column("Type", style="green")
            table.add_column("Release Date", style="yellow")
            
            for idx, album in enumerate(albums[:10], 1):  # Show first 10 albums
                table.add_row(
                    str(idx),
                    album.get('name', 'N/A'),
                    album.get('album_type', 'N/A'),
                    album.get('release_date', 'N/A')
                )
            
            console.print(table)
        
        # Export if requested
        if export:
            exporter = DataExporter()
            tracks_file = exporter.export_tracks_to_csv(top_tracks)
            albums_file = exporter.export_to_json(albums)
            
            console.print(f"[green]Data exported to:[/green]")
            console.print(f"  Tracks: {tracks_file}")
            console.print(f"  Albums: {albums_file}")
    
    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")

@cli.command()
@click.option('--query', '-q', prompt='Search query', help='Search query for tracks')
@click.option('--limit', '-l', default=20, help='Number of results to return')
@click.option('--export', '-e', is_flag=True, help='Export results to CSV')
def search_tracks(query, limit, export):
    """Search for tracks (public data)"""
    try:
        with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}")) as progress:
            task = progress.add_task("Searching for tracks...", total=None)
            
            client = SpotifyClient(use_user_auth=False)  # Use client credentials
            tracks = client.search_tracks(query, limit)
            
            progress.update(task, description="Displaying results...")
        
        if not tracks:
            console.print(f"[red]No tracks found for query '{query}'[/red]")
            return
        
        display_tracks_table(tracks, f"Search Results for '{query}'")
        
        if export:
            exporter = DataExporter()
            filename = exporter.export_tracks_to_csv(tracks)
            console.print(f"[green]Data exported to: {filename}[/green]")
    
    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")

@cli.command()
@click.option('--artist', '-a', help='Artist name for recommendations')
@click.option('--track', '-t', help='Track name for recommendations')
@click.option('--limit', '-l', default=20, help='Number of recommendations')
@click.option('--export', '-e', is_flag=True, help='Export results to CSV')
def get_recommendations(artist, track, limit, export):
    """Get track recommendations (public data)"""
    try:
        client = SpotifyClient(use_user_auth=False)  # Use client credentials
        
        seed_artists = []
        seed_tracks = []
        
        if artist:
            with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}")) as progress:
                task = progress.add_task("Searching for artist...", total=None)
                artist_data = client.search_artist(artist)
                if artist_data:
                    seed_artists = [artist_data['id']]
                progress.update(task, description="Getting recommendations...")
        
        if track:
            with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}")) as progress:
                task = progress.add_task("Searching for track...", total=None)
                tracks = client.search_tracks(track, 1)
                if tracks:
                    seed_tracks = [tracks[0]['id']]
                progress.update(task, description="Getting recommendations...")
        
        if not seed_artists and not seed_tracks:
            console.print("[red]Please provide either --artist or --track parameter[/red]")
            return
        
        recommendations = client.get_recommendations(
            seed_artists=seed_artists,
            seed_tracks=seed_tracks,
            limit=limit
        )
        
        if not recommendations:
            console.print("[red]No recommendations found[/red]")
            return
        
        display_tracks_table(recommendations, "Track Recommendations")
        
        if export:
            exporter = DataExporter()
            filename = exporter.export_tracks_to_csv(recommendations)
            console.print(f"[green]Data exported to: {filename}[/green]")
    
    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")

# Personal data commands (require user authentication)
@cli.command()
@click.option('--export', '-e', is_flag=True, help='Export results to CSV')
def my_profile(export):
    """Get your Spotify profile information"""
    try:
        with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}")) as progress:
            task = progress.add_task("Getting your profile...", total=None)
            
            client = SpotifyClient(use_user_auth=True)  # Use user authentication
            profile = client.get_current_user_profile()
            
            progress.update(task, description="Displaying results...")
        
        console.print(Panel(
            f"[bold cyan]{profile['display_name']}[/bold cyan]\n"
            f"Email: {profile.get('email', 'N/A')}\n"
            f"Country: {profile.get('country', 'N/A')}\n"
            f"Followers: {profile.get('followers', {}).get('total', 0):,}\n"
            f"Product: {profile.get('product', 'N/A')}",
            title="Your Spotify Profile"
        ))
        
        if export:
            exporter = DataExporter()
            filename = exporter.export_to_json(profile)
            console.print(f"[green]Profile exported to: {filename}[/green]")
    
    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")

@cli.command()
@click.option('--limit', '-l', default=50, help='Number of playlists to return')
@click.option('--export', '-e', is_flag=True, help='Export results to CSV')
def my_playlists(limit, export):
    """Get your Spotify playlists"""
    try:
        with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}")) as progress:
            task = progress.add_task("Getting your playlists...", total=None)
            
            client = SpotifyClient(use_user_auth=True)  # Use user authentication
            playlists = client.get_user_playlists(limit)
            
            progress.update(task, description="Displaying results...")
        
        if not playlists:
            console.print("[yellow]No playlists found[/yellow]")
            return
        
        display_playlists_table(playlists, "Your Playlists")
        
        if export:
            exporter = DataExporter()
            filename = exporter.export_to_json(playlists)
            console.print(f"[green]Playlists exported to: {filename}[/green]")
    
    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")

@cli.command()
@click.option('--limit', '-l', default=50, help='Number of tracks to return')
@click.option('--export', '-e', is_flag=True, help='Export results to CSV')
def my_saved_tracks(limit, export):
    """Get your saved tracks"""
    try:
        with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}")) as progress:
            task = progress.add_task("Getting your saved tracks...", total=None)
            
            client = SpotifyClient(use_user_auth=True)  # Use user authentication
            tracks = client.get_user_saved_tracks(limit)
            
            progress.update(task, description="Displaying results...")
        
        if not tracks:
            console.print("[yellow]No saved tracks found[/yellow]")
            return
        
        display_tracks_table(tracks, "Your Saved Tracks")
        
        if export:
            exporter = DataExporter()
            filename = exporter.export_tracks_to_csv(tracks)
            console.print(f"[green]Saved tracks exported to: {filename}[/green]")
    
    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")

@cli.command()
@click.option('--limit', '-l', default=20, help='Number of tracks to return')
@click.option('--time-range', '-t', default='medium_term', 
              type=click.Choice(['short_term', 'medium_term', 'long_term']),
              help='Time range for top tracks')
@click.option('--export', '-e', is_flag=True, help='Export results to CSV')
def my_top_tracks(limit, time_range, export):
    """Get your top tracks"""
    try:
        with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}")) as progress:
            task = progress.add_task("Getting your top tracks...", total=None)
            
            client = SpotifyClient(use_user_auth=True)  # Use user authentication
            tracks = client.get_user_top_tracks(limit, time_range)
            
            progress.update(task, description="Displaying results...")
        
        if not tracks:
            console.print("[yellow]No top tracks found[/yellow]")
            return
        
        time_range_display = {
            'short_term': 'Last 4 weeks',
            'medium_term': 'Last 6 months', 
            'long_term': 'All time'
        }
        
        display_tracks_table(tracks, f"Your Top Tracks ({time_range_display[time_range]})")
        
        if export:
            exporter = DataExporter()
            filename = exporter.export_tracks_to_csv(tracks)
            console.print(f"[green]Top tracks exported to: {filename}[/green]")
    
    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")

@cli.command()
@click.option('--name', '-n', prompt='Playlist name', help='Name for the new playlist')
@click.option('--description', '-d', default='', help='Description for the playlist')
@click.option('--public', '-p', is_flag=True, default=True, help='Make playlist public')
def create_playlist(name, description, public):
    """Create a new playlist"""
    try:
        with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}")) as progress:
            task = progress.add_task("Creating playlist...", total=None)
            
            client = SpotifyClient(use_user_auth=True)  # Use user authentication
            playlist = client.create_playlist(name, description, public)
            
            progress.update(task, description="Playlist created!")
        
        console.print(Panel(
            f"[bold green]✅ Playlist created successfully![/bold green]\n"
            f"Name: {playlist['name']}\n"
            f"Description: {playlist.get('description', 'No description')}\n"
            f"Public: {'Yes' if playlist.get('public', False) else 'No'}\n"
            f"ID: {playlist['id']}\n"
            f"URL: {playlist['external_urls']['spotify']}",
            title="Playlist Created"
        ))
    
    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")

@cli.command()
@click.option('--playlist-id', '-p', prompt='Playlist ID', help='Spotify playlist ID')
@click.option('--track-uris', '-t', prompt='Track URIs (comma-separated)', help='Track URIs to add')
def add_to_playlist(playlist_id, track_uris):
    """Add tracks to a playlist"""
    try:
        # Parse track URIs
        uris = [uri.strip() for uri in track_uris.split(',')]
        
        with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}")) as progress:
            task = progress.add_task("Adding tracks to playlist...", total=None)
            
            client = SpotifyClient(use_user_auth=True)  # Use user authentication
            result = client.add_tracks_to_playlist(playlist_id, uris)
            
            progress.update(task, description="Tracks added!")
        
        console.print(Panel(
            f"[bold green]✅ Tracks added successfully![/bold green]\n"
            f"Added {len(uris)} tracks to playlist",
            title="Tracks Added"
        ))
    
    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")

@cli.command()
@click.option('--decade', '-d', prompt='Decade (e.g., 1980 for 1980s)', type=int, help='Decade to create playlists for')
def create_decade_playlists(decade):
    """Create playlists for each year in a decade from your liked songs"""
    try:
        with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}")) as progress:
            task = progress.add_task("Creating decade playlists...", total=None)
            
            client = SpotifyClient(use_user_auth=True)
            
            start_year = decade
            end_year = decade + 9
            
            result = client.create_decade_playlists(start_year, end_year)
            
            progress.update(task, completed=True)
            
            if result:
                console.print(f"\n[bold green]✅ Created {len(result)} playlists for the {decade}s![/bold green]")
                
                table = Table(title=f"Created Playlists for {decade}s")
                table.add_column("Year", style="cyan")
                table.add_column("Playlist Name", style="green")
                table.add_column("Tracks", style="yellow")
                table.add_column("URL", style="blue")
                
                for item in result:
                    table.add_row(
                        str(item["year"]),
                        item["playlist"]["name"],
                        str(item["track_count"]),
                        item["playlist"]["external_urls"]["spotify"]
                    )
                
                console.print(table)
            else:
                console.print(f"[yellow]No tracks found for the {decade}s[/yellow]")
                
    except Exception as e:
        console.print(f"[red]❌ Error: {e}[/red]")

@cli.command()
@click.option('--start-year', '-s', prompt='Start year', type=int, help='Start year for the range')
@click.option('--end-year', '-e', prompt='End year', type=int, help='End year for the range')
@click.option('--name', '-n', help='Custom playlist name')
@click.option('--include-classical', is_flag=True, help='Include classical music (default: exclude)')
def create_year_range_playlist(start_year, end_year, name, include_classical):
    """Create a playlist with liked songs from a specific year range"""
    try:
        with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}")) as progress:
            task = progress.add_task("Creating year range playlist...", total=None)
            
            client = SpotifyClient(use_user_auth=True)
            
            result = client.create_year_range_playlist(
                start_year=start_year,
                end_year=end_year,
                playlist_name=name,
                exclude_classical=not include_classical
            )
            
            progress.update(task, completed=True)
            
            console.print(f"\n[bold green]✅ Playlist created successfully![/bold green]")
            console.print(f"[cyan]Name:[/cyan] {result['playlist']['name']}")
            console.print(f"[cyan]Tracks:[/cyan] {result['track_count']}")
            console.print(f"[cyan]Year Range:[/cyan] {result['year_range']}")
            console.print(f"[cyan]URL:[/cyan] {result['playlist']['external_urls']['spotify']}")
            
    except Exception as e:
        console.print(f"[red]❌ Error: {e}[/red]")

@cli.command()
@click.option('--name', '-n', help='Custom playlist name')
def create_classical_playlist(name):
    """Create a playlist with all your classical music"""
    try:
        with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}")) as progress:
            task = progress.add_task("Creating classical playlist...", total=None)
            
            client = SpotifyClient(use_user_auth=True)
            
            result = client.create_classical_playlist(playlist_name=name)
            
            progress.update(task, completed=True)
            
            console.print(f"\n[bold green]✅ Classical playlist created successfully![/bold green]")
            console.print(f"[cyan]Name:[/cyan] {result['playlist']['name']}")
            console.print(f"[cyan]Tracks:[/cyan] {result['track_count']}")
            console.print(f"[cyan]URL:[/cyan] {result['playlist']['external_urls']['spotify']}")
            
    except Exception as e:
        console.print(f"[red]❌ Error: {e}[/red]")

@cli.command()
@click.option('--include-classical', is_flag=True, help='Include classical music in analysis')
def analyze_saved_tracks(include_classical):
    """Analyze your saved tracks and show distribution by year"""
    try:
        with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}")) as progress:
            task = progress.add_task("Analyzing saved tracks...", total=None)
            
            client = SpotifyClient(use_user_auth=True)
            
            tracks_by_year = client.analyze_saved_tracks_by_year(exclude_classical=not include_classical)
            
            progress.update(task, completed=True)
            
            if tracks_by_year:
                # Sort years
                years = sorted(tracks_by_year.keys())
                
                console.print(f"\n[bold green]📊 Analysis Complete![/bold green]")
                console.print(f"Found tracks from {min(years)} to {max(years)}")
                if not include_classical:
                    console.print("[yellow]Note: Classical music excluded from analysis[/yellow]")
                
                # Create table
                table = Table(title="Saved Tracks by Year")
                table.add_column("Year", style="cyan")
                table.add_column("Track Count", style="green")
                table.add_column("Sample Tracks", style="yellow")
                
                for year in years:
                    tracks = tracks_by_year[year]
                    sample_tracks = ", ".join([track["name"] for track in tracks[:3]])
                    if len(tracks) > 3:
                        sample_tracks += f" (+{len(tracks) - 3} more)"
                    
                    table.add_row(
                        str(year),
                        str(len(tracks)),
                        sample_tracks
                    )
                
                console.print(table)
                
                # Show decade summary
                console.print(f"\n[bold]Decade Summary:[/bold]")
                decades = {}
                for year in years:
                    decade = (year // 10) * 10
                    if decade not in decades:
                        decades[decade] = 0
                    decades[decade] += len(tracks_by_year[year])
                
                for decade in sorted(decades.keys()):
                    console.print(f"[cyan]{decade}s:[/cyan] {decades[decade]} tracks")
                
            else:
                console.print("[yellow]No saved tracks found with release dates[/yellow]")
                
    except Exception as e:
        console.print(f"[red]❌ Error: {e}[/red]")

@cli.command()
@click.option('--track', '-t', prompt='Track name', help='Track name to debug')
@click.option('--artist', '-a', help='Artist name (optional)')
def debug_classical(track, artist):
    """Debug why a track is being classified as classical music"""
    try:
        with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}")) as progress:
            task = progress.add_task("Debugging classical detection...", total=None)
            
            client = SpotifyClient(use_user_auth=True)
            
            result = client.debug_classical_detection(track, artist)
            
            progress.update(task, completed=True)
            
            if "error" in result:
                console.print(f"[red]❌ {result['error']}[/red]")
                return
            
            console.print(f"\n[bold cyan]🔍 Classical Detection Debug[/bold cyan]")
            console.print(f"[cyan]Track:[/cyan] {result['track_name']}")
            console.print(f"[cyan]Artist:[/cyan] {result['artist_name']}")
            console.print(f"[cyan]Album:[/cyan] {result['album_name']}")
            console.print(f"[cyan]Is Classical:[/cyan] {'Yes' if result['is_classical'] else 'No'}")
            
            if result['reasons']:
                console.print(f"\n[bold yellow]Reasons for classification:[/bold yellow]")
                for reason in result['reasons']:
                    console.print(f"• {reason}")
            else:
                console.print(f"\n[yellow]No classical indicators found[/yellow]")
            
            if 'album_genres' in result:
                console.print(f"\n[cyan]Album Genres:[/cyan] {', '.join(result['album_genres'])}")
            
    except Exception as e:
        console.print(f"[red]❌ Error: {e}[/red]")

@cli.command()
def debug_classical_playlist():
    """Debug the classical playlist and show all tracks being classified as classical"""
    try:
        with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}")) as progress:
            task = progress.add_task("Analyzing classical playlist...", total=None)
            
            client = SpotifyClient(use_user_auth=True)
            
            result = client.analyze_classical_playlist_debug()
            
            progress.update(task, completed=True)
            
            console.print(f"\n[bold green]🎼 Classical Playlist Debug[/bold green]")
            console.print(f"[cyan]Classical Tracks:[/cyan] {result['total_classical']}")
            console.print(f"[cyan]Non-Classical Tracks:[/cyan] {result['total_non_classical']}")
            
            if result['classical']:
                console.print(f"\n[bold yellow]🎼 Tracks Classified as Classical:[/bold yellow]")
                
                table = Table(title="Classical Tracks")
                table.add_column("#", style="dim", width=3)
                table.add_column("Track Name", style="cyan")
                table.add_column("Artist", style="green")
                table.add_column("Album", style="yellow")
                table.add_column("Reasons", style="red")
                
                for idx, track in enumerate(result['classical'], 1):
                    reasons = "; ".join(track['reasons']) if track['reasons'] else "No specific reason"
                    table.add_row(
                        str(idx),
                        track['name'][:40] + "..." if len(track['name']) > 40 else track['name'],
                        track['artist'][:30] + "..." if len(track['artist']) > 30 else track['artist'],
                        track['album'][:30] + "..." if len(track['album']) > 30 else track['album'],
                        reasons[:50] + "..." if len(reasons) > 50 else reasons
                    )
                
                console.print(table)
            else:
                console.print("[yellow]No tracks classified as classical[/yellow]")
            
    except Exception as e:
        console.print(f"[red]❌ Error: {e}[/red]")

@cli.command()
def decade_breakdown():
    """Show comprehensive decade breakdown with classical music separated"""
    try:
        with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}")) as progress:
            task = progress.add_task("Analyzing decades...", total=None)
            
            client = SpotifyClient(use_user_auth=True)
            
            result = client.get_comprehensive_decade_breakdown()
            
            progress.update(task, completed=True)
            
            console.print(f"\n[bold green]📊 Comprehensive Decade Breakdown[/bold green]")
            console.print(f"[cyan]Total Tracks:[/cyan] {result['total_tracks']}")
            console.print(f"[cyan]Classical Tracks:[/cyan] {result['classical_tracks']}")
            console.print(f"[cyan]Non-Classical Tracks:[/cyan] {result['non_classical_tracks']}")
            
            # Create table
            table = Table(title="Decade Breakdown (Classical vs Non-Classical)")
            table.add_column("Decade", style="cyan")
            table.add_column("Total", style="green")
            table.add_column("Classical", style="yellow")
            table.add_column("Non-Classical", style="blue")
            table.add_column("Classical %", style="red")
            
            for decade_name, data in result["decade_summary"].items():
                total = data["total"]
                classical = data["classical"]
                non_classical = data["non_classical"]
                classical_percent = (classical / total * 100) if total > 0 else 0
                
                table.add_row(
                    decade_name,
                    str(total),
                    str(classical),
                    str(non_classical),
                    f"{classical_percent:.1f}%"
                )
            
            console.print(table)
            
            # Highlight decades with classical music
            classical_decades = []
            for decade_name, data in result["decade_summary"].items():
                if data["classical"] > 0:
                    classical_decades.append((decade_name, data["classical"]))
            
            if classical_decades:
                console.print(f"\n[bold yellow]🎼 Decades with Classical Music:[/bold yellow]")
                for decade_name, count in classical_decades:
                    console.print(f"• {decade_name}: {count} classical tracks")
            
    except Exception as e:
        console.print(f"[red]❌ Error: {e}[/red]")

@cli.command()
def interactive():
    """Start interactive mode with both public and personal data access"""
    console.print(Panel(
        "[bold cyan]Enhanced Spotify API Explorer[/bold cyan]\n"
        "Welcome to the interactive Spotify API explorer!\n"
        "You can access both public data and your personal Spotify data.\n"
        "Type 'help' for available commands or 'quit' to exit.",
        title="Welcome"
    ))
    
    # Initialize both clients
    public_client = SpotifyClient(use_user_auth=False)
    personal_client = None
    
    while True:
        try:
            command = Prompt.ask("\n[bold green]spotify[/bold green] > ")
            
            if command.lower() in ['quit', 'exit', 'q']:
                console.print("[yellow]Goodbye![/yellow]")
                break
            
            elif command.lower() == 'help':
                console.print(Panel(
                    "[bold]Available Commands:[/bold]\n"
                    "[cyan]Public Data (no login required):[/cyan]\n"
                    "• search <artist_name> - Search for an artist\n"
                    "• tracks <query> - Search for tracks\n"
                    "• recommend <artist_name> - Get recommendations based on artist\n"
                    "\n[green]Personal Data (requires login):[/green]\n"
                    "• profile - Get your Spotify profile\n"
                    "• playlists - Get your playlists\n"
                    "• saved - Get your saved tracks\n"
                    "• top - Get your top tracks\n"
                    "• create <name> - Create a new playlist\n"
                    "• add <playlist_id> <track_uris> - Add tracks to playlist\n"
                    "\n[blue]General:[/blue]\n"
                    "• help - Show this help\n"
                    "• quit - Exit the program",
                    title="Help"
                ))
            
            elif command.lower().startswith('search '):
                artist_name = command[7:].strip()
                if artist_name:
                    artist = public_client.search_artist(artist_name)
                    if artist:
                        console.print(f"[green]Found artist: {artist['name']}[/green]")
                        top_tracks = public_client.get_artist_top_tracks(artist['id'])
                        display_tracks_table(top_tracks, f"Top Tracks by {artist['name']}")
                    else:
                        console.print(f"[red]No artist found with name '{artist_name}'[/red]")
                else:
                    console.print("[red]Please provide an artist name[/red]")
            
            elif command.lower().startswith('tracks '):
                query = command[7:].strip()
                if query:
                    tracks = public_client.search_tracks(query, 10)
                    display_tracks_table(tracks, f"Search Results for '{query}'")
                else:
                    console.print("[red]Please provide a search query[/red]")
            
            elif command.lower().startswith('recommend '):
                artist_name = command[10:].strip()
                if artist_name:
                    artist = public_client.search_artist(artist_name)
                    if artist:
                        recommendations = public_client.get_recommendations(seed_artists=[artist['id']])
                        display_tracks_table(recommendations, "Recommendations")
                    else:
                        console.print(f"[red]No artist found with name '{artist_name}'[/red]")
                else:
                    console.print("[red]Please provide an artist name[/red]")
            
            elif command.lower() == 'profile':
                if not personal_client:
                    personal_client = SpotifyClient(use_user_auth=True)
                profile = personal_client.get_current_user_profile()
                console.print(f"[green]Profile: {profile['display_name']}[/green]")
                console.print(f"Email: {profile.get('email', 'N/A')}")
            
            elif command.lower() == 'playlists':
                if not personal_client:
                    personal_client = SpotifyClient(use_user_auth=True)
                playlists = personal_client.get_user_playlists()
                display_playlists_table(playlists, "Your Playlists")
            
            elif command.lower() == 'saved':
                if not personal_client:
                    personal_client = SpotifyClient(use_user_auth=True)
                tracks = personal_client.get_user_saved_tracks()
                display_tracks_table(tracks, "Your Saved Tracks")
            
            elif command.lower() == 'top':
                if not personal_client:
                    personal_client = SpotifyClient(use_user_auth=True)
                tracks = personal_client.get_user_top_tracks()
                display_tracks_table(tracks, "Your Top Tracks")
            
            elif command.lower().startswith('create '):
                playlist_name = command[7:].strip()
                if playlist_name:
                    if not personal_client:
                        personal_client = SpotifyClient(use_user_auth=True)
                    playlist = personal_client.create_playlist(playlist_name)
                    console.print(f"[green]Created playlist: {playlist['name']}[/green]")
                else:
                    console.print("[red]Please provide a playlist name[/red]")
            
            else:
                console.print("[red]Unknown command. Type 'help' for available commands.[/red]")
        
        except KeyboardInterrupt:
            console.print("\n[yellow]Goodbye![/yellow]")
            break
        except Exception as e:
            console.print(f"[red]Error: {e}[/red]")

@cli.command()
@click.option('--track', '-t', prompt='Track name', help='Track name to debug from saved songs')
def debug_saved_track(track):
    """Debug a specific track from your saved songs"""
    try:
        with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}")) as progress:
            task = progress.add_task("Debugging saved track...", total=None)
            
            client = SpotifyClient(use_user_auth=True)
            
            result = client.debug_saved_track(track)
            
            progress.update(task, completed=True)
            
            if "error" in result:
                console.print(f"[red]❌ {result['error']}[/red]")
                return
            
            console.print(f"\n[bold cyan]🔍 Saved Track Debug[/bold cyan]")
            console.print(f"[cyan]Track:[/cyan] {result['track_name']}")
            console.print(f"[cyan]Artist:[/cyan] {result['artist_name']}")
            console.print(f"[cyan]Album:[/cyan] {result['album_name']}")
            console.print(f"[cyan]Is Classical:[/cyan] {'Yes' if result['is_classical'] else 'No'}")
            
            if result['reasons']:
                console.print(f"\n[bold yellow]Reasons for classification:[/bold yellow]")
                for reason in result['reasons']:
                    console.print(f"• {reason}")
            else:
                console.print(f"\n[yellow]No classical indicators found[/yellow]")
            
    except Exception as e:
        console.print(f"[red]❌ Error: {e}[/red]")

if __name__ == '__main__':
    cli() 