import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import app as chatbot
import web_search
from knowledge import KnowledgeStore, split_into_chunks
from web_search import _search_query


class KnowledgeStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp_directory = tempfile.TemporaryDirectory()
        self.store = KnowledgeStore(Path(self.temp_directory.name) / "knowledge.sqlite3")

    def tearDown(self):
        self.temp_directory.cleanup()

    def test_chunks_overlap_and_retrieve_by_owner(self):
        text = " ".join(f"word{index}" for index in range(300))
        chunks = split_into_chunks(text)
        self.assertGreater(len(chunks), 1)
        self.assertIn("word180", chunks[0])
        self.assertIn("word180", chunks[1])

        self.store.add_document("owner-a", "project-notes.txt", "The project retention policy lasts twelve months.")
        self.store.add_document("owner-b", "private.txt", "The project retention policy lasts twelve months.")

        matches = self.store.retrieve("owner-a", "project retention policy", "document")
        self.assertEqual(len(matches), 1)
        self.assertIn("twelve months", matches[0]["content"])
        self.assertEqual(self.store.retrieve("owner-b", "project retention policy", "document")[0]["title"], "private.txt")
        self.assertEqual(self.store.retrieve("owner-a", "volcano geology", "document"), [])

    def test_replaces_web_results_and_deletes_only_owned_documents(self):
        document_id = self.store.add_document("owner-a", "notes.md", "A source about the release schedule.")
        self.store.replace_web_results("owner-a", [{
            "title": "Release guide",
            "url": "https://example.com/release",
            "content": "The release schedule starts in October.",
        }])
        self.assertEqual(len(self.store.retrieve("owner-a", "release schedule", "web")), 1)

        self.store.replace_web_results("owner-a", [{
            "title": "Updated guide",
            "url": "https://example.com/updated",
            "content": "The updated schedule starts in November.",
        }])
        updated = self.store.retrieve("owner-a", "release schedule", "web")
        self.assertEqual(len(updated), 1)
        self.assertEqual(updated[0]["title"], "Updated guide")
        self.assertFalse(self.store.delete_document("owner-b", document_id))
        self.assertTrue(self.store.delete_document("owner-a", document_id))
        self.assertEqual(self.store.list_documents("owner-a"), [])


class WebQueryTests(unittest.TestCase):
    def test_long_questions_are_reduced_to_searchable_keywords(self):
        query = (
            "What is retrieval-augmented generation (RAG), how does it work, "
            "and how does it help reduce hallucinations? Give a detailed "
            "explanation with current sources."
        )
        self.assertEqual(
            _search_query(query),
            "retrieval augmented generation RAG work reduce hallucinations sources",
        )
        self.assertEqual(_search_query("Who is Narendra Modi?"), "Narendra Modi")

    def test_institute_appearance_followup_uses_the_named_institute(self):
        self.assertEqual(
            _search_query(
                "How does that institute look?",
                "Who is the principal at Rajeev Institute of Technology Hassan? "
                "Why? Who is the HOD of CSE at that institute?",
            ),
            "Rajeev Institute Technology Hassan campus facilities photos reviews",
        )
        self.assertEqual(
            _search_query(
                "Show me photos of that institute",
                "Rajeev Institute of Technology Hassan",
            ),
            "Rajeev Institute Technology Hassan campus facilities photos reviews",
        )

    def test_web_search_uses_image_page_sources_when_text_search_fails(self):
        searcher = Mock()
        searcher.text.side_effect = [
            web_search.DDGSException("No results found."),
            web_search.DDGSException("No results found."),
        ]
        searcher.images.return_value = [{
            "url": "https://example.com/campus",
            "title": "Rajeev Institute campus",
        }]

        with (
            patch("web_search.DDGS") as ddgs,
            patch(
                "web_search._fetch_article",
                return_value=("Rajeev Institute campus", "The campus has engineering labs."),
            ),
        ):
            ddgs.return_value.__enter__.return_value = searcher
            results = web_search.search_web("Rajeev Institute campus facilities")

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["url"], "https://example.com/campus")
        self.assertEqual(results[0]["content"], "The campus has engineering labs.")
        searcher.images.assert_called_once()


