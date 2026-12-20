# Security

This is a technical demo, not production software. The demo sign-in (`RAG_DEMO_SIGN_IN=1`) hands
a token to anyone, and the API listens on `127.0.0.1`: do not expose it to a network. In
production, your identity provider or the gateway in front of the API signs the tokens (see the
README).

To report a vulnerability, use GitHub's private vulnerability reporting on this repository
(Security tab, "Report a vulnerability"). Please do not open a public issue for it.
