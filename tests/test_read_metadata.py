import unittest

from dr14tmeter.read_metadata import RetirveMetadata, UnreadableAudioFileException


def read_stream_info(line):
    track = {'file_name': 'x'}
    RetirveMetadata()._RetirveMetadata__read_stream_info(line, track)
    return track


class StreamInfoTests(unittest.TestCase):
    def test_common_stream_lines(self):
        t = read_stream_info("  Stream #0:0: Audio: flac, 44100 Hz, stereo, s16")
        self.assertEqual((t['codec'], t['sampling_rate'], t['channel'], t['bit']),
                         ("flac", "44100", "stereo", "16"))

        t = read_stream_info("  Stream #0:0(und): Audio: alac (alac / 0x63616C61), "
                             "44100 Hz, 2 channels, s16p (24 bit), 634 kb/s")
        self.assertEqual((t['codec'], t['sampling_rate'], t['bit']),
                         ("alac", "44100", "24"))

    def test_missing_sample_format_defaults_to_16_bit(self):
        t = read_stream_info("  Stream #0:0: Audio: mp3, 44100 Hz, stereo")
        self.assertEqual(t['bit'], "16")

    def test_damaged_stream_line_is_unreadable(self):
        # ffprobe output of a damaged mp3 ("Header missing"): no sample rate
        with self.assertRaises(UnreadableAudioFileException):
            read_stream_info("  Stream #0:0: Audio: mp3 (mp3float), 0 channels, fltp")

    def test_no_audio_stream_is_unreadable(self):
        with self.assertRaises(UnreadableAudioFileException):
            read_stream_info("  Stream #0:0: Video: mjpeg, yuvj420p, 500x500")


if __name__ == '__main__':
    unittest.main()
