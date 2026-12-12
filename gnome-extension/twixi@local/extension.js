import Cairo from 'cairo';
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import St from 'gi://St';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const ALL_STATES = [
    'idle',
    'listening',
    'thinking',
    'working',
    'needs_approval',
    'done',
    'error',
];

const AUTO_DISMISS_MS = 3000;

function lerp(a, b, t) {
    const k = Math.min(1.0, Math.max(0.0, t));
    return a + (b - a) * k;
}

class ClayMascotRig {
    constructor(bodySurface) {
        this.bodySurface = bodySurface;
        this.state = 'idle';
        this.micLevel = 0.0;
        this.smoothMic = 0.0;
        this.t = 0.0;
        this.stateAge = 0.0;
        this._nextBlink = 2.6;
        this._blinkTimer = 0.0;

        this.p = {
            bodyY: 0.0,
            tilt: 0.0,
            squashY: 1.0,
            gazeX: 0.0,
            gazeY: 0.0,
            eyeScale: 1.0,
            mouthOpen: 0.0,
            smile: 1.0,
        };
    }

    setState(state) {
        const norm = ALL_STATES.includes(state) ? state : 'idle';
        if (norm !== this.state) {
            this.state = norm;
            this.stateAge = 0.0;
        }
    }

    setMicLevel(level) {
        this.micLevel = Math.max(0.0, Math.min(1.0, level));
    }

    step(dt) {
        dt = Math.min(0.05, Math.max(0.004, dt));
        this.t += dt;
        this.stateAge += dt;
        this.smoothMic = lerp(this.smoothMic, this.micLevel, 12.0 * dt);
        this.micLevel = Math.max(0.0, this.micLevel - dt * 2.5);

        this._nextBlink -= dt;
        if (this._nextBlink <= 0) {
            this._blinkTimer = 0.15;
            this._nextBlink = 2.8 + Math.random() * 2.4;
        }
        let blinkFactor = 1.0;
        if (this._blinkTimer > 0) {
            this._blinkTimer = Math.max(0.0, this._blinkTimer - dt);
            const phase = this._blinkTimer / 0.15;
            blinkFactor = 0.06 + 0.94 * Math.abs(2.0 * phase - 1.0);
        }

        const t = this.t;
        const st = this.state;

        const tgt = {
            bodyY: Math.sin(t * 1.5) * 0.6,
            tilt: Math.sin(t * 0.75) * 0.012,
            squashY: 1.0 + Math.sin(t * 1.5 - 0.4) * 0.012,
            gazeX: Math.sin(t * 0.45) * 1.0,
            gazeY: Math.cos(t * 0.35) * 0.4,
            eyeScale: blinkFactor,
            mouthOpen: 0.0,
            smile: 1.0,
        };

        if (st === 'listening') {
            const pulse = this.smoothMic;
            tgt.bodyY = -1.0 - pulse * 1.2;
            tgt.tilt = 0.05;
            tgt.squashY = 1.0 + pulse * 0.025;
            tgt.gazeX = 1.2;
            tgt.gazeY = -0.3;
            tgt.eyeScale = blinkFactor * 1.06;
            tgt.mouthOpen = 0.16 + pulse * 0.45;
            tgt.smile = 0.75;
        } else if (st === 'thinking') {
            tgt.bodyY = -0.5;
            tgt.tilt = -0.065;
            tgt.squashY = 1.01;
            tgt.gazeX = 2.0 + Math.sin(t * 0.9) * 0.5;
            tgt.gazeY = -2.2;
            tgt.eyeScale = blinkFactor * 0.96;
            tgt.mouthOpen = 0.0;
            tgt.smile = 0.2;
        } else if (st === 'working') {
            tgt.bodyY = Math.sin(t * 2.4) * 0.7;
            tgt.tilt = Math.sin(t * 2.0) * 0.035;
            tgt.squashY = 1.0 + Math.sin(t * 2.4) * 0.015;
            tgt.gazeX = Math.sin(t * 1.8) * 1.6;
            tgt.gazeY = 0.8;
            tgt.eyeScale = blinkFactor * 0.95;
            tgt.mouthOpen = 0.0;
            tgt.smile = 0.85;
        } else if (st === 'needs_approval') {
            tgt.bodyY = -1.2;
            tgt.tilt = Math.sin(t * 1.8) * 0.02;
            tgt.squashY = 1.01;
            tgt.gazeX = 0.0;
            tgt.gazeY = -0.4;
            tgt.eyeScale = blinkFactor * 1.08;
            tgt.mouthOpen = 0.25;
            tgt.smile = 0.6;
        } else if (st === 'done') {
            const nod = Math.sin(Math.min(this.stateAge, 1.2) * Math.PI) * 2.2;
            tgt.bodyY = -nod;
            tgt.tilt = 0.025 * Math.sin(t * 1.5);
            tgt.squashY = 1.0 + nod * 0.01;
            tgt.gazeX = 0.0;
            tgt.gazeY = -0.4;
            tgt.eyeScale = blinkFactor * 1.04;
            tgt.mouthOpen = 0.42;
            tgt.smile = 1.25;
        } else if (st === 'error') {
            const decay = Math.exp(-this.stateAge * 2.2);
            const wobble = Math.sin(t * 16.0) * decay;
            tgt.bodyY = 0.0;
            tgt.tilt = wobble * 0.09;
            tgt.squashY = 1.0;
            tgt.gazeX = wobble * 1.8;
            tgt.gazeY = 0.4;
            tgt.eyeScale = blinkFactor * 1.05;
            tgt.mouthOpen = 0.22;
            tgt.smile = -0.7;
        }

        const speed = 9.0 * dt;
        for (const k of Object.keys(tgt))
            this.p[k] = lerp(this.p[k], tgt[k], speed);
    }

