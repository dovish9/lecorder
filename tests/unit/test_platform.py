"""Host contracts run on every OS without invoking another OS's tools."""
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, Mock

from web.backend.atomic import write_text
from web.backend.config import _read_env
from web.backend.files import clear_hidden_flag, safe_name
from web.backend.platforms import MacHost, WindowsHost, PosixHost, select_host
from web.backend.ocr import NativeOCR
from web.backend.processes import CancellationToken
from web.backend.ai_settings import Credentials


class PlatformTests(unittest.TestCase):
    def test_windows_lock_uses_first_byte_without_growing_existing_file(self):
        locking = Mock()
        api = SimpleNamespace(LK_NBLCK=1, locking=locking)
        with tempfile.TemporaryDirectory() as tmp, patch.dict(sys.modules, {'msvcrt': api}):
            path = Path(tmp) / 'dataset.lock'
            for _ in range(2):
                with path.open('a+b') as handle:
                    WindowsHost().lock_file(handle)
                    self.assertEqual(handle.tell(), 0)
                    locking.assert_called_with(handle.fileno(), api.LK_NBLCK, 1)
                self.assertEqual(path.read_bytes(), b'0')

    def test_selection_and_capabilities_are_explicit(self):
        for system, host, name in [('darwin', MacHost, 'macos'), ('win32', WindowsHost, 'windows'), ('linux', PosixHost, 'linux')]:
            with self.subTest(system=system):
                platform = select_host(system)
                self.assertIsInstance(platform, host)
                self.assertEqual(platform.capabilities()['platform'], name)
        self.assertFalse(WindowsHost().capabilities()['vision_ocr'])

    def test_windows_executable_release_and_spaces(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)/'한글 폴더/bin'
            (folder/'Release').mkdir(parents=True)
            target = folder/'Release/whisper-server.exe'
            target.touch()
            self.assertEqual(WindowsHost().executable(folder, 'whisper-server'), target)
            self.assertEqual(WindowsHost().executable(folder, 'whisper-server.exe'), target)
            direct = folder/'whisper-server.exe'; direct.touch()
            self.assertEqual(WindowsHost().executable(folder, 'whisper-server'), direct)

    def test_reserved_filenames_and_trailing_dots(self):
        for name in ['CON', 'con.txt', 'PRN', 'COM1', 'LPT9']:
            with self.subTest(name=name):
                self.assertTrue(safe_name(name).startswith('_'))
        self.assertEqual(safe_name('강의 기록. '), '강의 기록')
        self.assertEqual(safe_name('Convolution'), 'Convolution')

    def test_environment_preserves_windows_backslashes_and_unicode(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'.env'
            path.write_text('OUTPUT_DIR="C:\\Users\\이름\\My Notes"\n', encoding='utf-8')
            self.assertEqual(_read_env(path)['OUTPUT_DIR'], 'C:\\Users\\이름\\My Notes')

    def test_atomic_replace_is_repeatable_without_leaking_temporary_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'한글.json'
            for text in ['첫 번째', '두 번째']:
                write_text(path, text)
                self.assertEqual(path.read_text(encoding='utf-8'), text)
            self.assertEqual(list(Path(tmp).iterdir()), [path])

    def test_published_file_clears_only_macos_hidden_flag(self):
        path = Path("published.mp4")
        visible_flags = stat.UF_HIDDEN | 0x20
        with patch.object(Path, "stat", return_value=SimpleNamespace(st_flags=visible_flags)), \
             patch("web.backend.atomic.os.chflags", create=True) as change_flags:
            clear_hidden_flag(path)
        change_flags.assert_called_once_with(path, 0x20)

    @unittest.skipUnless(hasattr(os, "chflags"), "macOS file flags")
    def test_real_hidden_output_rename_and_atomic_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            staged = Path(tmp) / ".stage.mp4"
            staged.write_bytes(b"original audio bytes")
            os.chflags(staged, stat.UF_HIDDEN | stat.UF_NODUMP)
            final = Path(tmp) / "recording.mp4"
            staged.replace(final)
            clear_hidden_flag(final)
            self.assertEqual(final.read_bytes(), b"original audio bytes")
            self.assertFalse(final.stat().st_flags & stat.UF_HIDDEN)
            self.assertTrue(final.stat().st_flags & stat.UF_NODUMP)
            note = Path(tmp) / "recording.md"
            note.write_text("old")
            os.chflags(note, stat.UF_HIDDEN)
            write_text(note, "approved transcript")
            self.assertFalse(note.stat().st_flags & stat.UF_HIDDEN)
            self.assertEqual(note.read_text(), "approved transcript")

    def test_reveal_uses_argv_not_shell(self):
        path = Path('한글 폴더')/'a & b.wav'
        with patch('web.backend.platforms.subprocess.Popen') as launch:
            MacHost().reveal(path)
            self.assertEqual(launch.call_args.args[0], ['/usr/bin/open', '-R', str(path)])
            WindowsHost().reveal(path)
            self.assertEqual(launch.call_args.args[0], ['explorer.exe', '/select,', str(path)])
            self.assertNotIn('shell', launch.call_args.kwargs)

    def test_unsupported_secret_store_and_vision_fail_closed(self):
        with self.assertRaises(RuntimeError):
            Credentials(PosixHost()).set({'provider':'openai','base_url':'https://example.test'}, 'secret')
        with patch('web.backend.ocr.run') as run:
            with self.assertRaisesRegex(ValueError, 'Vision'):
                NativeOCR(WindowsHost(), 'vision').recognize(Path('image.png'), CancellationToken())
            run.assert_not_called()

    def test_native_library_environment_preserves_existing_search_path(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {'PATH':'existing'}):
            env = WindowsHost().library_environment([Path(tmp)])
            self.assertEqual(env['PATH'], tmp + ';existing')
