from app.auth_runner import AuthManager


def test_auth_required_event_sent_once_per_transition() -> None:
    transitions: list[tuple[str, str]] = []
    auth = AuthManager()
    auth.set_transition_store(
        lambda state, message: transitions.append((state, message))
    )

    auth.mark_auth_required("Session expired")
    auth.mark_auth_required("Session expired again")
    auth.mark_authenticated("Session authenticated")

    assert transitions == [
        ("auth_required", "Session expired"),
        ("ok", "Session authenticated"),
    ]