    draw(cr, width, height) {
        const scale = Math.min(width, height) / 160.0;
        cr.save();
        cr.translate(width / 2.0, height / 2.0);
        cr.scale(scale, scale);

        const cx = 0.0;
        const groundY = 60.0;
        const bodyBaseY = 54.0 + this.p.bodyY;
        const sy = Math.max(0.92, Math.min(1.08, this.p.squashY));
        const sx = 1.0 / Math.sqrt(sy);

        const airHeight = Math.max(0.0, -this.p.bodyY);
        const shadowScale = Math.max(0.80, 1.0 - airHeight * 0.02);
        const shadowAlpha = Math.max(0.16, 0.28 - airHeight * 0.01);
        cr.save();
        cr.translate(cx, groundY);
        cr.scale(shadowScale, 0.22 * shadowScale);
        const pat = new Cairo.RadialGradient(0, 0, 2, 0, 0, 44);
        pat.addColorStopRGBA(0, 0, 0, 0, shadowAlpha);
        pat.addColorStopRGBA(1, 0, 0, 0, 0.0);
        cr.setSource(pat);
        cr.arc(0, 0, 44, 0, 2 * Math.PI);
        cr.fill();
        cr.restore();

        cr.save();
        cr.translate(cx, bodyBaseY);
        cr.rotate(this.p.tilt);
        cr.scale(sx, sy);

        const bodyDrawSize = 122.0;
        const imgScale = bodyDrawSize / 256.0;
        cr.save();
        cr.translate(-bodyDrawSize / 2.0, -bodyDrawSize + 6.0);
        cr.scale(imgScale, imgScale);
        cr.setSourceSurface(this.bodySurface, 0, 0);
        cr.getSource().setFilter(Cairo.Filter.BILINEAR);
        cr.paint();
        cr.restore();

        const faceY = -42.0;
        const gx = this.p.gazeX;
        const gy = this.p.gazeY;

        for (const chX of [-24.5, 24.5]) {
            cr.save();
            cr.translate(chX + gx * 0.35, faceY + 10.5 + gy * 0.25);
            cr.scale(1.4, 0.85);
            const cheekPat = new Cairo.RadialGradient(0, 0, 0.5, 0, 0, 6.2);
            cheekPat.addColorStopRGBA(0, 0.96, 0.44, 0.38, 0.34);
            cheekPat.addColorStopRGBA(1, 0.96, 0.44, 0.38, 0.0);
            cr.setSource(cheekPat);
            cr.arc(0, 0, 6.2, 0, 2 * Math.PI);
            cr.fill();
            cr.restore();
        }

        const eyeH = Math.max(0.08, this.p.eyeScale);
        const eyeRx = 5.4;
        const eyeRy = 8.0;
        for (const ex of [-14.5, 14.5]) {
            cr.save();
            cr.translate(ex + gx, faceY + gy);
            cr.scale(eyeRx, eyeRy * eyeH);
            const eyePat = new Cairo.RadialGradient(0, 0, 0.55, 0, 0, 1.0);
            eyePat.addColorStopRGBA(0, 0.12, 0.10, 0.09, 0.96);
            eyePat.addColorStopRGBA(0.82, 0.12, 0.10, 0.09, 0.92);
            eyePat.addColorStopRGBA(1.0, 0.12, 0.10, 0.09, 0.0);
            cr.setSource(eyePat);
            cr.arc(0, 0, 1.0, 0, 2 * Math.PI);
            cr.fill();
            cr.restore();
        }

        const mouthY = faceY + 13.5 + gy * 0.4;
        const mouthOpen = this.p.mouthOpen;
        const smile = this.p.smile;
        cr.save();
        cr.translate(gx * 0.6, mouthY);
        if (mouthOpen > 0.18) {
            const mw = 5.2;
            const mh = 3.8 * mouthOpen + 1.1;
            cr.moveTo(-mw, -0.8);
            if (smile >= 0) {
                cr.curveTo(-mw * 0.5, mh * 1.4, mw * 0.5, mh * 1.4, mw, -0.8);
                cr.closePath();
                cr.setSourceRGBA(0.22, 0.14, 0.12, 0.90);
                cr.fill();
                if (smile > 0.9) {
                    cr.arc(0, mh * 0.42, 2.0, 0, Math.PI);
                    cr.setSourceRGBA(0.90, 0.45, 0.45, 0.85);
                    cr.fill();
                }
            } else {
                cr.arc(0, 1.0, 2.6, 0, 2 * Math.PI);
                cr.setSourceRGBA(0.22, 0.14, 0.12, 0.90);
                cr.fill();
            }
        } else {
            cr.setLineCap(Cairo.LineCap.ROUND);
            cr.setLineWidth(2.1);
            cr.setSourceRGBA(0.22, 0.16, 0.14, 0.88);
            const curve = smile * 3.8;
            cr.moveTo(-4.8, 0.0);
            cr.curveTo(-1.8, curve, 1.8, curve, 4.8, 0.0);
            cr.stroke();
        }
        cr.restore();
        cr.restore();
        cr.restore();
    }
}

