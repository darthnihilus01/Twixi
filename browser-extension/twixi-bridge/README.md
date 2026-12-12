# Twixi Context Bridge Extension

Shares your active tab's URL, title, selection, and meta description with your local Twixi daemon on `127.0.0.1:17499`.

## Setup

1. Print your local auth token:
   ```bash
   python3 -m twixi bridge-token
   ```
2. Load the extension:
   - **Chrome / Brave / Edge / Chromium / Vivaldi:**
     Open `chrome://extensions` (or `brave://extensions`), enable **Developer mode**, click **Load unpacked**, and select this folder (`browser-extension/twixi-bridge`).
   - **Firefox / Zen / LibreWolf:**
     Copy `manifest.firefox.json` over `manifest.json` (or load in a separate copy), open `about:debugging#/runtime/this-firefox`, click **Load Temporary Add-on**, and pick the manifest.
3. Open the extension's **Options** page, paste the token from step 1, and click **Save Settings**.
