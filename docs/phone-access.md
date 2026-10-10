# Using Study Bot on your phone

Study Bot runs on your PC. Your phone opens it in the browser, either on the same Wi-Fi or from
anywhere through Tailscale. Nothing is exposed to the public internet. **The PC must be on and
running `run-phone.bat`.**

## 1. Set a password (required)

Phone access makes the app reachable from other devices, so `run-phone.bat` won't start without
a password. Open `.env` in the Study Bot folder and set:

```
APP_PASSWORD=choose-a-password
```

Save the file. The app asks for this password once per browser session.

## 2. Start the app for phone access

Double-click **`run-phone.bat`** (instead of `run.bat`). The window shows the addresses to open,
for example:

```
Same Wi-Fi:  http://192.168.8.122:8501
Tailscale:   http://100.101.102.103:8501
```

The first time, **Windows Firewall** asks whether Python may communicate on networks. Tick
**Private networks** only and click **Allow**. (Don't allow Public networks.)

## 3a. Phone on the same Wi-Fi

1. Connect your phone to the same Wi-Fi as the PC.
2. Open the *Same Wi-Fi* address in the phone's browser and enter your password.
3. Tip: use your browser's **Add to Home screen** so it opens like an app.

The local address (`192.168.x.x`) can change when the router restarts. `run-phone.bat` always
prints the current one. If you find the PC's IP yourself: run `ipconfig` and look for
*IPv4 Address* under *Wireless LAN adapter Wi-Fi*.

## 3b. Phone from anywhere with Tailscale (recommended)

Tailscale creates a private, encrypted network between your own devices. The free Personal plan
is enough.

1. **PC:** download Tailscale from <https://tailscale.com/download/windows>, install it and sign
   in (Google or Microsoft account).
2. **Phone:** install **Tailscale** from the App Store / Google Play and sign in with the **same
   account**. Turn the VPN toggle on.
3. On the PC, restart `run-phone.bat`. It now also prints a *Tailscale* address (`100.x.y.z`).
4. On the phone, open `http://100.x.y.z:8501` (or `http://<pc-name>:8501` if MagicDNS is on; the
   PC name is shown in the Tailscale app).

This works on mobile data and other Wi-Fi networks, as long as both devices are signed in to
Tailscale and the PC is on.

## Keep the PC awake

If the PC sleeps, the app becomes unreachable. While studying from your phone:

- **Settings → System → Power & battery → Screen and sleep**: set *When plugged in, put my device
  to sleep after* to **Never** (the screen can still turn off).

## What works best on the phone

- **Phone:** chat, follow-up buttons, saved chats, web sources.
- **PC:** big uploads and recordings (transcription runs on the PC either way, but uploading
  large files over Wi-Fi is slow).

## Troubleshooting

| Problem | Fix |
|---|---|
| Phone says *site can't be reached* | Is `run-phone.bat` running (not `run.bat`)? Same Wi-Fi? Try the address printed in the window. |
| Worked before, not now | The PC's Wi-Fi IP may have changed: use the new address from the window, or use Tailscale. |
| Firewall blocked it | Windows Security → Firewall & network protection → *Allow an app through firewall* → tick **Private** for Python. |
| Tailscale address doesn't load | Both devices signed in to the same account with the VPN on? Is the PC listed as *Connected* in the Tailscale app? |
| Asked for the password again | Normal after closing the tab or restarting the app. |

## Safety notes

- Never set up port forwarding on your router or use public tunnel services (ngrok etc.) for this
  app. Wi-Fi and Tailscale keep it private.
- `run.bat` stays PC-only (`localhost`); only `run-phone.bat` opens the app to your networks.