export default class TwixiExtension extends Extension {
    enable() {
        this._state = 'idle';
        this._message = 'Ready.';
        this._pendingApproval = null;
        this._bubbleOpen = false;
        this._ttsMuted = false;
        this._voiceEnabled = true;
        this._hideTimerId = 0;
        this._socketConn = null;
        this._dataInput = null;
        this._reconnectTimer = 0;
        this._animTimer = 0;
        this._lastTickUs = GLib.get_monotonic_time();
        this._twixiWorkspaceIdx = -1;
        this._twixiWindows = new Set();
        this._pendingSandboxLaunches = [];
        this._windowCreatedId = 0;

        this._socketPath = `${GLib.get_user_runtime_dir()}/twixi.sock`;
        const bodyPath = GLib.build_filenamev([this.path, 'assets', 'clay_body.png']);
        const bodySurface = Cairo.ImageSurface.createFromPNG(bodyPath);
        this._rig = new ClayMascotRig(bodySurface);

        this._container = new St.BoxLayout({
            vertical: true,
            x_align: Clutter.ActorAlign.END,
            y_align: Clutter.ActorAlign.END,
            reactive: false,
        });

        // Clean dialogue card (auto-hides after 3s unless approval is pending)
        this._bubble = new St.BoxLayout({
            vertical: true,
            style_class: 'twixi-bubble',
            visible: false,
            reactive: true,
        });

        this._bodyLabel = new St.Label({text: this._message, style_class: 'twixi-body'});
        this._bodyLabel.clutter_text.line_wrap = true;

        this._btnRow = new St.BoxLayout({style_class: 'twixi-btn-row', visible: false});
        this._approveBtn = new St.Button({label: 'Approve', style_class: 'twixi-btn-approve'});
        this._denyBtn = new St.Button({label: 'Deny', style_class: 'twixi-btn-deny'});
        this._voiceBtn = new St.Button({label: 'Mic On', style_class: 'twixi-btn-dismiss'});
        this._approveBtn.connect('clicked', () => this._sendApproval(true));
        this._denyBtn.connect('clicked', () => this._sendApproval(false));
        this._voiceBtn.connect('clicked', () => {
            this._sendCommand({cmd: 'toggle_voice'});
        });

        this._btnRow.add_child(this._voiceBtn);
        this._btnRow.add_child(this._denyBtn);
        this._btnRow.add_child(this._approveBtn);

        this._bubble.add_child(this._bodyLabel);
        this._bubble.add_child(this._btnRow);

        this._canvas = new St.DrawingArea({style_class: 'twixi-mascot-canvas'});
        this._canvas.connect('repaint', area => {
            const cr = area.get_context();
            const [w, h] = area.get_surface_size();
            this._rig.draw(cr, w, h);
            cr.$dispose();
        });

        this._mascotBtn = new St.Button({
            style_class: 'twixi-mascot-btn',
            can_focus: false,
            reactive: true,
            x_align: Clutter.ActorAlign.END,
        });
        this._mascotBtn.set_child(this._canvas);
        this._mascotBtn.connect('clicked', () => {
            this._setBubble(!this._bubbleOpen, false);
        });

        this._container.add_child(this._bubble);
        this._container.add_child(this._mascotBtn);

        Main.layoutManager.addTopChrome(this._container, {
            trackFullscreen: false,
        });

        this._monitorsChangedId = Main.layoutManager.connect('monitors-changed', () => this._reposition());
        this._windowCreatedId = global.display.connect('window-created', (_d, win) => {
            this._onWindowCreated(win);
        });
        this._animTimer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 16, () => {
            const now = GLib.get_monotonic_time();
            const dt = (now - this._lastTickUs) / 1000000.0;
            this._lastTickUs = now;
            this._rig.step(dt);
            this._canvas.queue_repaint();
            return GLib.SOURCE_CONTINUE;
        });

