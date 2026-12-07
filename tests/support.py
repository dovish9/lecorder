from __future__ import annotations

import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from web.backend.config import EnvironmentStore
from web.backend.library.store import LectureStore
from web.backend.platforms import host
from web.backend.routes import create_app
from web.backend.speech.transcription import Options, Result, TranscriptSegment


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class FakeTranscriber:
    def __init__(self) -> None:
        self.calls: list[Options] = []

    def transcribe(self, source, options, incoming=None, progress=None,
                   cancellation=None) -> Result:
        self.calls.append(options)
        return Result(
            "정리된 전사문", segments=(TranscriptSegment(1, 12.0, 18.0, "정리된 전사문"),),
            duration_seconds=18.0,
            conversion_seconds=.1, whisper_primary_seconds=.2, qwen_seconds=.3,
            pipeline_settings={"entropy_thold": "2.8", "no_context": "true"},
            qwen_requests=2, qwen_prompt_tokens=120, qwen_output_tokens=24,
        )


class RecorderCase(unittest.TestCase):
    def setUp(self):
        super().setUp()
        for module in ('recordings.pipeline', 'recordings.review_jobs', 'notes.notes', 'notes.note_study', 'notes.note_intake'):
            availability = patch(f"web.backend.{module}.require_llm", return_value=None)
            self.enterContext(availability)

    def temporary_root(self) -> Path:
        return Path(self.enterContext(tempfile.TemporaryDirectory()))

    def open_store(self, path: Path, environment: EnvironmentStore, *, scope: ExitStack | None = None) -> LectureStore:
        """Close the store with its enclosing directory, even if fixture setup fails."""
        store = LectureStore(path, environment)
        register_cleanup = self.addCleanup if scope is None else scope.callback
        register_cleanup(store.close)
        if not store.courses.list_courses():
            store.courses.create_course('새 강의')
        return store

    def open_app(self, *args, scope: ExitStack | None = None, **kwargs):
        app = create_app(*args, **kwargs)
        register_cleanup = self.addCleanup if scope is None else scope.callback
        register_cleanup(app.extensions['lecorder_services'].close)
        return app

    @staticmethod
    def environment(root: Path) -> tuple[EnvironmentStore, Path]:
        project = root / "lecorder"
        whisper = project / "dependencies/whisper.cpp"
        output = root / "output"
        project.mkdir()
        whisper.mkdir(parents=True)
        output.mkdir()
        (project / "app.py").write_text("", encoding="utf-8")
        (project / "web/backend").mkdir(parents=True)
        (whisper / "build/bin").mkdir(parents=True)
        host.executable(whisper / "build/bin", "whisper-server").write_text("", encoding="utf-8")
        (whisper / "models").mkdir()
        (whisper / "models/ggml-large-v3.bin").write_text("", encoding="utf-8")
        (whisper / "models/ggml-silero-v6.2.0.bin").write_text("", encoding="utf-8")
        environment = EnvironmentStore(root / ".env", project)
        environment.update(project_dir=str(project), output_dir=str(output))
        return environment, output


class AppCase(RecorderCase):
    def setUp(self):
        super().setUp()
        self.root = self.temporary_root()
        environment, self.output = self.environment(self.root)
        self.store = self.open_store(self.root / 'test.db', environment)
        self.app = self.open_app(store=self.store)
        self.services = self.app.extensions['lecorder_services']
        self.client = self.app.test_client()

    def seed_reviewable_recording(self, *, include_audio=True):
        self.audio = self.output / '물리학.wav'
        if include_audio:
            self.audio.write_bytes(b'original audio')
        self.note = self.output / '물리학.md'
        self.note.write_text('분수 $x/y$', encoding='utf-8')
        row = self.store.create_recording('source', self.store.get(), '물리학', 'upload', '.wav', '', 'completed')
        self.store.update_recording(
            row.id, audio_path=str(self.audio) if include_audio else '', note_path=str(self.note),
            transcript_text='분수 $x/y$', segments_json='[{"text":"분수 $x/y$","start":12,"end":15}]',
        )
