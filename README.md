# LG Remote PWA

This is a static, installable phone web app. It connects directly to the configured LG webOS TV over the local network; the TV must already be on. It does not use a laptop bridge and does not send Wake-on-LAN packets.

## Free static deployment with GitHub Pages

1. Create a new **public** GitHub repository for the PWA.
2. Upload only the contents of this `pwa` folder to the repository root (for example, `index.html`, `app.js`, `manifest.webmanifest`, and the icons). Do not upload the whole LgRemote project; it contains local configuration and key files.
3. In the new repository, open **Settings → Pages**.
4. Under **Build and deployment**, choose **Deploy from a branch**, select `main` and `/(root)`, then save.
5. After the Pages deployment finishes, open the displayed `https://<username>.github.io/<repository>/` URL in Chrome on your phone.

The PWA uses relative paths, so it works from a GitHub Pages project subpath. On GitHub Free, Pages needs a public repository.

## Alternative: Cloudflare Pages

1. Sign in to Cloudflare and open **Workers & Pages**.
2. Create a **Pages** project using **Direct Upload**.
3. Upload the contents of this `pwa` folder (not the folder itself).
4. Open the generated `https://<project>.pages.dev` address in Chrome on your phone while connected to the same home network as the TV.
5. Use **Install app** if shown, or Chrome's menu → **Install app** / **Add to Home screen**.

There is no build command or package installation.

## Use

The TV IP defaults to `192.168.254.101`. Open **Settings** to change it, then connect while the TV is on. Approve the pairing prompt on the TV on first use. The client key is stored in this browser on this phone.

The app and TV must be reachable on the same home network. Public hosting only serves the app; it does not relay commands to the TV.

## Browser connection limitation

The PWA connects directly to the TV's secure webOS WebSocket on port 3001. LG TVs use a self-signed certificate, and a browser may reject it. A PWA cannot disable certificate validation. If the browser rejects the TV connection even when the TV is on and the phone is on the same network, this browser-only setup cannot control that TV without a trusted certificate or a native/local bridge.

## Source snapshot

The `src` and `tools` folders are included as source reference only; GitHub Pages does not run the Python application. Environment-specific TV values are generic here, and local pairing credentials and virtual-environment files are intentionally excluded.
