# Security Policy

## Supported Versions

AgentBenchKit is currently in pre-alpha development (`0.0.1.dev0`). Security fixes target the default `main` branch.

| Version | Supported |
|---|---|
| `main` (pre-alpha) | Yes |

## Reporting a Vulnerability

Please **do not** report security vulnerabilities through public GitHub issues or pull requests.

Instead, report vulnerabilities privately using **GitHub Private Vulnerability Reporting**:

1. Navigate to the repository's **Security** tab (`https://github.com/hmmmmubashir/AgentBenchKit/security`).
2. Select **Report a vulnerability**.
3. Include a clear description, affected version/commit, impact, and a minimal reproduction (without live credentials or destructive payloads).

You can expect an initial acknowledgment within 7 days. Please allow time for investigation and coordinated remediation before public disclosure.

## Security Expectations for Contributors

- Never commit API keys, tokens, credentials, or sensitive traces.
- Use synthetic/redacted fixtures in tests and documentation.
- Keep GitHub Actions workflows least-privilege (`contents: read` by default), SHA-pinned, and safe for fork pull requests (no unsafe `pull_request_target` execution of contributor code).
- Prefer safe standard-library APIs; avoid `eval`, `exec`, unsafe deserialization (e.g., `pickle`), and unvalidated subprocess/path handling.
