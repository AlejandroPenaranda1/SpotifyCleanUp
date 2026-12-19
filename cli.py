"""
Enhanced Interactive CLI for Spotify API
Provides a command-line interface for exploring Spotify data with personal account access
"""

from collections import Counter
from functools import wraps
from pathlib import Path

import click
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.text import Text
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.prompt import Prompt

from playlist_tools import ITEM_URI, read_backup_plan
from spotify_client import SpotifyClient, operation_error
from data_exporter import DataExporter

console = Console()

def get_personal_client(*, login_now=True) -> SpotifyClient:
    """Log in before a read spinner, or inside a write's accounting boundary."""
    client = SpotifyClient(use_user_auth=True)
    if login_now:
        client.ensure_logged_in()
    return client


def report_error(error):
    """Exit nonzero on failures, including legacy reads and exports."""
    if isinstance(error, click.ClickException):
        raise error
    raise click.ClickException(operation_error(error)) from None


def display_tracks_table(tracks, title="Tracks"):
    """Display tracks in a formatted table"""
    table = Table(title=title, show_header=True, header_style="bold magenta")
    table.add_column("#", style="dim", width=3)
    table.add_column("Track Name", style="cyan")
    table.add_column("Artist", style="green")
    table.add_column("Album", style="yellow")
    table.add_column("Duration", style="blue")
    
    for idx, track in enumerate(tracks, 1):
        duration_min = round(track.get('duration_ms', 0) / 60000, 2)
        artists = ', '.join([artist['name'] for artist in track.get('artists', [])])
        
        table.add_row(
            str(idx),
            track.get('name', 'N/A'),
            artists,
            track.get('album', {}).get('name', 'N/A'),
            f"{duration_min} min"
        )
    
    console.print(table)

def display_playlists_table(playlists, title="Playlists"):
    """Display playlists in a formatted table"""
    table = Table(title=title, show_header=True, header_style="bold magenta")
    table.add_column("#", style="dim", width=3)
    table.add_column("Playlist Name", style="cyan")
    table.add_column("ID", style="dim", no_wrap=True)
    table.add_column("Owner", style="green")
    table.add_column("Tracks", style="yellow")
    table.add_column("Public", style="blue")
    
    for idx, playlist in enumerate(playlists, 1):
        table.add_row(
            str(idx),
            Text(playlist.get('name') or 'N/A'),
            playlist.get('id', 'N/A'),
            (playlist.get('owner') or {}).get('display_name') or 'N/A',
            str((playlist.get('items') or playlist.get('tracks') or {}).get('total', 0)),
            {True: "Yes", False: "No"}.get(playlist.get('public'), "Unknown")
        )
    
    console.print(table)

def print_artist_genres(result):
    """Show the Spotify genres of each credited artist (classifier input)"""
    console.print("\n[cyan]Artist genres (from Spotify):[/cyan]")
    for credit in result["artist_evidence"]:
        labels = ", ".join(credit["genres"])
        status = credit["state"] + (" · expired labels ignored" if credit["expired"] else "")
        click.echo(f"• {credit['name']} · {status}" + (f" · {labels}" if labels else ""))


@click.group()
def cli():
    """Enhanced Spotify API Explorer - Interactive CLI for exploring Spotify data with personal account access"""
    pass

# Public data commands (work with client credentials)
@cli.command()
@click.option('--name', '-n', prompt='Artist name', help='Name of the artist to search for')
@click.option('--export', '-e', is_flag=True, help='Export results to JSON')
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
            
            # Get albums
            albums = client.get_artist_albums(artist['id'])
            
            progress.update(task, description="Displaying results...")
        
        # Display artist info
        console.print(Panel(
            f"[bold cyan]{artist['name']}[/bold cyan]\n"
            f"Genres: {', '.join(artist.get('genres', [])) or 'N/A'}\n"
            f"URL: {artist.get('external_urls', {}).get('spotify', 'N/A')}",
            title="Artist Information"
        ))
        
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
            albums_file = exporter.export_to_json(albums)
            console.print(f"[green]Albums exported to: {albums_file}[/green]")
    
    except Exception as e:
        report_error(e)

