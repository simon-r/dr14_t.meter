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


import re
import threading
import subprocess

from dr14tmeter.out_messages import print_msg


###########################
# Current version
v_major = 2
v_minor = 3
v_revision = 0
###########################

# latest version
l_major = 0
l_minor = 0
l_revision = 0

lock_ver = threading.Lock()

ffmpeg_cmd = None


def dr14_version():
    global v_major
    global v_minor
    global v_revision
    return "%d.%d.%d" % (v_major, v_minor, v_revision)


def min_dr():
    return -10000


def get_exe_name():
    return "dr14_tmeter"


def get_ffmpeg_cmd():

    global ffmpeg_cmd

    if ffmpeg_cmd == None:
        ffmpeg_f = subprocess.call(
            "type " + "ffmpeg", shell=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE) == 0
        avconv_f = subprocess.call(
            "type " + "avconv", shell=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE) == 0

        if ffmpeg_f:
            ffmpeg_cmd = "ffmpeg"
        elif avconv_f:
            ffmpeg_cmd = "avconv"

    return ffmpeg_cmd


class TestVer(threading.Thread):

    def run(self):
        _dr14_get_latest_version()


# Latest released version: debian/version.txt on the master branch, a single
# line "major.minor.revision". Keep it equal to v_major.v_minor.v_revision.
VERSION_URL = "https://raw.githubusercontent.com/simon-r/dr14_t.meter/refs/heads/master/debian/version.txt"


def parse_version(text):
    """Return (major, minor, revision) from the content of version.txt,
    or None if it is not a version."""
    m = re.match(r"\s*(\d+)\.(\d+)\.(\d+)\s*$", text)
    if m is None:
        return None
    return tuple(int(g) for g in m.groups())


def _dr14_get_latest_version():

    global l_major
    global l_minor
    global l_revision
    global lock_ver

    try:
        import urllib.request
        with urllib.request.urlopen(VERSION_URL, timeout=10) as f:
            vr = f.read().decode("utf-8")
    except Exception:
        return

    ver = parse_version(vr)
    if ver is None:
        return

    lock_ver.acquire()
    (l_major, l_minor, l_revision) = ver
    lock_ver.release()


def test_new_version():
    global l_major
    global l_minor
    global l_revision

    global v_major
    global v_minor
    global v_revision

    lock_ver.acquire()

    curr_ver = (v_major, v_minor, v_revision)
    online_ver = (l_major, l_minor, l_revision)

    for i in range(0, 3):
        if online_ver[i] > curr_ver[i]:
            lock_ver.release()
            return True
        elif online_ver[i] < curr_ver[i]:
            lock_ver.release()
            return False

    lock_ver.release()
    return False


def get_new_version():

    global lock_ver

    lock_ver.acquire()
    res = "%d.%d.%d" % (l_major, l_minor, l_revision)
    lock_ver.release()

    return res


def get_home_url():
    return "https://simon-r.github.io/dr14_t.meter"


def test_matplotlib_modules(fun_name):
    try:
        import matplotlib
    except ImportError:
        print_msg(
            "The %s function require the installation of MatPlotLib: https://matplotlib.org" % fun_name)
        return False

    return True

def test_mutagen(fun_name):
    try:
        import mutagen
    except ImportError:
        print_msg(
            "The %s function require the installation of Mutagen: https://mutagen.readthedocs.io" % fun_name)
        return False

    return True

def test_hist_modules():
    try:
        import matplotlib
    except ImportError:
        print_msg(
            "The histogram function require the installation of MatPlotLib: https://matplotlib.org")
        return False

    return True


def test_compress_modules():
    try:
        import scipy
    except:
        print_msg(
            "The compression function require the installation of SciPy: https://scipy.org/")
        return False

    return True
