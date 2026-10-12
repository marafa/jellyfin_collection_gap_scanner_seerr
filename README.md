# Jellyfin Collection Gap Scanner & Jellyseer Integration

A Python script that checks Jellyfin collections for missing movies and pushes them to Jellyseer for Radarr integration.

## Overview

This project consists of:

1. **`jellyfin_collection_gaps.py`** - Main Python scanner script
2. **`plugin/plugin.py`** - Jellyfin Python plugin
3. **`jellyfin_collection_gaps.json`** - Configuration file
4. **Report files** - Auto-generated txt and csv reports

### What It Does

- Scans your Jellyfin collections and identifies movies missing from your library
- Pushes missing movies to Jellyseer via the `/api/v1/request` endpoint
- Jellyseer forwards requests to Radarr for automatic movie addition
- Generates reports of complete/incomplete collections

## Configuration

All settings are in `jellyfin_collection_gaps.json`. 

```json
{
  "jellyfin_url": "http://truenas.local:30013",
  "jellyfin_api_key": "YOUR_JELLYFIN_API_KEY",
  "tmdb_api_key": "YOUR_TMDB_API_KEY",
  "jellyseer_url": "http://truenas.local:5055",
  "jellyseer_api_key": "YOUR_JELLYSEERR_API_KEY",
  "collection_parent_id": "9d7ad6afe9afa2dab1a2f6e00ad28fa6"
}
```

### Required Configuration Keys

| Key | Description |
|-----|-------------|
| `jellyfin_url` | Your Jellyfin server URL (include port) |
| `jellyfin_api_key` | Jellyfin API key (from Jellyfin → Server Settings → API) |
| `tmdb_api_key` | The Movie Database API key |
| `jellyseer_url` | Your Jellyseer server URL |
| `jellyseer_api_key` | Jellyseer API key (see below) |
| `collection_parent_id` | Jellyfin collection parent ID (find from Jellyfin API) |

### Getting Your Jellyseer API Key

1. Log into Jellyseer at `http://truenas.local:5055`
2. Go to **Settings** → **General** 
3. Click **"Generate API Key"** or find the key in the settings
4. Copy it to `jellyseer_api_key` in the config

### Finding Your Collection Parent ID

Run the script once and check the Jellyfin logs, or use the Jellyfin API:
```
GET /http://truenas.local:30013/System/Info
```
Or look at your Jellyfin collections - the parent ID is the `ParentId` of your BoxSet library.

## Usage

### Run the Script Directly

```bash
python3 jellyfin_collection_gaps.py
```

### Via Jellyfin Plugin

1. Place the `plugin/` directory in your Jellyfin plugins folder
2. Restart Jellyfin
3. Go to **Tools** → **Check Collection Gaps & Push to Jellyseer** (in Library context)
4. The plugin runs the scanner and shows notifications

## Output

### Reports Generated

Reports are auto-saved next to the script:

- `jellyfin_collection_gaps.txt` - Human-readable text report
- `jellyfin_collection_gaps.csv` - Machine-readable CSV report

### Sample Report Output

```
JELLYFIN COLLECTION GAP REPORT

Jellyfin URL: http://truenas.local:30013
Collections parent ID: 9d7ad6afe9afa2dab1a2f6e00ad28fa6
Jellyfin movies: 944
Movies with TMDb IDs: 519
Movies without TMDb IDs: 408

SUMMARY
-------
Collections checked: 31
Complete collections: 9
Collections with missing movies: 22
Skipped/error collections: 0
Total missing movies: 56

COLLECTIONS WITH MISSING MOVIES
-----------------------------

Ant-Man Collection
TMDb Collection ID: 422834
Present: 2/3
Missing:
  - Ant-Man and the Wasp: Quantumania (2023) [TMDb 640146]

The Avengers Collection
TMDb Collection ID: 86311
Present: 3/4
Missing:
  - The Avengers (2012) [TMDb 24428]

...
```

## Jellyseer Integration

### How It Works

1. Script identifies missing movies in each collection
2. For each missing movie, it POSTs to `JELLYSEER_URL/api/v1/request`
3. Request body includes:
   - `title` - Movie title
   - `tmdbId` - TMDb movie ID
   - `qualityProfileId` - Default: 1
   - `languageProfileId` - Default: 1
   - `addOptions` - import options (download, search artworks)

4. Jellyseer forwards these requests to Radarr
5. Radarr adds the movies to your library (if configured)

### Example Request Sent to Jellyseer

```json
{
  "title": "Ant-Man and the Wasp: Quantumania",
  "tmdbId": 640146,
  "qualityProfileId": 1,
  "languageProfileId": 1,
  "addOptions": {
    "importOption": "download",
    "searchForMissingArtworks": true
  }
}
```

### Expected Behavior

- **If Jellyseer is running**: Missing movies are pushed → Radarr receives request
- **If Jellyseer is offline**: Script reports "Connection refused" but continues (doesn't break)
- **Idempotent**: Re-requesting the same movie is safe (Radarr skips if already added)

## Plugin (Jellyfin Enhanced)

The `plugin/` directory contains a Jellyfin Python plugin that:

- Adds **"Check Collection Gaps & Push to Jellyseer"** to Jellyfin's Tools menu
- Runs the scanner script when selected
- Shows Jellyfin notifications on completion
- Can be triggered from any Library context

### Plugin Structure

```
plugin/
├── plugin.py    ← Main plugin entry point
└── __pycache__/ ← Auto-generated
```

## Project Structure

```
jellyfin_collection_gap_scanner_jellyseer/
├── jellyfin_collection_gaps.py    ← Main scanner script
├── jellyfin_collection_gaps.json  ← Configuration (all settings here)
├── jellyfin_collection_gaps.txt   ← Generated report (text)
├── jellyfin_collection_gaps.csv   ← Generated report (CSV)
├── plugin/
│   └── plugin.py                 ← Jellyfin Python plugin
├── .gitignore
├── README.md                     ← This file
└── __pycache__/
```

## Requirements

- Python 3.6+
- Jellyfin server with movie library
- TheMovieDB API key
- Jellyseer server (optional but required for push functionality)
- Jellyfin Python plugin support (Jellyfin 10+)

## Development

### Running Tests

No formal test suite - the script validates itself by connecting to Jellyfin and reporting results.

### Modifying the Script

- All configuration is in `jellyfin_collection_gaps.json`
- Paths are auto-detected from `__file__` location
- Jellyseer integration is in `push_missing_to_jellyseer()` function (lines ~46-69)

### Adding New Features

- Extend `push_missing_to_jellyseer()` for different request formats
- Add new report sections in the `main()` function's report generation block
- Enhance the plugin's `run_scan()` function for different UI interactions

## License

This project is open source. Feel free to modify and distribute.
