import unittest

from src.ui.shell.safe import guarded


class GuardedTest(unittest.TestCase):
    def test_exception_is_swallowed_and_logged_once(self):
        calls = []

        def boom():
            calls.append(1)
            raise ValueError("bad")

        run = guarded("test", boom)
        self.assertIsNone(run())
        self.assertIsNone(run())
        self.assertEqual(len(calls), 2)

    def test_runtime_error_calls_on_gone(self):
        stopped = []

        def gone():
            raise RuntimeError("Internal C++ object already deleted")

        guarded("test", gone, lambda: stopped.append(True))()
        self.assertEqual(stopped, [True])

    def test_result_passes_through(self):
        self.assertEqual(guarded("test", lambda x: x + 1)(1), 2)


if __name__ == "__main__":
    unittest.main()
