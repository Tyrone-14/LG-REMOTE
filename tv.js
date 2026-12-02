/* LG webOS TV client for browsers (SSAP over wss). Unsigned registration, button socket,
   live volume/mute/app state. Works in Chrome/Android once the TV certificate is trusted. */
(function (root) {
  const REG = {"type": "register", "id": "register_0", "payload": {"forcePairing": false, "manifest": {"appVersion": "1.1", "manifestVersion": 1, "permissions": ["LAUNCH", "LAUNCH_WEBAPP", "APP_TO_APP", "CLOSE", "TEST_OPEN", "TEST_PROTECTED", "CONTROL_AUDIO", "CONTROL_DISPLAY", "CONTROL_INPUT_JOYSTICK", "CONTROL_INPUT_MEDIA_RECORDING", "CONTROL_INPUT_MEDIA_PLAYBACK", "CONTROL_INPUT_TV", "CONTROL_POWER", "CONTROL_TV_SCREEN", "READ_APP_STATUS", "READ_CURRENT_CHANNEL", "READ_INPUT_DEVICE_LIST", "READ_NETWORK_STATE", "READ_RUNNING_APPS", "READ_TV_CHANNEL_LIST", "WRITE_NOTIFICATION_TOAST", "READ_POWER_STATE", "READ_COUNTRY_INFO", "CONTROL_INPUT_TEXT", "CONTROL_MOUSE_AND_KEYBOARD", "READ_INSTALLED_APPS", "READ_SETTINGS"]}, "pairingType": "PROMPT"}};
  const BUTTONS = { UP: "UP", DOWN: "DOWN", LEFT: "LEFT", RIGHT: "RIGHT", OK: "ENTER", BACK: "BACK",
    HOME: "HOME", VOLUME_UP: "VOLUMEUP", VOLUME_DOWN: "VOLUMEDOWN", MUTE: "MUTE" };
  const APPS = { "netflix": "Netflix", "youtube.leanback.v4": "YouTube", "com.disney.disneyplus-prod": "Disney+",
    "disneyplusph": "Disney+", "amazon": "Prime Video", "com.apple.appletv": "Apple TV", "com.wbd.stream": "HBO Max",
    "com.webos.app.home": "Home", "com.webos.app.livetv": "Live TV", "com.webos.app.browser": "Web Browser" };

  class LGTV {
    constructor(host, store) {
      this.host = host; this.store = store; this.ws = null; this.ptr = null; this._ptrP = null;
      this.n = 0; this.pending = {}; this.subs = {}; this.connected = false; this.playing = true;
      this.onstatus = () => {}; this.onstate = () => {};
    }
    _open(url, ms = 10000) {
      return new Promise((res, rej) => {
        let ws;
        try { ws = new WebSocket(url); } catch (e) { return rej(e); }
        const t = setTimeout(() => { try { ws.close(); } catch (_) {} rej(new Error("open failed")); }, ms);
        ws.onopen = () => { clearTimeout(t); res(ws); };
        ws.onerror = () => { clearTimeout(t); rej(new Error("open failed")); };
      });
    }
    async connect() {
      this.onstatus("connecting");
      const ws = await this._open("wss://" + this.host + ":3001");
      const reg = JSON.parse(JSON.stringify(REG));
      const saved = this.store.get(this.host);
      if (saved) reg.payload["client-key"] = saved;
      let key;
      try {
        key = await new Promise((res, rej) => {
          let pairing = false, t;
          const arm = () => { clearTimeout(t); t = setTimeout(() => rej(new Error(pairing ? "Pairing timed out" : "The TV did not answer")), pairing ? 90000 : 10000); };
          ws.onmessage = (e) => {
            const m = JSON.parse(e.data);
            if (m.type === "registered") { clearTimeout(t); res(m.payload["client-key"]); }
            else if (m.type === "error") { clearTimeout(t); rej(new Error(m.error)); }
            else if (!pairing) { pairing = true; this.onstatus("pairing"); arm(); }
          };
          ws.onclose = () => { clearTimeout(t); rej(new Error("Connection closed")); };
          arm(); ws.send(JSON.stringify(reg));
        });
      } catch (e) { try { ws.close(); } catch (_) {} throw e; }
      this.store.set(this.host, key);
      this.ws = ws; this.connected = true;
      ws.onmessage = (e) => this._msg(e.data);
      ws.onclose = () => { if (this.connected) { this.connected = false; this.onstatus("disconnected"); } };
      this.onstatus("connected"); this.onstate({ power: true });
      this.subscribe("audio/getStatus", (p) => {
        const vs = p.volumeStatus || {}, v = p.volume !== undefined ? p.volume : vs.volume,
          m = p.mute !== undefined ? p.mute : vs.muteStatus, o = {};
        if (v !== undefined) o.volume = v;
        if (m !== undefined) o.muted = !!m;
        if (Object.keys(o).length) this.onstate(o);
      });
      this.subscribe("com.webos.applicationManager/getForegroundAppInfo", (p) => {
        if (p.appId !== undefined) this.onstate({ screen: APPS[p.appId] || p.appId || "Home" });
      });
    }
    _msg(raw) {
      let m; try { m = JSON.parse(raw); } catch (_) { return; }
      if (this.subs[m.id]) { this.subs[m.id](m.payload || {}); return; }
      const p = this.pending[m.id];
      if (p) { delete this.pending[m.id]; clearTimeout(p.t); p.res(m); }
    }
    _send(type, uri, payload) {
      if (!this.connected) throw new Error("Not connected");
      const id = "req_" + (++this.n);
      this.ws.send(JSON.stringify({ type, id, uri: "ssap://" + uri, payload: payload || {} }));
      return id;
    }
    subscribe(uri, handler) { const id = this._send("subscribe", uri); this.subs[id] = handler; }
    request(uri, payload) {
      return new Promise((res, rej) => {
        const id = this._send("request", uri, payload);
        this.pending[id] = { res, t: setTimeout(() => { delete this.pending[id]; rej(new Error("No reply from TV")); }, 10000) };
      });
    }
    async _button(name) {
      for (let i = 0; i < 2; i++) {
        try {
          if (!this.ptr) {
            this._ptrP = this._ptrP || this.request("com.webos.service.networkinput/getPointerInputSocket")
              .then((r) => this._open(r.payload.socketPath));
            this.ptr = await this._ptrP; this._ptrP = null;
            this.ptr.onclose = () => { this.ptr = null; };
          }
          this.ptr.send("type:button\nname:" + name + "\n\n"); return;
        } catch (e) { this.ptr = null; this._ptrP = null; if (i) throw e; }
      }
    }
    async send(cmd) {
      if (cmd === "POWER") { this._send("request", "system/turnOff"); return; }
      if (cmd === "PLAY_PAUSE") {
        const name = this.playing ? "PAUSE" : "PLAY"; this.playing = !this.playing;
        await this._button(name); this.onstate({ playing: this.playing }); return;
      }
      await this._button(BUTTONS[cmd]);
    }
    launch(id) { this._send("request", "system.launcher/launch", { id }); }
    close() { this.connected = false; try { this.ws && this.ws.close(); } catch (_) {} try { this.ptr && this.ptr.close(); } catch (_) {} this.ws = this.ptr = null; }
  }
  root.LGTV = LGTV;
  if (typeof module !== "undefined") module.exports = { LGTV };
})(typeof window !== "undefined" ? window : globalThis);
