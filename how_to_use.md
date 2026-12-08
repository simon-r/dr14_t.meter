# How to use DR14 T.meter

A short reference of every feature of `dr14_tmeter`. For installation, see the [README](README.md). Run `dr14_tmeter --help` for the raw list of options.

Supported formats: FLAC, MP3, Ogg Vorbis, Opus, MP4/M4A, WAV, WavPack, AC3, WMA, DSF and DFF.

## Measuring the DR

| Command | What it does |
| --- | --- |
| `dr14_tmeter DIR` | Measures every audio file in `DIR` (the current directory if omitted) and the album DR. |
| `dr14_tmeter -r DIR` | Also scans all subdirectories, one result per directory. |
| `dr14_tmeter -f FILE` | Measures a single file and prints its DR, peak and RMS. |
| `dr14_tmeter --files_list LIST` | Measures the files listed in `LIST`, one path per line, or read from standard input if `LIST` is omitted. |
| `--no_overwrite` | Skips the directories that already contain result files. With `-r`, it analyses only new albums. |
| `--only_new` | Measures only the audio files whose path is not yet in the local database, and reuses the stored values of the others for the album DR and the result files. Directories with no new file are skipped. Use it with `-r`. It needs database schema v3, which is currently available only with the [developer database](#developer-database). |
| `-1` | Uses a single CPU core. By default, half of the cores are used. |
| `--quiet` | Hides the progress messages. |
| `--skip_version_check` | Skips the online check for a newer version. |
| `-v` | Prints the version. |

## Result files

By default, a text table named after the album DR (for example `dr14-DR12.txt`) is written in each analysed directory.

| Option | What it does |
| --- | --- |
| `-t t\|h\|b\|w\|a` | Chooses the format: `t` text, `h` HTML, `b` BBCode, `w` MediaWiki, `a` all of them. |
| `-o DIR` | Writes the files to `DIR` instead of the analysed directory. |
| `-a` | Appends the results of all directories to the files in the top directory. Use it with `-r`. |
| `-b` | Writes the basic table, which lists file names and leaves out the track titles, codec, bitrate, sample rate and bit depth. |
| `-d` | Writes the text table in the format accepted by the [DR database](https://dr.loudness-war.info/). |
| `-p` | Also prints the full table in the terminal. |
| `-n` | Writes no files. Note that this also skips the local database. |

## Local DR database

DR14 T.meter can keep every result in a local SQLite database, so that you can explore your whole collection: best and worst albums, DR per year, DR per codec, and more. The database is disabled by default.

### Enabling it

```sh
dr14_tmeter --enable_database
```

This command asks two questions:

1. **The database directory.** The default is `~/.config/dr14tmeter`. The file is named `dr14_database.db`.
2. **The collection directory.** Only tracks inside this directory are stored. Answer `any` (the default) to store everything.

The settings are saved in `~/.config/dr14tmeter/dr14.cfg` (or under `$XDG_CONFIG_HOME`).

### What is stored

Once enabled, the results of every directory scan, including `-r`, are stored automatically. For each track, the database stores the DR, peak, RMS, title, artist, album, genre, year, codec, duration, bit depth, bitrate, sample rate and file size. It also stores the DR of each album.

- Each track is identified by a hash of its audio data, so measuring an album again does not create duplicates, even if the files were moved or renamed.
- Single-file scans (`-f`) and runs with `-n` are **not** stored.
- Directories skipped by `--no_overwrite` are not stored either. To add an already measured collection to the database, run a plain `dr14_tmeter -r` on it once.
- With schema v3, the path of each stored track is recorded too, but only for the directories inside a collection. `--only_new` relies on these paths: files outside the collections, files that could not be read and runs with `-n` are never recorded, so they are measured again on every run.

### Querying it

| Command | Result |
| --- | --- |
| `dr14_tmeter -q` | Opens an interactive menu with all the queries below. Choose with the arrow keys and Enter; the result opens in a scrollable view (arrow keys, PgUp/PgDn, Home/End, Left/Right to pan, `q` to go back to the menu). |
| `dr14_tmeter -q top [N]` | The `N` tracks with the highest DR (default 30). |
| `dr14_tmeter -q worst [N]` | The `N` tracks with the lowest DR. |
| `dr14_tmeter -q top_alb [N]` | The `N` albums with the highest DR. |
| `dr14_tmeter -q worst_alb [N]` | The `N` albums with the lowest DR. |
| `dr14_tmeter -q top_art [N] [MIN]` | The `N` artists with the highest mean DR, counting only artists with at least `MIN` tracks (default 10). |
| `dr14_tmeter -q artist NAME [N]` | The `N` albums and the `N` tracks of the artist `NAME` with the highest DR. Quote names containing spaces, for example `-q artist "Pink Floyd"`. See [how names are searched](#how-names-are-searched). |
| `dr14_tmeter -q album NAME [N]` | The DR of the album `NAME` and of its tracks, in album order (at most `N` tracks). Names are searched as for `-q artist`. |
| `dr14_tmeter -q hist` | A histogram of how many tracks have each DR value. |
| `dr14_tmeter -q evol` | The mean DR per release year, as a table and a plot in the terminal. |
| `dr14_tmeter -q codec` | The number of tracks and the mean DR for each codec. |
| `dr14_tmeter -q info` | A summary of the collection: number of tracks, albums, artists and genres, total and mean track length, and the mean, median, minimum and maximum DR. |
| `dr14_tmeter -q genres [N]` | The `N` most common genres (default 30) with the number of tracks, their mean length and DR. |

#### How names are searched

`-q artist` and `-q album` ignore case, accents and extra spaces, and they tolerate typos:

- Every name that contains `NAME` is found: `-q artist pink` finds both Pink and Pink Floyd.
- Names a few typos away from `NAME` are found too, so `-q artist metalica` finds Metallica and `-q album "dark side of the mon"` finds The Dark Side of the Moon. A typo is a missing, extra, wrong, or swapped character. One typo is allowed for every 5 characters of `NAME`, so names shorter than 5 characters have to match exactly.
- When more than one name is found, a menu lists them with the closest first. All the names that contain `NAME` are listed, followed by the names with typos until the list holds 10 names. Move with the arrow keys, check the names with Space (`a` checks all) and confirm with Enter; the closest ones are already checked.
- When the output is not a terminal, for example in a script or when piped, there is no menu and the closest names are used. The menus need Python's `curses` module (on Windows, `pip install windows-curses`); without it a numbered text menu is used.

### Maintenance

| Command | What it does |
| --- | --- |
| `dr14_tmeter --dump_database` | Prints the whole database as SQL. |
| `dr14_tmeter --disable_database` | Stops storing new results. The file is kept, and `--enable_database` turns it back on. |

If the database file is damaged, `dr14_tmeter` offers to rebuild it, keeping a backup of the old file with the extension `.d_save`, or to disable it.

The database is a plain SQLite file, so you can also open it with `sqlite3` or any SQLite browser to run your own queries.

### Developer database

Developers can opt in to the latest available database migrations without
upgrading the normal database:

```sh
DR14_DEVELOPER_DB=1 dr14_tmeter -q info
```

The developer database is stored alongside the configured normal database,
with `.developer` appended to its filename. On first use, it is created as a
consistent copy of the normal SQLite database, then migrated to the latest
registered schema (currently version 3). The normal database must already
exist; if it is missing or invalid, an error is reported instead.

The copy is reused on later runs and changes to either database are not
synchronized. Unset the variable to use the normal database again; values
other than `1` also select the normal database. The database enabled/disabled
setting and collection directory are shared. The variable does not enable the
database by itself; `DR14_DEVELOPER_DB=1 dr14_tmeter --enable_database`
enables it using the existing normal database. Explicit queries and dumps also
prepare the developer copy when needed. If the developer copy is damaged,
the program reports an error; back it up or remove it to create a fresh copy.

## Writing DR tags

`--tag` writes the measured values into the tags of the audio files, during a directory scan or a `--files_list` scan. It requires [Mutagen](https://mutagen.readthedocs.io).

- FLAC, Ogg Vorbis and Opus files get a `DR` tag and an `ALBUM_DR` tag.
- MP3 files get a `TXXX:DR` frame, and MP4/M4A files a `----:com.apple.iTunes:DR` atom, with the track DR only.
- WAV, AC3 and WMA files cannot be tagged.

## Analysing a single track

These options take one audio file as `path_name`, show their result and exit. All of them require Matplotlib, except `--compress`, which requires SciPy.

| Option | What it shows |
| --- | --- |
| `--hist` | The histogram of the RMS levels of the track, measured in 0.2-second blocks, with their mean, standard deviation and the peak. |
| `--lev_hist` | The histogram of the sample levels. |
| `--dyn_vivacity` | The peak-to-RMS ratio of each second of the track. |
| `--plot_track` | The waveform of the track. |
| `--plot_track_dst` | The density of the sample values over time. |
| `--spectrogram` | The spectrogram of the track (beta). |
| `--compress MODE` | Writes a dynamically compressed copy of the track as WAV to the temp directory. `MODE` is one of `very_soft`, `soft`, `medium`, `hard` or `very_hard` (short forms `v`, `s`, `m`, `h`, `vh`). |
