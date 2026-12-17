import json
import os

this_dir = os.path.abspath(os.path.dirname(__file__))
top_dir = os.path.dirname(this_dir)
logcat_color = os.path.join(top_dir, "logcat-color")

# Load the logcat-color module so tests can use LogcatColor / MockAdbLogcatColor.
# __name__ is set to something other than "__main__" so the module's
# `if __name__ == "__main__"` guard does not run the loop at import time.
with open(logcat_color) as f:
    _exec_ns = {"__name__": "logcat_color_module", "__file__": logcat_color}
    exec(compile(f.read(), logcat_color, "exec"), _exec_ns)

# Expose the public API on this module so `from common import *` works.
LogcatColor = _exec_ns["LogcatColor"]

filter_results = os.path.join(this_dir, ".filter_results")
mock_adb = os.path.join(this_dir, "mock-adb")

from logcatcolor.reader import TextReader, LogdReader  # noqa: E402


class MockObject(object):
    def __init__(self, **kwargs):
        for key, value in kwargs.items():
            setattr(self, key, value)


class MockAdbLogcatColor(LogcatColor):
    def __init__(self, log, results, args=None, max_wait_count=None):
        LogcatColor.__init__(self, args=args)
        self.log = log
        self.results = results
        self.wait_count = 0
        self.max_wait_count = max_wait_count

    def get_adb_args(self):
        adb_args = LogcatColor.get_adb_args(self)
        adb_args[0:1] = [mock_adb, "--log", self.log, "--results", self.results]
        return adb_args

    # Tests run with non-tty stdin, so LogcatColor.start() would not invoke
    # adb. Always (re)invoke the mocked adb logcat on each iteration instead.
    def start(self):
        self.proc = self.start_logcat()
        if self.binary:
            self.reader = LogdReader(self.input, self.processor)
        else:
            self.reader = TextReader(self.input, self.processor)

    def wait_for_device(self):
        LogcatColor.wait_for_device(self)
        if self.max_wait_count:
            self.wait_count += 1
            if self.wait_count == self.max_wait_count:
                raise KeyboardInterrupt()


def test_filter(fn):
    def wrapped(data):
        result = fn(data)
        save_filter_results(fn.__name__, data, result)
        return result
    return wrapped


def save_filter_results(name, data, result):
    results = read_filter_results()
    if name not in results:
        results[name] = []

    results[name].append({
        "data": data,
        "result": result
    })

    with open(filter_results, "w") as f:
        f.write(json.dumps(results))


def read_filter_results():
    results = {}
    if os.path.exists(filter_results):
        with open(filter_results, "r") as f:
            results = json.loads(f.read())

    return results
