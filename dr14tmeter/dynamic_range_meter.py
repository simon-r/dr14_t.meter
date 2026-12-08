# dr14_t.meter: compute the DR14 value of the given audiofiles
# Copyright (C) 2011 - 2012  Simone Riva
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

import os
import sys
import codecs
import multiprocessing as mp

from dr14tmeter.compute_dr14 import compute_dr14
from dr14tmeter.compute_dr import *
from dr14tmeter.audio_track import *
from dr14tmeter.table import *
from dr14tmeter.dr_histogram import *
from dr14tmeter.lev_histogram import *
from dr14tmeter.spectrogram import *
from dr14tmeter.read_metadata import RetirveMetadata
from dr14tmeter.audio_decoder import AudioDecoder
from dr14tmeter.duration import StructDuration
from dr14tmeter.write_dr import WriteDr, WriteDrExtended
from dr14tmeter.audio_math import sha1_track_v1
from dr14tmeter.dr14_config import get_collection_dir
from dr14tmeter.database import dr_database_singletone
from dr14tmeter.out_messages import print_msg, flush_msg

import dr14tmeter.dr14_global as dr14

from dr14tmeter.out_messages import print_msg, print_out


def progress_line(cur, tot, file_name, status):
    width = len(str(tot))
    return "  [%*d/%d] %-50s %s" % (width, cur, tot, file_name, status)


class SharedDrResObj:

    def __init__(self):
        self.track_nr = -1
        self.file_name = ""
        self.dr14 = dr14.min_dr()
        self.dB_peak = 0.0
        self.dB_rms = 0.0
        self.duration = ""
        self.sha1 = ""
        self.fail = False
        self.dir_name = ""