class ChatRouteTests(unittest.TestCase):
    def setUp(self):
        self.temp_directory = tempfile.TemporaryDirectory()
        self.previous_store = chatbot.knowledge
        self.previous_client = chatbot.client
        chatbot.knowledge = KnowledgeStore(Path(self.temp_directory.name) / "knowledge.sqlite3")
        chatbot.client = Mock()
        chatbot.client.chat.completions.create.return_value.choices = [
            Mock(message=Mock(content="The project lasts one year. [1] [2]"))
        ]
        chatbot.app.config["TESTING"] = True
        self.browser = chatbot.app.test_client()

    def tearDown(self):
        chatbot.knowledge = self.previous_store
        chatbot.client = self.previous_client
        self.temp_directory.cleanup()

    def test_session_secret_persists_when_not_configured(self):
        with patch.dict(os.environ, {"FLASK_SECRET_KEY": ""}), patch.object(
            chatbot.app,
            "instance_path",
            self.temp_directory.name,
        ):
            first_key = chatbot._load_secret_key()
            second_key = chatbot._load_secret_key()

        self.assertEqual(first_key, second_key)
        self.assertEqual(len(first_key), 64)

    def test_upload_validation_does_not_partially_add_files(self):
        response = self.browser.post(
            "/upload",
            data={"files": [
                (io.BytesIO(b"Valid notes."), "valid.txt"),
                (io.BytesIO(b"Unsupported content."), "invalid.exe"),
            ]},
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.browser.get("/sources").get_json()["sources"], [])

    def test_upload_and_rag_answer_include_document_and_web_sources(self):
        upload = self.browser.post(
            "/upload",
            data={"files": (io.BytesIO(b"Project retention is twelve months."), "policy.txt")},
            content_type="multipart/form-data",
        )
        self.assertEqual(upload.status_code, 200)

        with self.browser.session_transaction() as browser_session:
            owner = browser_session["knowledge_owner"]
        chatbot.knowledge.add_document(owner, "timeline.md", "The project timeline lasts twelve months.")

        with patch.object(chatbot, "search_web", return_value=[{
            "title": "Project timeline",
            "url": "https://example.com/timeline",
            "content": "The project timeline is twelve months long.",
        }]):
            response = self.browser.post("/chat", json={
                "messages": [{"role": "user", "content": "How long is the project timeline and retention policy?"}],
                "web_search": True,
            })

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["reply"], "The project lasts one year. [1] [2]")
        self.assertEqual({source["kind"] for source in payload["sources"]}, {"document", "web"})
        sent_messages = chatbot.client.chat.completions.create.call_args.kwargs["messages"]
        retrieval_prompt = sent_messages[1]["content"]
        self.assertIn("Project retention is twelve months", retrieval_prompt)
        self.assertIn("The project timeline is twelve months long", retrieval_prompt)

    def test_followup_chat_retrieves_sources_for_the_institute_not_the_previous_topic(self):
        history = [
            {"role": "user", "content": "Who is the principal at Rajeev Institute of Technology Hassan?"},
            {"role": "assistant", "content": "I could not verify that person's name."},
            {"role": "user", "content": "Why?"},
            {"role": "assistant", "content": "I could not find an official source."},
            {"role": "user", "content": "Who is the HOD of CSE at that institute?"},
            {"role": "assistant", "content": "I could not verify the HOD."},
            {"role": "user", "content": "How does that institute look?"},
        ]
        with (
            patch.object(chatbot, "search_web", return_value=[{
                "title": "Rajeev Institute campus and facilities",
                "url": "https://example.com/rajeev-campus",
                "content": "Rajeev Institute of Technology in Hassan has campus facilities and engineering laboratories.",
            }]) as search,
            patch.object(chatbot, "search_images", return_value=[{
                "title": "Rajeev Institute campus",
                "image_url": "https://images.example.com/rajeev.jpg",
                "thumbnail_url": "https://images.example.com/rajeev-thumb.jpg",
                "source_url": "https://example.com/rajeev-campus",
                "source": "example.com",
            }]) as image_search,
        ):
            response = self.browser.post("/chat", json={
                "messages": history,
                "web_search": True,
            })

        self.assertEqual(response.status_code, 200)
        search.assert_called_once_with(
            "How does that institute look?",
            context=(
                "Who is the principal at Rajeev Institute of Technology Hassan? "
                "Why? Who is the HOD of CSE at that institute?"
            ),
        )
        image_search.assert_called_once_with(
            "How does that institute look?",
            context=(
                "Who is the principal at Rajeev Institute of Technology Hassan? "
                "Why? Who is the HOD of CSE at that institute?"
            ),
        )
        payload = response.get_json()
        self.assertEqual(payload["sources"][0]["title"], "Rajeev Institute campus and facilities")
        self.assertEqual(payload["images"][0]["title"], "Rajeev Institute campus")
        self.assertNotIn("No relevant web sources", " ".join(payload["warnings"]))
        retrieval_prompt = chatbot.client.chat.completions.create.call_args.kwargs["messages"][1]["content"]
        self.assertIn("campus facilities and engineering laboratories", retrieval_prompt)
        self.assertIn("matching sourced photos are available there", retrieval_prompt)
        self.assertIn("do not say photos are unavailable", retrieval_prompt)
        self.assertIn("Do not claim to have visually inspected them", retrieval_prompt)


if __name__ == "__main__":
    unittest.main()
