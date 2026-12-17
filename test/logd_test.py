"""Tests for the Android logd binary log reader (logcatcolor/logd.py)."""
import io
import struct
import sys
import tempfile
import os
import unittest

this_dir = os.path.dirname(os.path.abspath(__file__))
top_dir = os.path.dirname(this_dir)
sys.path.insert(0, top_dir)

from logcatcolor.logd import HEADER_STRUCT, split_msg, parse_logd_records, LogdEntry


def mkentry(pid, tid, sec, nsec, priority, tag, message):
    """Build a single binary ``logger_entry`` record as bytes."""
    msg = priority.encode("utf-8") + tag.encode("utf-8") + b"\x00" + message.encode("utf-8")
    length = HEADER_STRUCT.size + len(msg)
    return HEADER_STRUCT.pack(length, 0, pid, tid, sec, nsec) + msg


class LogdEntryTest(unittest.TestCase):
    def test_basic_fields(self):
        entry = LogdEntry(123, 456, 1700000000, 250_000_000, "I", "MyTag", "hello world")
        self.assertEqual(entry.pid, 123)
        self.assertEqual(entry.tid, 456)
        self.assertEqual(entry.priority, "I")
        self.assertEqual(entry.tag, "MyTag")
        self.assertEqual(entry.message, "hello world")
        self.assertAlmostEqual(entry.timestamp, 1700000000.25, places=6)

    def test_data_dict(self):
        entry = LogdEntry(123, 123, 1700000000, 0, "W", "Tag", "boom")
        data = entry.data
        self.assertEqual(data["priority"], "W")
        self.assertEqual(data["tag"], "Tag")
        self.assertEqual(data["pid"], "123")
        self.assertEqual(data["tid"], "123")
        self.assertEqual(data["message"], "boom")
        self.assertEqual(data["line"], "W/Tag(123): boom")


class SplitMsgTest(unittest.TestCase):
    def test_full_record(self):
        priority, tag, message = split_msg(b"IMyTag\0hello world")
        self.assertEqual(priority, "I")
        self.assertEqual(tag, "MyTag")
        self.assertEqual(message, "hello world")

    def test_empty(self):
        self.assertEqual(split_msg(b""), ("I", "", ""))

    def test_unknown_priority_defaults_to_info(self):
        priority, tag, message = split_msg(b"\x01Tag\0msg")
        self.assertEqual(priority, "I")

    def test_no_tag(self):
        priority, tag, message = split_msg(b"I\0just a message")
        self.assertEqual(priority, "I")
        self.assertEqual(tag, "")
        self.assertEqual(message, "just a message")

    def test_leading_newline_stripped(self):
        priority, tag, message = split_msg(b"I" + b"Tag" + b"\0" + b"\nleading newline")
        self.assertEqual(priority, "I")
        self.assertEqual(tag, "Tag")
        self.assertEqual(message, "leading newline")


class ParseRecordsTest(unittest.TestCase):
    def test_multiple_records(self):
        data = b"".join([
            mkentry(123, 123, 1700000000, 0, "I", "Tag", "hello main"),
            mkentry(234, 234, 1700000001, 500_000_000, "W", "Tag2", "warning here"),
            mkentry(567, 567, 1700000002, 0, "E", "Tag3", "error occurred"),
        ])
        entries = list(parse_logd_records(data))
        self.assertEqual(len(entries), 3)
        self.assertEqual(entries[0].priority, "I")
        self.assertEqual(entries[0].tag, "Tag")
        self.assertEqual(entries[0].message, "hello main")
        self.assertEqual(entries[1].priority, "W")
        self.assertEqual(entries[1].tag, "Tag2")
        self.assertEqual(entries[2].priority, "E")
        self.assertEqual(entries[2].tag, "Tag3")

    def test_ignores_trailing_partial_record(self):
        complete = mkentry(1, 1, 1700000000, 0, "I", "T", "ok")
        partial = b"\x00\x00\x00\x00"  # incomplete header
        entries = list(parse_logd_records(complete + partial))
        self.assertEqual(len(entries), 1)

    def test_empty_input(self):
        self.assertEqual(list(parse_logd_records(b"")), [])


class LogdReaderTest(unittest.TestCase):
    def _run_reader(self, data, layout=None):
        out = io.StringIO()
        from logcatcolor.reader import LogcatProcessor, LogdReader
        from logcatcolor.config import LogcatColorConfig

        class Options:
            config = None
            wrap = None
            stay_connected = None

        config = LogcatColorConfig(Options())
        processor = LogcatProcessor(config, layout=layout, writer=out, width=2000)
        reader = LogdReader(io.BytesIO(data), processor)
        reader.loop()
        return out.getvalue()

    def test_binary_reader_output(self):
        data = b"".join([
            mkentry(123, 123, 1700000000, 0, "I", "Tag", "hello main"),
            mkentry(234, 234, 1700000001, 0, "W", "Tag2", "warning here"),
        ])
        output = self._run_reader(data, layout="raw")
        lines = [l for l in output.splitlines() if l]
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[0], "I/Tag(123): hello main")
        self.assertEqual(lines[1], "W/Tag2(234): warning here")
