"""Rebuild the swipe app's song library from Apple's charts: python3 build_library.py

Run it every few weeks to bring in new songs, then commit library/songs.json and
public/swipe/starters.js. It takes a few minutes because it goes easy on Apple's servers.
To change the first songs of a mood, edit library/starters.json and run it again.
To always include an artist, add their name and Apple Music id to library/artists.json
(the id is the number at the end of their music.apple.com link).
"""
import json
import re
import time
from pathlib import Path

import requests

ROOT = Path(__file__).parent
CHARTS = ["us", "gb", "sg", "my", "in", "kr", "jp", "id", "br", "mx", "es", "fr", "ng", "za"]
SONGS_PER_ARTIST = 8
PAUSE = 4  # seconds between requests

SKIP = re.compile(
    r"\b(karaoke|tribute|cover|originally performed|instrumental|lullaby|live|remix|lofi|lo-fi|flip|"
    r"acoustic|demo|sped up|slowed|mixed|edit|unplugged|reprise|commentary|interlude|skit|"
    r"christmas|xmas|santa|jingle|noel|snowman|holiday|sleigh|mistletoe)\b", re.I)


def get(url, params=None):
    for attempt in range(4):
        time.sleep(PAUSE * (1 + 4 * attempt))
        response = requests.get(url, params=params, timeout=30)
        if response.ok:
            return response.json()
        print(f"  {response.status_code}, trying again")
    return {}


def lookup(ids, country="us", **extra):
    found = []
    size = 25 if extra else 100
    ids = list(dict.fromkeys(ids))
    for i in range(0, len(ids), size):
        params = {"id": ",".join(map(str, ids[i:i + size])), "country": country, **extra}
        found += get("https://itunes.apple.com/lookup", params).get("results", [])
    return [item for item in found if item.get("kind") == "song"]


def usable(track):
    words = f"{track['trackName']} {track.get('collectionName', '')}"
    return (track.get("previewUrl") and track.get("artworkUrl100")
            and not SKIP.search(words) and track.get("primaryGenreName") not in ("Christmas", "Holiday"))


def card(track):
    return {
        "id": track["trackId"],
        "title": track["trackName"],
        "artist": track["artistName"],
        "genre": track.get("primaryGenreName", ""),
        "year": track.get("releaseDate", "")[:4],
        "preview": track["previewUrl"],
        "link": track["trackViewUrl"].split("&uo=")[0],
        "thumb": track["artworkUrl100"],
    }


def main():
    starters = json.loads((ROOT / "library/starters.json").read_text(encoding="utf-8"))
    starter_tracks = {t["trackId"]: t for t in lookup([s["id"] for mood in starters.values() for s in mood])}

    tracks = list(starter_tracks.values())
    for country in CHARTS:
        feed = get(f"https://rss.marketingtools.apple.com/api/v2/{country}/music/most-played/100/songs.json")
        chart = lookup([song["id"] for song in feed.get("feed", {}).get("results", [])], country)
        print(f"{country}: {len(chart)} chart songs")
        tracks += chart

    favourites = json.loads((ROOT / "library/artists.json").read_text(encoding="utf-8"))
    favourite_songs = lookup(favourites.values(), entity="song", limit=20)
    print(f"{len(favourites)} favourite artists: {len(favourite_songs)} songs")

    artists = [t["artistId"] for t in tracks if t.get("artistId")]
    deeper = lookup(artists, entity="song", limit=SONGS_PER_ARTIST + 4)
    print(f"{len(set(artists))} artists: {len(deeper)} more songs")

    songs, titles, per_artist = [], set(), {}
    for track in tracks + favourite_songs + deeper:
        name = re.sub(r"\(.*?\)|\[.*?\]| - .*|\W", "", track["trackName"]).lower() or track["trackName"]
        key, artist = (name, track.get("artistId")), track.get("artistId")
        limit = 15 if artist in favourites.values() else SONGS_PER_ARTIST
        if not usable(track) or key in titles or per_artist.get(artist, 0) >= limit:
            continue
        titles.add(key)
        per_artist[artist] = per_artist.get(artist, 0) + 1
        songs.append(card(track))
    if len(songs) < 500:
        raise SystemExit(f"Only found {len(songs)} songs, so the old library was kept. Try again later.")

    lines = ",\n".join(json.dumps(song, ensure_ascii=False) for song in songs)
    (ROOT / "library/songs.json").write_text(f"[\n{lines}\n]\n", encoding="utf-8")

    ready = {
        mood: [{**card(starter_tracks[s["id"]]), "note": s["note"]} for s in picks if s["id"] in starter_tracks]
        for mood, picks in starters.items()
    }
    (ROOT / "public/swipe/starters.js").write_text(
        "// Made by build_library.py from library/starters.json\n"
        f"const STARTERS = {json.dumps(ready, ensure_ascii=False, indent=1)}\n", encoding="utf-8")
    print(f"Saved {len(songs)} songs")


if __name__ == "__main__":
    main()
