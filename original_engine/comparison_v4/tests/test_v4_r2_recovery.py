import ctypes
import multiprocessing as mp
import os
import tempfile
import unittest
from pathlib import Path

from scripts import v4_pipeline as pipeline


def _spawn_exit_without_result(connection):
    connection.close()
    os._exit(23)


class V4R2RecoveryTests(unittest.TestCase):
    def test_spawn_worker_eof_records_exit_code_instead_of_losing_cause(self):
        context = mp.get_context("spawn")
        receiver, sender = context.Pipe(duplex=False)
        child = context.Process(target=_spawn_exit_without_result, args=(sender,))
        child.start()
        sender.close()
        child.join(timeout=15)
        if child.is_alive():
            child.terminate()
            child.join(timeout=5)
            self.fail("spawn regression worker exceeded bounded test timeout")
        try:
            message, diagnostic = pipeline._read_worker_message(receiver)
        finally:
            receiver.close()
        self.assertIsNone(message)
        self.assertIsNotNone(diagnostic)
        self.assertIn(diagnostic["exception"], {"BrokenPipeError", "EOFError", "OSError"})
        self.assertEqual(child.exitcode, 23)

    @unittest.skipUnless(os.name == "nt", "Windows file-sharing semantics required")
    def test_checkpoint_replace_recovers_after_bounded_windows_handle_lock(self):
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32,
                                         ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32,
                                         ctypes.c_void_p]
        kernel32.CreateFileW.restype = ctypes.c_void_p
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        kernel32.CloseHandle.restype = ctypes.c_int
        invalid_handle = ctypes.c_void_p(-1).value
        generic_read, share_read, open_existing, normal = 0x80000000, 0x00000001, 3, 0x00000080

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            destination = root / "CHECKPOINT.json"
            source = root / "CHECKPOINT.json.pending"
            destination.write_text('{"state":"old"}\n', encoding="utf-8")
            source.write_text('{"state":"new"}\n', encoding="utf-8")
            handle = kernel32.CreateFileW(str(destination), generic_read, share_read, None,
                                          open_existing, normal, None)
            self.assertNotEqual(handle, invalid_handle, f"CreateFileW failed: {ctypes.get_last_error()}")
            try:
                with self.assertRaises(PermissionError):
                    pipeline._replace_with_bounded_retry(source, destination,
                                                         max_attempts=2, initial_delay_seconds=0)
                self.assertTrue(source.exists())
                self.assertEqual(destination.read_text(encoding="utf-8"), '{"state":"old"}\n')
            finally:
                self.assertTrue(kernel32.CloseHandle(handle))

            attempts = pipeline._replace_with_bounded_retry(source, destination)
            self.assertEqual(attempts, 1)
            self.assertFalse(source.exists())
            self.assertEqual(destination.read_text(encoding="utf-8"), '{"state":"new"}\n')


if __name__ == "__main__":
    unittest.main()