@cli.command()
@click.option('--query', '-q', prompt='Search query', help='Search query for tracks')
@click.option('--limit', '-l', default=20, type=click.IntRange(min=1), help='Number of results to return')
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
        
        click.echo(f"Found {len(tracks)} {'track' if len(tracks) == 1 else 'tracks'}.")
        display_tracks_table(tracks, f"Search Results for '{query}'")
        
        if export:
            exporter = DataExporter()
            filename = exporter.export_tracks_to_csv(tracks)
            console.print(f"[green]Data exported to: {filename}[/green]")
    
    except Exception as e:
        report_error(e)

# Personal data commands (require user authentication)
@cli.command()
@click.option('--export', '-e', is_flag=True, help='Export results to JSON')
def my_profile(export):
    """Get your Spotify profile information"""
    try:
        client = get_personal_client()

        with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}")) as progress:
            task = progress.add_task("Getting your profile...", total=None)
            
            profile = client.get_current_user_profile()
            
            progress.update(task, description="Displaying results...")
        
        console.print(Panel(
            f"[bold cyan]{profile.get('display_name') or profile.get('id', 'N/A')}[/bold cyan]\n"
            f"User ID: {profile.get('id', 'N/A')}\n"
            f"URI: {profile.get('uri', 'N/A')}",
            title="Your Spotify Profile"
        ))
        
        if export:
            exporter = DataExporter()
            filename = exporter.export_profile(profile)
            console.print(f"[green]Profile exported to: {filename}[/green]")
    
    except Exception as e:
        report_error(e)

@cli.command()
@click.option('--limit', '-l', default=None, type=click.IntRange(min=1), help='Max playlists to show (default: all)')
@click.option('--export', '-e', is_flag=True, help='Export results to JSON')
def my_playlists(limit, export):
    """Get your Spotify playlists"""
    try:
        client = get_personal_client()

        with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}")) as progress:
            task = progress.add_task("Getting your playlists...", total=None)
            
            playlists = client.get_user_playlists(limit)
            
            progress.update(task, description="Displaying results...")
        
        if not playlists:
            console.print("[yellow]No playlists found[/yellow]")
            return
        
        display_playlists_table(playlists, "Your Playlists")
        
        if export:
            exporter = DataExporter()
            filename = exporter.export_playlists(playlists)
            console.print(f"[green]Playlists exported to: {filename}[/green]")
    
    except Exception as e:
        report_error(e)

@cli.command()
@click.option('--limit', '-l', default=50, type=click.IntRange(min=1), help='Number of tracks to return')
@click.option('--export', '-e', is_flag=True, help='Export results to CSV')
def my_saved_tracks(limit, export):
    """Get your saved tracks"""
    try:
        client = get_personal_client()

        with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}")) as progress:
            task = progress.add_task("Getting your saved tracks...", total=None)
            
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
        report_error(e)

@cli.command()
@click.option('--limit', '-l', default=20, type=click.IntRange(min=1), help='Number of tracks to return')
@click.option('--time-range', '-t', default='medium_term', 
              type=click.Choice(['short_term', 'medium_term', 'long_term']),
              help='Time range for top tracks')
@click.option('--export', '-e', is_flag=True, help='Export results to CSV')
def my_top_tracks(limit, time_range, export):
    """Get your top tracks"""
    try:
        client = get_personal_client()

        with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}")) as progress:
            task = progress.add_task("Getting your top tracks...", total=None)
            
            tracks = client.get_user_top_tracks(limit, time_range)
            
            progress.update(task, description="Displaying results...")
        
        if not tracks:
            console.print("[yellow]No top tracks found[/yellow]")
            return
        
        time_range_display = {
            'short_term': 'Last 4 weeks',
            'medium_term': 'Last 6 months', 
            'long_term': 'Approximately the last year'
        }
        
        display_tracks_table(tracks, f"Your Top Tracks ({time_range_display[time_range]})")
        
        if export:
            exporter = DataExporter()
            filename = exporter.export_tracks_to_csv(tracks)
            console.print(f"[green]Top tracks exported to: {filename}[/green]")
    
    except Exception as e:
        report_error(e)

