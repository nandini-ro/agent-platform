"""The capture endpoint: a stand-in model that logs and echoes what it gets."""

import json
import logging

import pytest

from app.config.settings import get_settings

TOKEN = "capture-test-token"
URL = "/capture/v1/chat/completions"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
BODY = {
    "model": "capture",
    "messages": [
        {"role": "system", "content": "You are a travel assistant."},
        {"role": "user", "content": "My card is [MASKED]. Book Paris."},
    ],
}


@pytest.fixture
def capture_on(monkeypatch):
    monkeypatch.setattr(get_settings(), "capture_token", TOKEN)


def test_it_does_not_exist_without_a_token(client):
    assert client.post(URL, json=BODY, headers=AUTH).status_code == 404


def test_it_refuses_a_wrong_token(client, capture_on):
    response = client.post(URL, json=BODY, headers={"Authorization": "Bearer nope"})
    assert response.status_code == 401


def test_it_logs_and_echoes_what_it_received(client, capture_on, caplog):
    with caplog.at_level(logging.INFO, logger="app.api.capture"):
        response = client.post(URL, json=BODY, headers=AUTH)

    assert response.status_code == 200
    reply = response.json()["choices"][0]["message"]
    assert reply["role"] == "assistant"
    assert "[system] You are a travel assistant." in reply["content"]
    assert "[user] My card is [MASKED]. Book Paris." in reply["content"]
    assert "model received" in caplog.text
    assert "[user] My card is [MASKED]. Book Paris." in caplog.text


def test_it_streams_when_asked(client, capture_on):
    response = client.post(URL, json={**BODY, "stream": True}, headers=AUTH)
    assert response.status_code == 200
    events = [l[6:] for l in response.text.splitlines() if l.startswith("data: ")]
    assert events[-1] == "[DONE]"
    first = json.loads(events[0])["choices"][0]["delta"]["content"]
    assert "[system] You are a travel assistant." in first


def test_a_capture_with_no_matching_call_is_still_logged(client, capture_on):
    client.delete("/api/model-calls")
    client.post(URL, json=BODY, headers=AUTH)
    [call] = client.get("/api/model-calls").json()
    assert call["sent_messages"] is None
    assert call["received_messages"][1]["content"] == "My card is [MASKED]. Book Paris."
