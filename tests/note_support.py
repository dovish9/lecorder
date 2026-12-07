import io
import json
from web.backend.notes.notes import NoteLibrary
from tests.support import RecorderCase


class NoteCase(RecorderCase):
    def setUp(self):
        super().setUp()
        self.root = self.temporary_root()
        self.env, self.output = self.environment(self.root)
        self.store = self.open_store(self.root / 'test.db', self.env)
        self.notes = NoteLibrary(self.store, self.root / 'notes', False)
        self.addCleanup(self.notes.close)

    def register(self):
        return self.notes.register(
            self.store.courses.active_course_id(),
            [("slides.pdf", io.BytesIO(b"%PDF-1.7\nfixture"))],
        )


    def ready(self):
        note = self.register()
        page = {
            "number": 1,
            "text": "Electric field and Coulomb force",
            "image": "page-1.png",
            "error": "",
            "analysis": None,
        }
        self.notes._page(note["revision_id"], page)
        self.notes._update(
            note["revision_id"],
            status="ready",
            study_status="completed",
            page_count=1,
            keywords=json.dumps(
                [
                    {
                        "id": "k1",
                        "term": "Coulomb",
                        "pages": [1],
                        "score": 1,
                        "included": True,
                    }
                ]
            ),
        )
        return self.notes.get(note["id"])
