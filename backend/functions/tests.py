from unittest.mock import MagicMock, patch

from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import AccessToken

from users.models import User


class ChatOutputAuthTests(APITestCase):
    url = "/functions/chat_output"
    payload = {"message": "hello", "history": [], "model": "test-model"}

    def setUp(self):
        self.user = User.objects.create(
            username="chatuser",
            email="chatuser@example.com",
            password="unused",
            invited_by=None,
        )
        patcher = patch("functions.views.get_model_output", return_value="hi")
        self.get_model_output = patcher.start()
        self.addCleanup(patcher.stop)

    def test_anonymous_request_is_rejected_without_calling_the_model(self):
        response = self.client.post(self.url, self.payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.get_model_output.assert_not_called()

    def test_invalid_token_is_rejected_without_calling_the_model(self):
        self.client.credentials(HTTP_AUTHORIZATION="JWT not-a-real-token")
        response = self.client.post(self.url, self.payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.get_model_output.assert_not_called()

    def test_authenticated_request_reaches_the_model(self):
        token = AccessToken.for_user(self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f"JWT {token}")
        response = self.client.post(self.url, self.payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data, {"message": "hi", "model": "test-model"})
        self.get_model_output.assert_called_once()


class ChatLogAuthTests(APITestCase):
    url = "/functions/chat_log"
    payload = {
        "interaction_json": {"prompt": "hello", "output": "hi"},
        "user_data": {},
        "session_id": "test-session",
    }

    def setUp(self):
        self.user = User.objects.create(
            username="chatloguser",
            email="chatloguser@example.com",
            password="unused",
            invited_by=None,
        )
        conn_patcher = patch(
            "functions.views.test_container_connection", return_value=True
        )
        self.test_container_connection = conn_patcher.start()
        self.addCleanup(conn_patcher.stop)

        blob_patcher = patch("functions.views.BlobServiceClient")
        self.blob_service_client_cls = blob_patcher.start()
        self.addCleanup(blob_patcher.stop)

    def test_anonymous_request_is_rejected_without_touching_storage(self):
        response = self.client.post(self.url, self.payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.test_container_connection.assert_not_called()
        self.blob_service_client_cls.from_connection_string.assert_not_called()

    def test_invalid_token_is_rejected_without_touching_storage(self):
        self.client.credentials(HTTP_AUTHORIZATION="JWT not-a-real-token")
        response = self.client.post(self.url, self.payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.test_container_connection.assert_not_called()
        self.blob_service_client_cls.from_connection_string.assert_not_called()

    def test_authenticated_request_stores_log(self):
        blob_client = MagicMock()
        blob_client.exists.return_value = False
        service_client = MagicMock()
        service_client.get_blob_client.return_value = blob_client
        service_client.get_container_client.return_value.get_blob_client.return_value = (
            blob_client
        )
        self.blob_service_client_cls.from_connection_string.return_value = (
            service_client
        )

        token = AccessToken.for_user(self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f"JWT {token}")
        response = self.client.post(self.url, self.payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data, {"message": "Data stored successfully"})
        blob_client.create_append_blob.assert_called_once()
        self.assertEqual(blob_client.append_block.call_count, 2)


class UploadChatImageAuthTests(APITestCase):
    url = "/functions/upload_chat_image"

    def setUp(self):
        self.user = User.objects.create(
            username="uploaduser",
            email="uploaduser@example.com",
            password="unused",
            invited_by=None,
        )
        blob_patcher = patch("functions.views.BlobServiceClient")
        self.blob_service_client_cls = blob_patcher.start()
        self.addCleanup(blob_patcher.stop)

    def _image_file(self):
        return SimpleUploadedFile("test.png", b"fake-png-bytes", content_type="image/png")

    def test_anonymous_request_is_rejected_without_uploading(self):
        response = self.client.post(
            self.url, {"image": self._image_file()}, format="multipart"
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.blob_service_client_cls.assert_not_called()

    def test_invalid_token_is_rejected_without_uploading(self):
        self.client.credentials(HTTP_AUTHORIZATION="JWT not-a-real-token")
        response = self.client.post(
            self.url, {"image": self._image_file()}, format="multipart"
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.blob_service_client_cls.assert_not_called()

    def test_authenticated_request_uploads_image(self):
        blob_client = MagicMock()
        blob_client.url = "https://example.blob.core.windows.net/chat/test.png"
        self.blob_service_client_cls.return_value.get_blob_client.return_value = (
            blob_client
        )

        token = AccessToken.for_user(self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f"JWT {token}")
        response = self.client.post(
            self.url, {"image": self._image_file()}, format="multipart"
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data, {"image_url": blob_client.url})
        blob_client.upload_blob.assert_called_once()

    def test_authenticated_request_without_image_returns_400(self):
        token = AccessToken.for_user(self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f"JWT {token}")
        response = self.client.post(self.url, {}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data, {"error": "No image file provided"})
        self.blob_service_client_cls.assert_not_called()
