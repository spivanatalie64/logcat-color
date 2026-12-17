"""
logcat-color — Linux port

Android logd binary log reader.

Parses the ``logger_entry`` binary format used by Android's logd daemon
(/dev/log/*, /dev/socket/logd, and the binary logcat stream adb produces).

struct logger_entry {
    uint32_t len;     // total length of this record, including this header
    uint32_t __pad;   // reserved
    uint32_t pid;     // calling process id
    uint32_t tid;     // calling thread id
    uint32_t sec;     // seconds since the epoch
    uint32_t nsec;    // nanoseconds
    char msg[];       // variable message payload
}

The ``msg`` payload begins with a single priority character
(V/D/I/W/E/F/S/A), immediately followed by a NUL-terminated tag, then the
message content. Everything after the tag NUL is the message.
"""
import struct
from datetime import datetime, timezone

# len, __pad, pid, tid, sec, nsec — all little-endian uint32
HEADER_STRUCT = struct.Struct("<IIIIII")
HEADER_SIZE = HEADER_STRUCT.size  # 24 bytes

# One-char priority -> display priority. 'A' (assert) maps to 'F'-like.
PRIORITY_CHARS = set("VDIWEFSA")


class LogdEntry(object):
    """A single parsed binary log record."""

    def __init__(self, pid, tid, sec, nsec, priority, tag, message):
        self.pid = pid
        self.tid = tid
        self.sec = sec
        self.nsec = nsec
        self.priority = priority
        self.tag = tag
        self.message = message

    @property
    def timestamp(self):
        """seconds + nanoseconds since epoch as a float."""
        return self.sec + (self.nsec / 1e9)

    @property
    def data(self):
        """Structured log data compatible with the layout/column pipeline."""
        dt = datetime.fromtimestamp(self.timestamp, tz=timezone.utc)
        return {
            "priority": self.priority,
            "tag": self.tag or "",
            "pid": str(self.pid),
            "tid": str(self.tid),
            "date": dt.strftime("%m-%d"),
            "time": dt.strftime("%H:%M:%S.%f")[:-3],
            "message": self.message,
            "line": "%s/%s(%s): %s" % (self.priority, self.tag, self.pid, self.message),
        }


def split_msg(msg):
    """Split a binary msg payload into (priority, tag, message)."""
    if not msg:
        return "I", "", ""
    priority_byte = msg[0:1]
    try:
        priority_char = priority_byte.decode("ascii")
    except UnicodeDecodeError:
        priority_char = "I"
    if priority_char not in PRIORITY_CHARS:
        priority_char = "I"

    rest = msg[1:]
    # tag is NUL-terminated
    nul = rest.find(b"\x00")
    if nul == -1:
        tag = rest.decode("utf-8", "replace")
        message = ""
    else:
        tag = rest[:nul].decode("utf-8", "replace")
        message = rest[nul + 1:].decode("utf-8", "replace")

    # strip a leading newline that some logd builds insert before the message
    if message.startswith("\n"):
        message = message[1:]

    return priority_char, tag, message


def parse_logd_records(data):
    """Yield :class:`LogdEntry` from a bytes buffer containing binary log records.

    Records are concatenated back-to-back; each record's ``len`` field gives
    its total size. Trailing bytes that do not form a complete record are
    ignored (they may be a partial read).
    """
    offset = 0
    total = len(data)
    while offset + HEADER_SIZE <= total:
        (length, _pad, pid, tid, sec, nsec) = HEADER_STRUCT.unpack_from(data, offset)
        if length < HEADER_SIZE or offset + length > total:
            # Malformed or truncated record — stop here.
            break
        msg = data[offset + HEADER_SIZE:offset + length]
        priority, tag, message = split_msg(msg)
        yield LogdEntry(pid, tid, sec, nsec, priority, tag, message)
        offset += length