def playlist_command(fn):
    """Report failed playlist operations to both the terminal and calling scripts."""
    @wraps(fn)
    def run(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except Exception as exc:
            report_error(exc)

    return cli.command()(run)


dry_run_option = click.option("--dry-run", is_flag=True, help="Preview without changing Spotify or saving backups.")
backup_option = click.option("--backup", is_flag=True, help="Back up each existing target before adding items.")


def show_counts(label, result):
    click.echo(f"{label} · {result['total']} requested · {result['acknowledged']} acknowledged · "
               f"{result['rejected']} rejected · {result['uncertain']} uncertain · "
               f"{result['not_attempted']} not attempted")
    if result["errors"] and result["total"] > 1:
        # Writes stop on the first failure. The four counts describe contiguous slices.
        first = 1
        ranges = []
        for outcome in ("acknowledged", "rejected", "uncertain", "not_attempted"):
            count = result[outcome]
            if count:
                positions = str(first) if count == 1 else f"{first}–{first + count - 1}"
                ranges.append(f"{positions} {outcome.replace('_', ' ')}")
                first += count
        click.echo("Request positions · " + " · ".join(ranges))


def report_write(result, *, creation_only=False):
    """Report the create and its dependent writes even when verification stopped population."""
    creation = result if creation_only else result.get("creation")
    if creation:
        show_counts("Playlist creation", creation)
        if creation["playlist_id"]:
            click.echo(f"Destination ID · {creation['playlist_id']}")
    if not creation_only:
        show_counts("Items", result)
        if result.get("verification") == "verified":
            click.echo(f"Restoration verified · private copy · {result['total']} items in order · "
                       f"{result['skipped']} skipped. Playback was not tested.")
        elif result.get("verification") in ("incomplete", "uncertain"):
            click.echo("API acknowledgements retained. Inspect the new copy before taking further action.")
        elif result["acknowledged"]:
            click.echo("API acknowledgement only. Membership has not been independently verified.")
    if result["errors"]:
        if creation and (creation["acknowledged"] or creation["uncertain"]):
            click.echo("The playlist may already exist. Check it before creating another copy.")
            if not creation_only and result["total"] and result["acknowledged"] < result["total"]:
                click.echo("Playlist population incomplete.")
        if result["uncertain"] or (creation and creation["uncertain"]):
            click.echo("Write outcome unknown. Inspect Spotify before retrying.")
        raise click.ClickException(" ".join(result["errors"]))
    links = (result.get("playlist") or {}).get("external_urls")
    if isinstance(links, dict) and isinstance(links.get("spotify"), str):
        click.echo(links["spotify"])


def show_organization(result):
    playlist = result["playlist"]
    planned = result["planned_uris"]
    prefix = "Dry run · " if result["dry_run"] else ""
    target = f" ({playlist['id']})" if playlist.get("id") else ""
    if result["errors"]:
        action = "Incomplete review for" if result["dry_run"] else "Incomplete update for"
    elif not planned:
        action = "No changes for"
    elif result["dry_run"]:
        action = "Would update" if playlist.get("id") else "Would create"
    else:
        action = "Update acknowledged for"
    present = result["already_present"]
    membership = "Existing membership unknown" if present is None else f"{present} already present"
    click.echo(f"{prefix}{action} {playlist['name']}{target} · "
               f"{membership} · {result['skipped']} skipped · "
               f"{result['duplicates']} duplicate inputs")
    if result["dry_run"]:
        if result["errors"]:
            raise click.ClickException(" ".join(result["errors"]))
        visibility = "Public" if playlist["public"] else "Private"
        click.echo(f"{visibility} playlist · {len(planned)} proposed additions")
        for uri, track in zip(planned, result["preview_tracks"]):
            artist = ", ".join(a["name"] for a in track.get("artists") or [] if a.get("name"))
            title = track.get("name") or "Unknown title"
            if artist:
                title += " — " + artist
            click.echo(f"  + {title} ({uri})")
    elif planned or result["errors"]:
        report_write(result)


def create_empty(name, description, public, dry_run, client=None):
    SpotifyClient.validate_new_playlist(name, public)
    visibility = "public" if public else "private"
    if dry_run:
        click.echo(f"Dry run · Would create {visibility} playlist {name!r}.")
        return
    creation = (client or get_personal_client(login_now=False)).create_playlist(name, description, public)
    report_write(creation, creation_only=True)
    click.echo(f"Created {visibility} playlist {name!r} ({creation['playlist_id']}).")


@playlist_command
@click.option('--name', '-n', prompt='Playlist name')
@click.option('--description', '-d', default='')
@click.option('--public/--private', '-p/-P', default=False, help='Make the playlist public (default private).')
@dry_run_option
def create_playlist(name, description, public, dry_run):
    """Create an empty playlist."""
    create_empty(name, description, public, dry_run)


@playlist_command
@click.option('--playlist-id', '-p', prompt='Playlist ID')
@click.option('--track-uris', '-t', prompt='Track URIs (comma-separated)')
@click.option('--public', is_flag=True, help='Require an owned public playlist instead of a private one.')
@dry_run_option
@backup_option
def add_to_playlist(playlist_id, track_uris, public, dry_run, backup):
    """Append items by URI in the supplied order, including duplicates."""
    uris = [uri.strip() for uri in track_uris.split(',')]
    if not all(ITEM_URI.fullmatch(uri) for uri in uris):
        raise click.BadParameter("Use comma-separated Spotify track or episode URIs.", param_hint="--track-uris")
    client = get_personal_client(login_now=dry_run)
    if dry_run:
        info = client.prepare_append(playlist_id, public=public, backup=backup, dry_run=True)
        visibility = "public" if public else "private"
        click.echo(f"Dry run · Would append {len(uris)} items to {info['name']} ({playlist_id}, {visibility}).")
        for uri in uris:
            click.echo(f"  + {uri}")
        return
    report_write(client.add_tracks_to_playlist(playlist_id, uris, public=public, backup=backup))


@playlist_command
@click.option('--decade', '-d', prompt='Decade (e.g., 1980 for 1980s)', type=int)
@dry_run_option
@backup_option
def create_decade_playlists(decade, dry_run, backup):
    """Create or update one playlist per year in a decade."""
    results = get_personal_client().create_decade_playlists(decade, dry_run=dry_run, backup=backup)
    if not results:
        click.echo(f"No matching tracks for {decade}–{decade + 9}.")
    for result in results:
        if result["errors"]:
            completed = ", ".join(str(r["year"]) for r in results[:-1]) or "none"
            remaining = ", ".join(map(str, result["remaining_years"])) or "none"
            click.echo(f"Completed years: {completed}. Stopped at {result['year']}. "
                       f"Years not started: {remaining}.")
        show_organization(result)


@playlist_command
@click.option('--start-year', '-s', prompt='Start year', type=int)
@click.option('--end-year', '-e', prompt='End year', type=int)
@click.option('--name', '-n', help='Custom playlist name')
@click.option('--include-classical', is_flag=True, help='Include classical music (default exclude)')
@dry_run_option
@backup_option
def create_year_range_playlist(start_year, end_year, name, include_classical, dry_run, backup):
    """Organize liked songs from a range of release years."""
    result = get_personal_client().create_year_range_playlist(
        start_year, end_year, name, exclude_classical=not include_classical,
        dry_run=dry_run, backup=backup)
    show_organization(result)


@playlist_command
@click.option('--name', '-n', help='Custom playlist name')
@dry_run_option
@backup_option
def create_classical_playlist(name, dry_run, backup):
    """Organize classical music from Liked Songs."""
    show_organization(get_personal_client().create_classical_playlist(name, dry_run=dry_run, backup=backup))


@playlist_command
@click.option('--playlist-id', '-p', required=True, help='ID of a playlist you own.')
@click.option('--output', '-o', type=click.Path(dir_okay=False, path_type=Path),
              help='New JSON file. Defaults to a timestamped file under backups/.')
def backup_playlist(playlist_id, output):
    """Export a playlist in order, preserving duplicates and missing slots."""
    path = get_personal_client().backup_playlist(playlist_id, output)
    click.echo(f"Backup saved to {path}")


@playlist_command
@click.argument("file", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option('--name', '-n', help='Name for the new private copy.')
@dry_run_option
def restore_playlist(file, name, dry_run):
    """Restore a backup as a new private copy without editing the original."""
    plan = read_backup_plan(file)
    original, uris, skipped = plan.playlist, plan.uris, len(plan.skipped)
    name = name or f"{original['name']} (restored)"
    SpotifyClient.validate_new_playlist(name, False)
    click.echo(f"Source · {original['name']} ({original['id']}) · {len(uris)} Spotify items · "
               f"{skipped} local or missing entries skipped")
    click.echo("A new private copy cannot restore original addition dates, collaborators, followers "
               "or access to unavailable recordings. A matching URI does not guarantee playback.")
    for row in plan.skipped:
        reason = "Local file" if row["issue"] == "local" else "Missing Spotify URI"
        title = row["name"] or row["issue"]
        click.echo(f"  Skip #{row['position']} · {title} · {reason} · {row['reason']}")
    if not uris and skipped:
        if dry_run:
            click.echo("Dry run · No restorable Spotify items. No copy would be created.")
            return
        raise click.ClickException("No restorable Spotify items. No copy created.")
    if dry_run:
        click.echo(f"Dry run · Would create private playlist {name!r}.")
        for row in plan.entries:
            click.echo(f"  + #{row['position']} · {row['uri']} · {row['name'] or 'Unknown title'}")
        return
    client = get_personal_client(login_now=False)
    result = client.restore_playlist(original, name, uris, skipped,
                                     positions=[row["position"] for row in plan.entries])
    report_write(result)


@playlist_command
@click.option('--playlist-id', '-p', help='Scan a single accessible playlist.')
@click.option('--all-owned', is_flag=True, help='Scan every playlist you own.')
@click.option('--liked', is_flag=True, help='Scan your Liked Songs.')
def find_unavailable(playlist_id, all_owned, liked):
    """Find playback issues and missing playlist slots without removing them."""
    if sum((bool(playlist_id), all_owned, liked)) != 1:
        raise click.UsageError("Choose exactly one of --playlist-id, --all-owned or --liked.")
    client = get_personal_client()
    if all_owned:
        targets = [(p["id"], p["name"]) for p in client.get_owned_playlists()]
    else:
        targets = [(playlist_id, "Liked Songs" if liked else "Playlist")]
    counts = Counter()
    scanned = 0
    for target, label in targets:
        click.echo(f"{label} ({target})" if target else label)
        total, rows = client.find_unavailable(target)
        scanned += total
        for row in rows:
            counts[row["issue"]] += 1
            name = row["name"] or row["uri"] or "Unknown title"
            artist = ", ".join(row["artists"])
            title = f"{name} — {artist}" if artist else name
            click.echo(f"  #{row['position']}  {row['issue']} · {title} · {row['reason']}")
    click.echo(f"Scanned {scanned} entries · {counts['unplayable']} unplayable · "
               f"{counts['restricted']} restricted · {counts['placeholder']} placeholders · "
               f"{counts['local']} local · {counts['unknown']} unresolved identities · "
               f"{counts['unconfirmed']} unconfirmed")
    click.echo("Read only. Unflagged entries may still have playback issues.")


@cli.command()
@click.option('--include-classical', is_flag=True, help='Include classical music in analysis')
def analyze_saved_tracks(include_classical):
    """Analyze your saved tracks and show distribution by year"""
    try:
        client = get_personal_client()

        with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}")) as progress:
            task = progress.add_task("Analyzing saved tracks...", total=None)
            
            tracks_by_year = client.analyze_saved_tracks_by_year(exclude_classical=not include_classical)
            
            progress.update(task, completed=True)
            
            if tracks_by_year:
                # Sort years
                years = sorted(tracks_by_year.keys())
                
                console.print(f"\n[bold green]📊 Saved tracks by year[/bold green]")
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
                
        client.require_complete_classification()
    except Exception as e:
        report_error(e)

@cli.command()
@click.option('--track', '-t', prompt='Track name', help='Track name to debug')
@click.option('--artist', '-a', help='Artist name (optional)')
def debug_classical(track, artist):
    """Debug why a track is being classified as classical music"""
    try:
        client = get_personal_client()

        with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}")) as progress:
            task = progress.add_task("Debugging classical detection...", total=None)
            
            result = client.debug_classical_detection(track, artist)
            
            progress.update(task, completed=True)
            
            if "error" in result:
                raise click.ClickException(result["error"])
            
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
            
            print_artist_genres(result)
            
        client.require_complete_classification()
    except Exception as e:
        report_error(e)

