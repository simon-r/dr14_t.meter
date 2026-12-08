# dr14_t.meter: compute the DR14 value of the given audiofiles
# Copyright (C) 2011  Simone Riva
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <http://www.gnu.org/licenses/>.


# select track.title as title , track.id as id , dr_track.iddr , dr.dr as dr
#        from track inner join DR_Track on DR_Track.idtrack = track.id
#                   inner join dr on dr.id = DR_Track.iddr ;

# select dr.dr as dr , count(dr.dr) as dr_cnt from  DR_Track join dr on
# dr.id = DR_Track.iddr group by (dr.dr) ;

import configparser
import sqlite3
import tempfile
import threading
from urllib.parse import quote

from dr14tmeter.dr14_config import (
    developer_db_enabled, get_collection_dir, get_db_path, get_normal_db_path)
from dr14tmeter.out_messages import *


unique_db_object = 0
lock_db = threading.Lock()

"""
Schema version produced by the latest migration. Bump it together with a
new entry in dr_database._migrations.

Policy: DB_SCHEMA_VERSION Handling
    No Plan Steps / Options: Do not propose, schedule, or include any modification of DB_SCHEMA_VERSION as a step, task, or alternative option in any execution plan.
    Reminders Allowed (Read-Only Awareness): If a planned change fundamentally involves a new schema release, you may add an informational reminder stating that the main developer will need to handle this update.
    Strict Execution Lock: The agent must never edit or increment DB_SCHEMA_VERSION autonomously. Modification is permitted only upon a direct, explicit request from the main developer.
"""
DB_SCHEMA_VERSION = 2


def _is_developer_database_valid(conn):
    required_tables = {
        "Db_Version", "Artist", "Track", "Album", "DR", "Date",
        "Codec", "Genre", "DR_Track", "Codec_Track", "DR_Album",
        "Genre_Track", "Date_Track", "Artist_Track", "Artist_Album",
        "Album_Track",
    }
    tables = {row[0] for row in conn.execute(
        "select name from sqlite_master where type = 'table'")}
    return (required_tables.issubset(tables) and
            conn.execute("select max(Version) from Db_Version").fetchone()[0] is not None and
            conn.execute("pragma quick_check").fetchone()[0] == "ok")


def prepare_developer_database():
    """Create the developer database from a consistent normal-db snapshot."""
    if not developer_db_enabled():
        return

    destination = get_db_path()
    if os.path.lexists(destination):
        if not os.path.isfile(destination):
            raise ValueError("The developer database is not a regular file: %s" %
                             destination)
        return

    source = get_normal_db_path()
    if not os.path.isfile(source):
        raise ValueError("The normal database does not exist: %s" % source)

    temporary_path = None
    try:
        fd, temporary_path = tempfile.mkstemp(
            prefix=".dr14-developer-", dir=os.path.dirname(os.path.abspath(destination)))
        os.close(fd)
        source_uri = "file:%s?mode=ro" % quote(os.path.abspath(source))
        source_conn = sqlite3.connect(source_uri, uri=True)
        try:
            if source_conn.execute("pragma schema_version").fetchone()[0] < 21:
                raise ValueError("The normal database is invalid: %s" % source)
            dest_conn = sqlite3.connect(temporary_path)
            try:
                if hasattr(source_conn, "backup"):
                    source_conn.backup(dest_conn)
                else:
                    source_conn.execute("begin")
                    for statement in source_conn.iterdump():
                        dest_conn.execute(statement)

                if not _is_developer_database_valid(dest_conn):
                    raise ValueError("The normal database is invalid: %s" % source)
            finally:
                dest_conn.close()
        finally:
            source_conn.close()

        try:
            os.link(temporary_path, destination)
        except FileExistsError:
            # Another process published its complete copy first.
            if not os.path.isfile(get_db_path()):
                raise ValueError("The developer database is not a regular file: %s" %
                                 destination)
    except (OSError, sqlite3.Error) as e:
        raise RuntimeError("Unable to create the developer database: %s" % e)
    finally:
        if temporary_path is not None:
            os.unlink(temporary_path)


