# Security

EduMAS v0.1.0 is a **research preview** for local use with synthetic learners. It has no real authentication (the demo identity is a server-issued token), binds to `127.0.0.1` and **must not be exposed to a network**. See "Known limitations" in the [README](README.md).

**Reporting a problem.** Please use GitHub's private vulnerability reporting (the repository's **Security** tab, "Report a vulnerability") for anything that could expose learner data or let one learner reach another's records. If that option is not available, open an issue that says a security problem exists, without exploit details, and the maintainer will arrange a private channel.

**Supported versions.** Only the latest release and `main`.

**Out of scope.** The absence of authentication, authorisation and rate limiting in the demo is documented, not a vulnerability. Findings about a deployment that exposes the demo to the internet are out of scope.