class DynamicRangeMeter:

    def __init__(self):
        self.res_list = []
        self.dir_name = ''
        self.dr14 = 0
        self.__scanned_cnt = 0
        self.__tot_cnt = 1
        self.meta_data = RetirveMetadata()
        self.compute_dr = ComputeDR14()
        self.__write_to_local_db = False
        self.coll_dir = os.path.realpath(get_collection_dir())
        self.__measured = {}

    def write_to_local_db(self, f=False):
        self.__write_to_local_db = f

    def set_measured(self, measured):
        """Results already stored in the local database, keyed by file name
        (no directory): scan_dir and scan_mp reuse them instead of decoding
        those files again."""
        self.__measured = dict(measured)

    def __stored_result(self, file_name):
        m = self.__measured[file_name]
        duration = m['duration']
        if duration is None:
            dur_str = ""
        else:
            sec = int(round(float(duration)))
            dur_str = "%d:%02d" % (sec // 60, sec % 60)
        return {'file_name': file_name,
                'dr14':      m['dr14'],
                'dB_peak':   m['dB_peak'],
                'dB_rms':    m['dB_rms'],
                'duration':  dur_str,
                'sha1':      m['sha1']}

    def scan_file(self, file_name):

        at = AudioTrack()

        duration = StructDuration()

        if at.open(file_name):
            self.__compute_and_append(at, file_name)
            return 1
        else:
            return 0

    def scan_dir(self, dir_name):

        if not os.path.isdir(dir_name):
            return 0

        dir_list = sorted(os.listdir(dir_name))

        self.dir_name = dir_name
        self.dr14 = 0

        duration = StructDuration()

        ad = AudioDecoder()
        self.__scanned_cnt = 0
        self.__tot_cnt = len([f for f in dir_list
                              if os.path.splitext(f)[1] in ad.formats])

        at = AudioTrack()
        for file_name in dir_list:
            full_file = os.path.join(dir_name, file_name)

            if file_name in self.__measured:
                res = self.__stored_result(file_name)
                self.dr14 = self.dr14 + res['dr14']
                self.res_list.append(res)
                self.__scanned_cnt += 1
                print_msg(progress_line(self.__scanned_cnt, self.__tot_cnt, file_name,
                                        "DR %d (stored)" % int(res['dr14'])))
                continue

            #print_msg( full_file )
            if at.open(full_file):
                self.__compute_and_append(at, file_name)

        self.meta_data.scan_dir(dir_name)
        if len(self.res_list) > 0:
            self.dr14 = int(round(self.dr14 / len(self.res_list)))
            return len(self.res_list)
        else:
            return 0

    def __compute_and_append(self, at, file_name):

        duration = StructDuration()

        #( dr14, dB_peak, dB_rms ) = self.compute_dr.compute( at.Y , at.Fs )
        (dr14, dB_peak, dB_rms) = compute_dr14(at.Y, at.Fs, duration)
        sha1 = sha1_track_v1(at.Y, at.get_file_ext_code())

        self.dr14 = self.dr14 + dr14

        res = {'file_name': file_name,
               'dr14': dr14,
               'dB_peak': dB_peak,
               'dB_rms': dB_rms,
               'duration': duration.to_str(),
               'sha1': sha1}

        self.res_list.append(res)

        self.__scanned_cnt += 1
        print_msg(progress_line(self.__scanned_cnt, self.__tot_cnt, file_name,
                                "DR %d" % int(dr14)))

    def write_to_local_database(self):

        wr = WriteDr()

        if self.__write_to_local_db and self.__in_collection():
            wr.write_to_local_dr_database(self)

    def __in_collection(self):
        # From DB schema v3 the collection paths come from the database;
        # older databases fall back to collection_dir of the config file.
        db = dr_database_singletone().get()
        if db.db_version >= 3:
            return db.find_collection(self.dir_name) is not None
        return os.path.realpath(self.dir_name).startswith(self.coll_dir)

    def fwrite_dr(self, file_name, tm, ext_table=False, std_out=False, append=False, dr_database=True):

        if ext_table:
            wr = WriteDrExtended()
        else:
            wr = WriteDr()

        wr.set_loudness_war_db_compatible(dr_database)

        self.table_txt = wr.write_dr(self, tm)

        if std_out:
            print_out(self.table_txt)
            return

        if append:
            file_mode = "a"
        else:
            file_mode = "w"

        try:
            out_file = codecs.open(file_name, file_mode, "utf-8-sig")
        except:
            print_msg("File opening error [%s] :" %
                      file_name, sys.exc_info()[0])
            return False

        out_file.write(self.table_txt)
        out_file.close()
        return True

    def scan_mp(self, dir_name="", thread_cnt=2, files_list=[]):

        if sys.version_info[0] == 2:
            dir_name = dir_name.decode('utf-8')

        self.dr14 = 0

        if files_list == []:
            if not os.path.isdir(dir_name):
                return 0
            dir_list = sorted(os.listdir(dir_name))
            self.dir_name = dir_name
            files_list = None
        else:
            dir_list = sorted(files_list)

        ad = AudioDecoder()

        # files_list mode has full paths: the stored results are only used
        # for a directory scan
        measured = self.__measured if files_list is None else {}

        jobs = []
        stored = []
        for file_name in dir_list:
            (fn, ext) = os.path.splitext(file_name)
            if ext in ad.formats:
                if file_name in measured:
                    stored.append(self.__stored_result(file_name))
                    continue
                job = SharedDrResObj()
                job.file_name = file_name
                job.dir_name = dir_name
                jobs.append(job)

        if len(jobs) == 0 and len(stored) == 0:
            return 0

        tot = len(jobs) + len(stored)
        for (i, res) in enumerate(stored):
            print_msg(progress_line(i + 1, tot, res['file_name'],
                                    "DR %d (stored)" % int(res['dr14'])))

        job_queue_sh = mp.Queue()
        res_queue_sh = mp.Queue()

        threads = [mp.Process(target=self.run_mp, args=(job_queue_sh, res_queue_sh))
                   for t in range(min(thread_cnt, len(jobs)))]

        for t in threads:
            t.start()

        for job in jobs:
            job_queue_sh.put(job)

        # one stop marker for each worker
        for t in threads:
            job_queue_sh.put(None)

        # read the metadata while the workers are busy
        self.meta_data.scan_dir(dir_name, files_list)

        # every job produces exactly one result
        results = []
        for i in range(len(jobs)):
            res = res_queue_sh.get()
            results.append(res)
            cnt = len(stored) + i + 1
            if res.fail:
                print_msg(progress_line(cnt, tot, res.file_name, "- fail -"))
            else:
                print_msg(progress_line(cnt, tot, res.file_name,
                                        "DR %d" % int(res.dr14)))
            flush_msg()

        # the workers must be joined before the queues are released,
        # otherwise a slow-starting worker can't attach to them
        for t in threads:
            t.join()

        succ = 0

        self.res_list = list(stored)

        #i = 0

        dur = StructDuration()

        for res in results:
            if res.fail:
                continue
            self.res_list.append({'file_name':   res.file_name,
                                  'dr14':        res.dr14,
                                  'dB_peak':     res.dB_peak,
                                  'dB_rms':      res.dB_rms,
                                  'duration':    dur.float_to_str(res.duration),
                                  'sha1':        res.sha1})

        self.res_list = sorted(self.res_list, key=lambda res: res['file_name'])

        #    i = i + 1

        for d in self.res_list:
            if d['dr14'] > dr14.min_dr():
                self.dr14 = self.dr14 + d['dr14']
                succ = succ + 1

        if len(self.res_list) > 0 and succ > 0:
            self.dr14 = int(round(self.dr14 / succ))
            return succ
        else:
            return 0

    def run_mp(self, job_queue_sh, res_queue_sh):

        at = AudioTrack()
        duration = StructDuration()

        #print_msg("start .... ")

        while True:

            job = job_queue_sh.get()

            if job is None:
                return

            full_file = os.path.join(job.dir_name, job.file_name)
            #print ( full_file )

            if at.open(full_file):
                (dr14, dB_peak, dB_rms) = compute_dr14(at.Y, at.Fs, duration)
                sha1 = sha1_track_v1(at.Y, at.get_file_ext_code())

                job.dr14 = dr14
                job.dB_peak = dB_peak
                job.dB_rms = dB_rms
                job.duration = duration.to_float()
                job.sha1 = sha1

            else:
                job.fail = True

            res_queue_sh.put(job)
