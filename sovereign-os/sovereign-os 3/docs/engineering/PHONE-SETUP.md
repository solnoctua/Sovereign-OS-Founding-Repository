# Sovereign on your iPhone

Decision and limits: [ADR-0032](../adr/0032-phone-access.md). Synthetic or non-sensitive data only until the Security Gate passes.

## Once

1. Install Tailscale on the [Mac](https://tailscale.com/download) and from the iPhone's App Store. Sign in to both with the same account.
2. In the project folder on the Mac, with the environment active, stop Sovereign (Ctrl-C) and run:

   ```bash
   python -m pip install -e '.[subscriptions,phone]'
   SOVEREIGN_CLAUDE_SUBSCRIPTION=1 SOVEREIGN_CHATGPT_SUBSCRIPTION=1 python -m sovereign service install --keep-awake
   python -m sovereign phone on
   python -m sovereign phone pair
   ```

   In an environment made with `uv`, the first line is `uv pip install -e '.[subscriptions,phone]'`.
   If it says that **an earlier vault exists**, Sovereign waits for your choice. Run `python -m sovereign --copy-existing`
   (keeps your memory) or `python -m sovereign --start-fresh` once, stop it with Ctrl-C, and run the last three lines again.
   The first `phone on` may print a Tailscale link to approve HTTPS. If macOS asks for permissions, they are for Python.
3. Scan the QR code with the iPhone's Camera, open the page in Safari, and tap **Pair with Face ID**.
4. In Safari, tap Share, then **Add to Home Screen**, and leave **Open as Web App** on. From then on open **VELA** from its
   icon and unlock with Face ID. It runs full screen, like an app, and needs no second pairing.

Keep the Mac plugged in with the lid open.

## Later

| To | Run on the Mac |
| --- | --- |
| Open Sovereign on the Mac | `python -m sovereign open` |
| Restart after an update | `python -m sovereign service restart` |
| See paired phones | `python -m sovereign phone list` |
| Remove a lost phone | `python -m sovereign phone remove <code>`, then remove it at [Tailscale](https://login.tailscale.com/admin/machines) |
| Turn phone access off | `python -m sovereign phone off` |
| Stop starting by itself | `python -m sovereign service remove` |

If it does not start, read `service.log` in `~/Library/Application Support/Sovereign.noindex/`.
