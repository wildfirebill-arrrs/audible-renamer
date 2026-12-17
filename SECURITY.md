# Security Policy

## Supported versions

Only the latest release of Audible Renamer receives security fixes.

| Version | Supported |
| --- | --- |
| 0.1.x | ✅ |

## Reporting a vulnerability

Please do **not** open a public issue for security problems. Use GitHub's
private vulnerability reporting instead: open the repository's **Security**
tab and click **Report a vulnerability**.

Please include:

- what the issue is and where (file or module),
- how to reproduce it,
- the impact you expect,
- the version/commit and your OS.

You will get an acknowledgement as soon as possible, and a fix and disclosure
timeline will be coordinated with you.

## Local secrets

Audible Renamer stores your Audible device registration in `auth.json` and API
keys in `settings.json`, under your per-user application data directory - never
inside the project folder. Both files are gitignored. If you think a key has
leaked:

- revoke/rotate the API key with the provider,
- deregister the Audible device in your Amazon account settings,
- delete the local file.

The app never transmits your Amazon password anywhere except to Amazon during
sign-in; the resulting tokens are stored locally.
