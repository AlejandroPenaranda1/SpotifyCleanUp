"""
Data Export Utilities
Handles exporting Spotify data to various formats
"""

import json
import csv
import pandas as pd
from typing import List, Dict, Any
from datetime import datetime

class DataExporter:
    """Handles exporting Spotify data to various formats"""
    
    @staticmethod
    def export_to_json(data: Any, filename: str = None) -> str:
        """Export data to JSON file"""
        if filename is None:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"spotify_data_{timestamp}.json"
        
        with open(filename, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        
        return filename
    
    @staticmethod
    def export_tracks_to_csv(tracks: List[Dict[str, Any]], filename: str = None) -> str:
        """Export tracks data to CSV file"""
        if filename is None:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"tracks_{timestamp}.csv"
        
        # Extract relevant track information
        track_data = []
        for track in tracks:
            track_info = {
                'name': track.get('name', ''),
                'artist': ', '.join([artist['name'] for artist in track.get('artists', [])]),
                'album': track.get('album', {}).get('name', ''),
                'duration_ms': track.get('duration_ms', 0),
                'duration_min': round(track.get('duration_ms', 0) / 60000, 2),
                'popularity': track.get('popularity', 0),
                'track_id': track.get('id', ''),
                'external_url': track.get('external_urls', {}).get('spotify', ''),
                'release_date': track.get('album', {}).get('release_date', ''),
                'album_type': track.get('album', {}).get('album_type', ''),
                'explicit': track.get('explicit', False)
            }
            track_data.append(track_info)
        
        # Create DataFrame and export to CSV
        df = pd.DataFrame(track_data)
        df.to_csv(filename, index=False, encoding='utf-8')
        
        return filename
    
    @staticmethod
    def export_artists_to_csv(artists: List[Dict[str, Any]], filename: str = None) -> str:
        """Export artists data to CSV file"""
        if filename is None:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"artists_{timestamp}.csv"
        
        # Extract relevant artist information
        artist_data = []
        for artist in artists:
            artist_info = {
                'name': artist.get('name', ''),
                'artist_id': artist.get('id', ''),
                'popularity': artist.get('popularity', 0),
                'followers': artist.get('followers', {}).get('total', 0),
                'genres': ', '.join(artist.get('genres', [])),
                'external_url': artist.get('external_urls', {}).get('spotify', ''),
                'type': artist.get('type', '')
            }
            artist_data.append(artist_info)
        
        # Create DataFrame and export to CSV
        df = pd.DataFrame(artist_data)
        df.to_csv(filename, index=False, encoding='utf-8')
        
        return filename
    
    @staticmethod
    def export_audio_features_to_csv(features: List[Dict[str, Any]], filename: str = None) -> str:
        """Export audio features data to CSV file"""
        if filename is None:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"audio_features_{timestamp}.csv"
        
        # Create DataFrame and export to CSV
        df = pd.DataFrame(features)
        df.to_csv(filename, index=False, encoding='utf-8')
        
        return filename
    
    @staticmethod
    def create_summary_report(data: Dict[str, Any], filename: str = None) -> str:
        """Create a summary report of the data"""
        if filename is None:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"summary_report_{timestamp}.txt"
        
        with open(filename, 'w', encoding='utf-8') as f:
            f.write("SPOTIFY DATA SUMMARY REPORT\n")
            f.write("=" * 50 + "\n\n")
            f.write(f"Generated on: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")
            
            for key, value in data.items():
                f.write(f"{key.upper()}:\n")
                if isinstance(value, list):
                    f.write(f"  Total items: {len(value)}\n")
                    if value and isinstance(value[0], dict):
                        # Show first few items as examples
                        for i, item in enumerate(value[:3]):
                            f.write(f"  {i+1}. {item.get('name', 'N/A')}\n")
                        if len(value) > 3:
                            f.write(f"  ... and {len(value) - 3} more items\n")
                else:
                    f.write(f"  {value}\n")
                f.write("\n")
        
        return filename 