@cli.command()
def debug_classical_playlist():
    """Debug the classical playlist and show all tracks being classified as classical"""
    try:
        client = get_personal_client()

        with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}")) as progress:
            task = progress.add_task("Analyzing classical playlist...", total=None)
            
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
                        reasons
                    )
                
                console.print(table)
            else:
                console.print("[yellow]No tracks classified as classical[/yellow]")
            
        client.require_complete_classification()
    except Exception as e:
        report_error(e)

@cli.command()
def decade_breakdown():
    """Show comprehensive decade breakdown with classical music separated"""
    try:
        client = get_personal_client()

        with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}")) as progress:
            task = progress.add_task("Analyzing decades...", total=None)
            
            result = client.get_comprehensive_decade_breakdown()
            
            progress.update(task, completed=True)
            
            console.print(f"\n[bold green]📊 Comprehensive Decade Breakdown[/bold green]")
            console.print(f"[cyan]Total Tracks:[/cyan] {result['total_tracks']}")
            console.print(f"[cyan]Classical Tracks:[/cyan] {result['classical_tracks']}")
            console.print(f"[cyan]Non-Classical Tracks:[/cyan] {result['non_classical_tracks']}")
            
            console.print(f"Undated tracks outside the decades: {result['undated_tracks']}")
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
            
        client.require_complete_classification()
    except Exception as e:
        report_error(e)

