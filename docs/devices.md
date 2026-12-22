# Devices: who is signed in, and adding a phone

**Settings → Access and security** lists every browser that is signed in, with its name and when it was last used.
Each one can be given another name and be signed out by itself; the access key does not change. "Sign out every
other device" is still there.

## Adding a phone

"Add a phone" shows a QR code. The phone's camera opens the address in it, the owner presses "Open Huo" there, and it
stays signed in as with the key.

- The code works **once, for five minutes**. Asking for another, or closing it, ends the one before. Only its hash is
  kept, in memory.
- It goes after the `#` of the address: that part never travels to a server, a proxy or a log, and the page takes it out of
  the address at once. The phone gives it back with a press, so something that only opens the address does not use it.
- Wrong codes count for the same limit as wrong keys (ten in a minute).
- Whoever sees the QR code in those five minutes could use it. It then shows in the list, and the page says so.

## The address

Huo listens only on this computer. For the others it uses, in this order: `BATON_PUBLIC_URL`; the address that
[Tailscale Serve](https://tailscale.com/kb/1312/serve) gives to this port, which Huo asks the `tailscale` program for; or the one
the page was opened with. If Tailscale is on without serving Huo, a button runs `tailscale serve --bg <port>`: **only the
owner's own devices can open it**. Huo never turns on Funnel, which would be public.

## In the code

- `baton/auth.py`: a session is still a cookie signed with the access key. From `v4` it also carries which device it is of;
  the older ones say it by their nonce, so nobody was signed out by the update.
- `baton/devices.py`: the list (`devices` table) and the one-time code. **The list does not let anybody in**: the signature does. A
  device that is not in it is added; one that was signed out is refused until its cookie would have died. Its own notices
  (HX-59) end with it. What it already has open, like a chat that is being written, lasts until its next request.
- `baton/reach.py`: the address. `baton/qr.py`: the QR code, standard library only, compared module by module with another program.
- `baton/routes/devices.py`, `templates/pair.html`, `static/devices.js`.
