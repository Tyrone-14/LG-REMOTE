const STORAGE_HOST = "lg-remote-tv-host";
const DEFAULT_HOST = "192.168.254.101";
const BUTTONS = {
  UP: "UP",
  DOWN: "DOWN",
  LEFT: "LEFT",
  RIGHT: "RIGHT",
  ENTER: "ENTER",
  BACK: "BACK",
  HOME: "HOME",
  VOLUMEUP: "VOLUMEUP",
  VOLUMEDOWN: "VOLUMEDOWN",
  MUTE: "MUTE"
};
const APPS = new Set(["netflix", "youtube.leanback.v4", "com.disney.disneyplus-prod"]);
const PERMISSIONS = [
  "LAUNCH", "LAUNCH_WEBAPP", "APP_TO_APP", "CLOSE", "TEST_OPEN", "TEST_PROTECTED",
  "CONTROL_AUDIO", "CONTROL_DISPLAY", "CONTROL_INPUT_JOYSTICK",
  "CONTROL_INPUT_MEDIA_RECORDING", "CONTROL_INPUT_MEDIA_PLAYBACK", "CONTROL_INPUT_TV",
  "CONTROL_POWER", "CONTROL_TV_SCREEN", "READ_APP_STATUS", "READ_CURRENT_CHANNEL",
  "READ_INPUT_DEVICE_LIST", "READ_NETWORK_STATE", "READ_RUNNING_APPS",
  "READ_TV_CHANNEL_LIST", "WRITE_NOTIFICATION_TOAST", "READ_POWER_STATE",
  "READ_COUNTRY_INFO", "CONTROL_INPUT_TEXT", "CONTROL_MOUSE_AND_KEYBOARD",
  "READ_INSTALLED_APPS", "READ_SETTINGS"
];

const elements = {
  host: document.querySelector("#tv-host"),
  form: document.querySelector("#connection-form"),
  settingsToggle: document.querySelector("#settings-toggle"),
  status: document.querySelector("#connection-status"),
  statusDot: document.querySelector("#status-dot"),
  message: document.querySelector("#message"),
  controls: document.querySelector("#remote-controls"),
  power: document.querySelector("#power-button"),
  mute: document.querySelector("#mute-button"),
  play: document.querySelector("#play-button"),
  tvName: document.querySelector("#tv-name"),
  install: document.querySelector("#install-button")
};

class WebOSRemote {
  constructor() {
    this.socket = null;
    this.pointerSocket = null;
    this.host = "";
    this.nextId = 0;
    this.pending = new Map();
    this.subscriptions = new Map();
    this.connected = false;
    this.playing = true;
  }

