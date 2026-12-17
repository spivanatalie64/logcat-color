"""
logcat-color

Copyright 2012, Marshall Culpepper
Licensed under the Apache License, Version 2.0

Logcat I/O stream readers and helpers.

This module is synchronous (blocking) — the original asyncore/asynchat
based implementation does not run on Python 3.12+, where those modules
were removed. A blocking reader is a better fit for a tail-style log
tool anyway.
"""
import os
import sys
import traceback

from logcatcolor.format import Format, detect_format
from logcatcolor.layout import Layout
from logcatcolor.logd import HEADER_SIZE, HEADER_STRUCT, split_msg, LogdEntry


class LogcatProcessor(object):
    """Shared formatting pipeline used by both text and binary readers."""

    DETECT_COUNT = 3

    def __init__(self, config, profile=None, format=None, layout=None,
                 writer=None, width=80):
        self.config = config
        self.profile = profile
        self.width = width
        self.writer = writer or sys.stdout

        self.format = None
        if format is not None:
            FormatType = Format.TYPES[format]
            self.format = FormatType()

        self.layout = None
        if layout is not None:
            LayoutType = Layout.TYPES[layout]
            self.layout = LayoutType(config, profile, width)

        self.detect_lines = []

    def _ensure_layout(self, format_name):
        if self.layout is None:
            self.layout = Layout.TYPES[format_name](self.config, self.profile,
                self.width)

    def process_text_line(self, line):
        line = line.strip()
        if not line:
            return

        if self.format is None:
            if not self._detect_format(line):
                return

        self.layout_line(line)

    def _detect_format(self, line):
        if len(self.detect_lines) < self.DETECT_COUNT:
            self.detect_lines.append(line)
            return False

        format_name = detect_format(self.detect_lines) or "brief"
        FormatType = Format.TYPES[format_name]
        self.format = FormatType()
        self._ensure_layout(format_name)

        for pending in self.detect_lines:
            self.layout_line(pending)

        self.detect_lines = []
        return True

    def layout_line(self, line):
        if Format.MARKER_REGEX.match(line):
            result = self.layout.layout_marker(line)
            if result:
                self.writer.write(result)
                self.writer.write("\n")
            return

        try:
            if not self.format.match(line) or not self.format.include(self.profile):
                return

            result = self.layout.layout_data(self.format.data)
            if not result:
                return

            self.writer.write(result + "\n")
        finally:
            self.format.data.clear()

    def process_logd_entry(self, entry):
        """Format a parsed :class:`logcatcolor.logd.LogdEntry`."""
        data = entry.data
        if self.profile and not self.profile.include(data):
            return
        if self.layout is None:
            self._ensure_layout("brief")
        result = self.layout.layout_data(data)
        if not result:
            return
        self.writer.write(result + "\n")


class BaseReader(object):
    def __init__(self, stream, processor):
        self.stream = stream
        self.processor = processor

    def loop(self):
        raise NotImplementedError


class TextReader(BaseReader):
    """Read newline-terminated text lines (adb logcat output, piped files)."""

    def loop(self):
        for raw in self.stream:
            try:
                line = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw
            except AttributeError:
                line = raw
            self.processor.process_text_line(line)


class LogdReader(BaseReader):
    """Read binary ``logger_entry`` records from a binary stream.

    Records are concatenated back-to-back. We buffer reads and parse out
    complete records as they become available.
    """

    def __init__(self, stream, processor, chunk_size=65536):
        super(LogdReader, self).__init__(stream, processor)
        self.chunk_size = chunk_size
        self.buffer = b""

    def loop(self):
        while True:
            chunk = self.stream.read(self.chunk_size)
            if not chunk:
                break
            self.buffer += chunk
            # consume complete records, keep any trailing partial bytes
            consumed = self._drain_buffer()
            self.buffer = self.buffer[consumed:]

    def _drain_buffer(self):
        consumed = 0
        while True:
            record, used = self._next_record(self.buffer[consumed:])
            if record is None:
                break
            self.processor.process_logd_entry(record)
            consumed += used
        return consumed

    def _next_record(self, data):
        """Return (LogdEntry, bytes_consumed) or (None, 0) if incomplete."""
        if len(data) < HEADER_STRUCT.size:
            return None, 0

        (length, _pad, pid, tid, sec, nsec) = HEADER_STRUCT.unpack_from(data, 0)
        if length < HEADER_STRUCT.size or len(data) < length:
            return None, 0

        msg = data[HEADER_STRUCT.size:length]
        priority, tag, message = split_msg(msg)
        entry = LogdEntry(pid, tid, sec, nsec, priority, tag, message)
        return entry, length
