# ConnectIQ Companion (Chrome extension)

Shows what your ConnectIQ already knows about the person whose LinkedIn profile you have open, lets you add a note or
save a link, and notifies you when a scheduled post is published or needs you.

It never reads or changes LinkedIn's pages, cookies or your LinkedIn session. On your click it reads only the address of
the current tab.

## Install

1. `npm ci && npm run build` (for another server: `CONNECTIQ_SERVER=https://crm.example.com npm run build`)
2. In Chrome open `chrome://extensions`, turn on **Developer mode**, press **Load unpacked** and choose `extension/dist`.
3. Its settings page opens. Press **Connect**, then **Open the approval page**, and type the code it shows into ConnectIQ.

Pairing lasts 90 days. Disconnect from either side: the extension's settings, or **Integrations** in ConnectIQ.

## Permissions

`activeTab` (the tab you click it on), `storage` (its token), `alarms` and `notifications` (checking for news), and your
ConnectIQ address. No LinkedIn access is requested.