  async connect(host) {
    this.disconnect();
    this.host = host;
    this.setStatus("connecting", `Connecting to ${host}…`);
    const savedKey = localStorage.getItem(`lg-webos-key:${host}`);

    return new Promise((resolve, reject) => {
      let settled = false;
      const socket = new WebSocket(`wss://${host}:3001`);
      this.socket = socket;

      const finishError = (error) => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        reject(error);
      };

      const timer = setTimeout(() => {
        finishError(new Error("Connection timed out. Make sure the TV is on and on the same Wi-Fi/LAN."));
        socket.close();
      }, 90000);

      socket.onopen = () => {
        const registration = {
          type: "register",
          id: "register_0",
          payload: {
            forcePairing: false,
            manifest: { appVersion: "1.1", manifestVersion: 1, permissions: PERMISSIONS },
            pairingType: "PROMPT"
          }
        };
        if (savedKey) registration.payload["client-key"] = savedKey;
        socket.send(JSON.stringify(registration));
      };

      socket.onerror = () => {
        finishError(new Error(
          "The browser could not open the TV connection. Check the TV is on and on the same network. " +
          "The browser may also be blocking the TV's self-signed certificate."
        ));
      };

      socket.onclose = () => {
        if (!this.connected) {
          finishError(new Error("TV connection closed before pairing finished."));
          return;
        }
        this.connected = false;
        this.closePointer();
        this.rejectPending(new Error("TV disconnected."));
        this.setStatus("disconnected", "TV disconnected. Check that it is still on, then reconnect.");
      };

      socket.onmessage = (event) => {
        let message;
        try {
          message = JSON.parse(event.data);
        } catch (error) {
          this.setStatus("disconnected", "Received an invalid response from the TV.");
          return;
        }

        if (message.type === "registered") {
          const key = message.payload && message.payload["client-key"];
          if (key) localStorage.setItem(`lg-webos-key:${host}`, key);
          if (!settled) {
            settled = true;
            clearTimeout(timer);
            this.connected = true;
            this.setStatus("connected", "Connected. Use the remote controls below.");
            elements.tvName.textContent = host;
            this.subscribeState();
            resolve();
          }
          return;
        }

        if (message.type === "error") {
          const detail = message.error || "The TV rejected the connection.";
          if (!settled) finishError(new Error(detail));
          else this.setStatus("connected", `TV response: ${detail}`);
          return;
        }

        if (message.id === "register_0" && !settled) {
          this.setStatus("pairing", "Approve the connection request on your TV.");
          return;
        }

        const subscription = this.subscriptions.get(message.id);
        if (subscription) subscription(message.payload || {});

        const pending = this.pending.get(message.id);
        if (pending) {
          this.pending.delete(message.id);
          clearTimeout(pending.timer);
          pending.resolve(message);
        }
      };
    }).catch((error) => {
      if (this.socket) this.socket.close();
      this.connected = false;
      this.setStatus("disconnected", error.message);
      throw error;
    });
  }

  disconnect() {
    this.connected = false;
    this.closePointer();
    this.rejectPending(new Error("Connection replaced."));
    if (this.socket) {
      this.socket.onclose = null;
      this.socket.close();
      this.socket = null;
    }
  }

  setStatus(state, message) {
    elements.status.textContent = {
      connected: "Connected",
      connecting: "Connecting",
      pairing: "Pairing",
      disconnected: "Disconnected"
    }[state];
    elements.statusDot.className = `status-dot ${state}`;
    elements.message.textContent = message;
    const online = state === "connected";
    elements.controls.classList.toggle("is-disabled", !online);
    elements.controls.setAttribute("aria-disabled", String(!online));
    elements.power.disabled = !online;
  }

  request(uri, payload = {}, { subscribe = false, handler = null, wait = true } = {}) {
    if (!this.connected || !this.socket || this.socket.readyState !== WebSocket.OPEN) {
      return Promise.reject(new Error("Connect to the TV first."));
    }
    const id = `req_${++this.nextId}`;
    const message = {
      type: subscribe ? "subscribe" : "request",
      id,
      uri: `ssap://${uri}`,
      payload
    };
    if (handler) this.subscriptions.set(id, handler);
    if (!wait) {
      this.socket.send(JSON.stringify(message));
      return Promise.resolve(null);
    }

    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        this.pending.delete(id);
        this.subscriptions.delete(id);
        reject(new Error(`TV did not answer ${uri}.`));
      }, 10000);
      this.pending.set(id, { resolve, reject, timer });
      this.socket.send(JSON.stringify(message));
    });
  }

  async subscribeState() {
    try {
      await this.request("audio/getStatus", {}, {
        subscribe: true,
        wait: false,
        handler: (payload) => {
          const status = payload.volumeStatus || {};
          if (payload.mute !== undefined || status.muteStatus !== undefined) {
            elements.mute.textContent = (payload.mute ?? status.muteStatus) ? "Unmute" : "Mute";
          }
        }
      });
      await this.request("com.webos.applicationManager/getForegroundAppInfo", {}, {
        subscribe: true,
        wait: false,
        handler: () => {}
      });
    } catch (error) {
      console.warn("Could not subscribe to optional TV status:", error);
    }
  }

  async button(name) {
    if (name === "PLAY_PAUSE") {
      const key = this.playing ? "PAUSE" : "PLAY";
      await this.pointerButton(key);
      this.playing = !this.playing;
      elements.play.textContent = this.playing ? "Pause" : "Play";
      return;
    }
    const key = BUTTONS[name] || name;
    await this.pointerButton(key);
  }

  async pointerButton(name) {
    if (!this.pointerSocket || this.pointerSocket.readyState !== WebSocket.OPEN) {
      const response = await this.request("com.webos.service.networkinput/getPointerInputSocket");
      const path = response && response.payload && response.payload.socketPath;
      if (!path) throw new Error("The TV did not provide its input connection.");
      await this.openPointer(path);
    }
    this.pointerSocket.send(`type:button\nname:${name}\n\n`);
  }

  openPointer(path) {
    return new Promise((resolve, reject) => {
      const socket = new WebSocket(path);
      this.pointerSocket = socket;
      const timer = setTimeout(() => {
        socket.close();
        reject(new Error("Could not open the TV input connection."));
      }, 8000);
      socket.onopen = () => {
        clearTimeout(timer);
        resolve();
      };
      socket.onerror = () => {
        clearTimeout(timer);
        reject(new Error("The browser could not open the TV input connection."));
      };
      socket.onclose = () => {
        if (this.pointerSocket === socket) this.pointerSocket = null;
      };
    });
  }

  async launch(appId) {
    if (!APPS.has(appId)) throw new Error("Unsupported app shortcut.");
    await this.request("system.launcher/launch", { id: appId }, { wait: false });
  }

  async powerOff() {
    await this.request("system/turnOff", {}, { wait: false });
    elements.message.textContent = "Power-off command sent. This PWA cannot turn the TV back on.";
  }

  closePointer() {
    if (this.pointerSocket) {
      this.pointerSocket.onclose = null;
      this.pointerSocket.close();
      this.pointerSocket = null;
    }
  }

  rejectPending(error) {
    for (const pending of this.pending.values()) {
      clearTimeout(pending.timer);
      pending.reject(error);
    }
    this.pending.clear();
    this.subscriptions.clear();
  }
}

