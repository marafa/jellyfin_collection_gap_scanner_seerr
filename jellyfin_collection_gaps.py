#!/usr/bin/env python3

import csv
import datetime
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

# Determine script directory automatically from __file__
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

# Derived paths from script location
CONFIG_FILE = os.path.join(SCRIPT_DIR, "jellyfin_collection_gaps.json")
TXT_REPORT = os.path.join(SCRIPT_DIR, "jellyfin_collection_gaps.txt")
CSV_REPORT = os.path.join(SCRIPT_DIR, "jellyfin_collection_gaps.csv")

# ============================================================
# JELLYSEER HELPERS
# ============================================================

JELLYSEER_URL = ""
JELLYSEER_API_KEY = ""


def jellyseer_request(path, method="GET", json_body=None, label="Jellyseer", jellyseer_url="", jellyseer_api_key=""):
    url = f"{jellyseer_url.rstrip('/')}{path}"
    headers = {
        "X-Api-Key": jellyseer_api_key,
        "Content-Type": "application/json",
    }
    if json_body:
        data = json.dumps(json_body).encode("utf-8")
    else:
        data = None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        print(f"\n{label} HTTP {e.code}:\n{body}\n")
        raise
    except Exception as e:
        print(f"\n{label} request failed: {e}\n")
        raise


def push_missing_to_jellyseer(collection_name, missing_movies, jellyseer_url, jellyseer_api_key):
    """Push missing movies to Jellyseer for Radarr integration."""
    if not jellyseer_url or not jellyseer_api_key:
        print("ERROR: Jellyseer not configured. Set jellyseer_url and jellyseer_api_key in config.")
        return

    print(f"Pushing {len(missing_movies)} missing movies from '{collection_name}' to Jellyseer...")

    for movie in missing_movies:
        try:
            body = {
                "mediaType": "movie",
                "mediaId": int(movie["id"]),
                "qualityProfileId": 1,
                "languageProfileId": 1,
                "addOptions": {
                    "importOption": "download",
                    "searchForMissingArtworks": True,
                },
            }
            result = jellyseer_request(
                "/api/v1/request",
                method="POST",
                json_body=body,
                label="Jellyseer",
                jellyseer_url=jellyseer_url,
                jellyseer_api_key=jellyseer_api_key,
            )
            print(f"  -> Requested: {movie['title']} (TMDb {movie['id']}) - Jellyseer ID: {result.get('id')}")
        except Exception as e:
            print(f"  -> Failed to request {movie['title']}: {e}")

# ============================================================
# CONFIGURATION
# ============================================================

COLLECTION_PARENT_ID = "9d7ad6afe9afa2dab1a2f6e00ad28fa6"
DEBUG = False

# Jellyseer configuration
JELLYSEER_URL = ""
JELLYSEER_API_KEY = ""

# ============================================================
# CONFIG
# ============================================================


def load_config():
    # Try loading config from the script's directory first,
    # then fall back to user home
    config_candidates = [
        os.path.join(SCRIPT_DIR, "jellyfin_collection_gaps.json"),
        os.path.expanduser("~/jellyfin_collection_gaps.json"),
    ]
    
    config = None
    
    for candidate in config_candidates:
        if os.path.isfile(candidate):
            try:
                with open(candidate, "r", encoding="utf-8") as f:
                    config = json.load(f)
                break
            except (json.JSONDecodeError, OSError) as e:
                print(f"\nERROR: Invalid JSON in {candidate}: {e}\n")
                config = None
                continue
    
    if config is None:
        print(f"\nERROR: Configuration file not found.\n")
        print("Create it with:\n")
        print("""{
  "jellyfin_url": "http://your-jellyfin:port",
  "jellyfin_api_key": "YOUR_JELLYFIN_API_KEY",
  "tmdb_api_key": "YOUR_TMDB_API_KEY",
  "jellyseer_url": "http://your-jellyseer:port",
  "jellyseer_api_key": "YOUR_JELLYSEERR_API_KEY",
  "collection_parent_id": "YOUR_COLLECTION_PARENT_ID"
}""")
        print()
        return None

    required = ["jellyfin_url", "jellyfin_api_key", "tmdb_api_key", "jellyseer_url", "jellyseer_api_key", "collection_parent_id"]
    missing = [
        k for k in required
        if not config.get(k) or str(config.get(k)).startswith("YOUR_")
    ]
    if missing:
        print("\nERROR: Missing or placeholder configuration:")
        for k in missing:
            print(f"  - {k}")
        print()
        return None

    return config
    
    return config, script_dir, config_file, txt_report, csv_report


