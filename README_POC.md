# Spotify playback POC

This small local server accepts a Spotify track link from a phone on the same
Wi-Fi and asks Spotify to play it on a selected Spotify Connect device.

## Requirements

- Python 3.9 or newer; no third-party Python packages are needed.
- A Spotify Premium account.
- A Spotify app Client ID from the Spotify Developer Dashboard.
- Spotify must be open on the computer and appear as a controllable device.

## Configure Spotify

### Create the app and get its Client ID

1. Sign in to the [Spotify Developer Dashboard](https://developer.spotify.com/dashboard)
   with the Spotify account that will control playback. That account needs
   Spotify Premium to use the playback API.
2. Select **Create app**, then enter an app name and description.
3. In **Redirect URIs**, add this exact address:

`http://127.0.0.1:8765/callback`

4. Accept the developer terms and save the app.
5. Copy the **Client ID** from the app overview page.

The POC uses Authorization Code with PKCE and requests only playback-state read
and playback-control access. It does not need or store a Client Secret. Do not
put a Client Secret in this project. If the Spotify dashboard shows a user
allowlist, add the account that will authorize playback.

## Run on Windows PowerShell

From the dedicated project folder:

```powershell
Set-Location C:\quale_a_musica
$env:SPOTIFY_CLIENT_ID = "your-client-id"
python .\server_poc.py
```

Allow Python through Windows Firewall on the private Wi-Fi network if prompted.
Open the computer URL printed by the server, connect the Spotify account there,
then open the printed LAN URL on the phone. Enter the access code printed in
the computer terminal, refresh the device list, select the computer's Spotify
device, paste a link such as `https://open.spotify.com/track/...`, and tap play.

The access token is kept in memory and refreshed while the server is running.
Restarting the server requires connecting the account again. The access code
protects playback commands from other devices on the Wi-Fi, but the POC should
still be used only on a trusted private network.

## Troubleshooting

- If no device appears, open Spotify on the computer, sign in, and refresh the
  device list. Devices marked restricted cannot be controlled through the API.
- If playback returns an authorization or Premium error, check the Spotify
  account used in the OAuth approval and the account's Premium status.
- If the phone cannot load the page, verify it is on the same Wi-Fi and that
  Windows Firewall allows inbound Python connections on the private network.

Run the local tests with:

```powershell
python -B -m unittest -v test_server_poc
```