const remote = new WebOSRemote();
const savedHost = localStorage.getItem(STORAGE_HOST);
elements.host.value = savedHost || DEFAULT_HOST;
elements.tvName.textContent = savedHost || DEFAULT_HOST;

elements.settingsToggle.addEventListener("click", () => {
  const isOpen = !elements.form.hidden;
  elements.form.hidden = isOpen;
  elements.settingsToggle.setAttribute("aria-expanded", String(!isOpen));
  elements.settingsToggle.textContent = isOpen ? "Settings" : "Hide";
});

elements.form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const host = elements.host.value.trim();
  if (!host || /[\s/]/.test(host)) {
    remote.setStatus("disconnected", "Enter the TV's IP address, for example 192.168.254.101.");
    return;
  }
  localStorage.setItem(STORAGE_HOST, host);
  elements.tvName.textContent = host;
  try {
    await remote.connect(host);
  } catch (error) {
    console.error("TV connection failed:", error);
  }
});

document.querySelectorAll("[data-button]").forEach((button) => {
  button.addEventListener("click", async () => {
    try {
      await remote.button(button.dataset.button);
    } catch (error) {
      remote.setStatus("disconnected", error.message);
      console.error("Remote command failed:", error);
    }
  });
});

document.querySelectorAll("[data-app]").forEach((button) => {
  button.addEventListener("click", async () => {
    try {
      await remote.launch(button.dataset.app);
    } catch (error) {
      remote.setStatus("connected", error.message);
      console.error("App launch failed:", error);
    }
  });
});

elements.power.addEventListener("click", async () => {
  if (!window.confirm("Turn off the TV? This PWA cannot turn it back on.")) return;
  try {
    await remote.powerOff();
  } catch (error) {
    remote.setStatus("connected", error.message);
    console.error("Power-off command failed:", error);
  }
});

if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("./sw.js").catch((error) => {
    console.error("PWA offline support could not be installed:", error);
  });
}

let installPrompt = null;
window.addEventListener("beforeinstallprompt", (event) => {
  event.preventDefault();
  installPrompt = event;
  elements.install.hidden = false;
});

elements.install.addEventListener("click", async () => {
  if (!installPrompt) return;
  installPrompt.prompt();
  await installPrompt.userChoice;
  installPrompt = null;
  elements.install.hidden = true;
});

window.addEventListener("appinstalled", () => {
  elements.install.hidden = true;
});
