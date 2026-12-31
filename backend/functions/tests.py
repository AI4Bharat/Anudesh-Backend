from unittest.mock import patch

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