# ============================================================
# HTTP HELPERS
# ============================================================


def _get_json(request, label):
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        print(f"\n{label} HTTP {e.code}:\n{body}\n")
        raise
    except Exception as e:
        print(f"\n{label} request failed: {e}\n")
        raise


def jellyfin_request(jellyfin_url, api_key, path, params=None):
    url = f"{jellyfin_url}{path}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(
        url,
        headers={
            "Authorization": f'MediaBrowser Token="{api_key}"',
            "Accept": "application/json",
        },
    )
    return _get_json(request, "Jellyfin")


def tmdb_request(api_key, path, params=None):
    params = dict(params or {})
    params["api_key"] = api_key
    url = f"https://api.themoviedb.org/3{path}?{urllib.parse.urlencode(params)}"
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "JellyfinCollectionGapScanner/1.1",
        },
    )
    return _get_json(request, "TMDb")


# ============================================================
# HELPERS
# ============================================================


def provider_id(provider_ids, *names):
    """Case-insensitive provider ID lookup. Returns a clean string or None."""
    if not provider_ids:
        return None
    lowered = {str(k).lower(): v for k, v in provider_ids.items()}
    for name in names:
        value = lowered.get(name.lower())
        if value is None:
            continue
        value = str(value).strip()
        if value and value != "0":
            return value
    return None


def normalize_title(title):
    if not title:
        return ""
    title = unicodedata.normalize("NFKD", str(title))
    title = "".join(c for c in title if not unicodedata.combining(c))
    title = title.lower().replace("&", "and")
    title = re.sub(r"[^a-z0-9]+", " ", title)
    title = re.sub(r"^(the|a|an) ", "", title.strip())
    return title.strip()


def year_of(date_string):
    try:
        return int(str(date_string)[:4])
    except (ValueError, TypeError):
        return None


def is_future(release_date, today):
    if not release_date:
        return False
    try:
        return datetime.date.fromisoformat(release_date) > today
    except ValueError:
        return False


def fmt_year(movie):
    return movie["release_date"][:4] if movie["release_date"] else "????"


# ============================================================
# MAIN
# ============================================================