@cli.command()
@dry_run_option
def interactive(dry_run):
    """Start interactive mode with both public and personal data access"""
    console.print(Panel(
        "[bold cyan]Enhanced Spotify API Explorer[/bold cyan]\n"
        "Welcome to the interactive Spotify API explorer!\n"
        "You can access both public data and your personal Spotify data.\n"
        "Type 'help' for available commands or 'quit' to exit.",
        title="Welcome"
    ))
    
    # Initialize both clients
    public_client = None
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
                    "• search <artist_name> - Search for an artist and their albums\n"
                    "• tracks <query> - Search for tracks\n"
                    "\n[green]Personal Data (requires login):[/green]\n"
                    "• profile - Get your Spotify profile\n"
                    "• playlists - Get your playlists\n"
                    "• saved - Get your saved tracks\n"
                    "• top - Get your top tracks\n"
                    "• create <name> - Create a new playlist\n"
                    "\n[blue]General:[/blue]\n"
                    "• help - Show this help\n"
                    "• quit - Exit the program",
                    title="Help"
                ))
            
            elif command.lower().startswith('search '):
                artist_name = command[7:].strip()
                if artist_name:
                    public_client = public_client or SpotifyClient(use_user_auth=False)
                    artist = public_client.search_artist(artist_name)
                    if artist:
                        console.print(f"[green]Found artist: {artist['name']}[/green]")
                        for album in public_client.get_artist_albums(artist['id'], 10):
                            console.print(f"• {album.get('name', 'N/A')} ({album.get('release_date', 'N/A')})")
                    else:
                        console.print(f"[red]No artist found with name '{artist_name}'[/red]")
                else:
                    console.print("[red]Please provide an artist name[/red]")
            
            elif command.lower().startswith('tracks '):
                query = command[7:].strip()
                if query:
                    public_client = public_client or SpotifyClient(use_user_auth=False)
                    tracks = public_client.search_tracks(query, 10)
                    display_tracks_table(tracks, f"Search Results for '{query}'")
                else:
                    console.print("[red]Please provide a search query[/red]")
            
            elif command.lower() == 'profile':
                if not personal_client:
                    personal_client = SpotifyClient(use_user_auth=True)
                profile = personal_client.get_current_user_profile()
                console.print(f"[green]Profile: {profile.get('display_name') or profile['id']}[/green]")
                console.print(f"User ID: {profile.get('id', 'N/A')}")
            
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
                    if not dry_run and not personal_client:
                        personal_client = get_personal_client(login_now=False)
                    create_empty(playlist_name, "", False, dry_run, personal_client)
                else:
                    console.print("[red]Please provide a playlist name[/red]")
            
            else:
                console.print("[red]Unknown command. Type 'help' for available commands.[/red]")
        
        except (KeyboardInterrupt, EOFError):
            raise click.Abort() from None
        except click.ClickException:
            raise
        except Exception as e:
            report_error(e)

@cli.command()
@click.option('--track', '-t', prompt='Track name', help='Track name to debug from saved songs')
def debug_saved_track(track):
    """Debug a specific track from your saved songs"""
    try:
        client = get_personal_client()

        with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}")) as progress:
            task = progress.add_task("Debugging saved track...", total=None)
            
            result = client.debug_saved_track(track)
            
            progress.update(task, completed=True)
            
            if "error" in result:
                raise click.ClickException(result["error"])
            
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
            print_artist_genres(result)
            
        client.require_complete_classification()
    except Exception as e:
        report_error(e)

if __name__ == '__main__':
    cli()