def my_dict_factory(cursor, row):
    d = {}
    for idx, col in enumerate(cursor.description):
        d[col[0]] = row[idx]
    return d


class dr_database:

    def __init__(self):

        global unique_db_object
        global lock_db

        lock_db.acquire()
        if unique_db_object > 0:
            lock_db.release()
            raise Exception(
                "Error: database.dr_database.__init__ database is not unique !")

        unique_db_object = 1
        lock_db.release()

        self._insert_session = False

        self._tracks = {}
        self._albums = {}
        self._artists = {}
        self._genre = {}
        self._codec = {}
        self._dr = {}
        self._date = {}

        self._id_artist = 0
        self._id_album = 0
        self._id_track = 0
        self._id_genre = 0
        self._id_codec = 0
        self._id_dr = 0
        self._id_date = 0

        self._track_paths = []

        # {from_version: method}: each method returns the SQL script that
        # migrates the db from from_version to from_version + 1 and ends
        # with the matching insert into Db_Version.
        self._migrations = {1: self.dr14_db_migrate_v1_to_v2,
                            2: self.dr14_db_migrate_v2_to_v3}

        # {from_version: method(conn)}: optional Python data steps that run
        # after the SQL script of the same migration, in the same transaction.
        self._data_migrations = {2: self._migrate_v2_to_v3_data}

    def build_database(self):
        global lock_db
        lock_db.acquire()
        if self._insert_session:
            lock_db.release()
            raise Exception(
                "Error: database.build_database It's impossible to build the database during an insertion !")
        db = self.dr14_db_main_structure_v1()

        conn = sqlite3.connect(get_db_path())

        conn.executescript(db)
        conn.commit()

        self.upgrade_db()

        lock_db.release()

    def open_insert_session(self):
        global lock_db
        lock_db.acquire()

        if self._insert_session:
            lock_db.release()
            raise Exception(
                "Error: database.open_insert_session session already opened !")
        self._insert_session = True

        self._tracks = {}
        self._albums = {}
        self._artists = {}
        self._genre = {}
        self._codec = {}
        self._dr = {}
        self._date = {}
        self._track_paths = []

        self._id_artist = self.query("select max(Id) from Artist").pop()[0]
        self._id_artist = 0 if self._id_artist == None else self._id_artist + 1

        self._id_album = self.query("select max(Id) from Album").pop()[0]
        self._id_album = 0 if self._id_album == None else self._id_album + 1

        self._id_track = self.query("select max(Id) from track").pop()[0]
        self._id_track = 0 if self._id_track == None else self._id_track + 1

        self._id_genre = self.query("select max(Id) from Genre").pop()[0]
        self._id_genre = 0 if self._id_genre == None else self._id_genre + 1

        self._id_codec = self.query("select max(Id) from Codec").pop()[0]
        self._id_codec = 0 if self._id_codec == None else self._id_codec + 1

        self._id_dr = self.query("select max(Id) from DR").pop()[0]
        self._id_dr = 0 if self._id_dr == None else self._id_dr + 1

        self._id_date = self.query("select max(Id) from Date").pop()[0]
        self._id_date = 0 if self._id_date == None else self._id_date + 1

        lock_db.release()

    def commit_insert_session(self):
        global lock_db
        lock_db.acquire()
        if self._insert_session == False:
            lock_db.release()
            raise Exception(
                "Error: database.commit_insert_session the session has not been opened !")

        record_paths = self.db_version >= 3

        conn = sqlite3.connect(get_db_path())
        c = conn.cursor()

        for k_dr in self._dr.keys():
            c.execute("insert into DR ( Id , DR ) values ( ? , ? ) ",
                      (k_dr, self._dr[k_dr]))

        for k_artist in self._artists.keys():
            c.execute("insert into Artist ( Id , Name ) values ( ? , ? ) ",
                      (k_artist, self._artists[k_artist]))

        for k_codec in self._codec.keys():
            c.execute("insert into Codec ( Id , Name ) values ( ? , ? ) ",
                      (k_codec, self._codec[k_codec]))

        for k_genre in self._genre.keys():
            c.execute("insert into Genre ( Id , Name ) values ( ? , ? ) ",
                      (k_genre, self._genre[k_genre]))

        for k_date in self._date.keys():
            c.execute("insert into Date ( Id , Date ) values ( ? , ? ) ",
                      (k_date, self._date[k_date]))

        for k_album in self._albums.keys():
            q = "insert into Album ( Id , sha1 , title <s1> ) values ( :Id , :sha1 , :Title <s2> ) "

            if self._albums[k_album]["disk_nr"] != None:
                q = q.replace("<s1>", " , disk_nr <s1> ")
                q = q.replace("<s2>", " , :disk_nr <s2> ")

            q = q.replace("<s1>", "")
            q = q.replace("<s2>", "")

            c.execute(q, self._albums[k_album])

            c.execute(
                "insert into DR_Album ( IdDr , IdAlbum ) values ( :dr_id , :Id )",  self._albums[k_album])

            if self._albums[k_album]["artist_id"] >= 0:
                c.execute(
                    "insert into Artist_Album ( IdArtist , IdAlbum ) values ( :artist_id , :Id ) ", self._albums[k_album])

        for k_track in self._tracks.keys():

            q = """insert into Track  ( Id  ,  Title  , rms   , peak  , duration  , bit  , bitrate  , sampling_rate  , sha1  , size  <1s> ) 
                               values ( :id , :title  , :rms  , :peak , :duration , :bit , :bitrate , :sampling_rate , :sha1 , :size <2s> ) 
                """
            if self._tracks[k_track].get("track_nr", None) != None:
                q = q.replace("<1s>", " , track_nr <1s> ")
                q = q.replace("<2s>", " , :track_nr <2s> ")

            q = q.replace("<1s>", "")
            q = q.replace("<2s>", "")

            c.execute(q, self._tracks[k_track])

            c.execute(
                "insert into DR_Track ( IdDr , IdTrack ) values ( :dr_id , :id )", self._tracks[k_track])

            c.execute(
                "insert into Codec_Track ( IdCodec , IdTrack ) values ( :codec_id , :id )", self._tracks[k_track])

            if self._tracks[k_track]["genre_id"] >= 0:
                c.execute(
                    "insert into Genre_Track ( IdGenre , IdTrack ) values ( :genre_id , :id ) ", self._tracks[k_track])

            if self._tracks[k_track]["date_id"] >= 0:
                c.execute(
                    "insert into Date_Track ( IdDate , IdTrack ) values ( :date_id , :id ) ",  self._tracks[k_track])

            if self._tracks[k_track]["artist_id"] >= 0:
                c.execute(
                    "insert into Artist_Track ( IdArtist , IdTrack ) values ( :artist_id , :id ) ", self._tracks[k_track])

            if self._tracks[k_track]["album_id"] >= 0:
                c.execute(
                    "insert into Album_Track ( IdAlbum , IdTrack ) values ( :album_id , :id ) ", self._tracks[k_track])

        if record_paths:
            # The id is resolved by sha1, so this works both for the tracks
            # inserted above and for tracks that were already in the db.
            for (track_sha1, path) in self._track_paths:
                c.execute("insert or ignore into TrackPath ( IdTrack , path ) "
                          "select Id , ? from Track where sha1 = ? ",
                          (path, track_sha1))
        self._track_paths = []

        conn.commit()
        conn.close()

        self._insert_session = False
        lock_db.release()

    def insert_track(self, track_sha1, title,
                     dr, rms, peak, duration,
                     codec, bit, bitrate, sampling_rate,
                     album_sha1=None, artist=None,
                     genre=None, date=None, track_nr=None, size=None, path=None):
        """Queue a track for the current insert session.

        path, if given, is stored in TrackPath (schema v3 and later), also when
        the track is already in the db. Tracks stored before v3 have no path:
        it was never saved.
        """

        global lock_db
        lock_db.acquire()
        if self._insert_session == False:
            lock_db.release()
            raise Exception(
                "Error: database.insert_track the insert session has not been opened !")

        if path is not None:
            self._track_paths.append((track_sha1, os.path.realpath(path)))

        q = "select Id from track where sha1 = ? "
        rq = self.query(q, (track_sha1,))

        if len(rq) > 0:
            lock_db.release()
            return rq.pop()[0]

        #print("insert: " + title )

        artist_id = -1
        if artist != None:
            q = "select Id from artist where name = ? "
            rq = self.query(q, (artist, ))
            if len(rq) == 0 and not (artist in self._artists.values()):
                artist_id = self.__insert_artist(artist)
            elif len(rq) > 0:
                artist_id = rq.pop()[0]
            else:
                artist_id = [k for (k, v) in self._artists.items() if v == artist][
                    0]

        q = "select Id from codec where name = ? "
        rq = self.query(q, (codec, ))
        if len(rq) == 0 and not (codec in self._codec.values()):
            codec_id = self.__insert_codec(codec)
        elif len(rq) > 0:
            codec_id = rq.pop()[0]
        else:
            codec_id = [k for (k, v) in self._codec.items() if v == codec][0]

        genre_id = -1
        if genre != None:
            q = "select Id from Genre where name = ? "
            rq = self.query(q, (genre,))
            if len(rq) == 0 and not (genre in self._genre.values()):
                genre_id = self.__insert_genre(genre)
            elif len(rq) > 0:
                genre_id = rq.pop()[0]
            else:
                genre_id = [k for (k, v) in self._genre.items() if v == genre][
                    0]

        date_id = -1
        if date != None:
            date_nr = int(float(date))
            q = "select Id from Date where date = ? "
            rq = self.query(q, (date_nr, ))
            if len(rq) == 0 and not (date_nr in self._date.values()):
                date_id = self.__insert_date(date_nr)
            elif len(rq) > 0:
                date_id = rq.pop()[0]
            else:
                date_id = [k for (k, v) in self._date.items()
                           if v == date_nr][0]

        q = "select Id from DR where DR = ? "
        rq = self.query(q, (dr,))
        if len(rq) == 0 and not (dr in self._dr.values()):
            dr_id = self.__insert_dr(dr)
        elif len(rq) > 0:
            dr_id = rq.pop()[0]
        else:
            dr_id = [k for (k, v) in self._dr.items() if v == dr][0]

        album_id = -1
        if album_sha1 != None:
            rq = self.query(
                "select Id from Album where sha1 = ? ", (album_sha1, ))
            if len(rq) == 0 and not album_sha1 in [k for k in self._albums.keys()]:
                album_id = None
            elif len(rq) > 0:
                album_id = rq.pop()[0]
            else:
                album_id = [self._albums[k]["Id"]
                            for k in self._albums.keys() if k == album_sha1][0]

        self._tracks[track_sha1] = {"id": self._id_track, "sha1": track_sha1, "title": title, "dr_id": dr_id,
                                    "peak": peak, "rms": rms, "duration": duration,
                                    "codec_id": codec_id, "album_sha1": album_sha1, "artist_id": artist_id,
                                    "genre_id": genre_id, "date_id": date_id, "album_id": album_id, "track_nr": track_nr,
                                    "bit": bit, "bitrate": bitrate, "sampling_rate": sampling_rate, "size": size}

        self._id_track = self._id_track + 1

        lock_db.release()

        return self._id_track - 1

    def insert_album(self, album_sha1, title, dr, disk_nr=None, artist=None):
        global lock_db
        lock_db.acquire()

        #print( album_sha1 )
        q = "select Id from Album where sha1 = ? "
        rq = self.query(q, (album_sha1, ))

        if len(rq) > 0:
            lock_db.release()
            return rq.pop()[0]

        q = "select Id from DR where DR = ? "
        rq = self.query(q, (dr,))
        if len(rq) == 0 and not (dr in self._dr.values()):
            dr_id = self.__insert_dr(dr)
        elif len(rq) > 0:
            dr_id = rq.pop()[0]
        else:
            dr_id = [k for (k, v) in self._dr.items() if v == dr][0]

        artist_id = -1
        print(artist)
        if artist != None:
            q = "select Id from artist where name = ? "
            rq = self.query(q, (artist,))
            if len(rq) == 0 and not (artist in self._artists.values()):
                artist_id = self.__insert_artist(artist)
            elif len(rq) > 0:
                artist_id = rq.pop()[0]
            else:
                artist_id = [
                    k for (k, v) in self._artists.items() if v == artist]

        self._albums[album_sha1] = {"Id": self._id_album, "sha1": album_sha1,
                                    "Title": title, "dr_id": dr_id,
                                    "disk_nr": disk_nr, "artist_id": artist_id}

        self._id_album = self._id_album + 1

        lock_db.release()

        return self._id_album - 1

    def query(self, query, t=(), dict_factory_arg=None):

        conn = sqlite3.connect(get_db_path())
        try:
            if dict_factory_arg != None:
                conn.row_factory = dict_factory_arg
            c = conn.cursor()
            try:
                c.execute(query, t)
                return c.fetchall()
            finally:
                c.close()
        finally:
            conn.close()

    @property
    def db_version(self):
        q = """
        select max( Version ) from Db_Version ;
        """
        r = self.query(q)

        return int(r[0][0])

    def get_collections(self):
        """Collection paths stored in the database (empty before schema v3)."""
        if self.db_version < 3:
            return []
        return [row[0] for row in self.query("select path from Collections ;")]

    def find_collection(self, dir_path):
        """Return the stored collection path containing dir_path, or None."""
        real = os.path.realpath(dir_path)
        for c in self.get_collections():
            c = os.path.realpath(c)
            if real == c or real.startswith(c.rstrip(os.sep) + os.sep):
                return c
        return None

    def add_collection(self, dir_path):
        """Add a collection directory. Return False if it was already stored."""
        real = os.path.realpath(dir_path)
        if not os.path.isdir(real):
            raise ValueError("The collection is not a directory: %s" % dir_path)
        return self._write_collection(
            "insert or ignore into Collections ( path ) values ( ? ) ;", real)

    def remove_collection(self, dir_path):
        """Remove a collection directory. Return False if it was not stored."""
        return self._write_collection(
            "delete from Collections where path = ? ;", os.path.realpath(dir_path))

    def _write_collection(self, sql, path):
        return self._write_v3(sql, [(path,)]) > 0

    def _require_v3(self):
        if self.db_version < 3:
            raise ValueError("This needs database schema v3 or later "
                             "(the current database is v%d)" % self.db_version)

    def _write_v3(self, sql, rows):
        """Run sql once per parameter tuple in rows, in one transaction.
        Return the number of changed rows."""
        self._require_v3()
        lock_db.acquire()
        try:
            conn = sqlite3.connect(get_db_path())
            try:
                changed = 0
                for row in rows:
                    changed += conn.execute(sql, row).rowcount
                conn.commit()
                return changed
            finally:
                conn.close()
        finally:
            lock_db.release()

    def find_tracks_by_metadata(self, size, duration):
        """Ids of the tracks with this file size and duration (from ffprobe)."""
        self._require_v3()
        return [row[0] for row in self.query(
            "select Id from Track where size = ? and duration = ? ;",
            (size, duration))]

    def find_track_by_sha1(self, sha1):
        self._require_v3()
        rows = self.query("select Id from Track where sha1 = ? ;", (sha1,))
        return rows[0][0] if rows else None

    def get_track_paths(self, root):
        """[(TrackPath.Id, path)] for the paths equal to root or below it."""
        self._require_v3()
        root = os.path.realpath(root)
        prefix = root.rstrip(os.sep) + os.sep
        return self.query(
            "select Id , path from TrackPath "
            "where path = ? or substr( path , 1 , ? ) = ? ;",
            (root, len(prefix), prefix))

    def get_measured_tracks(self, paths):
        """Stored results of the files at the given paths, as a dict
        realpath -> {'sha1', 'dr14', 'dB_peak', 'dB_rms', 'duration'}.
        Paths with no stored track are left out."""
        self._require_v3()
        paths = [os.path.realpath(p) for p in paths]
        res = {}
        chunk = 500
        for i in range(0, len(paths), chunk):
            part = paths[i:i + chunk]
            q = ("select TrackPath.path , Track.sha1 , DR.DR , Track.peak , "
                 "Track.rms , Track.duration from TrackPath "
                 "join Track on Track.Id = TrackPath.IdTrack "
                 "join DR_Track on DR_Track.IdTrack = Track.Id "
                 "join DR on DR.Id = DR_Track.IdDr "
                 "where TrackPath.path in ( %s ) ;" % " , ".join("?" * len(part)))
            for (path, sha1, dr, peak, rms, duration) in self.query(q, tuple(part)):
                res[path] = {'sha1': sha1, 'dr14': dr, 'dB_peak': peak,
                             'dB_rms': rms, 'duration': duration}
        return res

    def add_track_paths(self, pairs):
        """Store (IdTrack, path) pairs. Return the number of new rows."""
        return self._write_v3(
            "insert or ignore into TrackPath ( IdTrack , path ) values ( ? , ? ) ;",
            [(id_track, os.path.realpath(path)) for (id_track, path) in pairs])

    def delete_track_paths(self, ids):
        """Delete TrackPath rows by Id. Return the number of deleted rows."""
        return self._write_v3("delete from TrackPath where Id = ? ;",
                              [(i,) for i in ids])

    def is_db_valid(self):

        if not os.path.exists(get_db_path()):
            return False

        if developer_db_enabled():
            # SQLite's backup API resets schema_version on the destination.
            conn = sqlite3.connect(get_db_path())
            try:
                return _is_developer_database_valid(conn)
            except sqlite3.DatabaseError:
                return False
            finally:
                conn.close()

        if self._pragma_schema_version() < 21:
            return False
        else:
            return True

    def _pragma_schema_version(self):
        q = """
        pragma schema_version;
        """

        r = self.query(q)

        return int(r[0][0])

    def _pragma_integrity_check(self):
        q = """
        pragma integrity_check;
        """

        r = self.query(q)

        return int(r[0][0])

    def dr14_db_main_structure_v1(self):
        db = """
        
            create table Db_Version (
                Version integer not null unique ,
                constraint OnlyPositive check ( Version > 0 )
            ) ;
            
            insert into Db_Version ( Version ) values ( 1 ) ;
        
            create table Artist (
                Id integer primary key autoincrement ,
                Name varchar(60)
            ) ;   
            create index Artist_indx on Artist ( Name ) ;
                    
                    
            create table Track (
                Id integer primary key autoincrement ,
                Title varchar(60) ,
                track_nr integer ,
                rms float ,
                peak float ,
                duration float ,
                bit integer,
                bitrate integer ,
                sampling_rate integer ,
                size integer ,
                sha1 varchar(40) not null unique
            ) ;
            create index Track_indx on Track ( sha1 ) ;
            create index Track_title_indx on Track ( Title ) ;
            
            
            create table Album (
                Id integer primary key autoincrement ,
                sha1 varchar(40) not null ,
                Title varchar(100) ,
                disk_nr integer
            ) ;
            create index Album_indx on Album ( sha1 ) ;
            create index Album_title_indx on Album ( Title ) ;

            insert into Album ( Id , Title , sha1 ) values ( 0 , "None" , "0000000000000000000000000000000000000000" ) ; 
            
            
            create table DR (
                Id integer primary key autoincrement ,
                DR integer not null unique 
            ) ;
            
            create table Date (
               Id integer primary key autoincrement ,
               Date integer not null unique 
            ) ;
            
            create table Codec (
                Id integer primary key autoincrement ,
                Name varchar[15] 
            ) ;
            
            insert into Codec ( Name ) values ( "wav" ) ;
            insert into Codec ( Name ) values ( "mp3" ) ;
            insert into Codec ( Name ) values ( "flac" ) ;
            insert into Codec ( Name ) values ( "mp4" ) ;
            insert into Codec ( Name ) values ( "ogg" ) ;
            insert into Codec ( Name ) values ( "ac3" ) ;
            insert into Codec ( Name ) values ( "wma" ) ;
            insert into Codec ( Name ) values ( "ape" ) ;
                        
            create table Genre (
                Id integer primary key autoincrement ,
                Name varchar(40) 
            ) ;
            
            create table DR_Track (
                IdDr integer not null ,
                IdTrack integer not null unique ,
                primary key ( IdDr , IdTrack ),
                foreign key ( IdDr ) references DR ( Id ),
                foreign key ( IdTrack ) references Track ( Id )
            ) ;
            
            create table Codec_Track (
                IdCodec integer not null ,
                IdTrack integer not null unique ,
                primary key ( IdCodec , IdTrack ),
                foreign key ( IdCodec ) references Codec ( Id ),
                foreign key ( IdTrack ) references Track ( Id )
            ) ;            
            
            create table DR_Album (
                IdDr integer not null ,
                IdAlbum integer not null unique ,
                primary key ( IdDr , IdAlbum ),
                foreign key ( IdDr ) references DR ( Id ),
                foreign key ( IdAlbum ) references Album ( Id )
            ) ;
            
            create table Genre_Track (
                IdGenre integer not null ,
                IdTrack integer not null unique ,
                primary key ( IdGenre , IdTrack ) ,
                foreign key ( IdGenre ) references Genre ( Id ) ,
                foreign key ( IdTrack ) references Track ( Id )
            ) ;
            
            create table Date_Track (
                IdDate integer not null ,
                IdTrack integer not null unique ,
                primary key ( IdDate , IdTrack ) ,
                foreign key ( IdDate ) references Date ( Id ) ,
                foreign key ( IdTrack ) references Track ( Id )
            ) ;         
            
            create table Artist_Track (
                IdArtist integer not null ,
                IdTrack integer not null unique ,
                primary key ( IdArtist , IdTrack ) ,
                foreign key ( IdArtist ) references Artist ( Id ) ,
                foreign key ( IdTrack ) references Track ( Id )
            ) ;     
            
            create table Artist_Album (
                IdArtist integer not null ,
                IdAlbum integer not null unique ,
                primary key ( IdArtist , IdAlbum ) ,
                foreign key ( IdArtist ) references Artist ( Id ) ,
                foreign key ( IdAlbum ) references Album ( Id )
            ) ;             
                        
            create table Album_Track (
                IdAlbum integer not null ,
                IdTrack integer not null ,
                primary key ( IdAlbum , IdTrack ) ,
                foreign key ( IdAlbum ) references Album ( Id ) ,
                foreign key ( IdTrack ) references Track ( Id )
            ) ;
            
        """

        return db

    def dr14_db_migrate_v1_to_v2(self):
        # Album_title_indx was created on Track instead of Album in v1.
        db = """
            drop index Album_title_indx ;
            create index Album_title_indx on Album ( Title ) ;
            insert into Db_Version ( Version ) values ( 2 ) ;
        """

        return db

    def dr14_db_migrate_v2_to_v3(self):
        db = """
            create table TrackPath (
                Id integer primary key autoincrement ,
                IdTrack integer not null ,
                path text not null ,
                unique ( IdTrack , path ) ,
                foreign key ( IdTrack ) references Track ( Id )
            ) ;

            create table Collections (
                Id integer primary key autoincrement ,
                path text not null unique
            ) ;
            
            create table TrackLists (
                Id integer primary key autoincrement ,
                name text not null
            ) ;

            create table Track_List (
                IdTrack integer not null ,
                IdList integer not null ,
                AddedAt datetime not null default current_timestamp ,
                primary key ( IdTrack , IdList ) ,
                foreign key ( IdTrack ) references Track ( Id ) ,
                foreign key ( IdList ) references TrackLists ( Id )
            ) ;
            
            -- The unique ( IdTrack , path ) index also serves lookups by IdTrack.

            -- SQLite cannot add a column with a non-constant default, so the
            -- column is added empty and set on insert by a trigger. Tracks that
            -- existed before v3 keep AddedAt null: their real add time is unknown.
            alter table Track add column AddedAt datetime ;

            create trigger Track_AddedAt_trg after insert on Track
            when new.AddedAt is null
            begin
                update Track set AddedAt = current_timestamp where Id = new.Id ;
            end ;

            insert into Db_Version ( Version ) values ( 3 ) ;
        """

        return db

    def _migrate_v2_to_v3_data(self, conn):
        # Before v3 the single collection lived in the config file; copy it
        # so the tracks of that collection are still written to the db.
        # '/' ("any") is copied as it is: it matches every directory.
        try:
            coll_dir = get_collection_dir()
        except (configparser.Error, OSError):
            return
        conn.execute("insert or ignore into Collections ( path ) values ( ? ) ;",
                     (os.path.realpath(coll_dir),))

    def upgrade_db(self):
        cur = self.db_version
        target = DB_SCHEMA_VERSION
        if developer_db_enabled():
            target = max([target] + [version + 1 for version in self._migrations])

        if cur > target:
            raise RuntimeError("Error: database.upgrade_db the database version "
                               "(%d) is newer than the supported one (%d)" %
                               (cur, target))

        while cur < target:
            if cur not in self._migrations:
                raise RuntimeError("Error: database.upgrade_db no migration "
                                   "from version %d to %d" % (cur, cur + 1))

            script = self._migrations[cur]()

            conn = sqlite3.connect(get_db_path())
            try:
                conn.executescript("begin; " + script)
                data_step = self._data_migrations.get(cur)
                if data_step is not None:
                    data_step(conn)
                conn.commit()
            except Exception as e:
                conn.rollback()
                raise RuntimeError("Error: database.upgrade_db migration "
                                   "%d -> %d failed: %s" % (cur, cur + 1, e))
            finally:
                conn.close()

            new = self.db_version
            if new != cur + 1:
                raise RuntimeError("Error: database.upgrade_db migration "
                                   "%d -> %d left the database at version %d" %
                                   (cur, cur + 1, new))
            cur = new

    def dump(self):
        global lock_db
        lock_db.acquire()

        conn = sqlite3.connect(get_db_path())

        for line in conn.iterdump():
            print_out('%s\n' % line)

        lock_db.release()

    # privates methods:
    def __insert_artist(self, name):

        self._artists[self._id_artist] = name
        self._id_artist = self._id_artist + 1

        return self._id_artist - 1

    def __insert_codec(self, codec):

        self._codec[self._id_codec] = codec
        self._id_codec = self._id_codec + 1

        return self._id_codec - 1

    def __insert_genre(self, genre):

        self._genre[self._id_genre] = genre
        self._id_genre = self._id_genre + 1

        return self._id_genre - 1

    def __insert_dr(self, dr):

        self._dr[self._id_dr] = dr
        self._id_dr = self._id_dr + 1

        return self._id_dr - 1

    def __insert_date(self, date):

        self._date[self._id_date] = date
        self._id_date = self._id_date + 1

        return self._id_date - 1


class dr_database_singletone():
    __database_singletone = None

    def get(self):
        if dr_database_singletone.__database_singletone == None:
            dr_database_singletone.__database_singletone = dr_database()

        return dr_database_singletone.__database_singletone
