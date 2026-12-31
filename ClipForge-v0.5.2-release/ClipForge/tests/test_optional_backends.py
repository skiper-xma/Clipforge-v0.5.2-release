import unittest
from unittest.mock import patch

from clipforge import semantic, reframing


class OptionalBackendTests(unittest.TestCase):
    def test_semantic_backend_gracefully_falls_back_when_unconfigured(self):
        self.assertIsNone(semantic.semantic_similarity("topic", "text"))

    def test_semantic_backend_missing_dependency_returns_none(self):
        with patch.object(semantic, "SentenceTransformer", None):
            self.assertFalse(semantic.semantic_backend_available())
            self.assertIsNone(semantic.semantic_similarity("topic", "text", model_name="unused"))


    def test_semantic_model_loading_is_local_only(self):
        class FakeModel:
            def encode(self, _texts, normalize_embeddings=True):
                return [[1.0, 0.0], [0.8, 0.2]]
        semantic._load_model.cache_clear()
        with patch.object(semantic, "SentenceTransformer", return_value=FakeModel()) as constructor:
            value = semantic.semantic_similarity("topic", "text", model_name="local-model")
        constructor.assert_called_once_with("local-model", local_files_only=True)
        self.assertIsNotNone(value)
        semantic._load_model.cache_clear()

    def test_face_detection_missing_opencv_returns_none(self):
        with patch.object(reframing, "cv2", None):
            self.assertIsNone(reframing.face_center("does-not-exist.png"))


if __name__ == "__main__":
    unittest.main()
