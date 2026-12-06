# PoE 1 browser import bridge

Chromium Manifest V3 extension for manual import of legitimate merchant sale snapshots. No GGG host permission, cookies permission, content scripts, background polling, or access to game files. It does not retrieve the history on its own.

1. In Chrome/Edge/Opera extension manager enable developer mode and load unpacked, choosing this directory.
2. Click the extension icon. It opens a dedicated import tab.
3. Open the official PoE 1 trade history separately. Obtain your own sale records through a permitted export or other authorized source. The tool accepts a JSON array or object with result array, using the normalized fields in ../examples/snapshot.json. CSV and unknown export formats need conversion first; actual GGG response compatibility is not verified.
4. Select the exact league, paste or choose the JSON, and preview.
5. Enter the private HTTPS backend URL and its APP_TOKEN (not POESESSID). Approve one temporary host permission and import.

First import is a silent baseline. Subsequent new IDs and timestamps queue push notifications if a device is registered. No background synchronization. No credentials are persisted by this extension. Run node --test browser-bridge/normalize.test.mjs from project root.

Automatic server polling remains available only for an authorized HTTPS source configured by the operator. Do not use an undocumented GGG endpoint without approval.