def main():
    print("=" * 72)
    print(" Jellyfin Collection Gap Scanner")
    print("=" * 72)
    print()

    config = load_config()
    if config is None:
        return 1

    jellyfin_url = config["jellyfin_url"].rstrip("/")
    jellyfin_api_key = config["jellyfin_api_key"]
    tmdb_api_key = config["tmdb_api_key"]
    jellyseer_url = config["jellyseer_url"].rstrip("/")
    jellyseer_api_key = config["jellyseer_api_key"]
    collection_parent_id = config["collection_parent_id"]

    # === TEST JELLYFIN CONNECTION FIRST (fail fast) ===
    print("Testing Jellyfin connection...", flush=True)
    try:
        system_info = jellyfin_request(
            jellyfin_url, jellyfin_api_key, "/System/Info"
        )
        print(
            f"Connected to Jellyfin {system_info.get('Version', 'unknown')} "
            f"on {system_info.get('ServerName', 'unknown server')}\n"
        )
    except Exception:
        print("ERROR: Could not connect to Jellyfin. Stopping.")
        return 1

    # === TEST JELLYSEER CONNECTION ===
    can_push_to_jellyseer = True
    print("Testing Jellyseer connection...", flush=True)
    try:
        jellyseer_request(
            "/api/v1/status",
            method="GET",
            jellyseer_url=jellyseer_url,
            jellyseer_api_key=jellyseer_api_key,
        )
        print("Jellyseer: CONNECTED - will push missing movies to Jellyseer")
    except Exception:
        print("Jellyseer: NOT REACHABLE - will produce reports only, skip Jellyseer push")
        can_push_to_jellyseer = False

    today = datetime.date.today()

    # Use collection_parent_id from config to scan collections
    collection_parent_id = config["collection_parent_id"]
    try:
        system_info = jellyfin_request(
            jellyfin_url, jellyfin_api_key, "/System/Info"
        )
    except Exception:
        print("ERROR: Could not connect to Jellyfin.")
        return 1
    print(
        f"Connected to Jellyfin {system_info.get('Version', 'unknown')} "
        f"on {system_info.get('ServerName', 'unknown server')}\n"
    )

    # ---- movies ----
    print("Scanning Jellyfin movie library...", flush=True)
    movie_data = jellyfin_request(
        jellyfin_url,
        jellyfin_api_key,
        "/Items",
        {
            "Recursive": "true",
            "IncludeItemTypes": "Movie",
            "Fields": "ProviderIds,ProductionYear,Path,OriginalTitle",
            "CollapseBoxSetItems": "false",
            "StartIndex": 0,
            "Limit": 100000,
        },
    )
    jellyfin_movies = movie_data.get("Items", [])
    print(f"Jellyfin movies found: {len(jellyfin_movies)}")
    print(f"Jellyfin reported total: {movie_data.get('TotalRecordCount')}")

    jellyfin_by_tmdb = {}
    by_title_year = {}  # normalized title -> list of years (None allowed)
    movies_without_tmdb = []
    seen_ids = set()

    def index_movie(movie):
        item_id = movie.get("Id")
        if item_id in seen_ids:
            return False
        seen_ids.add(item_id)

        tmdb_id = provider_id(movie.get("ProviderIds"), "Tmdb")
        if tmdb_id:
            jellyfin_by_tmdb[tmdb_id] = movie
        else:
            movies_without_tmdb.append(movie)

        # Title index covers ALL movies, as a fallback matcher.
        year = movie.get("ProductionYear")
        for title in (movie.get("Name"), movie.get("OriginalTitle")):
            key = normalize_title(title)
            if key:
                by_title_year.setdefault(key, []).append(year)
        return True

    for movie in jellyfin_movies:
        index_movie(movie)

    print(f"Movies with TMDb ID: {len(jellyfin_by_tmdb)}")
    print(f"Movies without TMDb ID: {len(movies_without_tmdb)}\n")

    if not jellyfin_by_tmdb:
        print("ERROR: No Jellyfin movies have TMDb IDs.")
        print("Do not trust the results.")
        return 1

    if DEBUG:
        print("Sample Jellyfin TMDb IDs:", list(jellyfin_by_tmdb)[:5], "\n")

    def title_year_match(tmdb_movie):
        key = normalize_title(tmdb_movie["title"])
        years = by_title_year.get(key)
        if not years:
            return False
        want = year_of(tmdb_movie["release_date"])
        if want is None:
            return True
        for y in years:
            if y is None or abs(int(y) - want) <= 1:
                return True
        return False

    # ---- collections ----
    print("Scanning Jellyfin Collections...", flush=True)
    collection_data = jellyfin_request(
        jellyfin_url,
        jellyfin_api_key,
        "/Items",
        {
            "ParentId": collection_parent_id,
            "IncludeItemTypes": "BoxSet",
            "Recursive": "true",
            "Fields": "ProviderIds,ProductionYear,ChildCount",
            "StartIndex": 0,
            "Limit": 100000,
        },
    )
    collections = collection_data.get("Items", [])
    print(f"Collections found: {len(collections)}\n")

    if not collections:
        print("ERROR: No Collections were found.")
        return 1

    results = []
    complete_count = incomplete_count = skipped_count = total_missing = 0

    for index, collection in enumerate(collections, start=1):
        name = collection.get("Name", "Unnamed Collection")
        collection_id = collection.get("Id", "")
        provider_ids = collection.get("ProviderIds", {})

        # Prefer the dedicated collection key, fall back to plain Tmdb.
        tmdb_collection_id = provider_id(
            provider_ids, "TmdbCollection", "Tmdb"
        )

        print(f"[{index}/{len(collections)}] {name}")

        def record(status, tmdb_n=0, present_n=0, missing=None):
            results.append({
                "collection": name,
                "collection_id": collection_id,
                "tmdb_collection_id": tmdb_collection_id or "",
                "status": status,
                "tmdb_movie_count": tmdb_n,
                "jellyfin_movie_count": present_n,
                "missing_count": len(missing or []),
                "missing_movies": missing or [],
            })

        if not tmdb_collection_id:
            print("    SKIPPED: no TMDb collection ID")
            if DEBUG:
                print(f"    ProviderIds: {provider_ids}")
            skipped_count += 1
            record("SKIPPED")
            continue

        try:
            tmdb_collection = tmdb_request(
                tmdb_api_key,
                f"/collection/{tmdb_collection_id}",
                {"language": "en-US"},
            )
        except Exception:
            print(
                f"    ERROR: Could not retrieve TMDb collection "
                f"{tmdb_collection_id}"
            )
            skipped_count += 1
            record("ERROR")
            continue

        tmdb_movies = []
        for part in tmdb_collection.get("parts", []):
            movie_id = str(part.get("id", "")).strip()
            if not movie_id:
                continue
            release_date = part.get("release_date", "") or ""
            if is_future(release_date, today):
                continue
            tmdb_movies.append({
                "id": movie_id,
                "title": part.get("title", "Unknown"),
                "release_date": release_date,
            })

        # Movies inside a collection can be hidden from the library-wide
        # list, so ask the collection itself what it contains.
        try:
            child_data = jellyfin_request(
                jellyfin_url,
                jellyfin_api_key,
                "/Items",
                {
                    "ParentId": collection_id,
                    "Fields": "ProviderIds,ProductionYear,OriginalTitle",
                    "CollapseBoxSetItems": "false",
                    "Limit": 1000,
                },
            )
            children = child_data.get("Items", [])
        except Exception:
            children = []

        added = sum(1 for c in children if index_movie(c))
        print(
            f"    Jellyfin collection holds {len(children)} items "
            f"({added} not in library-wide list)"
        )

        missing = []
        present_count = 0
        fallback_matches = []

        for movie in tmdb_movies:
            if movie["id"] in jellyfin_by_tmdb:
                present_count += 1
            elif title_year_match(movie):
                present_count += 1
                fallback_matches.append(movie)
            else:
                missing.append(movie)

        missing_count = len(missing)

        if tmdb_movies and missing_count == len(tmdb_movies):
            print(
                f"    NOTE: every movie reported missing. "
                f"TMDb collection '{tmdb_collection.get('name')}' "
                f"(id {tmdb_collection_id}) has IDs "
                f"{[m['id'] for m in tmdb_movies][:6]}"
            )
            print(
                f"          Jellyfin sample IDs: "
                f"{list(jellyfin_by_tmdb)[:6]} -- "
                f"if the collection ID is wrong, fix it in Jellyfin."
            )

        if fallback_matches:
            print(
                f"    (matched {len(fallback_matches)} by title/year, "
                f"no TMDb ID in Jellyfin)"
            )

        if missing_count == 0:
            status = "COMPLETE"
            complete_count += 1
            print(f"    COMPLETE ({present_count}/{len(tmdb_movies)})")
        else:
            status = "MISSING"
            incomplete_count += 1
            total_missing += missing_count
            print(f"    MISSING {missing_count} of {len(tmdb_movies)}")
            for movie in missing:
                print(
                    f"       - {movie['title']} ({fmt_year(movie)}) "
                    f"[TMDb {movie['id']}]"
                )

        record(status, len(tmdb_movies), present_count, missing)

        # Push missing movies to Jellyseer for Radarr integration (if Jellyseer is reachable)
        if can_push_to_jellyseer and missing_count > 0:
            push_missing_to_jellyseer(name, missing, jellyseer_url, jellyseer_api_key)
        elif missing_count > 0:
            print("  (Skipped Jellyseer push - Jellyseer not reachable)")

        time.sleep(0.15)

    # ========================================================
    # TXT REPORT
    # ========================================================

    bar = "=" * 72
    dash = "-" * 72

    with open(TXT_REPORT, "w", encoding="utf-8") as f:
        f.write(f"{bar}\nJELLYFIN COLLECTION GAP REPORT\n{bar}\n\n")
        f.write(f"Jellyfin URL: {jellyfin_url}\n")
        f.write(f"Collections parent ID: {collection_parent_id}\n")
        f.write(f"Jellyfin movies: {len(jellyfin_movies)}\n")
        f.write(f"Movies with TMDb IDs: {len(jellyfin_by_tmdb)}\n")
        f.write(f"Movies without TMDb IDs: {len(movies_without_tmdb)}\n\n")

        f.write(f"{dash}\nSUMMARY\n{dash}\n")
        f.write(f"Collections checked: {len(collections)}\n")
        f.write(f"Complete collections: {complete_count}\n")
        f.write(f"Collections with missing movies: {incomplete_count}\n")
        f.write(f"Skipped/error collections: {skipped_count}\n")
        f.write(f"Total missing movies: {total_missing}\n\n")

        f.write(f"{bar}\nCOLLECTIONS WITH MISSING MOVIES\n{bar}\n\n")
        for r in results:
            if r["status"] != "MISSING":
                continue
            f.write(f"{r['collection']}\n")
            f.write(f"TMDb Collection ID: {r['tmdb_collection_id']}\n")
            f.write(
                f"Present: {r['jellyfin_movie_count']}/"
                f"{r['tmdb_movie_count']}\n"
            )
            f.write("Missing:\n")
            for m in r["missing_movies"]:
                f.write(f"  - {m['title']} ({fmt_year(m)}) [TMDb {m['id']}]\n")
            f.write("\n")

        f.write(f"{bar}\nCOMPLETE COLLECTIONS\n{bar}\n\n")
        for r in results:
            if r["status"] == "COMPLETE":
                f.write(
                    f"{r['collection']} "
                    f"({r['jellyfin_movie_count']}/{r['tmdb_movie_count']})\n"
                )

        f.write(f"\n{bar}\nSKIPPED / ERROR COLLECTIONS\n{bar}\n\n")
        for r in results:
            if r["status"] in ("SKIPPED", "ERROR"):
                f.write(f"{r['collection']} - {r['status']}\n")

        f.write(f"\n{bar}\nJELLYFIN MOVIES WITHOUT TMDB IDs\n{bar}\n\n")
        for movie in sorted(
            movies_without_tmdb, key=lambda x: x.get("Name", "").lower()
        ):
            year = movie.get("ProductionYear", "")
            f.write(
                f"- {movie.get('Name', 'Unknown')}"
                f"{f' ({year})' if year else ''}\n"
            )

    # ========================================================
    # CSV REPORT
    # ========================================================

    with open(CSV_REPORT, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            "Collection",
            "TMDb Collection ID",
            "Status",
            "TMDb Movie Count",
            "Jellyfin Movie Count",
            "Missing Count",
            "Missing Movies",
        ])
        for r in results:
            writer.writerow([
                r["collection"],
                r["tmdb_collection_id"],
                r["status"],
                r["tmdb_movie_count"],
                r["jellyfin_movie_count"],
                r["missing_count"],
                "; ".join(
                    f"{m['title']} ({fmt_year(m)})"
                    for m in r["missing_movies"]
                ),
            ])

    # ========================================================
    # FINAL SUMMARY
    # ========================================================

    print()
    print(bar)
    print(" SCAN COMPLETE")
    print(bar)
    print()
    print(f"Collections checked : {len(collections)}")
    print(f"Complete            : {complete_count}")
    print(f"With missing movies : {incomplete_count}")
    print(f"Skipped/errors      : {skipped_count}")
    print(f"Missing movies      : {total_missing}")
    print()
    print("Reports:")
    print(f"  {TXT_REPORT}")
    print(f"  {CSV_REPORT}")
    print()

    if movies_without_tmdb:
        print(
            f"NOTE: {len(movies_without_tmdb)} Jellyfin movies have no "
            f"TMDb ID; they were only matched by title/year."
        )
        print()

    return 0


if __name__ == "__main__":
    sys.exit(main())