        this._reposition();
        this._connectDaemon();
    }

    disable() {
        if (this._hideTimerId) {
            GLib.source_remove(this._hideTimerId);
            this._hideTimerId = 0;
        }
        if (this._animTimer) {
            GLib.source_remove(this._animTimer);
            this._animTimer = 0;
        }
        if (this._reconnectTimer) {
            GLib.source_remove(this._reconnectTimer);
            this._reconnectTimer = 0;
        }
        this._closeSocket();
        if (this._monitorsChangedId) {
            Main.layoutManager.disconnect(this._monitorsChangedId);
            this._monitorsChangedId = 0;
        }
        if (this._windowCreatedId) {
            global.display.disconnect(this._windowCreatedId);
            this._windowCreatedId = 0;
        }
        if (this._container) {
            Main.layoutManager.removeChrome(this._container);
            this._container.destroy();
            this._container = null;
        }
    }

    _cancelHideTimer() {
        if (this._hideTimerId) {
            GLib.source_remove(this._hideTimerId);
            this._hideTimerId = 0;
        }
    }

    _setBubble(openFlag, autoHide = false) {
        this._cancelHideTimer();
        this._bubbleOpen = openFlag;
        this._bubble.visible = openFlag;
        if (openFlag) {
            const showApproval = Boolean(this._pendingApproval);
            this._approveBtn.visible = showApproval;
            this._denyBtn.visible = showApproval;
            this._voiceBtn.visible = !showApproval;
            this._btnRow.visible = true;
            if (autoHide && !showApproval) {
                this._hideTimerId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, AUTO_DISMISS_MS, () => {
                    this._hideTimerId = 0;
                    if (!this._pendingApproval)
                        this._setBubble(false, false);
                    return GLib.SOURCE_REMOVE;
                });
            }
        }
        this._reposition();
    }

    _reposition() {
        const monitor = Main.layoutManager.primaryMonitor;
        if (!monitor || !this._container)
            return;
        const marginRight = 16;
        const marginBottom = 12;
        const [, natW] = this._container.get_preferred_width(-1);
        const [, natH] = this._container.get_preferred_height(-1);
        this._container.set_position(
            monitor.x + monitor.width - natW - marginRight,
            monitor.y + monitor.height - natH - marginBottom
        );
    }

    _applyState(state, message) {
        if (!ALL_STATES.includes(state))
            state = 'idle';
        this._state = state;
        this._rig.setState(state);
        if (message !== undefined)
            this._message = message;

        this._bodyLabel.text = this._message || 'Ready.';

        if ((state === 'done' || state === 'error') && this._message) {
            this._setBubble(true, false);
        } else if (state === 'needs_approval') {
            this._setBubble(true, false);
        } else {
            this._reposition();
        }
    }

    _sendApproval(approved) {
        if (!this._pendingApproval)
            return;
        const id = this._pendingApproval.approval_id;
        this._pendingApproval = null;
        this._sendCommand({cmd: approved ? 'approve' : 'deny', approval_id: id});
        this._setBubble(false, false);
        this._rig.setState('working');
    }

    _sendCommand(payload) {
        if (!this._socketConn)
            return;
        try {
            const out = this._socketConn.get_output_stream();
            const line = `${JSON.stringify(payload)}\n`;
            out.write_bytes(new GLib.Bytes(new TextEncoder().encode(line)), null);
        } catch (_e) {
            this._scheduleReconnect();
        }
    }

    _closeSocket() {
        try {
            this._socketConn?.close(null);
        } catch (_e) {
            // ignore
        }
        this._socketConn = null;
        this._dataInput = null;
    }

    _scheduleReconnect() {
        this._closeSocket();
        if (this._reconnectTimer)
            return;
        this._reconnectTimer = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 3, () => {
            this._reconnectTimer = 0;
            this._connectDaemon();
            return GLib.SOURCE_REMOVE;
        });
    }

    _connectDaemon() {
        try {
            const client = new Gio.SocketClient();
            const address = Gio.UnixSocketAddress.new(this._socketPath);
            client.connect_async(address, null, (_c, res) => {
                try {
                    this._socketConn = client.connect_finish(res);
                    this._dataInput = new Gio.DataInputStream({
                        base_stream: this._socketConn.get_input_stream(),
                    });
                    this._readNextLine();
                } catch (_e) {
                    this._scheduleReconnect();
                }
            });
        } catch (_e) {
            this._scheduleReconnect();
        }
    }

    _readNextLine() {
        if (!this._dataInput)
            return;
        this._dataInput.read_line_async(GLib.PRIORITY_DEFAULT, null, (stream, res) => {
            try {
                const [bytes] = stream.read_line_finish_utf8(res);
                if (bytes === null) {
                    this._scheduleReconnect();
                    return;
                }
                const event = JSON.parse(bytes);
                this._handleEvent(event);
                this._readNextLine();
            } catch (_e) {
                this._scheduleReconnect();
            }
        });
    }

    _ensureBackgroundWorkspace(requestedIdx = -1) {
        const wm = global.workspace_manager;
        const activeIdx = wm.get_active_workspace_index();
        const nWs = wm.n_workspaces;

        if (typeof requestedIdx === 'number' && requestedIdx >= 0 && requestedIdx !== activeIdx) {
            while (wm.n_workspaces <= requestedIdx) {
                try {
                    wm.append_new_workspace(false, global.get_current_time());
                } catch (_e) {
                    break;
                }
            }
            this._twixiWorkspaceIdx = Math.min(requestedIdx, wm.n_workspaces - 1);
            return wm.get_workspace_by_index(this._twixiWorkspaceIdx);
        }

        if (this._twixiWorkspaceIdx < 0 || this._twixiWorkspaceIdx >= nWs || this._twixiWorkspaceIdx === activeIdx) {
            if (activeIdx + 1 < nWs) {
                this._twixiWorkspaceIdx = activeIdx + 1;
            } else {
                let ws = null;
                try {
                    ws = wm.append_new_workspace(false, global.get_current_time());
                } catch (_e) {
                    ws = null;
                }
                this._twixiWorkspaceIdx = ws ? ws.index() : (nWs > 1 ? 0 : activeIdx);
                if (ws && wm.get_active_workspace_index() !== activeIdx)
                    wm.get_workspace_by_index(activeIdx)?.activate(global.get_current_time());
            }
        }
        return wm.get_workspace_by_index(this._twixiWorkspaceIdx);
    }

    _moveWindowSilently(win, ws, userWsIdx, userFocusWin) {
        const moveOnce = () => {
            try {
                if (!win || !ws)
                    return;
                if (win.get_workspace?.()?.index?.() !== ws.index())
                    win.change_workspace(ws);
                if (win.minimized)
                    win.unminimize();
                const wm = global.workspace_manager;
                if (wm.get_active_workspace_index() !== userWsIdx)
                    wm.get_workspace_by_index(userWsIdx)?.activate(global.get_current_time());
                if (userFocusWin && userFocusWin !== win) {
                    try {
                        userFocusWin.activate(global.get_current_time());
                    } catch (_e) {
                        // ignore
                    }
                }
            } catch (_e) {
                // ignore
            }
        };
        moveOnce();
        GLib.idle_add(GLib.PRIORITY_DEFAULT_IDLE, () => {
            moveOnce();
            return GLib.SOURCE_REMOVE;
        });
    }

    _onWindowCreated(win) {
        if (!win || this._pendingSandboxLaunches.length === 0)
            return;
        const now = GLib.get_monotonic_time();
        this._pendingSandboxLaunches = this._pendingSandboxLaunches.filter(p => now - p.ts < 12000000);
        if (this._pendingSandboxLaunches.length === 0)
            return;

        const pid = win.get_pid ? win.get_pid() : 0;
        const wmClass = (win.get_wm_class?.() || '').toLowerCase();
        const appId = (win.get_gtk_application_id?.() || '').toLowerCase();
        const title = (win.get_title?.() || '').toLowerCase();
        const matchIdx = this._pendingSandboxLaunches.findIndex(p => {
            if (p.pid > 0 && pid > 0 && pid === p.pid)
                return true;
            const tok = p.matchToken;
            return !tok || wmClass.includes(tok) || appId.includes(tok) || title.includes(tok);
        });
        if (matchIdx < 0)
            return;

        const [req] = this._pendingSandboxLaunches.splice(matchIdx, 1);
        const ws = this._ensureBackgroundWorkspace(req.requestedWorkspace ?? -1);
        if (!ws)
            return;
        this._twixiWindows.add(win);
        win.connect('unmanaged', () => this._twixiWindows.delete(win));
        const userWsIdx = typeof req.userWorkspace === 'number'
            ? req.userWorkspace
            : global.workspace_manager.get_active_workspace_index();
        this._moveWindowSilently(win, ws, userWsIdx, req.userFocusWindow);
        if (req.jobId) {
            this._sendCommand({
                cmd: 'extension_ack',
                job_id: req.jobId,
                workspace_index: ws.index(),
            });
        }
    }

    _launchInBackgroundWorkspace(event) {
        const argv = Array.isArray(event.argv) ? event.argv : [];
        if (argv.length === 0)
            return;

        const wm = global.workspace_manager;
        const userWorkspace = wm.get_active_workspace_index();
        const userFocusWindow = global.display.focus_window;
        this._ensureBackgroundWorkspace();
        this._pendingSandboxLaunches.push({
            jobId: event.job_id || '',
            pid: 0,
            matchToken: String(event.match_token || '').toLowerCase(),
            userWorkspace,
            userFocusWindow,
            ts: GLib.get_monotonic_time(),
        });

        try {
            const launcher = new Gio.SubprocessLauncher({
                flags: Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_SILENCE,
            });
            launcher.spawnv(argv);
            GLib.timeout_add(GLib.PRIORITY_DEFAULT, 120, () => {
                if (wm.get_active_workspace_index() !== userWorkspace)
                    wm.get_workspace_by_index(userWorkspace)?.activate(global.get_current_time());
                return GLib.SOURCE_REMOVE;
            });
        } catch (e) {
            this._sendCommand({cmd: 'extension_error', job_id: event.job_id || '', error: String(e)});
        }
    }

    _focusOrCloseTwixiWorkspace(action) {
        const wm = global.workspace_manager;
        if (action === 'focus' && this._twixiWorkspaceIdx >= 0) {
            wm.get_workspace_by_index(this._twixiWorkspaceIdx)?.activate(global.get_current_time());
        } else if (action === 'close') {
            for (const win of Array.from(this._twixiWindows)) {
                try {
                    win.delete(global.get_current_time());
                } catch (_e) {
                    // ignore
                }
            }
            this._twixiWindows.clear();
        }
    }

    _getContextSnapshot() {
        const wm = global.workspace_manager;
        const activeIdx = wm.get_active_workspace_index();
        const total = wm.n_workspaces;
        const focusWin = global.display.focus_window;
        const twixiWinList = [];
        for (const win of this._twixiWindows) {
            try {
                twixiWinList.push({
                    title: win.get_title?.() || '',
                    wm_class: win.get_wm_class?.() || '',
                    workspace: win.get_workspace?.()?.index?.() ?? -1,
                });
            } catch (_e) {
                this._twixiWindows.delete(win);
            }
        }
        return {
            active_workspace: activeIdx,
            total_workspaces: total,
            twixi_workspace: this._twixiWorkspaceIdx,
            focused_window: focusWin ? {
                title: focusWin.get_title?.() || '',
                wm_class: focusWin.get_wm_class?.() || '',
                pid: focusWin.get_pid?.() || 0,
            } : null,
            twixi_windows: twixiWinList,
        };
    }

    _handleExtensionRequest(event) {
        const reqId = event.req_id;
        const action = event.action;
        const params = event.params || {};
        let result = {};
        let ok = true;

        try {
            if (action === 'get_context') {
                result = this._getContextSnapshot();
            } else if (action === 'prepare_sandbox_launch') {
                const userWorkspace = global.workspace_manager.get_active_workspace_index();
                const reqWs = typeof params.requested_workspace === 'number' ? params.requested_workspace : -1;
                const ws = this._ensureBackgroundWorkspace(reqWs);
                const twixiWorkspace = ws ? ws.index() : this._twixiWorkspaceIdx;
                const token = params.token || `${GLib.get_monotonic_time()}`;
                this._pendingSandboxLaunches.push({
                    token,
                    jobId: '',
                    pid: Number(params.pid || 0),
                    matchToken: String(params.hint || '').toLowerCase(),
                    requestedWorkspace: reqWs,
                    userWorkspace,
                    userFocusWindow: global.display.focus_window,
                    ts: GLib.get_monotonic_time(),
                });
                result = {twixi_workspace: twixiWorkspace, user_workspace: userWorkspace, token};
            } else if (action === 'attach_sandbox_pid') {
                const entry = this._pendingSandboxLaunches.find(e => e.token === params.token);
                const pid = Number(params.pid || 0);
                if (entry && pid > 0)
                    entry.pid = pid;
                result = {attached: Boolean(entry)};
            } else if (action === 'switch_workspace') {
                const wm = global.workspace_manager;
                const activeIdx = wm.get_active_workspace_index();
                const nWs = wm.n_workspaces;
                let targetIdx = activeIdx;
                if (params.target === 'twixi')
                    targetIdx = this._twixiWorkspaceIdx >= 0 ? this._twixiWorkspaceIdx : Math.min(activeIdx + 1, nWs - 1);
                else if (params.target === 'next')
                    targetIdx = Math.min(activeIdx + 1, nWs - 1);
                else if (params.target === 'prev' || params.target === 'previous')
                    targetIdx = Math.max(activeIdx - 1, 0);
                else if (typeof params.index === 'number')
                    targetIdx = Math.max(0, Math.min(params.index, nWs - 1));
                wm.get_workspace_by_index(targetIdx)?.activate(global.get_current_time());
                result = {active_workspace: targetIdx, total_workspaces: nWs};
            } else if (action === 'bring_twixi_windows') {
                const activeIdx = global.workspace_manager.get_active_workspace_index();
                let moved = 0;
                for (const win of this._twixiWindows) {
                    try {
                        win.change_workspace_by_index(activeIdx, false);
                        moved += 1;
                    } catch (_e) {
                        // ignore
                    }
                }
                result = {moved, active_workspace: activeIdx};
            } else if (action === 'close_twixi_windows') {
                const count = this._twixiWindows.size;
                this._focusOrCloseTwixiWorkspace('close');
                result = {closed: count};
            } else if (action === 'take_screenshot') {
                const outPath = String(params.path || '').trim();
                const mode = String(params.mode || 'screen').trim().toLowerCase();
                if (!outPath) {
                    ok = false;
                    result = {error: 'missing_path'};
                } else {
                    const file = Gio.File.new_for_path(outPath);
                    const stream = file.replace(null, false, Gio.FileCreateFlags.REPLACE_DESTINATION, null);
                    const shooter = new Shell.Screenshot();
                    const done = (success, errMsg) => {
                        try {
                            stream.close(null);
                        } catch (_e) {
                            // ignore
                        }
                        if (reqId) {
                            this._sendCommand({
                                cmd: 'extension_response',
                                req_id: reqId,
                                ok: success,
                                result: success ? {path: outPath} : {error: errMsg || 'screenshot_failed'},
                            });
                        }
                    };
                    if (mode === 'window') {
                        shooter.screenshot_window(false, false, stream, (_s, res) => {
                            try {
                                shooter.screenshot_window_finish(res);
                                done(true);
                            } catch (e) {
                                done(false, String(e));
                            }
                        });
                    } else {
                        shooter.screenshot(false, stream, (_s, res) => {
                            try {
                                shooter.screenshot_finish(res);
                                done(true);
                            } catch (e) {
                                done(false, String(e));
                            }
                        });
                    }
                    return;
                }
            } else {
                ok = false;
                result = {error: `unknown_action: ${action}`};
            }
        } catch (e) {
            ok = false;
            result = {error: String(e)};
        }

        if (reqId)
            this._sendCommand({cmd: 'extension_response', req_id: reqId, ok, result});
    }

    _handleEvent(event) {
        if (event.event === 'level') {
            this._rig.setMicLevel(Number(event.value || 0));
        } else if (event.event === 'approval_required') {
            this._pendingApproval = event;
            this._applyState('needs_approval', event.reason || `Approve ${event.tool_name}?`);
        } else if (event.event === 'approval_resolved') {
            this._pendingApproval = null;
        } else if (event.event === 'state_changed') {
            this._applyState(event.state, event.message);
        } else if (event.event === 'voice_state') {
            this._voiceEnabled = Boolean(event.enabled);
            this._voiceBtn.label = this._voiceEnabled ? 'Mic On' : 'Mic Off';
        } else if (event.event === 'tts_state') {
            this._ttsMuted = Boolean(event.muted);
        } else if (event.event === 'extension_request') {
            this._handleExtensionRequest(event);
        } else if (event.event === 'launch_in_background_workspace') {
            this._launchInBackgroundWorkspace(event);
        } else if (event.event === 'workspace_control') {
            this._focusOrCloseTwixiWorkspace(event.action);
        }
    }
}
