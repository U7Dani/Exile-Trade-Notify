# PoE 1 integration status

Official history: https://www.pathofexile.com/trade/history
Official API policy: https://www.pathofexile.com/developer/docs

GGG currently lists no supported merchant transaction history OAuth resource and says it cannot process new applications. The web history is not proof of permission for unattended third-party polling.

Release gate for automatic notifications:
- Approved documented interface or written approval from GGG, including allowed authentication and rate limits.
- Validate a sanitized real PoE 1 response against the importer.
- Configure private HTTPS backend and Firebase.
- Test baseline, new sale, duplicate, session expiration, restart, and physical Android notification while PC is off.

No POESESSID extraction, login proxy, or unattended browser session is shipped. Public listing removal cannot establish a completed sale. Manual imports are explicitly manual and cannot notify while the PC is off without an independent authorized producer.
